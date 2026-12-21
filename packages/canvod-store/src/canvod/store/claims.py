"""Claims of distributed runs: which machine writes a group of a store (ADR 0029).

Each group of the GNSS store and the VOD store has one claim branch,
``claims/<group>``, created once from the store's first snapshot and never
deleted. A machine changes it only with empty commits on the tip it read,
so Icechunk's conditional commit decides every race: of two machines that
commit on one tip, one lands and the other gets ``ConflictError``.

| Commit    | Allowed when                                                    |
|-----------|-----------------------------------------------------------------|
| claimed   | the tip says released, or its last heartbeat is older than the  |
|           | stale time the store keeps                                      |
| heartbeat | the tip is the holder's own last commit                         |
| released  | the tip is the holder's own last commit                         |

Each claim commit's metadata carries the kind, the group, the unit of
days, the run id, the machine name, and the time of the commit by the
machine's clock (the clock Icechunk's ``written_at`` comes from too, kept
in the metadata so tests can pass their own); so the machines' clocks
must agree within a few minutes.

These commits don't go through ``commit_with_rebase``: they change no
data and no metadata, and a claim must never be rebased onto another
machine's commit, since the conflict is the answer.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import icechunk

from canvod.store_metadata.schema import DEFAULT_CLAIM_STALE_AFTER_MINUTES
from canvod.store_metadata.status import writable_session

if TYPE_CHECKING:
    from canvod.store_metadata.location import StoreLocation

#: Prefix of the claim branches; it holds no ``_temp``, so branch clean-up
#: never takes a claim branch for a temporary one.
CLAIM_PREFIX = "claims/"

#: A claim without a heartbeat for longer than this is dead (ADR 0029),
#: on a store that keeps no stale time of its own (#827).
DEFAULT_STALE_AFTER = timedelta(minutes=DEFAULT_CLAIM_STALE_AFTER_MINUTES)

CLAIMED = "claimed"
HEARTBEAT = "heartbeat"
RELEASED = "released"
_HELD = (CLAIMED, HEARTBEAT)


class ClaimLostError(Exception):
    """Another machine took the claim over: the run must drop its unit.

    Not a ``RuntimeError``: runs count a ``RuntimeError`` of a commit as a
    failed day, and a lost claim fails no day.
    """


def claim_branch(group: str) -> str:
    """The claim branch of ``group``."""
    return f"{CLAIM_PREFIX}{group}"


#: The branch of the maintenance claim of a store on S3 (#838), under the
#: reserved name ``canvod``; :mod:`canvod.store.maintenance_claim` holds it.
MAINTENANCE_BRANCH = claim_branch("canvod/maintenance")


def is_claim_branch(branch: str) -> bool:
    """Whether ``branch`` is a claim branch."""
    return branch.startswith(CLAIM_PREFIX)


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _commit_time(tip: icechunk.SnapshotInfo) -> datetime:
    """When a claim commit was made, by the clock of its machine."""
    return datetime.fromisoformat(tip.metadata["at"])


@dataclass(frozen=True)
class Claim:
    """A live claim, as read from the tip of its claim branch."""

    group: str
    first_day: date
    last_day: date
    machine_name: str
    run_id: str
    last_heartbeat: datetime


def store_stale_after(repo: icechunk.Repository) -> timedelta:
    """The stale time of claims the store keeps (#827).

    Every machine of a distributed run judges claims by it, so they never
    disagree on when a claim is stale. A store created before keeps none
    and has the default, :data:`DEFAULT_STALE_AFTER`.
    """
    claims = (repo.get_metadata() or {}).get("claims") or {}
    minutes = claims.get("stale_after_minutes")
    return DEFAULT_STALE_AFTER if minutes is None else timedelta(minutes=minutes)


def _free(tip: icechunk.SnapshotInfo, stale_after: timedelta, now: datetime) -> bool:
    """Whether a claim branch's tip lets a machine claim the group."""
    kind = (tip.metadata or {}).get("claim")
    if kind not in _HELD:
        return True
    return now - _commit_time(tip) > stale_after


def live_claims(
    repo: icechunk.Repository,
    stale_after: timedelta | None = None,
    clock: Callable[[], datetime] = _utcnow,
) -> list[Claim]:
    """The live claims of a store, of every machine, sorted by group.

    A claim is live when its last commit is a claim or a heartbeat no
    older than ``stale_after``; by default the store's stale time
    (:func:`store_stale_after`). The maintenance claim is not a claim of a
    run and is not listed (:func:`~canvod.store.maintenance_claim.live_maintenance_claim`).
    """
    if stale_after is None:
        stale_after = store_stale_after(repo)
    now = clock()
    claims = []
    for branch in sorted(repo.list_branches()):
        if not is_claim_branch(branch) or branch == MAINTENANCE_BRANCH:
            continue
        tip = repo.lookup_snapshot(repo.lookup_branch(branch))
        if _free(tip, stale_after, now):
            continue
        meta = tip.metadata
        claims.append(
            Claim(
                group=meta["group"],
                first_day=date.fromisoformat(meta["first_day"]),
                last_day=date.fromisoformat(meta["last_day"]),
                machine_name=meta["machine_name"],
                run_id=meta["run_id"],
                last_heartbeat=_commit_time(tip),
            )
        )
    return claims


class HeldClaim:
    """A claim this machine holds: send heartbeats, then release it."""

    def __init__(
        self, claims: Claims, group: str, days: tuple[date, date], snapshot_id: str
    ) -> None:
        self._claims = claims
        self.group = group
        self.days = days
        self._snapshot_id = snapshot_id
        self.released = False
        # A heartbeat thread and the run's check before a commit share it.
        self._lock = threading.Lock()

    def check(self) -> None:
        """Make sure the claim is still this machine's, before a data commit.

        Raises
        ------
        ClaimLostError
            If another machine took the claim over.
        RuntimeError
            If the claim was released.
        """
        with self._lock:
            self._claims._check_held(self)

    def heartbeat(self) -> None:
        """Keep the claim alive.

        Raises
        ------
        ClaimLostError
            If another machine took the claim over.
        RuntimeError
            If the claim was released: claim the group again instead.
        """
        with self._lock:
            self._snapshot_id = self._claims._commit_held(self, HEARTBEAT)

    def release(self) -> None:
        """Free the group for other machines.

        Raises
        ------
        ClaimLostError
            If another machine took the claim over.
        RuntimeError
            If the claim was released already.
        """
        with self._lock:
            self._snapshot_id = self._claims._commit_held(self, RELEASED)
            self.released = True


class Claims:
    """One machine's claims on the groups of one store.

    Parameters
    ----------
    repo : icechunk.Repository
        The store's repository.
    location : StoreLocation, Path or str
        The store's location, named when a read-only store refuses a claim.
    machine_name : str
        The machine name the user set; never the host name.
    run_id : str
        The id of the run that claims.
    stale_after : timedelta, optional
        A claim without a heartbeat for longer than this is dead. Default:
        the store's stale time (:func:`store_stale_after`), read once here;
        a run started before the store's stale time changes keeps the old
        one.
    clock : callable, optional
        Returns the time now, in UTC; tests pass their own.
    """

    def __init__(
        self,
        repo: icechunk.Repository,
        *,
        location: StoreLocation | Path | str,
        machine_name: str,
        run_id: str,
        stale_after: timedelta | None = None,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        self._repo = repo
        self._location = location
        self.machine_name = machine_name
        self.run_id = run_id
        self.stale_after = (
            store_stale_after(repo) if stale_after is None else stale_after
        )
        self._clock = clock

    def claim(self, group: str, days: tuple[date, date]) -> HeldClaim | None:
        """Claim ``group`` for the unit of ``days`` (first and last day).

        Returns
        -------
        HeldClaim or None
            The claim, or None if another machine holds the group or won
            the race for it.
        """
        branch = self._claim_branch(group)
        session = writable_session(self._repo, branch, self._location)
        tip = self._repo.lookup_snapshot(session.snapshot_id)
        if not self._free(tip):
            return None
        try:
            snapshot_id = self._commit(session, CLAIMED, group, days)
        except icechunk.ConflictError:
            return None
        return HeldClaim(self, group, days, snapshot_id)

    def live(self) -> list[Claim]:
        """The live claims of the store, of every machine, sorted by group."""
        return live_claims(self._repo, self.stale_after, self._clock)

    def machine_name_in_use(self) -> list[Claim]:
        """Live claims that carry this machine name under another run id.

        A run refuses to start when there is one: two machines were given
        the same name, or a run of this machine still holds claims. Names
        that differ only in case count as the same name.
        """
        name = self.machine_name.lower()
        return [
            claim
            for claim in self.live()
            if claim.machine_name.lower() == name and claim.run_id != self.run_id
        ]

    # ── internals ────────────────────────────────────────────────────────

    def _free(self, tip: icechunk.SnapshotInfo) -> bool:
        """Whether the claim branch's tip lets a machine claim the group."""
        return _free(tip, self.stale_after, self._clock())

    def _claim_branch(self, group: str) -> str:
        """The claim branch of ``group``, created from the first snapshot.

        The first snapshot holds no data, so the branch keeps no chunk
        from being garbage collected.
        """
        branch = claim_branch(group)
        if branch in self._repo.list_branches():
            return branch
        *_, first = self._repo.ancestry(branch="main")
        try:
            self._repo.create_branch(branch, first.id)
        except icechunk.AlreadyExistsError:
            pass  # another machine created it meanwhile
        return branch

    @staticmethod
    def _refuse_released(held: HeldClaim) -> None:
        if held.released:
            msg = (
                f"The claim on group '{held.group}' was released; "
                "claim the group again."
            )
            raise RuntimeError(msg)

    @staticmethod
    def _lost(held: HeldClaim) -> ClaimLostError:
        return ClaimLostError(
            f"The claim on group '{held.group}' "
            f"({held.days[0]} to {held.days[1]}) was taken over by another "
            "machine after a missed heartbeat; drop the unit and claim again."
        )

    def _check_held(self, held: HeldClaim) -> None:
        """Raise unless the claim branch's tip is the holder's last commit."""
        self._refuse_released(held)
        if self._repo.lookup_branch(claim_branch(held.group)) != held._snapshot_id:
            raise self._lost(held)

    def _commit_held(self, held: HeldClaim, kind: str) -> str:
        """Commit ``kind`` on a held claim, conditional on its last commit."""
        self._refuse_released(held)
        branch = claim_branch(held.group)
        session = writable_session(self._repo, branch, self._location)
        lost = self._lost(held)
        if session.snapshot_id != held._snapshot_id:
            raise lost
        try:
            return self._commit(session, kind, held.group, held.days)
        except icechunk.ConflictError as error:
            # Icechunk also raises it when it ran out of tries to update the
            # repository info; then the tip is still this claim's and the
            # next heartbeat tries again.
            if self._repo.lookup_branch(branch) == held._snapshot_id:
                raise
            raise lost from error

    def _commit(
        self,
        session: icechunk.Session,
        kind: str,
        group: str,
        days: tuple[date, date],
    ) -> str:
        """An empty commit of ``kind`` on the claim branch; may conflict."""
        return session.commit(
            self._message(kind, group, days),
            metadata=self._metadata(kind, group, days),
            allow_empty=True,
        )

    def _metadata(self, kind: str, group: str, days: tuple[date, date]) -> dict:
        return {
            "claim": kind,
            "group": group,
            "first_day": days[0].isoformat(),
            "last_day": days[1].isoformat(),
            "machine_name": self.machine_name,
            "run_id": self.run_id,
            "at": self._clock().isoformat(),
        }

    def _message(self, kind: str, group: str, days: tuple[date, date]) -> str:
        return (
            f"Claim {kind}: {group}, {days[0]} to {days[1]}, "
            f"machine {self.machine_name} (run={self.run_id})"
        )
