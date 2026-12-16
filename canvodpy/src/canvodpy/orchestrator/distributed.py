"""Distributed runs: machines share a site's work through claims (ADR 0029).

Every machine runs the same command; they share nothing but the store.
Each one asks the work order (:func:`next_work`) what to claim next,
claims it in the store (:mod:`canvod.store.claims`), processes it while a
heartbeat keeps the claim alive (:class:`Heartbeat`), releases it, and
asks again, until no day of the run's range is open.
"""

from __future__ import annotations

import contextvars
import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from enum import Enum
from pathlib import Path
from types import TracebackType

import structlog

from canvod.store import GnssResearchSite
from canvod.store.claims import Claim, ClaimLostError, Claims, HeldClaim
from canvod.store_metadata import store_exists
from canvod.store_metadata.location import store_location

log = structlog.get_logger(__name__)


class DistributedRunError(ValueError):
    """A distributed run can't start: the message says why and what to do."""


@dataclass(frozen=True)
class ClaimUnit:
    """A group and the unit of its open days (YYYYDOY, in order) to claim."""

    group: str
    days: tuple[str, ...]


class _Signal(Enum):
    WAIT = "wait"
    DONE = "done"


#: Every open group is held by another machine: check again later.
WAIT = _Signal.WAIT
#: No day of the run's range is open.
DONE = _Signal.DONE


def next_work(
    open_days: Mapping[str, Iterable[str]],
    claims: Iterable[Claim],
    unit_days: int,
) -> ClaimUnit | _Signal:
    """What a machine claims next.

    Parameters
    ----------
    open_days
        Per group, the days (YYYYDOY) of the run's range not stored yet.
    claims
        The live claims of the store, of every machine.
    unit_days
        Days per unit (ADR 0021).

    Returns
    -------
    ClaimUnit, WAIT or DONE
        Of the groups no machine holds, the one with the oldest open day,
        with up to ``unit_days`` of its oldest open days; ``WAIT`` if every
        group with open days is held; ``DONE`` if no day is open.
    """
    held = {claim.group for claim in claims}
    open_groups = {group: sorted(days) for group, days in open_days.items()}
    open_groups = {group: days for group, days in open_groups.items() if days}
    if not open_groups:
        return DONE
    free = [
        (days[0], group) for group, days in open_groups.items() if group not in held
    ]
    if not free:
        return WAIT
    _, group = min(free)
    return ClaimUnit(group, tuple(open_groups[group][: max(1, unit_days)]))


def refuse_store_not_on_s3(store_path: Path | str) -> None:
    """Refuse a distributed run on a store that is not on S3.

    Raises
    ------
    DistributedRunError
        If the store is local or on a network mount: Icechunk detects two
        commits at once only on S3 (ADR 0026).
    """
    if store_location(store_path).local_path is not None:
        msg = (
            f"A distributed run needs its stores on S3, but the GNSS store is "
            f"at {store_path}: on a local folder or a network mount, Icechunk "
            "can't tell when two machines commit at once, and one commit is "
            "lost. Set processing.storage.stores_root_dir to s3://bucket/prefix, "
            "or run without --distributed on one machine."
        )
        raise DistributedRunError(msg)


def check_machine_name(machine_name: str | None) -> str:
    """The machine name a distributed run needs.

    Raises
    ------
    DistributedRunError
        If none is set.
    """
    if not machine_name:
        msg = (
            "A distributed run needs a name for this machine: set "
            "processing.storage.machine_name in the settings, a different "
            "one on each machine (e.g. 'rivendell'). It shows in the store's "
            "log book, so canvodpy doesn't take the computer's name."
        )
        raise DistributedRunError(msg)
    return machine_name


def refuse_machine_name_in_use(claims: Claims) -> None:
    """Refuse to start while a live claim carries this machine name.

    Raises
    ------
    DistributedRunError
        If a live claim carries this machine's name under another run id:
        two machines were given the same name, or a run of this machine
        still holds a claim.
    """
    in_use = claims.machine_name_in_use()
    if in_use:
        held = ", ".join(
            f"'{c.group}' ({c.first_day} to {c.last_day}, run {c.run_id})"
            for c in in_use
        )
        msg = (
            f"The machine name '{claims.machine_name}' is in use: a live claim "
            f"carries it under another run: {held}. Give each machine its own "
            "processing.storage.machine_name. If that run of this machine has "
            "stopped, wait until its claims are stale "
            f"({claims.stale_after} without a heartbeat), then start again."
        )
        raise DistributedRunError(msg)


def open_claims(
    site: GnssResearchSite,
    *,
    machine_name: str,
    run_id: str,
    stale_after: timedelta,
    gnss_store_strategy: str,
) -> Claims:
    """This machine's claims on the site's GNSS store, after the start checks.

    Raises
    ------
    DistributedRunError
        If the GNSS store is not on S3, doesn't exist yet, or is written
        with a strategy other than ``skip``, or if a live claim carries this
        machine name under another run id.
    """
    refuse_store_not_on_s3(site.gnss_store_path)
    if gnss_store_strategy != "skip":
        msg = (
            "A distributed run needs processing.storage.gnss_store_strategy "
            f"'skip', but it is '{gnss_store_strategy}': the machines find the "
            "days still to do by the files stored. Run without --distributed "
            "to write over stored files."
        )
        raise DistributedRunError(msg)
    if not store_exists(site.gnss_store_path):
        msg = (
            f"The GNSS store at {site.gnss_store_path} doesn't exist yet, and "
            "machines of a distributed run can't create it together. Create "
            "it with a run of one day on one machine, without --distributed "
            "(canvodpy run --site SITE --start DAY --end DAY), then start the "
            "distributed runs."
        )
        raise DistributedRunError(msg)
    claims = Claims(
        site.gnss_store.repo,
        location=site.gnss_store_path,
        machine_name=machine_name,
        run_id=run_id,
        stale_after=stale_after,
    )
    refuse_machine_name_in_use(claims)
    return claims


class Heartbeat:
    """Keep a held claim alive while its unit is processed.

    A thread sends a heartbeat every ``interval``. When one is refused,
    another machine took the claim over: :attr:`lost` is set and
    ``on_lost`` is called, so the run can drop the unit.
    """

    def __init__(
        self,
        held: HeldClaim,
        interval: timedelta,
        on_lost: Callable[[], None],
    ) -> None:
        self._held = held
        self._interval = interval.total_seconds()
        self._on_lost = on_lost
        self._stop = threading.Event()
        self.lost = threading.Event()
        # In a copy of the caller's context, so its log has the run id.
        self._thread = threading.Thread(
            target=contextvars.copy_context().run,
            args=(self._beat,),
            name="canvodpy-heartbeat",
            daemon=True,
        )

    def _beat(self) -> None:
        while not self._stop.wait(self._interval):
            try:
                self._held.heartbeat()
            except ClaimLostError:
                log.warning(
                    "claim_lost",
                    group=self._held.group,
                    first_day=str(self._held.days[0]),
                    last_day=str(self._held.days[1]),
                )
                self.lost.set()
                self._on_lost()
                return
            except Exception:
                # A failed heartbeat (e.g. the network) is tried again at
                # the next interval; the claim is stale only once the stale
                # time has passed without one.
                log.warning("heartbeat_failed", group=self._held.group, exc_info=True)

    def __enter__(self) -> Heartbeat:
        self._thread.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._stop.set()
        self._thread.join()
