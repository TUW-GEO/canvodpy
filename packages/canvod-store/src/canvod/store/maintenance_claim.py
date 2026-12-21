"""The maintenance claim of a store on S3: one expiry or garbage collection at a time.

Icechunk lets only one expiry or garbage collection run on a repository at
a time, and has no lock of its own. On a local store, ``commit_lock`` keeps
maintenance to one at a time on the one machine that can reach it. A store
on S3 can be maintained from any machine, so maintenance there first takes
the maintenance claim, the branch :data:`MAINTENANCE_BRANCH` (#838).

The claim is a lease, not a claim with heartbeats as in a distributed run
(ADR 0029): any commit to the store, also on another branch, makes a
running expiry or garbage collection start over, so maintenance makes no
commit while it works. Its claim commit records when the lease ends; until
then every other machine is refused. Maintenance then releases it with
another empty commit, conditional on its own claim commit like every claim
commit, so a machine that kept it past its lease finds it taken over and
says so.

The branch lives under the reserved name ``canvod`` (``RESERVED_STORE_GROUPS``),
so it never clashes with the claim branch of a receiver or VOD analysis, and
under :data:`~canvod.store.claims.CLAIM_PREFIX`, so expiry and branch
clean-up keep it as they keep every claim branch.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import icechunk
import structlog

from canvod.store.claims import CLAIMED, MAINTENANCE_BRANCH, RELEASED, _utcnow
from canvod.store_metadata.status import refusing_read_only, writable_session

if TYPE_CHECKING:
    from canvod.store_metadata.location import StoreLocation

log = structlog.get_logger(__name__)

#: How long a maintenance claim holds when the settings don't say
#: (``processing.storage.maintenance.lease_hours``).
DEFAULT_LEASE = timedelta(hours=6)


class MaintenanceClaimedError(Exception):
    """Another machine holds the maintenance claim of the store."""


class StoreBusyError(Exception):
    """Runs hold live claims on the store: maintenance waits for a quiet store.

    Any commit to the store makes a running expiry or garbage collection
    start over, so on a store that runs write, maintenance may never end
    (#838).
    """


class MachineNameNeededError(Exception):
    """Maintenance of a store on S3 needs a name for this machine."""


@dataclass(frozen=True)
class MaintenanceClaim:
    """A live maintenance claim, as read from the tip of its branch."""

    machine_name: str
    maintenance_id: str
    claimed_at: datetime
    lease_until: datetime


def _held(tip: icechunk.SnapshotInfo, now: datetime) -> MaintenanceClaim | None:
    meta = tip.metadata or {}
    if meta.get("claim") != CLAIMED:
        return None
    lease_until = datetime.fromisoformat(meta["lease_until"])
    if now >= lease_until:
        return None
    return MaintenanceClaim(
        machine_name=meta["machine_name"],
        maintenance_id=meta["maintenance_id"],
        claimed_at=datetime.fromisoformat(meta["at"]),
        lease_until=lease_until,
    )


def live_maintenance_claim(
    repo: icechunk.Repository, clock: Callable[[], datetime] = _utcnow
) -> MaintenanceClaim | None:
    """The maintenance claim of the store, if one is live."""
    if MAINTENANCE_BRANCH not in repo.list_branches():
        return None
    tip = repo.lookup_snapshot(repo.lookup_branch(MAINTENANCE_BRANCH))
    return _held(tip, clock())


def _maintenance_branch(
    repo: icechunk.Repository, location: StoreLocation | Path | str
) -> str:
    """The maintenance branch, created from the store's first snapshot.

    The first snapshot holds no data, so the branch keeps no chunk from
    being garbage collected.
    """
    if MAINTENANCE_BRANCH in repo.list_branches():
        return MAINTENANCE_BRANCH
    *_, first = repo.ancestry(branch="main")
    try:
        with refusing_read_only(repo, location):
            repo.create_branch(MAINTENANCE_BRANCH, first.id)
    except icechunk.AlreadyExistsError:
        pass  # another machine created it meanwhile
    return MAINTENANCE_BRANCH


def _refusal(claim: MaintenanceClaim, location: object) -> MaintenanceClaimedError:
    return MaintenanceClaimedError(
        f"The store at {location} is being maintained by machine "
        f"'{claim.machine_name}' (since {claim.claimed_at.isoformat()}, lease "
        f"until {claim.lease_until.isoformat()}). Icechunk lets one expiry or "
        "garbage collection run at a time; try again after it ends."
    )


@contextmanager
def maintenance_claim(
    repo: icechunk.Repository,
    *,
    location: StoreLocation | Path | str,
    machine_name: str,
    lease: timedelta = DEFAULT_LEASE,
    clock: Callable[[], datetime] = _utcnow,
) -> Generator[MaintenanceClaim]:
    """Hold the maintenance claim of the store while the block runs.

    Raises
    ------
    MaintenanceClaimedError
        If another machine holds the claim, or won the race for it.
    StoreReadOnlyError
        If the store is read-only.
    """
    branch = _maintenance_branch(repo, location)
    session = writable_session(repo, branch, location)
    now = clock()
    held = _held(repo.lookup_snapshot(session.snapshot_id), now)
    if held is not None:
        raise _refusal(held, location)
    claim = MaintenanceClaim(
        machine_name=machine_name,
        maintenance_id=uuid.uuid4().hex[:12],
        claimed_at=now,
        lease_until=now + lease,
    )
    try:
        snapshot_id = session.commit(
            f"Maintenance claimed: machine {machine_name}, lease until "
            f"{claim.lease_until.isoformat()}",
            metadata=_metadata(CLAIMED, claim, now),
            allow_empty=True,
        )
    except icechunk.ConflictError:
        winner = live_maintenance_claim(repo, clock)
        if winner is None:  # released in between; one try is enough
            raise
        raise _refusal(winner, location) from None
    log.info(
        "maintenance_claimed",
        machine_name=machine_name,
        lease_until=claim.lease_until.isoformat(),
    )
    try:
        yield claim
    finally:
        _release(repo, location, claim, snapshot_id, clock)


def _release(
    repo: icechunk.Repository,
    location: StoreLocation | Path | str,
    claim: MaintenanceClaim,
    snapshot_id: str,
    clock: Callable[[], datetime],
) -> None:
    """Release the claim, if it is still this maintenance's.

    Runs after maintenance, also after a failed one, so it never raises: an
    error here would hide the error of the maintenance. A claim it can't
    release holds until its lease ends.
    """
    try:
        released = _release_if_ours(repo, location, claim, snapshot_id, clock)
    except Exception as error:
        log.warning(
            "maintenance_release_failed",
            machine_name=claim.machine_name,
            lease_until=claim.lease_until.isoformat(),
            error=repr(error),
            hint="The claim holds until its lease ends.",
        )
        return
    if not released:
        log.warning(
            "maintenance_lease_ran_out",
            machine_name=claim.machine_name,
            lease_until=claim.lease_until.isoformat(),
            hint=(
                "Maintenance ran past its lease and another machine claimed the "
                "store; raise processing.storage.maintenance.lease_hours"
            ),
        )
    elif clock() > claim.lease_until:
        log.warning(
            "maintenance_ran_past_its_lease",
            machine_name=claim.machine_name,
            lease_until=claim.lease_until.isoformat(),
            hint=(
                "No other machine claimed the store, but one could have "
                "started maintenance meanwhile; raise "
                "processing.storage.maintenance.lease_hours"
            ),
        )


def _release_if_ours(
    repo: icechunk.Repository,
    location: StoreLocation | Path | str,
    claim: MaintenanceClaim,
    snapshot_id: str,
    clock: Callable[[], datetime],
) -> bool:
    """Commit the release on our claim commit; false if it was taken over."""
    session = writable_session(repo, MAINTENANCE_BRANCH, location)
    if session.snapshot_id != snapshot_id:
        return False
    try:
        session.commit(
            f"Maintenance released: machine {claim.machine_name}",
            metadata=_metadata(RELEASED, claim, clock()),
            allow_empty=True,
        )
    except icechunk.ConflictError:
        # Icechunk also raises it when it runs out of tries to update the
        # repository info; then the claim is still ours and holds.
        if repo.lookup_branch(MAINTENANCE_BRANCH) == snapshot_id:
            raise
        return False
    log.info("maintenance_released", machine_name=claim.machine_name)
    return True


def _metadata(kind: str, claim: MaintenanceClaim, now: datetime) -> dict:
    return {
        "claim": kind,
        "group": "canvod/maintenance",
        "machine_name": claim.machine_name,
        "maintenance_id": claim.maintenance_id,
        "lease_until": claim.lease_until.isoformat(),
        "at": now.isoformat(),
    }
