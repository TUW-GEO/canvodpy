"""Processing pipeline orchestration for site-level workflows."""

from __future__ import annotations

import contextvars
import gc
import json
import os
import queue
import threading
import time as _time
from collections import Counter, defaultdict
from collections.abc import Callable, Generator, Hashable, Iterable, Sequence
from concurrent.futures import (
    FIRST_COMPLETED,
    Executor,
    Future,
    ThreadPoolExecutor,
    as_completed,
    wait,
)
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from functools import partial
from itertools import zip_longest
from pathlib import Path
from typing import Any, TypeVar, cast

import icechunk
import numpy as np
import pandas as pd
import psutil
import structlog
import xarray as xr
from icechunk.session import ForkSession
from loky import get_reusable_executor as _loky_reusable
from loky.process_executor import ProcessPoolExecutor as _LokyPool

from canvod.config import CanvodConfig, load_config
from canvod.config.models import mixed_format_error, reference_store_group
from canvod.ops import preprocess_files
from canvod.preflight import CanVODFilename
from canvod.readers import MatchedDirs
from canvod.store import GnssResearchSite
from canvod.store.claims import ClaimLostError, Claims, HeldClaim
from canvod.store.derived import StoreCommit
from canvod.store.prepare import NO_POSITION_ATTR
from canvod.store.store import _with_run_id
from canvod.store_metadata import (
    check_content_settings,
    get_workload,
    missing_store_settings,
    missing_store_settings_message,
    read_repository_metadata,
    refuse_read_only,
    store_exists,
)
from canvod.store_metadata.io import commit_with_rebase
from canvod.store_metadata.status import writable_session
from canvod.utils.logging import (
    get_machine_name,
    get_run_id,
    new_run_id,
    record_stage_timing,
    reset_machine_name,
    reset_run_id,
    set_machine_name,
    set_run_id,
    stage_timer,
)
from canvod.utils.tools import (
    YYYYDOY,
    RemovedError,
    canvodpy_version,
    file_hash,
    removed,
    removed_argument,
)
from canvodpy.logging.logging_config import active_log_dir, ensure_file_logging
from canvodpy.orchestrator.derived_updates import (
    UpdateFailure,
    update_derived_stores,
    updaters_installed,
)
from canvodpy.orchestrator.discovery import (
    ReceiverDay,
    check_receivers,
    clear_discovery_cache,
    detect_reader_format,
    discover_files,
    files_per_day,
    is_compressed,
    receiver_days,
    recipe_file,
    require_filemap,
    saved_file_index,
    scan_directory,
    unprocessed_files,
)
from canvodpy.orchestrator.distributed import (
    DONE,
    WAIT,
    ClaimUnit,
    Heartbeat,
    VodOpen,
    VodUnitDone,
    VodWork,
    next_work,
)
from canvodpy.orchestrator.file_worker import (
    _warn_if_epoch_count_differs_from_name,
    _worker_init_with_run_id,
    preprocess_reference_with_hermite_aux_fanout,
    preprocess_with_hermite_aux,
)
from canvodpy.orchestrator.forked_writes import (
    ForkedDay,
    ForkResult,
    ForkTask,
    rows_around,
    stored_spans,
    write_files_into_fork,
    written_rows,
)
from canvodpy.orchestrator.memory_budget import (
    GB,
    InputFile,
    chunk_tasks,
    largest_task,
    main_day_bytes,
    plan_memory,
)
from canvodpy.orchestrator.processor import (
    GroupWriteResult,
    RinexDataProcessor,
    _processing_progress,
    logbook_row_of,
)
from canvodpy.orchestrator.refusals import STORE_REFUSALS
from canvodpy.orchestrator.resources import (
    MemoryMonitor,
    remove_no_effect_arguments,
    run_measured,
)
from canvodpy.orchestrator.run_dates import NothingStoredError
from canvodpy.orchestrator.store_retry import (
    CONFLICT_TRIES,
    RETRYABLE_STORE_ERRORS,
    STORE_ERROR_TYPES,
    call_with_store_retries,
    log_lost_conflict,
    wait_after_conflict,
    wait_after_store_error,
)
from canvodpy.run_history import (
    ActiveRun,
    DayResult,
    FolderListing,
)

# Old-style TypeVar (not PEP 695 `def f[T](...)`): CodeQL's Python analysis
# doesn't yet understand the newer generic syntax and flags T as a
# potentially-uninitialized local inside the nested _submit() closure below.
# A module-level TypeVar is unambiguous to both type checkers and CodeQL.
T = TypeVar("T")

#: Days of a unit prepared at the same time, each in a worker of the run's
#: pool (#433). Each one may download its orbit and clock files, and a unit
#: has up to 31 days; more connections at once than this risk being refused
#: by the download server.
PREPARE_THREADS = 4

#: Held while a thread gets or replaces a run's worker pool.
_POOL_LOCK = threading.Lock()

# A day prepared in Phase 1: its processor (without orbits and clocks: a
# worker prepared the day), file tasks and files per receiver.
_PreparedDate = tuple[RinexDataProcessor, list[tuple], list[tuple[str, list[Path]]]]


@dataclass(frozen=True)
class _DayTasks:
    """A day prepared in a worker: what the main process needs of it.

    The day's orbits and clocks stay in the aux Zarr the worker wrote,
    which the file tasks read.
    """

    task_descriptors: list[tuple]
    receiver_file_map: list[tuple[str, list[Path]]]
    canonical_names: dict[Path, str]


def _date_of(date_key: str) -> date:
    """The calendar day of a ``YYYYDOY`` date key."""
    day = YYYYDOY.from_str(date_key).date
    assert day is not None, "a YYYYDOY key always has a date"
    return day


def _matched_dirs(
    date_key: str,
    receiver_configs: list[tuple[str, str, ReceiverDay, ReceiverDay | None, str]],
) -> MatchedDirs:
    """The ``MatchedDirs`` of a day's processor: the first receiver's folder."""
    first_data_dir = receiver_configs[0][2]
    return MatchedDirs(
        canopy_data_dir=first_data_dir.directory,
        reference_data_dir=first_data_dir.directory,
        yyyydoy=YYYYDOY.from_str(date_key),
    )


def _prepare_day(
    site: GnssResearchSite,
    config: CanvodConfig,
    date_key: str,
    receiver_configs: list[tuple[str, str, ReceiverDay, ReceiverDay | None, str]],
    keep_vars: list[str] | None,
    n_max_workers: int | None,
) -> _DayTasks | None:
    """Prepare one day (Phase 1) in a worker process of the run's pool.

    Reads the orbit and clock products, interpolates them onto the day's
    epochs, computes the receiver positions and builds one task per file
    (:meth:`RinexDataProcessor.prepare_batch_tasks`). This work holds the
    GIL, so a worker process does it, not a thread of the main process
    (#433). Takes the run's settings, never the settings file.

    Returns
    -------
    _DayTasks | None
        ``None`` if the day gets no tasks.
    """
    processor = RinexDataProcessor(
        matched_data_dirs=_matched_dirs(date_key, receiver_configs),
        site=site,
        n_max_workers=n_max_workers,
        config=config,
    )
    task_descriptors, receiver_file_map = processor.prepare_batch_tasks(
        keep_vars, receiver_configs
    )
    if not task_descriptors:
        return None
    return _DayTasks(
        task_descriptors, receiver_file_map, dict(processor._canonical_names)
    )


def _windowed_completions(  # noqa: UP047 -- see TypeVar comment above
    submit: Callable[[T], Future], tasks: Sequence[T], window: int
) -> Generator[tuple[T, Future]]:
    """Submit ``tasks`` keeping at most ``window`` futures in flight.

    Seeds ``window`` tasks, then on each completion submits one more from
    the backlog before yielding ``(task, future)``. Unlike submitting the
    whole batch upfront and draining via ``as_completed()``, this bounds
    how many workers can be concurrently active while a caller is busy
    handling a completed result (e.g. writing to Icechunk) -- a full-batch
    submission let the write path race a still-fully-loaded worker pool.

    Never calls ``future.result()`` itself -- the caller owns exception
    handling. Each future is popped from the in-flight mapping before being
    yielded, so a consumed future's retained result isn't held here.

    If ``submit`` itself raises ``BrokenProcessPool`` (e.g. a worker was
    OOM-killed), that used to only ever surface via a pre-submitted
    future's ``.result()`` -- submission all happened upfront, before any
    worker had a chance to die. Submitting mid-stream here means a
    ``submit()`` call can now hit an already-broken pool directly. Once
    that happens, stop calling ``submit`` (it would just keep failing) and
    synthesize an already-failed future for every remaining task instead,
    so the caller's existing per-task ``except BrokenProcessPool`` handling
    (`_process_multi_day_batches`) still sees one exception per task, not
    one uncaught exception that kills the whole generator.
    """
    in_flight: dict[Future, T] = {}
    idx = 0
    pool_broken: BrokenProcessPool | None = None

    def _submit(task: T) -> Future:
        nonlocal pool_broken
        if pool_broken is not None:
            fut: Future = Future()
            fut.set_exception(pool_broken)
            return fut
        try:
            return submit(task)
        except BrokenProcessPool as exc:
            pool_broken = exc
            fut = Future()
            fut.set_exception(exc)
            return fut

    try:
        while idx < min(window, len(tasks)):
            in_flight[_submit(tasks[idx])] = tasks[idx]
            idx += 1
        while in_flight:
            done, _ = wait(list(in_flight), return_when=FIRST_COMPLETED)
            for fut in done:
                task = in_flight.pop(fut)
                if idx < len(tasks):
                    in_flight[_submit(tasks[idx])] = tasks[idx]
                    idx += 1
                yield task, fut
    finally:
        # A caller that stops early (a run told to stop) leaves the tasks
        # not yet started; the running ones finish and are dropped.
        for fut in in_flight:
            fut.cancel()


def _run_ahead(  # noqa: UP047 -- see TypeVar comment above
    items: Callable[[threading.Event], Generator[T]], ahead: int, name: str
) -> Generator[T]:
    """Iterate ``items(stop)`` in a thread of its own, ``ahead`` items ahead.

    The caller works on an item while the thread makes the next ones; the
    thread waits while ``ahead`` items wait for the caller. An error in the
    thread is raised here, after the items made before it. When the caller
    stops early (an error, or closing this generator), ``stop`` is set and
    this waits for the thread, which finishes the commit it is in and makes
    no more items.
    """
    stop = threading.Event()
    waiting: queue.Queue[tuple[str, object]] = queue.Queue(maxsize=max(1, ahead))

    def put(kind: str, payload: object) -> bool:
        while not stop.is_set():
            try:
                waiting.put((kind, payload), timeout=0.1)
            except queue.Full:
                continue
            return True
        return False

    def produce() -> None:
        # Every error reaches the caller, which would otherwise wait forever.
        try:
            made = items(stop)
            try:
                for item in made:
                    if not put("item", item):
                        return
            finally:
                made.close()
            put("done", None)
        except Exception as exc:  # handed to the caller, raised there
            put("error", exc)
        except BaseException as exc:
            # Not an error of the items (SystemExit in this thread, say):
            # the caller gets it too, so it doesn't wait forever.
            put("error", exc)
            raise

    # The thread runs in a copy of this context, so its log events carry
    # the run ID like those of the caller.
    thread = threading.Thread(
        target=contextvars.copy_context().run, args=(produce,), name=name
    )
    thread.start()
    try:
        while True:
            kind, payload = waiting.get()
            if kind == "done":
                return
            if kind == "error":
                raise cast("BaseException", payload)
            yield cast("T", payload)
    finally:
        stop.set()
        thread.join()


@dataclass(frozen=True)
class _ForkJob:
    """A task of a forked day: write its files into its fork (ADR 0016)."""

    task: ForkTask
    fork: ForkSession


@dataclass
class _UnitDay:
    """A forked day of a unit: its processor, plan, tasks and fork results."""

    processor: RinexDataProcessor
    planned: ForkedDay
    task_descriptors: Sequence[tuple]
    results: list[ForkResult]


def _input_bytes(files: Iterable[Path | str]) -> int:
    """The size of a task's input files on disk (0 for a missing file)."""
    total = 0
    for f in files:
        try:
            total += Path(f).stat().st_size
        except OSError:
            continue
    return total


def _round_robin[I](items: Sequence[I], key: Callable[[I], Hashable]) -> list[I]:
    """Reorder *items* round-robin across the values of *key*."""
    by_key: dict[Hashable, list[I]] = {}
    for item in items:
        by_key.setdefault(key(item), []).append(item)
    return [
        item
        for row in zip_longest(*by_key.values())
        for item in row
        if item is not None
    ]


def _interleave_by_receiver(task_descriptors: list[tuple]) -> list[tuple]:
    """Reorder one date's task descriptors round-robin across receivers.

    ``prepare_batch_tasks`` builds descriptors receiver-major, file-minor
    (all of receiver A's files, then all of receiver B's). Handed straight
    to ``_windowed_completions``, a receiver's daily file count (e.g. 96 at
    15-min cadence) typically exceeds ``window``, so the window stays
    saturated on one receiver until its group nearly drains before the next
    receiver's tasks even enter it -- groups then complete in near-strict
    submission order instead of interleaved.
    Round-robining here means the window always spans multiple receivers'
    groups regardless of group size; uneven group sizes just mean the
    shorter receiver's tail drops out of rotation first, not an error.
    """
    return _round_robin(task_descriptors, lambda task_args: task_args[4])


def _build_ordered_tasks(
    ordered_date_keys: Sequence[str],
    task_descriptors_by_date: dict[str, list[tuple]],
    forked_days: dict[str, ForkedDay] | None = None,
) -> list[tuple[str, tuple | _ForkJob]]:
    """Flatten per-date task descriptors in ``ordered_date_keys`` order.

    Phase 1 prepares dates concurrently and collects results via
    ``as_completed()``, whose order is completion order, not submission
    order -- inserting straight into the flat task list from there let
    whichever date's prep happened to finish first jump ahead of
    chronologically-earlier dates, scrambling the write/dashboard order.
    Iterating ``ordered_date_keys``
    (the original, already-chronological batch list) instead restores
    that order regardless of prep completion order. Each date's own
    tasks are further round-robined across receivers via
    ``_interleave_by_receiver``. A date missing from
    ``task_descriptors_by_date`` (failed/skipped Phase 1 prep) is
    silently omitted, matching the previous behavior. A date in
    ``forked_days`` gets its fork jobs instead of its file tasks,
    round-robined across their store groups.
    """
    all_tasks: list[tuple[str, tuple | _ForkJob]] = []
    for date_key in ordered_date_keys:
        planned = (forked_days or {}).get(date_key)
        if planned is not None:
            jobs = [_ForkJob(task, fork) for task, fork in planned.tasks]
            for job in _round_robin(jobs, lambda job: job.task.groups):
                all_tasks.append((date_key, job))
            continue
        task_descriptors = task_descriptors_by_date.get(date_key)
        if task_descriptors is None:
            continue
        for task_args in _interleave_by_receiver(task_descriptors):
            all_tasks.append((date_key, task_args))
    return all_tasks


def _sum_no_position(attrs: Iterable[dict[str, Any]]) -> dict[str, int]:
    """Epochs per satellite without a position, summed over files (#571).

    ``attrs`` are the dataset attributes of the files, with
    :data:`~canvod.store.prepare.NO_POSITION_ATTR` as the worker set it.
    """
    total: Counter[str] = Counter()
    for file_attrs in attrs:
        total.update(json.loads(str(file_attrs.get(NO_POSITION_ATTR) or "{}")))
    return dict(sorted(total.items()))


def _stored_day(canonical_name: str, start: np.datetime64) -> str:
    """The day (YYYYDOY) of a stored file: from its name, else its first epoch."""
    try:
        name = CanVODFilename.from_filename(canonical_name)
    except ValueError:
        return pd.Timestamp(start).strftime("%Y%j")
    return f"{name.year}{name.doy:03d}"


def _release(held: HeldClaim, log: Any) -> None:
    """Release a claim; a failed release leaves it to go stale."""
    try:
        held.release()
        log.info("claim_released")
    except Exception:
        # The claim goes stale after the stale time instead; the days it
        # stored stay stored.
        log.warning("claim_release_failed", exc_info=True)


class PipelineOrchestrator:
    """Orchestrate RINEX processing pipeline for all receiver pairs at a site.

    Processes each unique receiver once per day, regardless of how many
    pairs it's involved in.

    Parameters
    ----------
    site : GnssResearchSite
        Research site configuration
    n_max_workers : int | None
        Most parallel workers. ``None`` means the number of cores
        (``os.cpu_count()``). A number above the cores is used as given.
        Fewer workers run if they do not fit in the memory budget
        (:mod:`canvodpy.orchestrator.memory_budget`).
    dry_run : bool
        If True, only simulate processing without executing
    max_memory_gb : float | None
        Memory budget of the run in GB; ``None`` means the memory available
        when the run starts. The workers and the days per unit are sized to
        fit it before the first file is read (ADR 0021).
    threads_per_worker : int | None
        Threads per worker process (used to cap BLAS thread env vars).
        None defaults to 1.
    config : CanvodConfig
        The settings of this run, for example from
        ``canvod.config.load_config()``.
    on_group_written : Callable[[str], None] | None
        Called with the receiver-group name (e.g. ``"canopy_01"``,
        ``"reference_01_canopy_02"``) each time a group's data for one day
        finishes writing to Icechunk. Lets a caller drive its own progress
        display (e.g. the CLI's per-site/receiver rows) without this class
        owning any display itself — two independently-created Rich ``Live``
        instances on the same terminal corrupt each other's output, so
        display ownership belongs entirely to the caller. Default None
        (no-op) for standalone/programmatic use.
    run : ActiveRun | None
        The run recorded in the run history (``Pipeline`` starts it): the
        orchestrator records the receiver-days it plans and finishes.
        ``None``: nothing is recorded.
    on_discovery_start : Callable[[str, Path], None] | None
        Called with the receiver name and its data folder when the run starts
        finding that receiver's files, so the CLI can say what it is doing.
        Default None (no-op) for standalone/programmatic use.
    on_discovery_end : Callable[[str, int, int, float], None] | None
        Called with the receiver name, the number of files found, the number
        of days and the elapsed seconds when the run has found them. Default
        None (no-op) for standalone/programmatic use.
    on_incomplete_day : Callable[[str, str, int, int], None] | None
        Called with ``(receiver, YYYYDOY, files_found, files_expected)`` for
        each receiver-day to process with missing files
        (:meth:`_warn_incomplete_days`). Default None (no-op).
    on_days_without_vod : Callable[[str, list[str]], None] | None
        Called with a receiver and the days in the range on which it has no
        files while its pair has (:meth:`_warn_days_without_vod`). Default
        None (no-op).
    on_satellites_without_position : Callable[[str, str, dict[str, int]], None] | None
        Called with ``(receiver, YYYYDOY, {satellite: epochs})`` for each
        processed receiver-day with satellites observed without a position
        (:meth:`_warn_satellites_without_position`). Default None (no-op).

    """

    #: The claim a distributed run holds while it stores a unit.
    _held_claim: HeldClaim | None = None

    #: The run's worker pool (:meth:`worker_pool`), once a thread asked for it.
    _pool: _LokyPool | None = None

    @remove_no_effect_arguments
    @removed_argument(
        "days_per_batch",
        "The 'days_per_batch' argument of PipelineOrchestrator() was deprecated in v1.0.0 "
        "and removed in v2.0.0. A run derives its days per unit from the "
        "memory budget. Remove the argument.",
    )
    def __init__(
        self,
        site: GnssResearchSite,
        n_max_workers: int | None = None,
        dry_run: bool = False,
        days_per_batch: int | None = None,
        max_memory_gb: float | None = None,
        cpu_affinity: list[int] | None = None,
        nice_priority: int | None = None,
        threads_per_worker: int | None = None,
        on_group_written: Callable[[str], None] | None = None,
        on_discovery_start: Callable[[str, Path], None] | None = None,
        on_discovery_end: Callable[[str, int, int, float], None] | None = None,
        on_incomplete_day: Callable[[str, str, int, int], None] | None = None,
        on_days_without_vod: Callable[[str, list[str]], None] | None = None,
        on_satellites_without_position: (
            Callable[[str, str, dict[str, int]], None] | None
        ) = None,
        config: CanvodConfig | None = None,
        run: ActiveRun | None = None,
        machine_name: str | None = None,
    ) -> None:
        if config is None:
            raise RemovedError(
                "Creating PipelineOrchestrator without config= was deprecated "
                "in v1.0.0 and removed in v2.0.0. Pass "
                "config=canvod.config.load_config() instead."
            )
        self._config = config
        self.site = site
        self._on_group_written = on_group_written
        self._on_discovery_start = on_discovery_start
        self._on_discovery_end = on_discovery_end
        self._on_incomplete_day = on_incomplete_day
        self._on_days_without_vod = on_days_without_vod
        self._on_satellites_without_position = on_satellites_without_position
        self._days_without_pair: dict[str, set[str]] = {}
        self._run = run
        self._logger = structlog.get_logger(__name__).bind(site=site.site_name)
        # The log location comes from the configuration of this run.
        ensure_file_logging()
        # A new run sees files added since the previous one. The files are
        # found once the days to process are known (_find_files).
        clear_discovery_cache()
        # A run started from Python gets a run_id like one of `canvodpy run`
        # (which sets its own first); close() removes it again.
        self._run_id_token = (
            set_run_id(new_run_id(site.site_name)) if get_run_id() is None else None
        )
        # A distributed run's machine name goes into its log-book rows
        # (ADR 0029); close() removes it again.
        self._machine_name_token = (
            set_machine_name(machine_name) if machine_name is not None else None
        )
        # File hashes of this run, by path: a distributed run looks for
        # open days again after every unit.
        self._file_hashes: dict[Path, str] = {}

        self.n_max_workers = n_max_workers
        self.max_memory_gb = max_memory_gb
        # Set by _size_to_memory when a run starts.
        self._workers: int | None = None
        self.dry_run = dry_run
        # Set by _size_to_memory when a run starts.
        self.unit_days = 1
        self._threads_per_worker = threads_per_worker
        self._memory_monitor = MemoryMonitor()

        if n_max_workers is not None:
            self._logger.info(
                "resource_mode_manual",
                n_max_workers=n_max_workers,
                threads_per_worker=threads_per_worker,
            )
        else:
            self._logger.info(
                "resource_mode_auto",
                detected_cores=os.cpu_count(),
                threads_per_worker=threads_per_worker,
            )

        self._logger.info(
            "pipeline_initialized",
            site=site.site_name,
            analysis_pairs=len(site.active_vod_analyses),
            n_max_workers=n_max_workers,
            dry_run=dry_run,
        )

    def close(self) -> None:
        """End the pipeline and remove the run_id it set, if any.

        loky's reusable executor is shared and left running.
        """
        self._logger.info("pipeline_orchestrator_closed")
        if self._run_id_token is not None:
            reset_run_id(self._run_id_token)
            self._run_id_token = None
        if self._machine_name_token is not None:
            reset_machine_name(self._machine_name_token)
            self._machine_name_token = None

    def __enter__(self) -> PipelineOrchestrator:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _find_files(self, start: str | None, end: str | None) -> None:
        """Find the files of every receiver for the days to process, and report it.

        Lists the folders that hold a day from *start* to *end* (``YYYYDOY``,
        inclusive, ``None`` open), folders without data files and folders
        not in the file index; the others come from the index (ADR 0020).
        ``check_receivers`` then reads a no-recipe receiver's identity from
        the scan, and ``_receiver_days`` reads the same scan when the run
        schedules a receiver's days; the scan is cached, so both get it for
        free. On a network drive the listing is the slowest quiet part of a
        run, so this says, per receiver, what the run is finding.
        """
        site_config = self.site._site_config
        # A receiver with a naming recipe needs the optional canvod-filemap
        # extra; fail before scanning with the same message check_receivers
        # would raise, so a run reports the missing extra the same way.
        recipe_receivers = [
            name for name, cfg in site_config.receivers.items() if cfg.recipe
        ]
        require_filemap(recipe_receivers)
        for receiver_name, cfg in site_config.receivers.items():
            reader_format = None if cfg.reader_format == "auto" else cfg.reader_format
            directory = site_config.get_base_path() / cfg.directory
            recipe = recipe_file(self.site.site_name, cfg.recipe)
            if self._on_discovery_start is not None:
                self._on_discovery_start(receiver_name, directory)
            t_discovery = _time.perf_counter()
            scan = scan_directory(
                directory,
                recipe,
                file_index=self._file_index(directory, recipe),
                days=(start, end),
            )
            if self._run is not None:
                self._run.save_file_index(directory, recipe, scan.listings)
            self._logger.info(
                "files_found",
                receiver=receiver_name,
                folders_listed=len(scan.listings) - scan.folders_from_index,
                folders_from_index=scan.folders_from_index,
            )
            days = receiver_days(receiver_name, directory, reader_format, recipe)
            unprocessed_files(directory, reader_format, recipe)
            dt_discovery = _time.perf_counter() - t_discovery
            if self._on_discovery_end is not None:
                n_files = sum(len(discover_files(day, reader_format)) for day in days)
                self._on_discovery_end(receiver_name, n_files, len(days), dt_discovery)
        check_receivers(
            self.site.receivers,
            site_config.get_base_path(),
            self.site.site_name,
        )

    def _file_index(
        self, directory: Path, recipe: Path | None
    ) -> dict[str, FolderListing] | None:
        """The receiver directory's file index from the run history, if any.

        A run reads it from its own run history; a dry run reads the run
        history of the log folder without writing to it, so it finds the
        files a run would find.
        """
        if self._run is not None:
            return self._run.history.file_index(directory, recipe)
        return saved_file_index(self._config, directory, recipe)

    def _receiver_days(self, receiver_name: str) -> dict[str, ReceiverDay]:
        """Days with files to process for one receiver, keyed by ``YYYYDOY``.

        Uses the run's file discovery (recipe, otherwise canonical names), so
        a day is scheduled only if files would actually be read for it.
        Files the run never reads are reported in one warning per receiver,
        and the run continues with the others.
        """
        site_config = self.site._site_config
        cfg = site_config.receivers[receiver_name]
        reader_format = None if cfg.reader_format == "auto" else cfg.reader_format
        directory = site_config.get_base_path() / cfg.directory
        recipe = recipe_file(self.site.site_name, cfg.recipe)
        days = receiver_days(receiver_name, directory, reader_format, recipe)
        skipped = unprocessed_files(directory, reader_format, recipe)
        from canvodpy.orchestrator.data_check import group_by_file_type

        compressed = [p for p in skipped if is_compressed(p)]
        skipped = [p for p in skipped if not is_compressed(p)]
        if compressed:
            self._logger.warning(
                "compressed_files_not_processed",
                receiver=receiver_name,
                directory=str(directory),
                n_files=len(compressed),
                by_file_type={
                    kind: f"{count} (e.g. {example.name})"
                    for kind, count, example in group_by_file_type(compressed)
                },
                hint=(
                    "canVODpy does not decompress yet. Decompress these files "
                    "first (gzip/zip, and crx2rnx for Hatanaka-compressed "
                    "RINEX)."
                ),
            )
        if skipped:
            self._logger.warning(
                "files_not_processed",
                receiver=receiver_name,
                directory=str(directory),
                n_files=len(skipped),
                by_file_type={
                    kind: f"{count} (e.g. {example.name})"
                    for kind, count, example in group_by_file_type(skipped)
                },
                hint=(
                    "Neither the naming recipe nor the canVOD naming convention "
                    "recognizes these files, or the receiver's reader_format "
                    "does not read them. Run 'canvodpy config validate' for "
                    "details."
                ),
            )
        return {day.yyyydoy: day for day in days}

    @staticmethod
    def _detect_reader_format(day: ReceiverDay) -> str:
        """Detect the reader format of a receiver configured as ``auto``.

        Returns
        -------
        str
            ``"sbf"`` if all files a run would process for ``day`` are SBF,
            otherwise ``"rinex3"``.
        """
        return detect_reader_format(discover_files(day))

    def _group_by_date_and_receiver(
        self, start: str | None = None, end: str | None = None
    ) -> dict[str, dict[str, tuple[ReceiverDay, str, ReceiverDay | None, str]]]:
        """Group receivers by date, expanding references per paired canopy.

        Finds the files first (:meth:`_find_files`): the folders of the days
        from *start* to *end* are listed, the others come from the file
        index, so the days outside the range may miss files added since the
        index was saved. Callers keep only the days in the range.

        A date is scheduled for an analysis when both its canopy and its
        reference receiver have files for that day (see
        :mod:`canvodpy.orchestrator.discovery`). Canopy receivers are
        deduplicated (processed once with own position). Reference receivers
        are expanded: one entry per paired canopy, stored as
        ``{ref_name}_{canopy_name}``, with the canopy's day as position
        source.

        Returns
        -------
        dict[str, dict[str, tuple[ReceiverDay, str, ReceiverDay | None, str]]]
            {date: {store_group_name: (day, receiver_type, position_day, reader_format)}}

        """
        self._find_files(start, end)
        grouped: dict[
            str, dict[str, tuple[ReceiverDay, str, ReceiverDay | None, str]]
        ] = defaultdict(dict)
        site_config = self.site._site_config

        analyses = [
            cfg.model_dump() if hasattr(cfg, "model_dump") else cfg
            for cfg in self.site.vod_analyses.values()
        ]
        days_of: dict[str, dict[str, ReceiverDay]] = {}
        for analysis in analyses:
            for name in (analysis["canopy_receiver"], analysis["reference_receiver"]):
                if name not in days_of:
                    days_of[name] = self._receiver_days(name)

        # The days on which one receiver of a pair has files and the other
        # none: they are not processed (_warn_days_without_vod).
        self._days_without_pair = defaultdict(set)
        for analysis in analyses:
            canopy_rx = analysis["canopy_receiver"]
            ref_name = analysis["reference_receiver"]
            canopy_days, ref_days = set(days_of[canopy_rx]), set(days_of[ref_name])
            self._days_without_pair[ref_name] |= canopy_days - ref_days
            self._days_without_pair[canopy_rx] |= ref_days - canopy_days
            common = sorted(canopy_days & ref_days)
            for date_key in common:
                canopy_day = days_of[canopy_rx][date_key]
                reference_day = days_of[ref_name][date_key]

                # Add canopy receiver if not already present (uses own position)
                if canopy_rx not in grouped[date_key]:
                    canopy_cfg = site_config.receivers.get(canopy_rx)
                    canopy_fmt = canopy_cfg.reader_format if canopy_cfg else "auto"
                    if canopy_fmt == "auto":
                        canopy_fmt = self._detect_reader_format(canopy_day)
                    grouped[date_key][canopy_rx] = (
                        canopy_day,
                        "canopy",
                        None,
                        canopy_fmt,
                    )

                # Expand reference receiver per paired canopy
                ref_cfg = site_config.receivers.get(ref_name)
                if not (ref_cfg and ref_cfg.type == "reference"):
                    continue
                ref_fmt = ref_cfg.reader_format
                if ref_fmt == "auto":
                    ref_fmt = self._detect_reader_format(reference_day)
                mixed = mixed_format_error(
                    canopy_rx, grouped[date_key][canopy_rx][3], ref_name, ref_fmt
                )
                if mixed:
                    raise ValueError(f"{date_key}: {mixed}")
                for canopy_name in site_config.resolve_paired_canopies(ref_name):
                    store_group = reference_store_group(ref_name, canopy_name)
                    if store_group in grouped[date_key]:
                        continue
                    # A canopy without files on the day is a data gap: no
                    # copy of the reference for it, which would take its
                    # position from those files (#538). The canopy of a VOD
                    # analysis is reported with the days without VOD (above);
                    # one in no analysis gets no VOD anyway.
                    if canopy_name not in days_of:
                        days_of[canopy_name] = self._receiver_days(canopy_name)
                    if date_key not in days_of[canopy_name]:
                        self._logger.info(
                            "reference_copy_not_prepared",
                            group=store_group,
                            date=date_key,
                            reason=f"{canopy_name} has no files",
                        )
                        continue
                    # The canopy's files of the same day give the position
                    canopy_cfg = site_config.receivers.get(canopy_name)
                    canopy_position_day = (
                        ReceiverDay(
                            canopy_name,
                            site_config.get_base_path() / canopy_cfg.directory,
                            date_key,
                            recipe_file(self.site.site_name, canopy_cfg.recipe),
                        )
                        if canopy_cfg
                        else None
                    )
                    grouped[date_key][store_group] = (
                        reference_day,
                        "reference",
                        canopy_position_day,
                        ref_fmt,
                    )

        return grouped

    def preview_processing_plan(
        self,
        start: str | None = None,
        end: str | None = None,
    ) -> dict:
        """Preview what would be processed without executing.

        Parameters
        ----------
        start : str, optional
            YYYYDOY string to start from (inclusive). ``None`` previews
            every available date, matching legacy behavior.
        end : str, optional
            YYYYDOY string to end at (inclusive). ``None`` previews every
            available date, matching legacy behavior.
        Returns
        -------
        dict
            Summary of dates, receivers, and files to process

        """
        grouped = self._group_by_date_and_receiver(start, end)
        dates = self._filter_dates(grouped, start, end)
        self._warn_days_without_vod(start, end)
        self._warn_incomplete_days(dates)

        plan = {
            "site": self.site.site_name,
            "dates": [],
            "total_receivers": 0,
            "total_files": 0,
        }

        for date_key, receivers in dates:
            date_info = {"date": date_key, "receivers": []}

            for receiver_name, (day, receiver_type, _pos_day, fmt) in sorted(
                receivers.items()
            ):
                # Same selection as the real run (processor._get_rinex_files).
                files = discover_files(day, fmt)

                receiver_info = {
                    "name": receiver_name,
                    "type": receiver_type,
                    "files": len(files),
                    "dir": str(day.directory),
                }

                date_info["receivers"].append(receiver_info)
                plan["total_files"] += len(files)

            plan["dates"].append(date_info)
            plan["total_receivers"] += len(receivers)

        return plan

    def print_preview(self, start: str | None = None, end: str | None = None) -> None:
        """Print a formatted preview of the processing plan."""
        plan = self.preview_processing_plan(start, end)

        print(f"\n{'=' * 70}")
        print(f"PROCESSING PLAN FOR SITE: {plan['site']}")
        print(f"{'=' * 70}")
        print(f"Total unique receivers to process: {plan['total_receivers']}")
        print(f"Total RINEX files: {plan['total_files']}")
        print(f"{'=' * 70}\n")

        for date_info in plan["dates"]:
            print(f"Date: {date_info['date']}")
            for receiver_info in date_info["receivers"]:
                print(
                    f"  {receiver_info['name']} ({receiver_info['type']}): "
                    f"{receiver_info['files']} files"
                )
                print(f"    {receiver_info['dir']}")
            print()

    def _filter_dates(
        self,
        grouped: dict[str, dict[str, tuple[ReceiverDay, str, ReceiverDay | None, str]]],
        start_from: str | None,
        end_at: str | None,
    ) -> list[tuple[str, dict[str, tuple[ReceiverDay, str, ReceiverDay | None, str]]]]:
        """Filter and sort dates within the requested range.

        Parameters
        ----------
        grouped : dict
            Date-grouped receiver configs from ``_group_by_date_and_receiver()``.
        start_from : str | None
            YYYYDOY string to start from (inclusive).
        end_at : str | None
            YYYYDOY string to end at (inclusive).

        Returns
        -------
        list[tuple[str, dict]]
            Filtered and sorted ``(date_key, receivers)`` pairs.

        """
        filtered = []
        before = [d for d in sorted(grouped) if start_from and d < start_from]
        if before:
            self._logger.info(
                "dates_skipped_before_range",
                n_dates=len(before),
                first=before[0],
                last=before[-1],
                start_from=start_from,
            )
        for date_key, receivers in sorted(grouped.items()):
            if start_from and date_key < start_from:
                continue
            if end_at and date_key > end_at:
                self._logger.info(
                    "date_range_complete",
                    date=date_key,
                    end_at=end_at,
                )
                break
            filtered.append((date_key, receivers))
        return filtered

    def update_range(self) -> tuple[str, str] | None:
        """The days a run with ``--update-to-latest`` processes.

        Per store group of the site's VOD analyses, its last stored day is
        the day of the last file its log book records as written. A group
        counts if it has files after its last stored day, or files on that
        day that its log book doesn't hold (by canonical name, so no file
        is read): a day stored while its files were still arriving gets
        its remaining files. A receiver whose last day is completely
        stored and that sends no more files (retired, or not delivering)
        doesn't count. The run starts on the earliest last stored day of
        the groups that count; a group with nothing stored yet counts from
        its first day with files. A reference's group of a canopy counts
        only the days on which that canopy has files too. The run ends on
        the latest day on which a receiver has files.

        Only the folders of the days from the earliest last stored day on
        are listed again; the older days come from the file index (ADR
        0020).

        Returns
        -------
        tuple[str, str] | None
            The first and last day (YYYYDOY), or None if no group has new
            files.

        Raises
        ------
        NothingStoredError
            If the site's GNSS store holds nothing of these groups yet.
        """
        canopy_of = self._analysis_groups()
        stored = self._stored_files(canopy_of)
        last = {group: day for group, (day, _names) in stored.items()}
        known = sorted(day for day in last.values() if day is not None)
        if not known:
            raise NothingStoredError(self.site.site_name)
        # A group with nothing stored needs all its days.
        lowest = None if None in last.values() else known[0]
        grouped = self._group_by_date_and_receiver(lowest, None)

        def has_files(group: str, date_key: str) -> bool:
            groups = grouped.get(date_key, {})
            return group in groups and canopy_of[group] in groups

        starts = []
        for group, (last_day, names) in stored.items():
            if last_day is None:
                days = sorted(d for d in grouped if has_files(group, d))
                if days:
                    starts.append(days[0])
                continue
            later = any(d > last_day and has_files(group, d) for d in grouped)
            if later or (
                has_files(group, last_day)
                and self._new_names(grouped[last_day][group], names)
            ):
                starts.append(last_day)
        if not starts:
            self._logger.info("update_nothing_new", last_stored=last)
            return None
        days_with_files = set(grouped).union(*self._days_without_pair.values())
        start, end = min(starts), max(days_with_files)
        self._logger.info("update_range", start=start, end=end, last_stored=last)
        return start, end

    @staticmethod
    def _new_names(
        receiver_day: tuple[ReceiverDay, str, ReceiverDay | None, str],
        held: set[str],
    ) -> bool:
        """Whether a receiver-day has a file whose canonical name isn't held."""
        day, _type, _position, fmt = receiver_day
        return any(f.canonical_name not in held for f in discover_files(day, fmt))

    def _analysis_groups(self) -> dict[str, str]:
        """The store groups of the site's VOD analyses, each with its canopy."""
        canopy_of: dict[str, str] = {}
        for analysis in self.site.vod_analyses.values():
            cfg = analysis.model_dump() if hasattr(analysis, "model_dump") else analysis
            canopy, reference = cfg["canopy_receiver"], cfg["reference_receiver"]
            canopy_of[canopy] = canopy
            canopy_of[reference_store_group(reference, canopy)] = canopy
        return canopy_of

    def _stored_files(
        self, groups: Iterable[str]
    ) -> dict[str, tuple[str | None, set[str]]]:
        """Per group, its last stored day (YYYYDOY) and the canonical names held.

        ``(None, set())`` for a group the GNSS store doesn't hold, and for
        every group without a store.
        """
        stored: dict[str, tuple[str | None, set[str]]] = {
            group: (None, set()) for group in sorted(groups)
        }
        if not store_exists(self.site.gnss_store_path):
            return stored
        store = self.site.gnss_store
        held = set(store.list_groups())
        for group in stored:
            if group not in held:
                continue
            spans = stored_spans(store.load_metadata_for_dedup(group))
            days = [_stored_day(name, start) for name, _hash, start, _end in spans]
            names = {name for name, *_ in spans if name}
            stored[group] = (max(days, default=None), names)
        return stored

    def _warn_custom_sids(self) -> None:
        """Warn once per run of each custom SID that no store will hold (#855).

        :func:`~canvodpy.orchestrator.data_check.custom_sid_warnings` names
        the SIDs of ``sids.custom_sids`` that canvodpy doesn't know or that
        aren't of the form ``sv|band|code``. Called at run start, not per
        day, so a long run logs each warning once.
        """
        from canvodpy.orchestrator.data_check import custom_sid_warnings

        for warning in custom_sid_warnings(self._config):
            self._logger.warning("custom_sid_not_stored", message=warning)

    def _warn_incomplete_days(
        self,
        dates: list[
            tuple[str, dict[str, tuple[ReceiverDay, str, ReceiverDay | None, str]]]
        ],
    ) -> None:
        """Warn of each receiver-day to process that misses files (#387).

        A receiver-day is complete with as many files as its file length
        gives for a whole day (:func:`files_per_day`). Today is not checked:
        its files are still arriving. Each warning is logged, so it reaches
        the run history, and passed to ``on_incomplete_day``.
        """
        today = datetime.now().strftime("%Y%j")
        for date_key, groups in dates:
            if date_key == today:
                continue
            checked: set[str] = set()
            for day, _type, _position, fmt in groups.values():
                if day.receiver in checked:
                    continue
                checked.add(day.receiver)
                files = discover_files(day, fmt)
                expected = files_per_day(files)
                if len(files) >= expected:
                    continue
                self._logger.warning(
                    "receiver_day_incomplete",
                    receiver=day.receiver,
                    date=date_key,
                    files_found=len(files),
                    files_expected=expected,
                    summary=(
                        f"{day.receiver} has {len(files)} of {expected} files "
                        f"on {date_key}"
                    ),
                )
                if self._on_incomplete_day is not None:
                    self._on_incomplete_day(
                        day.receiver, date_key, len(files), expected
                    )

    def _warn_days_without_vod(self, start: str | None, end: str | None) -> None:
        """Warn of the days in the range that one receiver of a pair lacks.

        Such a day is not processed, so it gets no VOD (#387). One warning
        per receiver, logged and passed to ``on_days_without_vod``.
        """
        for receiver, days in sorted(self._days_without_pair.items()):
            in_range = sorted(
                d for d in days if (not start or d >= start) and (not end or d <= end)
            )
            if not in_range:
                continue
            self._logger.warning(
                "days_without_vod",
                receiver=receiver,
                n_days=len(in_range),
                first=in_range[0],
                last=in_range[-1],
                summary=(
                    f"no VOD on {len(in_range)} day(s) from {in_range[0]} to "
                    f"{in_range[-1]}: {receiver} has no files"
                ),
            )
            if self._on_days_without_vod is not None:
                self._on_days_without_vod(receiver, in_range)

    #: Class default, so an orchestrator made without ``__init__`` (tests)
    #: has it too.
    _on_satellites_without_position: (
        Callable[[str, str, dict[str, int]], None] | None
    ) = None

    def _warn_satellites_without_position(
        self, receiver: str, date_key: str, attrs: Iterable[dict[str, Any]]
    ) -> None:
        """Warn of the satellites a receiver-day observed without a position (#571).

        A satellite without a position at an epoch has no orbit record (or
        product) for it: its angles are NaN. ``attrs`` are the dataset
        attributes of the day's files; their epochs are summed per
        satellite. The warning is logged, so it reaches the run history, and
        passed to ``on_satellites_without_position``. Each file's satellites
        are also in its log-book row.
        """
        satellites = _sum_no_position(attrs)
        if not satellites:
            return
        listed = ", ".join(f"{sv} ({n} epochs)" for sv, n in satellites.items())
        self._logger.warning(
            "satellites_without_position",
            receiver=receiver,
            date=date_key,
            satellites=satellites,
            summary=f"{receiver} has satellites without a position on {date_key}: {listed}",
        )
        if self._on_satellites_without_position is not None:
            self._on_satellites_without_position(receiver, date_key, satellites)

    def _split_stored_dates(
        self,
        dates: list[
            tuple[str, dict[str, tuple[ReceiverDay, str, ReceiverDay | None, str]]]
        ],
    ) -> tuple[
        list[tuple[str, dict[str, tuple[ReceiverDay, str, ReceiverDay | None, str]]]],
        list[tuple[str, dict[str, tuple[ReceiverDay, str, ReceiverDay | None, str]]]],
        dict[str, list[tuple[Path, dict[str, Any]]]],
    ]:
        """Split off the dates whose files every group of theirs holds.

        A file is held when its hash is in a log-book row of the group that
        wrote data, from the day before the date to the day after: the test
        a task applies before writing it (``gnss_store_strategy: skip``).
        Hashing a file reads its bytes but does not parse it, so a stored
        date costs neither auxiliary data nor reading. A date with a new
        file is read twice, once to hash it here and once to parse it; on
        a slow network share this costs time. With
        ``gnss_store_strategy: overwrite`` no date is split off.

        Returns
        -------
        tuple
            The stored dates and the dates to process, each in date order,
            and per group the files of the stored dates with the log-book
            row that holds each.
        """
        storage = self._config.processing.storage
        if storage.gnss_store_strategy != "skip" or not store_exists(
            self.site.gnss_store_path
        ):
            return [], dates, {}
        t_start = _time.monotonic()
        store = self.site.gnss_store
        log_books = {
            group: written_rows(store.load_metadata_for_dedup(group))
            for group in {group for _, groups in dates for group in groups}
        }

        def held(date_key: str, group: str) -> dict[str, dict[str, Any]]:
            day = np.datetime64(YYYYDOY.from_str(date_key).date, "D")
            rows = rows_around(log_books[group], day)
            if rows is None:
                return {}
            # The last row of a hash is its latest write.
            return {str(row["rinex_hash"]): row for row in rows.iter_rows(named=True)}

        files = {
            (date_key, group): [f.path for f in discover_files(day, fmt)]
            for date_key, groups in dates
            for group, (day, _type, _position, fmt) in groups.items()
        }
        paths = sorted({path for group_files in files.values() for path in group_files})
        new = [path for path in paths if path not in self._file_hashes]
        with ThreadPoolExecutor(
            max_workers=min(8, os.cpu_count() or 1),
            thread_name_prefix="canvodpy-hash",
        ) as pool:
            self._file_hashes.update(zip(new, pool.map(file_hash, new), strict=True))
        hashes = {path: self._file_hashes[path] for path in paths}
        stored, rest = [], []
        holders: dict[str, list[tuple[Path, dict[str, Any]]]] = defaultdict(list)
        for date_key, groups in dates:
            group_rows = {g: held(date_key, g) for g in groups}
            # A group without files on the date is not held: its day is
            # processed, so the run reports it as it does today.
            if all(files[date_key, g] for g in groups) and all(
                hashes[path] in group_rows[g]
                for g in groups
                for path in files[date_key, g]
            ):
                stored.append((date_key, groups))
                for g in groups:
                    holders[g].extend(
                        (path, group_rows[g][hashes[path]])
                        for path in files[date_key, g]
                    )
            else:
                rest.append((date_key, groups))
        self._logger.info(
            "stored_days_skipped",
            days=[date_key for date_key, _ in stored],
            files_hashed=len(paths),
            seconds=round(_time.monotonic() - t_start, 2),
        )
        return stored, rest, dict(holders)

    def _commit_skipped_files(
        self,
        date_keys: list[str],
        holders: dict[str, list[tuple[Path, dict[str, Any]]]],
    ) -> None:
        """Write a log-book row for each file of the stored dates, in one commit.

        The row is that of a file skipped as already stored, as a task
        writes it (``action`` "skipped"), with this run's ``run_id``. Its
        epochs, attributes and preprocessing record come from the row that
        holds the file, since the file is not read. One commit per run, so
        the log book records every run that saw a file. A commit that fails
        is logged; the stored dates stay stored.
        """
        if not holders:
            return
        store = self.site.gnss_store
        data_root = Path(self.site.site_config["gnss_site_data_root"])
        strategy = self._config.processing.storage.gnss_store_strategy
        span = (
            date_keys[0]
            if len(date_keys) == 1
            else f"{date_keys[0]}..{date_keys[-1]} ({len(date_keys)} days)"
        )
        commit_msg = _with_run_id(
            f"[v{canvodpy_version()}] {span}: {len(holders)} groups: "
            + ", ".join(f"{g}(skipped={len(holders[g])})" for g in sorted(holders))
        )

        def rows_of(group: str) -> list[dict[str, Any]]:
            rows = []
            for path, held in holders[group]:
                attrs = json.loads(str(held.get("attrs") or "{}"))
                row = logbook_row_of(
                    path,
                    str(held["rinex_hash"]),
                    np.datetime64(held["start"], "ns"),
                    np.datetime64(held["end"], "ns"),
                    attrs,
                    str(held.get("canonical_name") or ""),
                    True,
                    data_root,
                    "skipped",
                    -1,
                    strategy,
                )
                row["preprocessing"] = str(held.get("preprocessing") or "")
                # The file on disk in this run, not where it was first
                # written: below the site's data root (#692).
                row["physical_path"] = row["rel_path"]
                row["commit_msg"] = commit_msg
                rows.append(row)
            return rows

        rows = {group: rows_of(group) for group in sorted(holders)}
        metadata: dict[str, str] = {
            "date": ",".join(date_keys),
            "receivers": ",".join(rows),
            "total_files": str(sum(map(len, rows.values()))),
        }
        for group, group_rows in rows.items():
            metadata[f"group__{group}"] = json.dumps(
                {
                    "receiver": group,
                    "start": str(min(r["start"] for r in group_rows)),
                    "end": str(max(r["end"] for r in group_rows)),
                    "rinex_hashes": ",".join(str(r["rinex_hash"]) for r in group_rows),
                    "canonical_names": ",".join(
                        str(r["canonical_name"])
                        for r in group_rows
                        if r["canonical_name"]
                    ),
                }
            )

        def commit() -> str:
            session = writable_session(store.repo, "main", store.store_path)
            for group, group_rows in rows.items():
                store.append_metadata_bulk(
                    group_name=group, rows=group_rows, session=session
                )
            return commit_with_rebase(
                session,
                commit_msg,
                metadata=metadata,
                store_path=store.store_path,
                config=self._config,
            )

        try:
            snapshot_id = call_with_store_retries(
                commit, logger=self._logger, date=span, op="commit_skipped_files"
            )
        except (icechunk.ConflictError, *STORE_ERROR_TYPES) as exc:
            self._logger.error(
                "skipped_files_not_logged", days=date_keys, error=repr(exc)
            )
            return
        self._logger.info(
            "skipped_files_logged",
            days=date_keys,
            files=int(metadata["total_files"]),
            snapshot_id=snapshot_id[:12],
        )

    @staticmethod
    def _build_receiver_configs(
        receivers: dict[str, tuple[ReceiverDay, str, ReceiverDay | None, str]],
    ) -> list[tuple[str, str, ReceiverDay, ReceiverDay | None, str]]:
        """Build sorted receiver config tuples from the receivers dict.

        Parameters
        ----------
        receivers : dict
            ``{store_group: (data_dir, receiver_type, position_data_dir, reader_format)}``.

        Returns
        -------
        list[tuple[str, str, ReceiverDay, ReceiverDay | None, str]]
            ``(receiver_name, receiver_type, data_dir, position_data_dir, reader_format)`` tuples.

        """
        return [
            (name, rtype, ddir, pdir, fmt)
            for name, (ddir, rtype, pdir, fmt) in sorted(receivers.items())
        ]

    def _create_processor_for_date(
        self,
        date_key: str,
        receivers: dict[str, tuple[ReceiverDay, str, ReceiverDay | None, str]],
        *,
        load_aux_data: bool = True,
    ) -> RinexDataProcessor:
        """Create a RinexDataProcessor for a single DOY.

        Parameters
        ----------
        date_key : str
            YYYYDOY string.
        receivers : dict
            ``{store_group: (data_dir, receiver_type, position_data_dir, reader_format)}``.
        load_aux_data : bool, default True
            As for ``RinexDataProcessor``: ``False`` for a day prepared in
            a worker, whose processor only plans and writes.

        Returns
        -------
        RinexDataProcessor

        """
        receiver_configs = self._build_receiver_configs(receivers)
        return RinexDataProcessor(
            matched_data_dirs=_matched_dirs(date_key, receiver_configs),
            site=self.site,
            n_max_workers=self.n_max_workers,
            config=self._config,
            load_aux_data=load_aux_data,
        )

    def _prepare_single_date(
        self,
        date_key: str,
        receivers: dict[str, tuple[ReceiverDay, str, ReceiverDay | None, str]],
        keep_vars: list[str] | None,
    ) -> _PreparedDate | None:
        """Prepare one DOY for flat loky submission (Phase 1 helper).

        A worker of the run's pool prepares the day (:func:`_prepare_day`);
        the calling thread waits for it. The day's processor in this
        process loads no orbits or clocks: it plans and writes.

        Days prepared at once don't collide: each date downloads different
        SP3/CLK files, aux Zarr paths are date-specific, and position
        computation reads independent RINEX headers.

        Returns
        -------
        tuple or None
            ``(processor, task_descriptors, receiver_file_map)`` or None
            if no RINEX files found.

        Raises
        ------
        RuntimeError
            If auxiliary data download fails.

        """
        args = self._prepare_day_args(date_key, receivers, keep_vars)
        day = cast(
            "_DayTasks | None",
            self.worker_pool().submit(run_measured, 0, _prepare_day, *args).result(),
        )
        if day is None:
            return None
        processor = self._create_processor_for_date(
            date_key, receivers, load_aux_data=False
        )
        processor._canonical_names.update(day.canonical_names)
        return processor, day.task_descriptors, day.receiver_file_map

    def _prepare_day_args(
        self,
        date_key: str,
        receivers: dict[str, tuple[ReceiverDay, str, ReceiverDay | None, str]],
        keep_vars: list[str] | None,
    ) -> tuple:
        """The arguments of :func:`_prepare_day` for one day of this run."""
        return (
            self.site,
            self._config,
            date_key,
            self._build_receiver_configs(receivers),
            keep_vars,
            self.n_max_workers,
        )

    def _grow_day_blocks(
        self,
        doy_contexts: dict[
            str, tuple[RinexDataProcessor, list[tuple[str, list[Path]]]]
        ],
        batch_index: int,
    ) -> None:
        """Grow the batch's day blocks in one small commit, before reading.

        Only the days whose Phase 1 succeeded (``doy_contexts``) get a
        block, so days whose orbit products are not out yet get none. A
        block of a day whose files fail later stays as fill and is reused
        when the day is run again (ADR 0016).
        """
        days: dict[str, dict[np.datetime64, float]] = defaultdict(dict)
        for processor, receiver_file_map in doy_contexts.values():
            for group, cadences in processor.day_blocks_to_grow(
                receiver_file_map
            ).items():
                days[group].update(cadences)
        if not days:
            return
        message = _with_run_id(
            f"[v{canvodpy_version()}] Day blocks for {', '.join(sorted(doy_contexts))}"
        )
        t_start = _time.monotonic()
        snapshot_id = call_with_store_retries(
            partial(self.site.gnss_store.grow_day_blocks, days, message=message),
            logger=self._logger,
            date=",".join(sorted(doy_contexts)),
            op="grow_day_blocks",
        )
        seconds = _time.monotonic() - t_start
        record_stage_timing("day_block_growth", seconds)
        self._logger.info(
            "day_blocks_grown",
            batch_index=batch_index,
            groups=sorted(days),
            committed=snapshot_id is not None,
            seconds=round(seconds, 2),
        )

    def _prepare_in_context(
        self,
        context: contextvars.Context,
        date_key: str,
        receivers: dict[str, tuple[ReceiverDay, str, ReceiverDay | None, str]],
        keep_vars: list[str] | None,
    ) -> _PreparedDate | None:
        """:meth:`_prepare_single_date` in *context*, a copy of the caller's."""
        return cast(
            "_PreparedDate | None",
            context.run(self._prepare_single_date, date_key, receivers, keep_vars),
        )

    def _prepare_batch(
        self,
        batch: list[
            tuple[str, dict[str, tuple[ReceiverDay, str, ReceiverDay | None, str]]]
        ],
        keep_vars: list[str] | None,
        batch_index: int,
    ) -> tuple[
        dict[str, tuple[RinexDataProcessor, list[tuple[str, list[Path]]]]],
        dict[str, list[tuple]],
    ]:
        """Phase 1 of a batch: prepare its dates in the run's worker pool.

        Auxiliary data (SP3/CLK interpolation or cache), receiver positions
        and one task per file, each date in a worker process
        (:meth:`_prepare_single_date`); one thread per date here waits for
        it, at most ``PREPARE_THREADS`` at a time. Reads no store, so it
        runs while the batch before is read and written. A date whose orbit products cannot be
        downloaded is left out. A receiver-day that gets no tasks (its
        files give no receiver position, for example), or whose date fails
        otherwise, also on a second try, is recorded as failed.

        Returns
        -------
        tuple
            ``(doy_contexts, task_descriptors_by_date)``: per prepared date,
            its processor and files per receiver, and its file tasks.
        """
        t_phase1_start = _time.monotonic()
        doy_contexts: dict[
            str,
            tuple[RinexDataProcessor, list[tuple[str, list[Path]]]],
        ] = {}
        task_descriptors_by_date: dict[str, list[tuple]] = {}

        phase1_workers = min(len(batch), PREPARE_THREADS)
        batch_receivers_by_date = dict(batch)
        with ThreadPoolExecutor(max_workers=phase1_workers) as tp:
            # Each thread runs in a copy of this context, so its log
            # events carry the run ID like those of the main thread.
            futures = {
                tp.submit(
                    self._prepare_in_context,
                    contextvars.copy_context(),
                    date_key,
                    receivers,
                    keep_vars,
                ): date_key
                for date_key, receivers in batch
            }
            for fut in as_completed(futures):
                date_key = futures[fut]
                try:
                    result = fut.result()
                except RuntimeError as e:
                    if "Failed to download" in str(e):
                        self._logger.warning(
                            "auxiliary_download_failed",
                            date=date_key,
                            error=str(e),
                        )
                        continue
                    raise
                except (OSError, ValueError) as e:
                    # Transient race: Zarr's internal directory listing can
                    # briefly see another day's .DS_Store cleanup mid-scan
                    # during Phase-1 aux cache prep. Retry once before
                    # dropping the date.
                    self._logger.warning(
                        "prepare_batch_failed_retrying",
                        date=date_key,
                        error=str(e),
                    )
                    try:
                        result = self._prepare_single_date(
                            date_key,
                            batch_receivers_by_date[date_key],
                            keep_vars,
                        )
                    except (OSError, ValueError) as retry_e:
                        self._logger.error(
                            "prepare_batch_failed",
                            date=date_key,
                            error=str(retry_e),
                        )
                        self._fail_receiver_days(
                            date_key, list(batch_receivers_by_date[date_key]), retry_e
                        )
                        continue

                # A receiver with files that got no tasks (no position from
                # its files, for example) is a failed receiver-day, not a
                # day left out without a word.
                prepared = {name for name, _ in result[2]} if result else set()
                not_prepared = [
                    receiver
                    for receiver in batch_receivers_by_date[date_key]
                    if receiver not in prepared
                ]
                if not_prepared:
                    self._fail_receiver_days(
                        date_key,
                        not_prepared,
                        RuntimeError(
                            "Preparing the day gave no tasks for this receiver "
                            "(no receiver position from its files, or no files); "
                            "see the warnings before this message."
                        ),
                    )
                if result is None:
                    continue

                processor, task_descriptors, receiver_file_map = result
                doy_contexts[date_key] = (processor, receiver_file_map)
                task_descriptors_by_date[date_key] = task_descriptors

        t_phase1_end = _time.monotonic()
        self._logger.info(
            "phase1_prepare_complete",
            batch_index=batch_index,
            phase1_seconds=round(t_phase1_end - t_phase1_start, 2),
            doys_prepared=len(doy_contexts),
            total_tasks=sum(map(len, task_descriptors_by_date.values())),
        )

        return doy_contexts, task_descriptors_by_date

    def _process_multi_day_batches(
        self,
        filtered_dates: list[
            tuple[str, dict[str, tuple[ReceiverDay, str, ReceiverDay | None, str]]]
        ],
        keep_vars: list[str] | None,
        stop: threading.Event,
        *,
        read_back: bool = True,
    ) -> Generator[list[tuple[str, dict[str, xr.Dataset | None], dict[str, float]]]]:
        """Process dates in units of ``unit_days`` days (ADR 0021).

        Each unit (a batch, in the code) runs in three phases:

        1. Prepare (:meth:`_prepare_batch`), while the unit before is read
           and written. The prepared dates then get their day blocks in one
           growth commit (:meth:`_grow_day_blocks`), after the unit before
           is committed, and are planned on one session. The next unit's
           preparing starts after this growth commit, not beside it.
        2. Process the files of all dates of the unit in loky's reusable
           process pool, at most twice the worker count in flight. Each
           task of a day with its blocks writes into a fork of the unit's
           session.
        3. Commit, in a thread of this process, the forks of all days of
           the unit once all are back (:meth:`_write_forked_unit`). A day
           written in one session instead (the first day of a group) is
           written here as soon as all its files are back:
           ``processing.preprocessing`` (if set), then
           ``_append_to_icechunk``.

        A new store's first day is a unit of its own, so it creates the
        groups the next units fork from. A unit is yielded once it is
        written. :meth:`process_by_date` and :meth:`store_by_unit` run this
        in a thread of their own, so the next unit is read while the caller
        works on this one (:func:`_run_ahead`).

        Parameters
        ----------
        filtered_dates : list
            Filtered ``(date_key, receivers)`` pairs.
        keep_vars : list[str] | None
            Variables to keep in datasets.
        stop : threading.Event
            Set when the caller stops early: no file result is taken any
            more, the receiver-days being committed finish, and nothing
            more is yielded.
        read_back : bool, default True
            Read each stored receiver-day back from the store. Without it
            (a run, whose VOD phase reads the days itself), a group's
            dataset is ``None``.

        Yields
        ------
        list[tuple[str, dict[str, xr.Dataset | None], dict[str, float]]]
            Per unit with a stored day, ``(date_key, datasets, timings)``
            of each of its stored days, in date order.

        """
        batches = self._units(filtered_dates)
        total_batches = len(batches)
        self._logger.info(
            "run_units",
            unit_days=self.unit_days,
            total_dates=len(filtered_dates),
            units=total_batches,
            first_day_alone=len(batches[0]) < min(self.unit_days, len(filtered_dates)),
        )
        # Phase 1 of the next batch runs in this thread while the current
        # batch is read and written; it reads no store. Leaving the block
        # waits for a Phase 1 that is still running.
        with ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="canvodpy-phase1"
        ) as phase1_ahead:

            def prepare(index: int) -> Future:
                # ty 0.0.90 can't check a submitted function that takes another
                # function and its arguments; the call is correct (#490).
                return phase1_ahead.submit(
                    contextvars.copy_context().run,
                    self._prepare_batch,
                    batches[index],
                    keep_vars,
                    index + 1,
                )

            prepared = prepare(0)
            for batch_idx, batch in enumerate(batches):
                if stop.is_set():
                    return
                batch_date_keys = [dk for dk, _ in batch]
                batch_start_time = _time.monotonic()

                self._logger.info(
                    "batch_started",
                    batch_index=batch_idx + 1,
                    total_batches=total_batches,
                    batch_dates=batch_date_keys,
                    batch_size=len(batch),
                )

                self._memory_monitor.log_memory_stats(
                    context=f"before_batch_{batch_idx + 1}"
                )

                doy_contexts, task_descriptors_by_date = prepared.result()

                try:
                    self._grow_day_blocks(doy_contexts, batch_idx + 1)
                except STORE_ERROR_TYPES as exc:
                    # A lost growth fails the batch's days, not the run; the
                    # next run grows and writes them.
                    self._logger.exception(
                        "day_block_growth_failed",
                        batch_index=batch_idx + 1,
                        batch_dates=batch_date_keys,
                    )
                    for date_key, (
                        _processor,
                        receiver_file_map,
                    ) in doy_contexts.items():
                        self._fail_receiver_days(
                            date_key, [name for name, _ in receiver_file_map], exc
                        )
                    continue
                finally:
                    # The next unit's Phase 1 starts after the growth commit:
                    # beside it, the commit took 15 times as long (#433).
                    if batch_idx + 1 < len(batches):
                        prepared = prepare(batch_idx + 1)

                forked_days: dict[str, ForkedDay] = {}
                unit_session = self._unit_session()
                for date_key, (processor, _receiver_file_map) in doy_contexts.items():
                    try:
                        with stage_timer("planning", date_key=date_key):
                            planned = call_with_store_retries(
                                partial(
                                    processor.plan_forked_day,
                                    task_descriptors_by_date[date_key],
                                    session=unit_session,
                                ),
                                logger=self._logger,
                                date=date_key,
                                op="plan_forked_day",
                            )
                    except STORE_ERROR_TYPES as exc:
                        self._logger.exception(
                            "forked_day_planning_failed", date=date_key
                        )
                        self._fail_receiver_days(
                            date_key, [name for name, _ in _receiver_file_map], exc
                        )
                        task_descriptors_by_date.pop(date_key)
                        continue
                    if planned is not None:
                        forked_days[date_key] = planned

                all_tasks = _build_ordered_tasks(
                    [date_key for date_key, _receivers in batch],
                    task_descriptors_by_date,
                    forked_days,
                )

                if not all_tasks:
                    self._logger.warning(
                        "batch_no_tasks",
                        batch_index=batch_idx + 1,
                        batch_dates=batch_date_keys,
                    )
                    continue

                # ── Phase 2+3: Pipelined loky processing + streaming writes ─
                #
                # Submit all tasks to loky, then write to Icechunk as soon as
                # all tasks for a (date, receiver) group complete. This frees
                # raw results immediately instead of buffering everything.

                # Build expected counts and receiver→files lookup
                expected_counts: dict[tuple[str, str], int] = {}
                receiver_files_lookup: dict[tuple[str, str], list[Path]] = {}
                reader_format_lookup: dict[tuple[str, str], str | None] = {}
                for date_key in doy_contexts:
                    if date_key in forked_days:
                        continue  # written by fork jobs and the writer thread
                    _processor, receiver_file_map = doy_contexts[date_key]
                    for receiver_name, rinex_files in receiver_file_map:
                        key = (date_key, receiver_name)
                        expected_counts[key] = len(rinex_files)
                        receiver_files_lookup[key] = rinex_files
                # Build reader_format lookup from the original receivers dict
                for date_key, receivers in batch:
                    for store_group, (_, _, _, fmt) in receivers.items():
                        reader_format_lookup[(date_key, store_group)] = fmt

                # ── Phase 2: submit all tasks ─────────────────────────────────────
                # Cap BLAS/OpenMP thread counts so workers don't each spawn
                # os.cpu_count() threads (n_workers × blas_threads = oversubscription).
                _effective_blas_threads = self._threads_per_worker or 1
                _thread_str = str(_effective_blas_threads)
                for _var in (
                    "OMP_NUM_THREADS",
                    "MKL_NUM_THREADS",
                    "OPENBLAS_NUM_THREADS",
                    "NUMEXPR_NUM_THREADS",
                    "VECLIB_MAXIMUM_THREADS",
                ):
                    if _var not in os.environ:
                        os.environ[_var] = _thread_str

                t_submit_start = _time.monotonic()
                n_wrk = self.pool_workers
                _pool = self.worker_pool()

                def _submit_fork(job: _ForkJob, *, _pool=_pool) -> Future:
                    # ty 0.0.90 can't check a submitted function that takes another
                    # function and its arguments; the call is correct (#490).
                    return _pool.submit(
                        run_measured,
                        _input_bytes(ft[0] for ft in job.task.file_tasks),
                        write_files_into_fork,
                        job.fork,
                        job.task,
                    )

                def _submit_task(
                    task: tuple[str, tuple | _ForkJob],
                    *,
                    _pool=_pool,
                    _submit_fork=_submit_fork,
                ) -> Future:
                    task_args = task[1]
                    if isinstance(task_args, _ForkJob):
                        return _submit_fork(task_args)
                    # Trailing element marks a reference fan-out task (dict
                    # result, one canopy_positions arg instead of a single
                    # receiver_position/receiver_name pair) vs. the normal
                    # one-file-one-receiver shape -- see prepare_batch_tasks.
                    func = (
                        preprocess_reference_with_hermite_aux_fanout
                        if task_args[-1]
                        else preprocess_with_hermite_aux
                    )
                    # ty 0.0.90 can't check a submitted function that takes another
                    # function and its arguments; the call is correct (#490).
                    return _pool.submit(
                        run_measured,
                        _input_bytes([task_args[0]]),
                        func,
                        *task_args[:-1],
                    )

                fork_results: dict[str, list[ForkResult]] = defaultdict(list)
                fork_jobs_left = sum(len(p.tasks) for p in forked_days.values())
                unit_write: Future | None = None

                # Windowed submission (~2x worker count in flight), not the whole
                # batch upfront: submitting all ~n_days*n_receivers*n_files tasks
                # before draining left the write path racing a fully-loaded pool
                # for the earliest-completing groups. Streaming-write behavior
                # (write the moment a group completes) is unchanged.
                window = max(1, 2 * n_wrk)
                t_setup_end = _time.monotonic()
                self._logger.info(
                    "phase2_windowed_scheduling_started",
                    batch_index=batch_idx + 1,
                    # Submission is now lazy -- spread across the batch by
                    # _windowed_completions, not done upfront -- so this is the
                    # total that *will* be submitted, not a completed count, and
                    # setup_seconds times pool/window setup only, not submission.
                    tasks_to_submit=len(all_tasks),
                    n_workers=n_wrk,
                    window=window,
                    setup_seconds=round(t_setup_end - t_submit_start, 4),
                )
                completion_iter = _windowed_completions(_submit_task, all_tasks, window)

                # Streaming collection: write as groups complete
                pending_results: dict[
                    tuple[str, str], list[tuple[Path, xr.Dataset]]
                ] = defaultdict(list)
                pending_aux: dict[
                    tuple[str, str], dict[Path, dict[str, xr.Dataset]]
                ] = defaultdict(dict)
                completed_counts: dict[tuple[str, str], int] = defaultdict(int)
                tasks_succeeded = 0
                tasks_failed = 0

                # Per-date accumulators for final yield
                date_datasets: dict[str, dict[str, xr.Dataset | None]] = defaultdict(
                    dict
                )
                date_timings: dict[str, dict[str, float]] = defaultdict(dict)
                groups_written: set[tuple[str, str]] = set()

                # Build file-size lookup for throughput display
                file_sizes_mb: dict[tuple[str, str], float] = {}
                for (dk, rn), files in receiver_files_lookup.items():
                    file_sizes_mb[(dk, rn)] = sum(
                        f.stat().st_size / 1_048_576 for f in files if f.exists()
                    )

                # One thread commits the unit's forked days once their fork
                # jobs are back, while this thread writes the other days.
                # Leaving the block, also by an error, waits for the commit.
                with (
                    ThreadPoolExecutor(max_workers=1) as day_writer,
                    _processing_progress(disable=True) as _progress_inner,
                ):
                    # Stub tasks on the disabled inner progress (no-ops for rendering)
                    _progress_inner.add_task(
                        f"[bold]batch {batch_idx + 1}",
                        total=len(all_tasks),
                    )

                    for task, fut in completion_iter:
                        if stop.is_set():
                            # The caller stopped: take no more results. A
                            # unit being committed finishes when this block
                            # is left; the files still out are dropped.
                            break
                        date_key, task_args = task
                        if isinstance(task_args, _ForkJob):
                            fork_result = self._fork_result(
                                date_key, task_args, fut, batch_idx + 1
                            )
                            if fork_result.files or not fork_result.failed:
                                tasks_succeeded += 1
                            else:
                                tasks_failed += 1
                            fork_results[date_key].append(fork_result)
                            fork_jobs_left -= 1
                            if not fork_jobs_left:
                                # ty 0.0.90 can't check a submitted function that takes another
                                # function and its arguments; the call is correct (#490).
                                unit_write = day_writer.submit(
                                    contextvars.copy_context().run,
                                    self._write_forked_unit,
                                    [
                                        _UnitDay(
                                            doy_contexts[dk][0],
                                            planned,
                                            task_descriptors_by_date[dk],
                                            fork_results.pop(dk, []),
                                        )
                                        for dk, planned in forked_days.items()
                                    ],
                                    _submit_fork,
                                    batch_idx + 1,
                                )
                            continue
                        is_fanout = bool(task_args[-1])
                        lane_key = task_args[4]
                        # A reference fan-out task's pairing names are known from its
                        # submitted args (canopy_positions' keys), independent of
                        # whether the call below succeeds or fails.
                        pairing_names = (
                            list(task_args[3].keys()) if is_fanout else [lane_key]
                        )
                        group_keys = [(date_key, p) for p in pairing_names]

                        try:
                            if is_fanout:
                                fname, ds_by_pairing, aux, _sids = fut.result()
                                for pairing_name in pairing_names:
                                    ds = ds_by_pairing.get(pairing_name)
                                    if ds is None:
                                        continue
                                    pk = (date_key, pairing_name)
                                    pending_results[pk].append((fname, ds))
                                    if aux:
                                        pending_aux[pk][fname] = aux
                            else:
                                fname, ds, aux, _sids = fut.result()
                                pk = group_keys[0]
                                pending_results[pk].append((fname, ds))
                                if aux:
                                    pending_aux[pk][fname] = aux
                            tasks_succeeded += 1
                        except BrokenProcessPool:
                            tasks_failed += 1
                            self._logger.exception(
                                "worker_pool_broken",
                                date=date_key,
                                receiver=lane_key,
                                batch_index=batch_idx + 1,
                                hint="worker process likely killed by OOM or segfault",
                            )
                        except Exception:
                            tasks_failed += 1
                            self._logger.exception(
                                "task_failed",
                                date=date_key,
                                receiver=lane_key,
                                batch_index=batch_idx + 1,
                            )

                        # A fan-out task can complete multiple pairing groups at
                        # once (one per canopy sharing this reference file) --
                        # count/check/write independently for each.
                        for group_key in group_keys:
                            receiver_name = group_key[1]

                            # Count both successes and failures toward completion
                            completed_counts[group_key] += 1

                            # Check if this group is fully complete
                            if completed_counts[group_key] < expected_counts.get(
                                group_key, 0
                            ):
                                continue

                            # ── Group complete: write to Icechunk immediately ──
                            group_results = pending_results.pop(group_key, [])
                            if not group_results:
                                self._logger.warning(
                                    "receiver_all_tasks_failed",
                                    date=date_key,
                                    receiver=receiver_name,
                                    batch_index=batch_idx + 1,
                                )
                                self._finish_receiver_day(
                                    receiver_name, date_key, "failed"
                                )
                                continue

                            processor = doy_contexts[date_key][0]
                            for fname, ds in group_results:
                                _warn_if_epoch_count_differs_from_name(
                                    processor._logger,
                                    fname,
                                    processor._canonical_name(fname),
                                    ds,
                                )
                            # The receiver's `metadata` setting, then
                            # processing.preprocessing (if set) on the whole
                            # receiver-day, so time bins can span two files
                            augmented = preprocess_files(
                                [
                                    (
                                        fname,
                                        processor.site.add_receiver_metadata(
                                            ds, receiver_name
                                        ),
                                    )
                                    for fname, ds in sorted(
                                        group_results, key=lambda x: x[0].name
                                    )
                                ],
                                processor._config.processing.preprocessing,
                            )
                            rinex_files = receiver_files_lookup[group_key]
                            group_aux = pending_aux.pop(group_key, None)
                            group_fmt = reader_format_lookup.get(group_key)

                            t_write_start = _time.monotonic()
                            try:
                                skipped = call_with_store_retries(
                                    partial(
                                        processor._append_to_icechunk,
                                        augmented,
                                        receiver_name,
                                        rinex_files,
                                        aux_datasets=group_aux or None,
                                        reader_format=group_fmt,
                                    ),
                                    logger=self._logger,
                                    date=date_key,
                                    receiver=receiver_name,
                                    op="write",
                                )
                            except STORE_ERROR_TYPES:
                                self._logger.exception(
                                    "icechunk_write_failed",
                                    date=date_key,
                                    receiver=receiver_name,
                                )
                                self._finish_receiver_day(
                                    receiver_name, date_key, "failed"
                                )
                                continue
                            t_write_end = _time.monotonic()
                            # Data of files already stored were not written again.
                            bytes_added = sum(
                                int(ds.nbytes)
                                for _, ds in augmented
                                if ds.attrs.get("File Hash") not in skipped
                            )
                            day_result: DayResult = (
                                "written" if bytes_added else "skipped"
                            )
                            self._warn_satellites_without_position(
                                receiver_name,
                                date_key,
                                (ds.attrs for _, ds in augmented),
                            )

                            # Build the daily dataset: from in-memory parts when
                            # nothing was skipped by dedup (avoids a full store
                            # round-trip), or fall back to a store read on
                            # resume / overlap runs.
                            date_obj = processor.matched_data_dirs.yyyydoy.date
                            assert date_obj is not None, "yyyydoy.date must not be None"
                            time_range = (
                                datetime.combine(date_obj, datetime.min.time()),
                                datetime.combine(date_obj, datetime.max.time()),
                            )
                            daily_ds: xr.Dataset | None
                            if not read_back:
                                daily_ds = None
                                assembly_source = "none"
                            elif len(augmented) == 1:
                                # Single-file day: use the processed dataset
                                # directly. The hash railguard guarantees
                                # in-memory data == store content whether the
                                # file was just written or already existed
                                # (re-run). No store round-trip needed.
                                daily_ds = augmented[0][1]
                                assembly_source = "memory"
                            else:
                                try:
                                    daily_ds = self._read_back_day(
                                        receiver_name, date_key, time_range
                                    )
                                except STORE_ERROR_TYPES:
                                    self._logger.exception(
                                        "read_back_failed",
                                        date=date_key,
                                        receiver=receiver_name,
                                    )
                                    self._finish_receiver_day(
                                        receiver_name,
                                        date_key,
                                        "failed",
                                        bytes_added=bytes_added,
                                    )
                                    continue
                                assembly_source = "store"
                            t_read_end = _time.monotonic()

                            self._logger.info(
                                "group_write_complete",
                                date=date_key,
                                receiver=receiver_name,
                                write_seconds=round(t_write_end - t_write_start, 2),
                                assembly_seconds=round(t_read_end - t_write_end, 2),
                                assembly_source=assembly_source,
                                total_seconds=round(t_read_end - t_write_start, 2),
                            )

                            self._finish_receiver_day(
                                receiver_name,
                                date_key,
                                day_result,
                                bytes_added=bytes_added,
                            )
                            if self._on_group_written is not None:
                                self._on_group_written(receiver_name)
                            date_datasets[date_key][receiver_name] = daily_ds
                            date_timings[date_key][receiver_name] = (
                                t_read_end - t_write_start
                            )
                            groups_written.add(group_key)

                unit_outcome = self._unit_outcome(unit_write)
                for date_key in sorted(forked_days if unit_write else ()):
                    groups_done = self._finish_forked_day(
                        date_key,
                        forked_days[date_key],
                        unit_outcome.get(date_key)
                        if isinstance(unit_outcome, dict)
                        else unit_outcome,
                        read_back=read_back,
                    )
                    for receiver_name, (daily_ds, seconds) in groups_done.items():
                        date_datasets[date_key][receiver_name] = daily_ds
                        date_timings[date_key][receiver_name] = seconds
                        groups_written.add((date_key, receiver_name))

                self._logger.info(
                    "flat_loky_complete",
                    batch_index=batch_idx + 1,
                    tasks_succeeded=tasks_succeeded,
                    tasks_failed=tasks_failed,
                    groups_written=len(groups_written),
                )

                # Guard: skip yield if all tasks failed
                if tasks_succeeded == 0:
                    self._logger.error(
                        "batch_all_tasks_failed",
                        batch_index=batch_idx + 1,
                        total_tasks=len(all_tasks),
                        batch_dates=batch_date_keys,
                    )
                    batch_elapsed = _time.monotonic() - batch_start_time
                    self._logger.info(
                        "batch_complete",
                        batch_index=batch_idx + 1,
                        total_batches=total_batches,
                        batch_dates=batch_date_keys,
                        doys_succeeded=0,
                        doys_failed=len(batch),
                        batch_seconds=round(batch_elapsed, 2),
                    )
                    gc.collect()
                    continue

                if stop.is_set():
                    return

                # The unit's stored dates, in batch order (deterministic output)
                stored = [
                    (date_key, date_datasets[date_key], date_timings[date_key])
                    for date_key, _receivers in batch
                    if date_datasets.get(date_key)
                ]
                doys_succeeded = len(stored)
                doys_failed = len(batch) - doys_succeeded
                self._update_derived_stores(batch_date_keys)
                if stored:
                    yield stored

                batch_elapsed = _time.monotonic() - batch_start_time
                self._logger.info(
                    "batch_complete",
                    batch_index=batch_idx + 1,
                    total_batches=total_batches,
                    batch_dates=batch_date_keys,
                    doys_succeeded=doys_succeeded,
                    doys_failed=doys_failed,
                    batch_seconds=round(batch_elapsed, 2),
                )

                # Belt-and-suspenders: these should already be empty (pending_
                # results/aux are .pop()'d as groups complete, and the windowed
                # completion iterator above pops each future before yielding
                # it), but this whole method is one generator whose frame spans
                # the entire multi-batch run via `yield from` -- clearing plus
                # an explicit gc.collect() bounds any reference-cycle garbage
                # (xarray/Dask objects are known to form cycles refcounting
                # alone can't clear) that would otherwise accumulate for the
                # rest of the run.
                pending_results.clear()
                pending_aux.clear()
                completed_counts.clear()
                date_datasets.clear()
                date_timings.clear()
                doy_contexts.clear()
                receiver_files_lookup.clear()
                expected_counts.clear()
                gc.collect()

    @property
    def pool_workers(self) -> int:
        """The number of workers of the run's pool (:meth:`worker_pool`)."""
        return self._workers or self.n_max_workers or os.cpu_count() or 4

    def worker_pool(self) -> Executor:
        """The run's worker pool: loky's reusable executor, sized for the run.

        The GNSS phase and a run's VOD phase share it; asking loky for an
        executor with other settings would restart its workers. loky keeps
        one executor per thread, and a run asks from several threads (the
        main thread, the one reading the units, those preparing the days),
        so the run keeps the first one and hands it to every thread: one
        pool, the workers the memory budget planned (#433). A pool that
        broke or was shut down, or that a new memory plan resized, is
        replaced; a replaced pool that still runs lets its workers go.
        """
        with _POOL_LOCK:
            old = self._pool
            if (
                old is not None
                and not old._flags.broken  # loky's state of the pool
                and not old._flags.shutdown
                and old._max_workers == self.pool_workers
            ):
                return old
            self._pool = pool = self._new_pool()
            # loky resizes the pool of the asking thread in place.
            if old is not None and old is not pool and not old._flags.shutdown:
                old.shutdown(wait=False)
            return pool

    def _new_pool(self) -> _LokyPool:
        resources = self._config.processing.params.resolve_resources()
        return _loky_reusable(
            max_workers=self.pool_workers,
            # loky's own default idle timeout is 10s -- Phase 1 date-prep
            # (position computation, aux data) routinely takes 90-165s+,
            # so every worker idles out and gets respawned at every batch
            # boundary with the default. 900s comfortably outlasts a
            # single batch's prep gap while still letting the pool wind
            # down between separate cron invocations.
            timeout=900,
            initializer=_worker_init_with_run_id,
            initargs=(
                resources["nice_priority"],
                resources["cpu_affinity"],
                get_run_id(),
                active_log_dir(),
                get_workload(),
                get_machine_name(),
            ),
        )

    def _check_content_settings_before_run(self) -> None:
        """Refuse the run before any file is read if its settings don't fit the store.

        Compares the run's content settings (ADR 0019), preprocessing
        included, with those of the GNSS store, key by key. The same
        comparison runs at the tip before each commit; this one stops a run
        before it spends time on data that would be refused. A store
        without content settings is refused too, naming the migrate
        command.

        Raises
        ------
        ContentSettingsError
            If a content setting differs, or the store has none.
        """
        path = self.site.gnss_store_path
        if not store_exists(path):
            return  # a first run: the run's settings become the store's
        repository = read_repository_metadata(path)
        if not repository:
            return  # predates repository metadata; the write names the migration
        check_content_settings(
            repository,
            self._config,
            store_path=path,
            migrate_command=f"canvodpy store migrate {self.site.site_name}",
        )

    def _check_new_store_settings(self) -> None:
        """Refuse a first run before processing if a new store's settings are missing.

        A store records its site description, publisher, license and naming
        authority when it is created (DataCite/STAC). A first run on a site
        whose GNSS store does not exist yet must not read every day and
        compute geometry only to fail at the write: this checks the settings
        up front, before any file is read. An existing store is never checked:
        its metadata is already written.

        Raises
        ------
        ValueError
            If the new store is missing one of the settings, naming them all.
        """
        if store_exists(self.site.gnss_store_path):
            return  # not a first run: the store's metadata is already written
        missing = missing_store_settings(
            self.site.site_name, self.site._site_config, self._config
        )
        if not missing:
            return
        raise ValueError(
            missing_store_settings_message(missing, store_label="GNSS store")
        )

    def _fail_receiver_days(
        self, date_key: str, receivers: Sequence[str], error: BaseException
    ) -> None:
        """Record *receivers* of *date_key* as failed, with the error."""
        for receiver_name in receivers:
            self._logger.error(
                "receiver_day_not_written",
                date=date_key,
                receiver=receiver_name,
                error=f"{type(error).__name__}: {error}",
            )
            self._finish_receiver_day(receiver_name, date_key, "failed")

    def _fork_result(
        self, date_key: str, job: _ForkJob, fut: Future, batch_index: int
    ) -> ForkResult:
        """The result of a fork job; a failed job lists all its files as failed.

        A store refusal (:data:`~canvodpy.orchestrator.refusals.STORE_REFUSALS`)
        is raised: it stops the run.
        """
        try:
            return cast("ForkResult", fut.result())
        except STORE_REFUSALS:
            raise
        except Exception as exc:
            event = (
                "worker_pool_broken"
                if isinstance(exc, BrokenProcessPool)
                else "task_failed"
            )
            self._logger.exception(
                event,
                date=date_key,
                receiver=",".join(job.task.groups),
                batch_index=batch_index,
            )
            return ForkResult(
                task=job.task,
                fork=job.fork,
                failed=[
                    (group, Path(file_task[0]).name, repr(exc))
                    for file_task in job.task.file_tasks
                    for group in job.task.groups
                ],
            )

    def _units(
        self,
        filtered_dates: list[
            tuple[str, dict[str, tuple[ReceiverDay, str, ReceiverDay | None, str]]]
        ],
    ) -> list[
        list[tuple[str, dict[str, tuple[ReceiverDay, str, ReceiverDay | None, str]]]]
    ]:
        """The run's dates in units of :attr:`unit_days` days.

        If the GNSS store lacks a group of the first date, that date is a
        unit of its own: it is written in one session and creates the
        group, so the days after it can be written by forks (ADR 0016).
        """
        days = max(1, self.unit_days)
        first: list = []
        rest = filtered_dates
        if filtered_dates and days > 1:
            stored = (
                set(self.site.gnss_store.list_groups() or [])
                if store_exists(self.site.gnss_store_path)
                else set()
            )
            if not set(filtered_dates[0][1]) <= stored:
                first, rest = [filtered_dates[0]], filtered_dates[1:]
        units = [rest[start : start + days] for start in range(0, len(rest), days)]
        return [first, *units] if first else units

    def _unit_session(self) -> icechunk.Session | None:
        """A writable session of the GNSS store for a unit's forks, if it exists."""
        if not store_exists(self.site.gnss_store_path):
            return None
        store = self.site.gnss_store
        return writable_session(store.repo, "main", store.store_path)

    def _write_forked_unit(
        self,
        days: list[_UnitDay],
        submit_fork: Callable[[_ForkJob], Future],
        batch_index: int,
    ) -> dict[str, dict[str, GroupWriteResult]]:
        """Commit a unit's forked days once; after a lost conflict, write it again.

        Runs in the writer thread. A conflict means another run committed
        first: after :func:`~canvod.store_metadata.io.wait_after_conflict`
        the unit's days are planned again on one session at the new tip
        (whose log book now holds that run's files), their fork jobs run
        again in the pool, and the unit is committed; up to
        :data:`~canvod.store_metadata.io.CONFLICT_TRIES` tries in all
        (#339, ADR 0021). A transient store error (a dropped connection, an
        object store's server error) is handled the same way after the
        waits of :func:`~canvodpy.orchestrator.store_retry.wait_after_store_error`,
        so one such error does not lose the unit's days. Each retry redoes
        the unit's fork jobs, so it costs about as much as the first try.
        If the commit landed but its reply was lost, the files are stored
        when the days are planned again: they are skipped, and the next
        commit adds a ``skipped`` row for each, as any run over stored
        files does.

        Returns
        -------
        dict[str, dict[str, GroupWriteResult]]
            Per day, per store group, what was written.

        Raises
        ------
        icechunk.ConflictError
            If the unit lost the conflict on every try.
        OSError, icechunk.IcechunkError
            If the store failed on every try.
        RuntimeError
            If a day could not be planned again.
        ClaimLostError
            In a distributed run, if another machine took the claim over.
        """
        date_keys = ",".join(d.planned.date_key for d in days)
        conflicts = store_errors = 0
        replan = False
        while True:
            try:
                if replan:
                    days = self._replan_unit(days, submit_fork, batch_index)
                if self._held_claim is not None:
                    # A distributed run commits only while it holds its
                    # claim (ADR 0029); ClaimLostError drops the unit. A
                    # dropped connection while checking is retried here,
                    # so it does not cost the unit's fork jobs.
                    call_with_store_retries(
                        self._held_claim.check,
                        logger=self._logger,
                        date=date_keys,
                        op="check_claim",
                    )
                return days[0].processor._commit_forked_unit(
                    [(d.processor, d.planned, d.results) for d in days]
                )
            except icechunk.ConflictError as exc:
                conflicts += 1
                if conflicts >= CONFLICT_TRIES:
                    log_lost_conflict(
                        self._logger, exc, date=date_keys, op="write_unit"
                    )
                    raise
                seconds = wait_after_conflict(conflicts)
                self._logger.warning(
                    "forked_unit_conflict_retrying",
                    date=date_keys,
                    retry=conflicts,
                    of=CONFLICT_TRIES - 1,
                    waited_seconds=round(seconds, 1),
                    error=str(exc),
                )
            except RETRYABLE_STORE_ERRORS as exc:
                store_errors += 1
                if not wait_after_store_error(
                    store_errors,
                    exc,
                    logger=self._logger,
                    date=date_keys,
                    op="write_unit",
                ):
                    raise
            replan = True

    def _replan_unit(
        self,
        days: list[_UnitDay],
        submit_fork: Callable[[_ForkJob], Future],
        batch_index: int,
    ) -> list[_UnitDay]:
        """Plan a unit's days again at the tip and run their fork jobs again.

        Raises
        ------
        RuntimeError
            If a day could not be planned again.
        """
        session = self._unit_session()
        replanned_days: list[_UnitDay] = []
        for day in days:
            with stage_timer("planning", date_key=day.planned.date_key):
                replanned = day.processor.plan_forked_day(
                    day.task_descriptors, session=session
                )
            if replanned is None:
                msg = (
                    f"Day {day.planned.date_key} could not be planned again "
                    "after a failed try: the store no longer has its day "
                    "blocks."
                )
                raise RuntimeError(msg)
            replanned_days.append(
                _UnitDay(day.processor, replanned, day.task_descriptors, [])
            )
        futures = [
            (day, job, submit_fork(job))
            for day in replanned_days
            for job in (_ForkJob(task, fork) for task, fork in day.planned.tasks)
        ]
        for day, job, fut in futures:
            day.results.append(
                self._fork_result(day.planned.date_key, job, fut, batch_index)
            )
        return replanned_days

    def _unit_outcome(
        self, write: Future | None
    ) -> dict[str, dict[str, GroupWriteResult]] | BaseException:
        """What the unit's commit wrote per day, or the store error it failed with.

        Other errors (a file over another stored file's epochs, data
        preprocessed differently) stop the run.
        """
        if write is None:
            return {}
        try:
            return cast("dict[str, dict[str, GroupWriteResult]]", write.result())
        except icechunk.ConflictError as exc:
            return exc  # logged as store_conflict_lost
        except STORE_ERROR_TYPES as exc:
            self._logger.exception("icechunk_write_failed")
            return exc

    def _read_back_day(
        self,
        receiver_name: str,
        date_key: str,
        time_range: tuple[datetime, datetime],
    ) -> xr.Dataset:
        """Read a written receiver-day back from the GNSS store, for VOD.

        Timed as the stage ``assembly``.
        """
        with stage_timer("assembly", receiver=receiver_name, date_key=date_key):
            return call_with_store_retries(
                partial(
                    self.site.read_receiver_data,
                    receiver_name=receiver_name,
                    time_range=time_range,
                ),
                logger=self._logger,
                date=date_key,
                receiver=receiver_name,
                op="read_back",
            )

    def _finish_forked_day(
        self,
        date_key: str,
        planned: ForkedDay,
        outcome: dict[str, GroupWriteResult] | BaseException | None,
        *,
        read_back: bool = True,
    ) -> dict[str, tuple[xr.Dataset | None, float]]:
        """Record a forked day's groups and, with ``read_back``, read them back.

        ``outcome`` is what the unit's commit wrote of the day, or the error
        the commit failed with. A group is failed when the commit failed,
        or when none of its files has a log-book row and some failed;
        otherwise written, or skipped when every file was already stored.

        Returns
        -------
        dict[str, tuple[xarray.Dataset | None, float]]
            Per group stored: its day's data (``None`` without
            ``read_back``) and the seconds of its write and read back.
        """
        groups = sorted({g for task, _ in planned.tasks for g in task.groups})
        if outcome is None or isinstance(outcome, BaseException):
            error = outcome or RuntimeError("The unit's commit did not run.")
            self._fail_receiver_days(date_key, groups, error)
            return {}

        time_range = (
            datetime.combine(planned.date, datetime.min.time()),
            datetime.combine(planned.date, datetime.max.time()),
        )
        done: dict[str, tuple[xr.Dataset | None, float]] = {}
        for receiver_name in groups:
            result = outcome[receiver_name]
            if not result.metadata_records:
                if result.failed_files:
                    self._logger.warning(
                        "receiver_all_tasks_failed",
                        date=date_key,
                        receiver=receiver_name,
                    )
                    self._finish_receiver_day(receiver_name, date_key, "failed")
                else:
                    self._finish_receiver_day(receiver_name, date_key, "skipped")
                continue
            bytes_added = result.total_nbytes
            day_result: DayResult = "written" if bytes_added else "skipped"
            self._warn_satellites_without_position(
                receiver_name,
                date_key,
                (row.get("dataset_attrs", {}) for row in result.metadata_records),
            )
            t_read = _time.monotonic()
            try:
                daily_ds = (
                    self._read_back_day(receiver_name, date_key, time_range)
                    if read_back
                    else None
                )
            except STORE_ERROR_TYPES:
                self._logger.exception(
                    "read_back_failed", date=date_key, receiver=receiver_name
                )
                self._finish_receiver_day(
                    receiver_name, date_key, "failed", bytes_added=bytes_added
                )
                continue
            read_seconds = _time.monotonic() - t_read
            self._logger.info(
                "group_write_complete",
                date=date_key,
                receiver=receiver_name,
                write_seconds=round(result.duration_seconds, 2),
                assembly_seconds=round(read_seconds, 2),
                assembly_source="store" if read_back else "none",
                total_seconds=round(result.duration_seconds + read_seconds, 2),
                forked=True,
            )
            self._finish_receiver_day(
                receiver_name, date_key, day_result, bytes_added=bytes_added
            )
            if self._on_group_written is not None:
                self._on_group_written(receiver_name)
            done[receiver_name] = (daily_ds, result.duration_seconds + read_seconds)
        return done

    #: Receiver-days of this run that ended "failed", as ``(receiver,
    #: YYYYDOY)``. A class default, so an orchestrator made without
    #: ``__init__`` (tests) has it too.
    _failed_receiver_days: tuple[tuple[str, str], ...] = ()
    # Receiver-days written and not yet passed to the derived-store
    # updaters; taken per unit by _update_derived_stores.
    _written_receiver_days: tuple[tuple[str, str], ...] = ()
    _failed_updates: tuple[UpdateFailure, ...] = ()
    # Receiver-days finish in the batch thread, the day-writer thread and
    # the thread preparing the next batch.
    _finish_lock = threading.Lock()

    @property
    def failed_receiver_days(self) -> tuple[tuple[str, str], ...]:
        """Receiver-days of this run that failed (#334).

        ``(receiver, YYYYDOY)`` pairs, in the order they failed: every file
        failed, the write failed, reading the written day back failed, or a
        forked day was not written (``receiver_all_tasks_failed``,
        ``icechunk_write_failed``, ``read_back_failed``,
        ``receiver_day_not_written``).
        """
        return self._failed_receiver_days

    @property
    def failed_updates(self) -> tuple[UpdateFailure, ...]:
        """Derived-store updaters that raised on this run's GNSS commits.

        In the order they failed; empty with no updater installed (ADR
        0028). The GNSS store holds the days either way.
        """
        return self._failed_updates

    def _update_derived_stores(self, date_keys: Sequence[str]) -> None:
        """Call the derived-store updaters with the unit's written days.

        ``date_keys`` are the unit's days; only receiver-days written by
        this run count. Nothing is called if the unit wrote nothing.
        """
        with self._finish_lock:
            keys = set(date_keys)
            written = [rd for rd in self._written_receiver_days if rd[1] in keys]
            self._written_receiver_days = tuple(
                rd for rd in self._written_receiver_days if rd[1] not in keys
            )
        if not written or not updaters_installed():
            return
        store = self.site.gnss_store
        commit = StoreCommit(
            site=self.site.site_name,
            store="gnss",
            store_path=store.store_path,
            snapshot_id=store.repo.lookup_branch("main"),
            days=tuple(sorted({_date_of(date_key) for _receiver, date_key in written})),
            groups=tuple(sorted({receiver for receiver, _date_key in written})),
        )
        failures = update_derived_stores(commit, log=self._logger)
        if failures:
            with self._finish_lock:
                self._failed_updates = (*self._failed_updates, *failures)

    def _finish_receiver_day(
        self,
        receiver: str,
        date_key: str,
        result: DayResult,
        *,
        bytes_added: int | None = None,
    ) -> None:
        """Record a finished receiver-day in the run history, if recorded."""
        with self._finish_lock:
            if result == "failed":
                self._failed_receiver_days = (
                    *self._failed_receiver_days,
                    (receiver, date_key),
                )
            elif result == "written":
                self._written_receiver_days = (
                    *self._written_receiver_days,
                    (receiver, date_key),
                )
            if self._run is not None:
                self._run.finish(receiver, date_key, result, bytes_added=bytes_added)

    def _size_to_memory(
        self,
        filtered_dates: list[
            tuple[str, dict[str, tuple[ReceiverDay, str, ReceiverDay | None, str]]]
        ],
    ) -> None:
        """Size the workers and the days per unit to the memory budget.

        See :mod:`canvodpy.orchestrator.memory_budget`. A reference receiver
        paired with several canopies is counted once per pairing: one task
        reads its file for all pairings. A VOD task holds one pair-day, a
        canopy and its reference, each counted once.

        Raises
        ------
        MemoryBudgetError
            If not even one worker fits with one day per unit.
        """
        preprocessing = self._config.processing.preprocessing
        aggregation = (
            None if preprocessing is None else preprocessing.temporal_aggregation
        )
        cadence_s = (
            pd.Timedelta(aggregation.freq).total_seconds()
            if aggregation is not None and aggregation.enabled
            else None
        )
        epoch_chunk = self._config.processing.icechunk.chunk_strategies.gnss_store.epoch
        pairs = [
            (cfg["canopy_receiver"], cfg["reference_receiver"])
            for cfg in (
                a.model_dump() if hasattr(a, "model_dump") else a
                for a in self.site.vod_analyses.values()
            )
        ]
        tasks: list[list[InputFile]] = []
        day_bytes = 0
        pair_day_bytes = 0
        for _date_key, groups in filtered_dates:
            pairings: dict[tuple[str, str], int] = defaultdict(int)
            days: dict[tuple[str, str], tuple[ReceiverDay, str]] = {}
            for day, _type, _position_day, fmt in groups.values():
                key = (day.receiver, fmt)
                pairings[key] += 1
                days[key] = (day, fmt)
            this_day = 0
            receiver_bytes: dict[str, int] = defaultdict(int)
            # discover_files reads the scans _find_files cached for this
            # run: no folder is listed again.
            for key, (day, fmt) in days.items():
                files = [
                    InputFile(
                        path=found.path,
                        size=_input_bytes([found.path]),
                        reader=fmt,
                        canonical_name=found.canonical_name,
                    )
                    for found in discover_files(day, fmt)
                ]
                receiver_bytes[day.receiver] += main_day_bytes(files)
                files = [replace(f, size=f.size * pairings[key]) for f in files]
                this_day += main_day_bytes(files)
                tasks.extend(
                    chunk_tasks(files, epoch_chunk=epoch_chunk, cadence_s=cadence_s)
                )
            day_bytes = max(day_bytes, this_day)
            pair_day_bytes = max(
                [pair_day_bytes]
                + [
                    receiver_bytes[canopy] + receiver_bytes[reference]
                    for canopy, reference in pairs
                ]
            )

        main_now = psutil.Process().memory_info().rss
        if self.max_memory_gb is not None:
            budget = int(self.max_memory_gb * GB)
            source = "processing.params.max_memory_gb"
        else:
            budget = psutil.virtual_memory().available + main_now
            source = "the memory available at the start"
        max_workers = self.n_max_workers or os.cpu_count() or 4
        plan = plan_memory(
            budget_bytes=budget,
            main_now_bytes=main_now,
            day_bytes=day_bytes,
            pair_day_bytes=pair_day_bytes,
            task=largest_task(tasks),
            tasks_per_day=len(tasks) / max(1, len(filtered_dates)),
            max_workers=max_workers,
            days_to_run=len(filtered_dates),
            budget_source=source,
        )
        limited = plan.workers < max_workers or plan.unit_limit == "memory"
        (self._logger.warning if limited else self._logger.info)(
            "memory_budget",
            budget_source=source,
            max_workers=max_workers,
            **plan.log_fields(),
        )
        self._workers = plan.workers
        self.unit_days = plan.unit_days
        if self._run is not None:
            self._run.set_workers(plan.workers)

    def process_by_date(
        self,
        keep_vars: list[str] | None = None,
        start_from: str | None = None,
        end_at: str | None = None,
    ) -> Generator[tuple[str, dict[str, xr.Dataset], dict[str, float]]]:
        """Process all receivers grouped by date; yield each day read back.

        Each unique receiver is processed once per day with its actual name
        as the Icechunk group name. Dates are processed in units of days
        (``_process_multi_day_batches``); each stored receiver-day is read
        back from the store for the caller. A run, which needs no data back,
        uses :meth:`store_by_unit`.

        Parameters
        ----------
        keep_vars : list[str], optional
            Variables to keep in datasets
        start_from : str, optional
            YYYYDOY string to start from
        end_at : str, optional
            YYYYDOY string to end at

        Yields
        ------
        tuple[str, dict[str, xr.Dataset], dict[str, float]]
            Date string, dict of {receiver_name: dataset}, and timings

        """
        for unit in self._units_stored(keep_vars, start_from, end_at, read_back=True):
            for date_key, datasets, timings in unit:
                yield date_key, cast("dict[str, xr.Dataset]", datasets), timings

    def store_by_unit(
        self,
        start_from: str | None = None,
        end_at: str | None = None,
    ) -> Generator[dict[str, tuple[str, ...]]]:
        """Store the days in units of days and read nothing back (ADR 0021).

        The GNSS phase of a run: as :meth:`process_by_date`, but no
        receiver-day is read back. The VOD phase reads the days it needs
        from the store.

        Parameters
        ----------
        start_from, end_at
            As :meth:`process_by_date`.

        Yields
        ------
        dict[str, tuple[str, ...]]
            Per unit once it is committed: each stored day (YYYYDOY) with
            the groups that stored it, in date order. A day of which no
            group was stored is left out.
        """
        for unit in self._units_stored(None, start_from, end_at, read_back=False):
            yield {date_key: tuple(sorted(datasets)) for date_key, datasets, _ in unit}

    def store_distributed(
        self,
        start_from: str | None,
        end_at: str | None,
        *,
        claims: Claims,
        heartbeat_interval: timedelta,
        vod: VodWork | None = None,
    ) -> Generator[dict[str, tuple[str, ...]] | VodUnitDone]:
        """Store the days as one machine of a distributed run (ADR 0029).

        Finds the files of the range once, then repeats: asks the work
        order (:func:`~canvodpy.orchestrator.distributed.next_work`) for the
        next group and unit of its open days, claims it, stores it while a
        heartbeat keeps the claim alive, and releases it. GNSS groups come
        first; with ``vod``, then the VOD analyses whose receivers are
        stored for their open days. While every open group is held by
        another machine, or VOD days wait for their inputs, it waits a
        heartbeat interval and asks again. It ends when no day of the range
        is open, except the days that failed on this machine, which it
        doesn't claim again (they are listed in ``failed_receiver_days``;
        a failed VOD unit is yielded with its error). With ``vod``, every
        pass of the loop, also while it waits, reads the log books of both
        stores to plan the open VOD days.

        Parameters
        ----------
        start_from, end_at
            As :meth:`store_by_unit`.
        claims
            This machine's claims on the GNSS store.
        heartbeat_interval
            How often a heartbeat is sent, and how long the run waits
            before it asks again.
        vod
            The VOD analyses' claims and steps; ``None`` when the run
            computes no VOD.

        Yields
        ------
        dict[str, tuple[str, ...]] or VodUnitDone
            As :meth:`store_by_unit`, per stored unit of a claimed GNSS
            group; a :class:`VodUnitDone` per unit of a claimed analysis.
        """
        refuse_read_only(self.site.gnss_store_path)
        self._check_new_store_settings()
        self._check_content_settings_before_run()

        grouped = self._group_by_date_and_receiver(start_from, end_at)
        filtered_dates = self._filter_dates(grouped, start_from, end_at)
        self._warn_days_without_vod(start_from, end_at)
        self._warn_incomplete_days(filtered_dates)
        self._warn_custom_sids()
        if not filtered_dates:
            self._logger.warning(
                "no_dates_in_range", start_from=start_from, end_at=end_at
            )
            return
        self._size_to_memory(filtered_dates)

        by_group: dict[str, dict[str, tuple]] = defaultdict(dict)
        for date_key, groups in filtered_dates:
            for group, day in groups.items():
                by_group[group][date_key] = day
        tried: dict[str, set[str]] = defaultdict(set)
        vod_days = sorted(date_key for date_key, _ in filtered_dates)
        vod_tried: dict[str, set[str]] = defaultdict(set)

        while True:
            live = claims.live()
            gnss_open = self._open_days(by_group, tried)
            work = next_work(gnss_open, live, self.unit_days)
            vod_live = []
            if vod is not None and not isinstance(work, ClaimUnit):
                # The VOD log books are read only once no GNSS group is free.
                vod_live = vod.claims.live()
                work = next_work(
                    gnss_open,
                    live,
                    self.unit_days,
                    vod=self._vod_open(vod, vod_days, vod_tried),
                    vod_claims=vod_live,
                )
            if work is DONE:
                self._logger.info("distributed_run_done")
                return
            if work is WAIT:
                held = [
                    (c.group, str(c.first_day), str(c.last_day), c.machine_name)
                    for c in [*live, *vod_live]
                ]
                self._logger.info(
                    "claim_waiting",
                    held=held,
                    seconds=heartbeat_interval.total_seconds(),
                )
                _time.sleep(heartbeat_interval.total_seconds())
                continue
            assert isinstance(work, ClaimUnit)
            if work.store == "vod":
                assert vod is not None
                yield from self._vod_claimed(work, vod, heartbeat_interval, vod_tried)
                continue
            yield from self._store_claimed(
                work, by_group[work.group], claims, heartbeat_interval, tried
            )

    @staticmethod
    def _vod_open(
        vod: VodWork, days: list[str], tried: dict[str, set[str]]
    ) -> dict[str, VodOpen]:
        """Per analysis, its open days, without the days tried by this run."""
        return {
            analysis: replace(
                open_,
                ready=tuple(d for d in open_.ready if d not in tried[analysis]),
            )
            for analysis, open_ in vod.open_days(days).items()
        }

    def _vod_claimed(
        self,
        work: ClaimUnit,
        vod: VodWork,
        heartbeat_interval: timedelta,
        tried: dict[str, set[str]],
    ) -> Generator[VodUnitDone]:
        """Claim an analysis's unit of days, compute its VOD, release the claim.

        Before each commit of the unit, the claim is checked: when another
        machine took it over, the unit is dropped before that commit, and
        the days go back to the work order (ADR 0029).
        """
        span = (_date_of(work.days[0]), _date_of(work.days[-1]))
        log = self._logger.bind(
            analysis=work.group, first_day=work.days[0], last_day=work.days[-1]
        )
        held = vod.claims.claim(work.group, span)
        if held is None:
            log.info("claim_missed")
            return
        log.info("claimed", days=list(work.days))
        tried[work.group].update(work.days)
        # Unlike a GNSS unit, a VOD unit has no stop hook: a claim the
        # heartbeat finds lost stops the unit at its next commit, where
        # check_claim raises. Until then the computation runs on.
        heartbeat = Heartbeat(held, heartbeat_interval, on_lost=lambda: None)

        def check_claim() -> None:
            # A dropped connection while checking is retried, so it does
            # not cost the unit.
            call_with_store_retries(
                held.check, logger=log, date=list(work.days), op="check_claim"
            )

        done = VodUnitDone(work.group, work.days)
        lost = False
        try:
            with heartbeat:
                try:
                    done = replace(
                        done, report=vod.compute(work.group, work.days, check_claim)
                    )
                except ClaimLostError:
                    lost = True
                except STORE_REFUSALS:
                    raise  # stops the run; the claim is released below
                except Exception as exc:
                    # The days keep their GNSS data; the run doesn't claim
                    # them again, and 'canvodpy vod-reconcile' finds them.
                    log.exception("vod_failed")
                    done = replace(done, error=exc)
        except BaseException:
            # Ctrl+C or the caller stopping early: the analysis is free for
            # other machines at once.
            if not heartbeat.lost.is_set():
                _release(held, log)
            raise
        if lost:
            # The unit's VOD data are not committed (empty day blocks may be);
            # the days go back to the work order, and the machine that took
            # them over computes them.
            tried[work.group].difference_update(work.days)
            log.warning("claim_dropped")
            return
        # Lost only after the last commit (or after a failure): the unit is
        # reported as it ended, and a failed unit's days are not claimed
        # again by this machine. A lost claim is not released.
        if not heartbeat.lost.is_set():
            _release(held, log)
        yield done

    def _open_days(
        self,
        by_group: dict[str, dict[str, tuple]],
        tried: dict[str, set[str]],
    ) -> dict[str, list[str]]:
        """Per group, the days not stored yet and not tried by this run."""
        dates = [
            (date_key, {group: day})
            for group, days in by_group.items()
            for date_key, day in days.items()
            if date_key not in tried[group]
        ]
        _, rest, _ = self._split_stored_dates(dates)
        open_days: dict[str, list[str]] = {group: [] for group in by_group}
        for date_key, groups in rest:
            for group in groups:
                open_days[group].append(date_key)
        return open_days

    def _store_claimed(
        self,
        work: ClaimUnit,
        days: dict[str, tuple],
        claims: Claims,
        heartbeat_interval: timedelta,
        tried: dict[str, set[str]],
    ) -> Generator[dict[str, tuple[str, ...]]]:
        """Claim a group's unit of days, store it, and release the claim.

        Before each data commit of the unit, the claim is checked: when
        another machine took it over, the unit is dropped before that
        commit, so it writes nothing more and fails no day, and the run
        asks the work order again. A commit the check let through just
        before a takeover is still correct (ADR 0029, ADR 0026): stored
        files are skipped, other days are kept.
        """
        span = (_date_of(work.days[0]), _date_of(work.days[-1]))
        log = self._logger.bind(
            group=work.group, first_day=work.days[0], last_day=work.days[-1]
        )
        held = claims.claim(work.group, span)
        if held is None:
            log.info("claim_missed")
            return
        log.info("claimed", days=list(work.days))
        tried[work.group].update(work.days)
        # A lost claim the heartbeat notices stops the unit at once: no
        # file result is taken any more.
        stop = threading.Event()
        heartbeat = Heartbeat(held, heartbeat_interval, on_lost=stop.set)
        lost = False
        self._held_claim = held
        try:
            with heartbeat:
                # Another machine may have stored days since the work
                # order looked.
                stored, rest, holders = self._split_stored_dates(
                    [(date_key, {work.group: days[date_key]}) for date_key in work.days]
                )
                if self._run is not None:
                    self._run.plan((work.group, date_key) for date_key in work.days)
                if stored:
                    call_with_store_retries(
                        held.check,
                        logger=self._logger,
                        date=[d for d, _ in stored],
                        op="check_claim",
                    )
                    self._commit_skipped_files([d for d, _ in stored], holders)
                    for date_key, _ in stored:
                        self._finish_receiver_day(work.group, date_key, "skipped")
                    yield {date_key: (work.group,) for date_key, _ in stored}
                if rest:
                    for unit in self._process_multi_day_batches(
                        rest, None, stop, read_back=False
                    ):
                        yield {
                            date_key: tuple(sorted(datasets))
                            for date_key, datasets, _ in unit
                        }
        except ClaimLostError:
            lost = True
        except BaseException:
            # An error, Ctrl+C, or the caller stopping early: the group is
            # free for other machines at once.
            if not heartbeat.lost.is_set():
                _release(held, log)
            raise
        finally:
            self._held_claim = None
        if lost or heartbeat.lost.is_set():
            # The days go back to the work order: the machine that took
            # them over stores them, or this one claims them again later.
            tried[work.group].difference_update(work.days)
            log.warning("claim_dropped")
            return
        _release(held, log)

    def _units_stored(
        self,
        keep_vars: list[str] | None,
        start_from: str | None,
        end_at: str | None,
        *,
        read_back: bool,
    ) -> Generator[list[tuple[str, dict[str, xr.Dataset | None], dict[str, float]]]]:
        """Find, plan and store the dates; yield each unit once it is written."""
        if self.dry_run:
            self._logger.info(
                "dry_run_mode", message="Simulating processing without execution"
            )
            self.print_preview(start_from, end_at)
            return

        # A first run whose new store is missing settings is refused before
        # any file is read; the write would refuse every day at the end. So
        # is a run on a read-only store (#701), and one whose settings
        # don't fit the store's content settings.
        refuse_read_only(self.site.gnss_store_path)
        self._check_new_store_settings()
        self._check_content_settings_before_run()

        grouped = self._group_by_date_and_receiver(start_from, end_at)
        filtered_dates = self._filter_dates(grouped, start_from, end_at)
        self._warn_days_without_vod(start_from, end_at)
        self._warn_incomplete_days(filtered_dates)
        self._warn_custom_sids()

        if not filtered_dates:
            self._logger.warning(
                "no_dates_in_range", start_from=start_from, end_at=end_at
            )
            return

        if self._run is not None:
            self._run.plan(
                (group, date_key)
                for date_key, groups in filtered_dates
                for group in groups
            )

        # A run without read-back passes stored days on without reading
        # them; with read-back the caller needs their data.
        if not read_back:
            stored_dates, filtered_dates, holders = self._split_stored_dates(
                filtered_dates
            )
            self._commit_skipped_files([d for d, _ in stored_dates], holders)
            for date_key, groups in stored_dates:
                for group in groups:
                    self._finish_receiver_day(group, date_key, "skipped")
            days = max(1, self.unit_days)
            for start in range(0, len(stored_dates), days):
                yield [
                    (date_key, dict.fromkeys(groups), {})
                    for date_key, groups in stored_dates[start : start + days]
                ]
            if not filtered_dates:
                return

        self._size_to_memory(filtered_dates)

        self._logger.info(
            "process_by_date_started",
            total_dates=len(filtered_dates),
            date_range_start=filtered_dates[0][0],
            date_range_end=filtered_dates[-1][0],
            unit_days=self.unit_days,
            n_max_workers=self.n_max_workers,
        )

        overall_start = _time.monotonic()

        # The units run in a thread of their own, one unit ahead of the
        # caller: while the caller works on a unit (VOD, or the days read
        # back), the next unit is read and written. Two units' data are in
        # memory at most.
        yield from _run_ahead(
            partial(
                self._process_multi_day_batches,
                filtered_dates,
                keep_vars,
                read_back=read_back,
            ),
            ahead=1,
            name="canvodpy-batches",
        )

        overall_elapsed = _time.monotonic() - overall_start
        self._logger.info(
            "process_by_date_complete",
            total_dates=len(filtered_dates),
            total_seconds=round(overall_elapsed, 2),
        )


@removed(
    "SingleReceiverProcessor was deprecated in v0.4.0 and removed in "
    "v2.0.0. Use canvodpy.Site(<site>).pipeline().process_date(<YYYYDOY>)"
    " instead."
)
class SingleReceiverProcessor:
    """Removed in v2.0.0; raises ``RemovedError``."""


if __name__ == "__main__":
    from canvod.config import load_config
    from canvod.store import GnssResearchSite

    cfg = load_config()
    proc = cfg.processing.params
    site = GnssResearchSite(site_name="ExampleSite")

    # All params from config — no hardcoded defaults
    keep_vars = proc.keep_gnss_observables
    resources = proc.resolve_resources()
    with PipelineOrchestrator(
        site=site,
        dry_run=False,
        n_max_workers=resources["n_workers"],
        config=cfg,
    ) as orchestrator:
        for date_key, datasets, _timings in orchestrator.process_by_date(
            keep_vars=keep_vars
        ):
            print(f"\nProcessed date: {date_key}")
            for receiver_name, ds in datasets.items():
                print(f"  {receiver_name}: {dict(ds.sizes)}")
