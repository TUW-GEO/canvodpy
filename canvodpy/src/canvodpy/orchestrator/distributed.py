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
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from enum import Enum
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING

import structlog

from canvod.store import GnssResearchSite
from canvod.store.claims import Claim, ClaimLostError, Claims, HeldClaim
from canvod.store_metadata import store_exists
from canvod.store_metadata.location import store_location

if TYPE_CHECKING:
    from canvodpy.orchestrator.vod_phase import VodUnitReport

log = structlog.get_logger(__name__)


class DistributedRunError(ValueError):
    """A distributed run can't start: the message says why and what to do."""


@dataclass(frozen=True)
class ClaimUnit:
    """A group and the unit of its open days (YYYYDOY, in order) to claim.

    ``store`` says which store the group is in: ``"gnss"`` for a receiver
    group, ``"vod"`` for a VOD analysis.
    """

    group: str
    days: tuple[str, ...]
    store: str = "gnss"


@dataclass(frozen=True)
class VodOpen:
    """The open days (YYYYDOY) of one VOD analysis in the run's range.

    Attributes
    ----------
    inputs
        The GNSS groups the analysis reads (canopy and reference).
    ready
        Days whose inputs are stored and whose VOD is still to compute.
    missing
        Days an input of which is not stored.
    """

    inputs: tuple[str, ...]
    ready: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()


@dataclass(frozen=True)
class VodWork:
    """What a distributed run needs to compute VOD (ADR 0029).

    Attributes
    ----------
    claims
        This machine's claims on the VOD store.
    open_days
        Per analysis, which of the given days (YYYYDOY) still need their
        VOD (:meth:`canvodpy.vod_computer.VodComputer.open_days`).
    compute
        Computes and writes the VOD of an analysis on a unit of days; the
        third argument raises when the claim was lost, and is called before
        each commit. Returns what was done (a ``VodUnitReport``).
    """

    claims: Claims
    open_days: Callable[[Sequence[str]], Mapping[str, VodOpen]]
    compute: Callable[[str, tuple[str, ...], Callable[[], None]], VodUnitReport]


@dataclass(frozen=True)
class VodUnitDone:
    """A claimed unit of a VOD analysis, computed (or failed) by this machine."""

    analysis: str
    days: tuple[str, ...]
    report: VodUnitReport | None = None
    error: Exception | None = None


class _Signal(Enum):
    WAIT = "wait"
    DONE = "done"


#: Every open group is held by another machine, or VOD days wait for their
#: inputs: check again later.
WAIT = _Signal.WAIT
#: No day of the run's range is open.
DONE = _Signal.DONE


def next_work(
    open_days: Mapping[str, Iterable[str]],
    claims: Iterable[Claim],
    unit_days: int,
    *,
    vod: Mapping[str, VodOpen] | None = None,
    vod_claims: Iterable[Claim] = (),
) -> ClaimUnit | _Signal:
    """What a machine claims next.

    GNSS groups come first: of the groups no machine holds, the one with
    the oldest open day. Then VOD analyses: of those no machine holds, the
    one with the oldest day whose inputs are stored.

    Parameters
    ----------
    open_days
        Per GNSS group, the days (YYYYDOY) of the run's range not stored
        yet.
    claims
        The live claims of the GNSS store, of every machine.
    unit_days
        Days per unit (ADR 0021).
    vod
        Per VOD analysis, its open days; ``None`` when the run computes no
        VOD.
    vod_claims
        The live claims of the VOD store, of every machine.

    Returns
    -------
    ClaimUnit, WAIT or DONE
        A group with up to ``unit_days`` of its oldest open days;
        ``WAIT`` while open days are held by other machines, or VOD days
        wait for inputs that are still open; ``DONE`` otherwise. A VOD day
        whose inputs are neither stored nor open (no files, or failed on
        this machine) gets no VOD and doesn't keep the run waiting.
    """
    n = max(1, unit_days)
    gnss_open = {group: sorted(set(days)) for group, days in open_days.items()}
    gnss_open = {group: days for group, days in gnss_open.items() if days}
    work = _oldest_free(gnss_open, {claim.group for claim in claims}, n)
    if work is not None:
        return work
    waiting = bool(gnss_open)
    if vod:
        ready = {name: sorted(set(v.ready)) for name, v in vod.items()}
        ready = {name: days for name, days in ready.items() if days}
        work = _oldest_free(ready, {claim.group for claim in vod_claims}, n)
        if work is not None:
            return ClaimUnit(work.group, work.days, store="vod")
        open_sets = {group: set(days) for group, days in gnss_open.items()}
        waiting = (
            waiting
            or bool(ready)
            or any(
                day in open_sets.get(group, ())
                for v in vod.values()
                for day in v.missing
                for group in v.inputs
            )
        )
    return WAIT if waiting else DONE


def _oldest_free(
    open_days: Mapping[str, list[str]], held: set[str], unit_days: int
) -> ClaimUnit | None:
    """Of the groups not ``held``, the one with the oldest open day."""
    free = [(days[0], group) for group, days in open_days.items() if group not in held]
    if not free:
        return None
    _, group = min(free)
    return ClaimUnit(group, tuple(open_days[group][:unit_days]))


def refuse_store_not_on_s3(store_path: Path | str, kind: str = "GNSS") -> None:
    """Refuse a distributed run on a store that is not on S3.

    Raises
    ------
    DistributedRunError
        If the store is local or on a network mount: Icechunk detects two
        commits at once only on S3 (ADR 0026).
    """
    if store_location(store_path).local_path is not None:
        msg = (
            f"A distributed run needs its stores on S3, but the {kind} store is "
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


def open_vod_claims(
    site: GnssResearchSite,
    *,
    machine_name: str,
    run_id: str,
    stale_after: timedelta,
) -> Claims:
    """This machine's claims on the site's VOD store, after the start checks.

    Called when the run computes VOD, after :func:`open_claims`.

    Raises
    ------
    DistributedRunError
        If the VOD store is not on S3 or doesn't exist yet, or if a live
        claim carries this machine name under another run id.
    """
    refuse_store_not_on_s3(site.vod_store_path, "VOD")
    if not store_exists(site.vod_store_path):
        msg = (
            f"The VOD store at {site.vod_store_path} doesn't exist yet, and "
            "machines of a distributed run can't create it together. Create "
            "it with a run of one day on one machine, without --distributed "
            "(canvodpy run --site SITE --start DAY --end DAY), then start the "
            "distributed runs."
        )
        raise DistributedRunError(msg)
    claims = Claims(
        site.vod_store.repo,
        location=site.vod_store_path,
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
