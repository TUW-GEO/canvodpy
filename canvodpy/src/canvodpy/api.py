"""High-level public API for canvodpy.

This module provides the user-friendly API.

Recommended surfaces:
- Run the pipeline via the ``canvodpy`` CLI (production runs, resumable).
- Script a configured pipeline run in Python via ``Site.pipeline()``
  (``Pipeline`` class) — this is what the CLI wraps internally.

Examples
--------
Object-oriented (recommended for Python-native pipeline runs):
    >>> from canvodpy import Site, Pipeline
    >>> site = Site("ExampleSite")
    >>> pipeline = site.pipeline()
    >>> data = pipeline.process_date("2025001")

Low-level (full control):
    >>> from canvod.store import GnssResearchSite
    >>> from canvodpy.processor.pipeline_orchestrator import PipelineOrchestrator
    >>> # Direct access to internals

"""

from __future__ import annotations

import sys
import time
from contextlib import ExitStack
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any

from canvod.utils.tools import removed, removed_argument
from canvodpy.orchestrator.distributed import VodUnitDone
from canvodpy.orchestrator.refusals import STORE_REFUSALS
from canvodpy.orchestrator.resources import remove_no_effect_arguments
from canvodpy.orchestrator.run_dates import check_run_dates
from canvodpy.vod_computer import VodComputer

# Lazy imports to avoid circular dependencies

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Sequence
    from pathlib import Path
    from types import TracebackType

    import xarray as xr

    from canvod.store import MyIcechunkStore
    from canvodpy.orchestrator.derived_updates import UpdateFailure
    from canvodpy.orchestrator.vod_phase import VodUnitReport


class Site:
    """User-friendly wrapper around GnssResearchSite.

    Provides a clean, modern API for site management while using
    the proven GnssResearchSite implementation internally.

    Parameters
    ----------
    name : str
        Site name from configuration (e.g., "ExampleSite")

    Attributes
    ----------
    name : str
        Site name
    receivers : dict
        All configured receivers
    active_receivers : dict
        Only active receivers
    vod_analyses : dict
        Configured VOD analysis pairs
    gnss_store
        Access to RINEX data store
    vod_store
        Access to VOD results store

    Examples
    --------
    >>> site = Site("ExampleSite")
    >>> print(site.receivers)
    {'canopy_01': {...}, 'reference_01': {...}}

    >>> # Create pipeline
    >>> pipeline = site.pipeline()

    >>> # Access stores
    >>> site.gnss_store.list_groups()

    """

    def __init__(self, name: str) -> None:
        # Lazy import to avoid circular dependency
        from canvod.store import GnssResearchSite
        from canvod.utils.remote_file import new_run

        # A new Site is a new run: settings and recipes given as links are
        # fetched again, also in a notebook that runs more than once.
        new_run()

        # Use proven implementation
        self._site = GnssResearchSite(name)
        self.name = name

    @property
    def receivers(self) -> dict:
        """Get all configured receivers."""
        return self._site.receivers

    @property
    def active_receivers(self) -> dict:
        """Get only active receivers."""
        return self._site.active_receivers

    @property
    def vod_analyses(self) -> dict:
        """Get configured VOD analysis pairs."""
        return self._site.active_vod_analyses

    @property
    def vod(self) -> VodComputer:
        """Lazy VOD computation helper."""
        if not hasattr(self, "_vod_computer"):
            self._vod_computer = VodComputer(self)
        return self._vod_computer

    @property
    def gnss_store(self) -> MyIcechunkStore:
        """Access RINEX data store."""
        return self._site.gnss_store

    @property
    def vod_store(self) -> MyIcechunkStore:
        """Access VOD results store."""
        return self._site.vod_store

    @property
    def gnss_store_path(self) -> Path | str:
        """Where the site's GNSS store is, from the settings; read-only.

        A local directory, or the ``s3://`` URL of a store on S3.
        """
        return self._site.gnss_store_path

    @property
    def vod_store_path(self) -> Path | str:
        """Where the site's VOD store is, from the settings; read-only.

        A local directory, or the ``s3://`` URL of a store on S3.
        """
        return self._site.vod_store_path

    @remove_no_effect_arguments
    @removed_argument(
        "days_per_batch",
        "The 'days_per_batch' argument of Site.pipeline() was deprecated in v1.0.0 "
        "and removed in v2.0.0. A run derives its days per unit from the "
        "memory budget. Remove the argument.",
    )
    def pipeline(
        self,
        keep_vars: list[str] | None = None,
        aux_agency: str | None = None,
        n_workers: int | None = None,
        dry_run: bool = False,
        days_per_batch: int | None = None,
        max_memory_gb: float | None = None,
        cpu_affinity: list[int] | None = None,
        nice_priority: int | None = None,
        threads_per_worker: int | None = None,
        on_group_written: Callable[[str], None] | None = None,
        label: str | None = None,
        on_discovery_start: Callable[[str, Path], None] | None = None,
        on_discovery_end: Callable[[str, int, int, float], None] | None = None,
        on_incomplete_day: Callable[[str, str, int, int], None] | None = None,
        on_days_without_vod: Callable[[str, list[str]], None] | None = None,
        on_satellites_without_position: (
            Callable[[str, str, dict[str, int]], None] | None
        ) = None,
        distributed: bool = False,
    ) -> Pipeline:
        """Create a processing pipeline for this site.

        All parameters default to ``None``, which means "read from config".
        Explicit values override the config.

        Reader format is configured per-receiver via ``reader_format`` in
        the ``sites:`` section of ``config/canvod-settings.yaml`` (default:
        ``"auto"``).

        Parameters
        ----------
        keep_vars : list[str], optional
            RINEX variables to keep. Default: from config.
        aux_agency : str, optional
            Analysis center for auxiliary data (COD, ESA, GFZ, JPL).
            Default: from config.
        n_workers : int, optional
            Number of parallel workers. Default: from config.
        dry_run : bool, default False
            If True, simulate processing without execution.
        max_memory_gb : float, optional
            Memory budget of the run in GB: the workers and the days per
            unit are sized to fit it. Default: from config; without a value
            there, the memory available when the run starts.
        threads_per_worker : int, optional
            Threads per worker process. Default: from config.
        on_group_written : Callable[[str], None], optional
            Called with the receiver-group name each time a group's data for
            one day finishes writing to Icechunk. Lets a caller drive its own
            progress display (e.g. the CLI's per-site/receiver rows) without
            this class owning any display itself.
        label : str, optional
            Free-text label of the run, stored in the run history (for
            example to group the repetitions of a benchmark).
        on_discovery_start : Callable[[str, Path], None], optional
            Called with the receiver name and its data folder when the run
            starts finding that receiver's files.
        on_discovery_end : Callable[[str, int, int, float], None], optional
            Called with the receiver name, the number of files found, the
            number of days and the elapsed seconds when the run has found
            them.
        on_incomplete_day : Callable[[str, str, int, int], None], optional
            Called with ``(receiver, YYYYDOY, files_found, files_expected)``
            for each receiver-day to process that has fewer files than its
            file length gives for a whole day. Today is not checked.
        on_days_without_vod : Callable[[str, list[str]], None], optional
            Called with a receiver and the days in the range on which it has
            no files while its pair has: those days are not processed and
            get no VOD.
        on_satellites_without_position : Callable[[str, str, dict[str, int]], None], optional
            Called with ``(receiver, YYYYDOY, {satellite: epochs})`` for each
            processed receiver-day with satellites observed at epochs
            without a position (no orbit record or product): their angles
            are NaN.
        distributed : bool, default False
            Share the site's work with other machines that run the same
            (ADR 0029): :meth:`Pipeline.run` claims one receiver and unit
            of days at a time in the store. Needs the stores on S3 and
            ``processing.storage.machine_name``.

        Returns
        -------
        Pipeline
            Configured pipeline for this site

        Examples
        --------
        >>> site = Site("ExampleSite")
        >>> pipeline = site.pipeline(n_workers=8)
        >>> data = pipeline.process_date("2025001")

        """
        return Pipeline(
            site=self,
            keep_vars=keep_vars,
            aux_agency=aux_agency,
            n_workers=n_workers,
            dry_run=dry_run,
            max_memory_gb=max_memory_gb,
            threads_per_worker=threads_per_worker,
            on_group_written=on_group_written,
            label=label,
            on_discovery_start=on_discovery_start,
            on_discovery_end=on_discovery_end,
            on_incomplete_day=on_incomplete_day,
            on_days_without_vod=on_days_without_vod,
            on_satellites_without_position=on_satellites_without_position,
            distributed=distributed,
        )

    def __repr__(self) -> str:
        n_receivers = len(self.active_receivers)
        n_analyses = len(self.vod_analyses)
        return f"Site('{self.name}', receivers={n_receivers}, analyses={n_analyses})"

    def __str__(self) -> str:
        return f"GNSS Site: {self.name}"


@dataclass
class RunUnit:
    """What :meth:`Pipeline.run` did with one unit of days.

    Attributes
    ----------
    days
        Each day (YYYYDOY) the GNSS phase stored, with the groups that
        stored it. A day that failed in every group is not here; it stays
        open for the next run.
    vod
        What the VOD phase did with the days: written, stored before, or
        missing (with the reason), per analysis. ``None`` when the run
        computes no VOD or the VOD phase failed.
    vod_error
        Why the VOD phase failed, if it did. The days then have their GNSS
        data but no VOD; ``canvodpy vod-reconcile`` finds them.
    vod_days
        The days (YYYYDOY) of a VOD unit of a distributed run, which comes
        with empty ``days``; empty otherwise.
    gnss_seconds, vod_seconds
        Wall time of the unit's GNSS phase (as the caller waited for it)
        and of its VOD phase.
    """

    days: dict[str, tuple[str, ...]]
    vod: VodUnitReport | None = None
    vod_error: Exception | None = None
    vod_days: tuple[str, ...] = ()
    gnss_seconds: float = 0.0
    vod_seconds: float = 0.0


class Pipeline:
    """User-friendly wrapper around PipelineOrchestrator.

    Provides a clean API for processing workflows while using
    proven orchestrator logic internally.

    All parameters default to ``None``, which means "read from the
    ``processing:`` section of ``config/canvod-settings.yaml``". Explicit
    values override the config.

    Reader format is configured per-receiver via ``reader_format`` in the
    ``sites:`` section (default: ``"auto"``).

    Parameters
    ----------
    site : Site or str
        Site object or site name
    keep_vars : list[str], optional
        RINEX variables to keep. Default: from config.
    aux_agency : str, optional
        Analysis center for auxiliary data. Default: from config.
    n_workers : int, optional
        Number of parallel loky worker processes. Default: from config
        (``processing.n_max_threads``).
    dry_run : bool, default False
        If True, simulate without execution.
    max_memory_gb : float, optional
        Memory budget of the run in GB: the workers and the days per unit
        are sized to fit it (ADR 0021). Default: from config; without a
        value there, the memory available when the run starts.
    threads_per_worker : int, optional
        Threads per loky worker process. Default: from config.
    on_group_written : Callable[[str], None], optional
        Called with the receiver-group name each time a group's data for one
        day finishes writing to Icechunk. Lets a caller drive its own
        progress display without this class owning any display itself.
    label : str, optional
        Free-text label of the run, stored in the run history.
    on_discovery_start : Callable[[str, Path], None], optional
        Called with the receiver name and its data folder when the run starts
        finding that receiver's files.
    on_discovery_end : Callable[[str, int, int, float], None], optional
        Called with the receiver name, the number of files found, the number
        of days and the elapsed seconds when the run has found them.
    on_incomplete_day : Callable[[str, str, int, int], None], optional
        Called with ``(receiver, YYYYDOY, files_found, files_expected)`` for
        each receiver-day to process that has fewer files than its file
        length gives for a whole day. Today is not checked.
    on_days_without_vod : Callable[[str, list[str]], None], optional
        Called with a receiver and the days in the range on which it has no
        files while its pair has: those days are not processed and get no
        VOD.
    on_satellites_without_position : Callable[[str, str, dict[str, int]], None], optional
        Called with ``(receiver, YYYYDOY, {satellite: epochs})`` for each
        processed receiver-day with satellites observed at epochs without a
        position (no orbit record or product): their angles are NaN.
    distributed : bool, default False
        Share the site's work with other machines (ADR 0029); see
        :meth:`Site.pipeline` and :meth:`run`.

    Raises
    ------
    DistributedRunError
        With ``distributed``, if ``processing.storage.machine_name`` is not
        set.

    Notes
    -----
    A pipeline that is not a dry run is a run: it records itself in the run
    history of the log folder (ADR 0018) from its creation until
    :meth:`close` (or the end of its ``with`` block), and ends as failed
    with the error when processing raises.

    Examples
    --------
    >>> # From site object
    >>> site = Site("ExampleSite")
    >>> pipeline = Pipeline(site)

    >>> # Or directly from name
    >>> pipeline = Pipeline("ExampleSite")

    >>> # Process single date
    >>> data = pipeline.process_date("2025001")

    >>> # Process range
    >>> for date, datasets in pipeline.process_range("2025001", "2025007"):
    ...     print(f"Processed {date}")

    """

    @remove_no_effect_arguments
    @removed_argument(
        "days_per_batch",
        "The 'days_per_batch' argument of Pipeline() was deprecated in v1.0.0 "
        "and removed in v2.0.0. A run derives its days per unit from the "
        "memory budget. Remove the argument.",
    )
    def __init__(
        self,
        site: Site | str,
        keep_vars: list[str] | None = None,
        aux_agency: str | None = None,
        n_workers: int | None = None,
        dry_run: bool = False,
        days_per_batch: int | None = None,
        max_memory_gb: float | None = None,
        cpu_affinity: list[int] | None = None,
        nice_priority: int | None = None,
        threads_per_worker: int | None = None,
        on_group_written: Callable[[str], None] | None = None,
        label: str | None = None,
        on_discovery_start: Callable[[str, Path], None] | None = None,
        on_discovery_end: Callable[[str, int, int, float], None] | None = None,
        on_incomplete_day: Callable[[str, str, int, int], None] | None = None,
        on_days_without_vod: Callable[[str, list[str]], None] | None = None,
        on_satellites_without_position: (
            Callable[[str, str, dict[str, int]], None] | None
        ) = None,
        distributed: bool = False,
    ) -> None:
        # Handle both Site object and string
        if isinstance(site, str):
            site = Site(site)

        self.site = site

        from canvod.config import load_config

        config = load_config()
        proc = config.processing.params
        self.distributed = distributed
        self._storage = config.processing.storage
        self._machine_name: str | None = None
        if distributed:
            from canvodpy.orchestrator.distributed import check_machine_name

            self._machine_name = check_machine_name(self._storage.machine_name)

        # All params default to config values; explicit values override
        if keep_vars is None:
            keep_vars = proc.keep_gnss_observables
        if aux_agency is None:
            aux_agency = config.processing.aux_data.agency
        if max_memory_gb is None:
            max_memory_gb = proc.max_memory_gb

        # Resource resolution: explicit n_workers overrides everything,
        # otherwise use resolve_resources() which respects resource_mode.
        if n_workers is not None:
            # Caller explicitly set n_workers → manual-like behavior
            if threads_per_worker is None:
                threads_per_worker = proc.threads_per_worker
        else:
            # No explicit n_workers → use resource_mode from config
            resources = proc.resolve_resources()
            n_workers = resources["n_workers"]
            if threads_per_worker is None:
                threads_per_worker = resources["threads_per_worker"]

        self.keep_vars = keep_vars
        # The VOD computers of this pipeline's runs, for failed_updates.
        self._vod_computers: list[VodComputer] = []
        self.aux_agency = aux_agency
        self.n_workers = n_workers
        self.dry_run = dry_run

        # Setup logging
        import structlog

        self.log = structlog.get_logger(__name__).bind(
            site=site.name,
            component="pipeline",
        )

        # Lazy import to avoid circular dependency
        from canvod.store_metadata import store_location
        from canvodpy.orchestrator import PipelineOrchestrator
        from canvodpy.run_history import recorded_run

        self._run = ExitStack()
        active_run = None
        if not dry_run:
            local_stores = {
                name: location.local_path
                for name, path in (
                    ("GNSS store", site.gnss_store_path),
                    ("VOD store", site.vod_store_path),
                )
                for location in [store_location(path)]
                if location.local_path is not None
            }
            active_run = self._run.enter_context(
                recorded_run(
                    site.name,
                    log_dir=config.processing.logging.get_log_dir(),
                    settings=config.model_dump(mode="json"),
                    workers=n_workers,
                    # Free disk of local stores only; S3 has no disk here.
                    disks=list(local_stores.values()),
                    # The on-disk size of each local store, measured in the
                    # background; a store on S3 has no local size to record.
                    stores=local_stores,
                    label=label,
                )
            )
        try:
            # Use proven orchestrator implementation
            self._orchestrator = PipelineOrchestrator(
                site=site._site,
                n_max_workers=n_workers,
                dry_run=dry_run,
                max_memory_gb=max_memory_gb,
                threads_per_worker=threads_per_worker,
                on_group_written=on_group_written,
                on_discovery_start=on_discovery_start,
                on_discovery_end=on_discovery_end,
                on_incomplete_day=on_incomplete_day,
                on_days_without_vod=on_days_without_vod,
                on_satellites_without_position=on_satellites_without_position,
                config=config,
                run=active_run,
                machine_name=self._machine_name,
            )
        except Exception:
            self._run.__exit__(*sys.exc_info())
            raise

        self.log.info(
            "pipeline_initialized",
            aux_agency=aux_agency,
            n_workers=n_workers,
            keep_vars=len(self.keep_vars),
            dry_run=dry_run,
            threads_per_worker=threads_per_worker,
        )

    @property
    def failed_receiver_days(self) -> tuple[tuple[str, str], ...]:
        """Receiver-days of this run that failed.

        ``(receiver, YYYYDOY)`` pairs, empty while every receiver-day is
        written or skipped. ``canvodpy run`` exits with code 3 when a run
        has any; the log says why each one failed.
        """
        return self._orchestrator.failed_receiver_days

    @property
    def failed_updates(self) -> tuple[UpdateFailure, ...]:
        """Derived-store updaters that raised on this run's commits (ADR 0028).

        GNSS commits first, then VOD commits, each in the order they failed;
        empty with no updater installed. ``canvodpy run`` exits with code 3
        when a run has any, like for failed receiver-days; the stores hold
        the days either way.
        """
        return (
            *self._orchestrator.failed_updates,
            *(f for vod in self._vod_computers for f in vod.failed_updates),
        )

    def close(self) -> None:
        """End the run and release orchestrator resources.

        loky's reusable executor is shared and left running.
        """
        self._orchestrator.close()
        self._run.close()

    def __enter__(self) -> Pipeline:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._orchestrator.close()
        self._run.__exit__(exc_type, exc, tb)

    def _fail(self) -> None:
        """End the run as failed with the exception being handled."""
        self._run.__exit__(*sys.exc_info())

    def process_date(self, date: str) -> dict[str, xr.Dataset]:
        """Process RINEX data for one date.

        Parameters
        ----------
        date : str
            Date in YYYYDOY format (e.g., "2025001" for Jan 1, 2025)

        Returns
        -------
        dict[str, xr.Dataset]
            Processed datasets for each receiver

        Examples
        --------
        >>> pipeline = Pipeline("ExampleSite")
        >>> data = pipeline.process_date("2025001")
        >>> print(data.keys())
        dict_keys(['canopy_01', 'canopy_02', 'reference_01'])

        >>> # Access individual receiver
        >>> canopy_data = data['canopy_01']
        >>> print(canopy_data.dims)
        Dimensions: (epoch: 2880, sv: 32, ...)

        """
        log = self.log.bind(date=date)
        log.info("date_processing_started")

        # Use proven orchestrator logic
        try:
            for _date_key, datasets, _timing in self._orchestrator.process_by_date(
                keep_vars=self.keep_vars,
                start_from=date,
                end_at=date,
            ):
                log.info(
                    "date_processing_complete",
                    receivers=len(datasets),
                    receiver_names=list(datasets.keys()),
                )
                return datasets  # Return first (only) date
        except Exception:
            self._fail()
            raise

        log.warning("no_data_processed", date=date)
        return {}  # No data processed

    def process_range(
        self,
        start: str,
        end: str,
    ) -> Generator[tuple[str, dict[str, xr.Dataset]]]:
        """Process RINEX data for a date range.

        Parameters
        ----------
        start : str
            Start date (YYYYDOY)
        end : str
            End date (YYYYDOY)

        Yields
        ------
        tuple[str, dict[str, xr.Dataset]]
            (date_key, datasets) for each processed date

        Examples
        --------
        >>> pipeline = Pipeline("ExampleSite")
        >>> for date, datasets in pipeline.process_range("2025001", "2025007"):
        ...     print(f"Processed {date}: {len(datasets)} receivers")
        Processed 2025001: 3 receivers
        Processed 2025002: 3 receivers
        ...

        """
        # Use proven orchestrator logic
        try:
            for date_key, datasets, _timing in self._orchestrator.process_by_date(
                keep_vars=self.keep_vars,
                start_from=start,
                end_at=end,
            ):
                yield date_key, datasets
        except Exception:
            self._fail()
            raise

    def run(
        self,
        start: str | None = None,
        end: str | None = None,
        *,
        update_to_latest: bool = False,
        vod_analyses: Sequence[str] | None = None,
        calculator: str = "tau_omega",
    ) -> Generator[RunUnit]:
        """Store the days from ``start`` to ``end``, then compute their VOD.

        The run of ``canvodpy run`` (ADR 0021). The GNSS phase stores the
        days in units of days and reads nothing back; after each unit, the
        VOD phase computes the VOD of its days in the same worker pool,
        from the GNSS store, and commits once (``VodComputer.compute_days``).
        Meanwhile, the GNSS phase works on the next unit. A day that failed
        gets no VOD and stays open for the next run.

        Parameters
        ----------
        start, end : str, optional
            First and last day (YYYYDOY). ``start`` is needed unless
            ``update_to_latest``; without ``end`` the run goes to the last
            day with files.
        update_to_latest : bool, default False
            Process the days from the last stored day on instead of
            ``start``/``end`` (:meth:`update_range`); with nothing new, the
            run yields nothing.
        vod_analyses : sequence of str, optional
            The VOD analyses to compute; all the site's by default. An
            empty sequence computes no VOD.
        calculator : str, default "tau_omega"
            The registered VOD calculator.

        Yields
        ------
        RunUnit
            Per unit, once its VOD is committed: the days stored and what
            the VOD phase did. A failing VOD phase is logged and reported
            in ``RunUnit.vod_error``; the run goes on.

        Raises
        ------
        ValueError
            If neither ``start`` nor ``update_to_latest`` is given, or
            ``update_to_latest`` comes with ``start`` or ``end``.
        NothingStoredError
            With ``update_to_latest``, if nothing is stored for the site yet.
        StoreReadOnlyError
            If the GNSS store, or the VOD store when VOD is computed, is
            read-only (names the reason and the command that clears it).
        DistributedRunError
            If a distributed run can't start: a store is not on S3 or
            doesn't exist yet (the VOD store only when VOD is computed), or
            a live claim carries this machine's name under another run id.

        Notes
        -----
        A distributed pipeline (``distributed=True``) stores the GNSS days
        it claims, one receiver and unit of days at a time, then computes
        the VOD of the analyses it claims, one analysis and unit of days at
        a time, until no day of the range is open
        (``PipelineOrchestrator.store_distributed``). A unit of VOD comes as
        a :class:`RunUnit` with empty ``days`` and its days in ``vod_days``.

        Examples
        --------
        >>> with Site("ExampleSite").pipeline() as pipeline:
        ...     for unit in pipeline.run("2025001", "2025007"):
        ...         print(sorted(unit.days), unit.vod.written)
        """
        from canvod.store_metadata import refuse_read_only
        from canvod.utils.tools import YYYYDOY

        check_run_dates(start, end, update_to_latest=update_to_latest)
        if update_to_latest:
            dates = self.update_range()
            if dates is None:
                return
            start, end = dates
        analyses = list(
            self.site.vod_analyses if vod_analyses is None else vod_analyses
        )
        if analyses:
            # The GNSS phase refuses a read-only GNSS store before any file
            # is read; a read-only VOD store is refused here, before then.
            refuse_read_only(self.site.vod_store_path)
        vod_computer = VodComputer(self.site, calculator=calculator)
        self._vod_computers.append(vod_computer)
        try:
            if self.distributed:
                from canvod.utils.logging import get_run_id
                from canvodpy.orchestrator.distributed import (
                    VodWork,
                    open_claims,
                    open_vod_claims,
                )

                claims = open_claims(
                    self.site._site,
                    machine_name=self._machine_name or "",
                    run_id=get_run_id() or "",
                    heartbeat_interval=self._storage.heartbeat_interval,
                    gnss_store_strategy=self._storage.gnss_store_strategy,
                )
                vod_work = None
                if analyses:
                    vod_work = VodWork(
                        claims=open_vod_claims(
                            self.site._site,
                            machine_name=self._machine_name or "",
                            run_id=get_run_id() or "",
                            heartbeat_interval=self._storage.heartbeat_interval,
                        ),
                        open_days=partial(vod_computer.open_days, analyses=analyses),
                        compute=lambda analysis, days, check_claim: (
                            vod_computer.compute_days(
                                [YYYYDOY.from_str(day).date for day in days],
                                [analysis],
                                unit_days=len(days),
                                executor=self._orchestrator.worker_pool(),
                                check_claim=check_claim,
                            )
                        ),
                    )
                units = self._orchestrator.store_distributed(
                    start,
                    end,
                    claims=claims,
                    heartbeat_interval=self._storage.heartbeat_interval,
                    vod=vod_work,
                )
            else:
                units = self._orchestrator.store_by_unit(start_from=start, end_at=end)
            while True:
                t_gnss = time.perf_counter()
                days = next(units, None)
                if days is None:
                    return
                if isinstance(days, VodUnitDone):
                    # A VOD unit of a distributed run, computed as claimed.
                    yield RunUnit(
                        days={},
                        vod=days.report,
                        vod_error=days.error,
                        vod_days=days.days,
                        vod_seconds=time.perf_counter() - t_gnss,
                    )
                    continue
                unit = RunUnit(days=days, gnss_seconds=time.perf_counter() - t_gnss)
                if analyses:
                    t_vod = time.perf_counter()
                    try:
                        unit.vod = vod_computer.compute_days(
                            [YYYYDOY.from_str(day).date for day in days],
                            analyses,
                            unit_days=len(days),
                            executor=self._orchestrator.worker_pool(),
                        )
                    except STORE_REFUSALS:
                        raise  # every later unit would be refused too (#826)
                    except Exception as exc:
                        # The days keep their GNSS data; the next run says
                        # which days have no VOD (vod-reconcile).
                        self.log.exception("vod_failed", days=sorted(days))
                        unit.vod_error = exc
                    unit.vod_seconds = time.perf_counter() - t_vod
                yield unit
        except Exception:
            self._fail()
            raise

    @removed(
        "Pipeline.calculate_vod() was deprecated in v1.0.0 and removed in "
        "v2.0.0. Use canvodpy.Site(<site>).vod.compute_bulk(<analysis>, "
        "start=..., end=...) instead."
    )
    def calculate_vod(self, *args: object, **kwargs: object) -> None:
        """Removed in v2.0.0; raises ``RemovedError``.

        Use ``Site(<site>).vod.compute_bulk()``.
        """

    def preview(
        self,
        start: str | None = None,
        end: str | None = None,
        *,
        update_to_latest: bool = False,
    ) -> dict:
        """Preview processing plan without execution.

        Parameters
        ----------
        start : str, optional
            YYYYDOY string to start from (inclusive). ``None`` previews
            every available date.
        end : str, optional
            YYYYDOY string to end at (inclusive). ``None`` previews every
            available date.
        update_to_latest : bool, default False
            Preview the days a run with ``update_to_latest`` processes
            (:meth:`update_range`); with nothing new, the plan has no dates.

        Returns
        -------
        dict
            Summary of dates, receivers, and files

        Raises
        ------
        ValueError
            If ``update_to_latest`` comes with ``start`` or ``end``.
        NothingStoredError
            With ``update_to_latest``, if nothing is stored for the site yet.

        Examples
        --------
        >>> pipeline = Pipeline("ExampleSite")
        >>> plan = pipeline.preview(start="2025001", end="2025003")
        >>> print(f"Total files: {plan['total_files']}")

        """
        if update_to_latest:
            check_run_dates(start, end, update_to_latest=True)
            dates = self.update_range()
            if dates is None:
                return {
                    "site": self.site.name,
                    "dates": [],
                    "total_receivers": 0,
                    "total_files": 0,
                }
            start, end = dates
        return self._orchestrator.preview_processing_plan(start, end)

    def update_range(self) -> tuple[str, str] | None:
        """The days a run with ``update_to_latest`` processes.

        It starts on the earliest last stored day in the site's GNSS store,
        counting only the receivers with new files: after their own last
        stored day, or on it but not in the store's log book. A day stored
        while its files were still arriving thus gets the rest, and a
        retired receiver doesn't hold the start back. It ends on the latest
        day with files.

        Returns
        -------
        tuple[str, str] | None
            The first and last day (YYYYDOY); None if no receiver has new
            files.

        Raises
        ------
        NothingStoredError
            If nothing is stored for the site yet.

        Examples
        --------
        >>> with Site("ExampleSite").pipeline(dry_run=True) as pipeline:
        ...     pipeline.update_range()
        ('2026293', '2026298')
        """
        return self._orchestrator.update_range()

    @property
    @removed(
        "Pipeline.days_per_batch was deprecated in v1.0.0 and removed in v2.0.0, "
        "together with the setting processing.params.days_per_batch. A run "
        "derives its days per unit from the memory budget "
        "(processing.params.max_memory_gb)."
    )
    def days_per_batch(self) -> Any:
        """Removed in v2.0.0."""

    def __repr__(self) -> str:
        return (
            f"Pipeline(site='{self.site.name}', "
            f"keep_vars={len(self.keep_vars)} vars, "
            f"workers={self.n_workers})"
        )


# ============================================================================
# Removed in v2.0.0 (ADR 0027): the names stay and raise RemovedError
# ============================================================================


@removed(
    "canvodpy.process_date() was deprecated in v0.4.0 and removed in v2.0.0. "
    "Use canvodpy.Site(<site>).pipeline().process_date(<date>) or the "
    "terminal command `canvodpy run` instead."
)
def process_date(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``.

    Use ``Site(<site>).pipeline().process_date(<date>)``.
    """


@removed(
    "canvodpy.calculate_vod() was deprecated in v0.4.0 and removed in v2.0.0. "
    "Use the terminal command `canvodpy run` instead, or process the day "
    "with canvodpy.Site(<site>).pipeline().process_date(<date>) and compute "
    "VOD with canvodpy.Site(<site>).vod.compute_bulk(<analysis>, "
    "start=..., end=...)."
)
def calculate_vod(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``.

    Use ``canvodpy run`` or ``Site(<site>).vod.compute_bulk()``.
    """


@removed(
    "canvodpy.preview_processing() was deprecated in v0.4.0 and removed in "
    "v2.0.0. Use canvodpy.Site(<site>).pipeline(dry_run=True).preview() "
    "instead."
)
def preview_processing(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``.

    Use ``Site(<site>).pipeline(dry_run=True).preview()``.
    """
