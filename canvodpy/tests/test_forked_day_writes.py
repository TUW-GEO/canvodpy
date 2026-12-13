"""Forked writes of day blocks (ADR 0016): workers write, one thread commits.

A day of a store made of day blocks is planned as tasks that own whole
epoch chunks (``RinexDataProcessor.plan_forked_day``); each task writes its
files into its own fork (``write_files_into_fork``); the writer thread
merges the forks and commits the day once (``_commit_forked_day``). Here
the tasks run in this process: the fork and the result cross a pickle
round trip, as they cross the process boundary of the worker pool.
"""

from __future__ import annotations

import hashlib
import multiprocessing
import pickle
import threading
import time
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from typing import Self

import icechunk
import numpy as np
import pytest
import structlog
import xarray as xr
from canvodpy.orchestrator import forked_writes, store_retry
from canvodpy.orchestrator import pipeline as pipeline_module
from canvodpy.orchestrator import processor as processor_module
from canvodpy.orchestrator.forked_writes import ForkResult, write_files_into_fork
from canvodpy.orchestrator.pipeline import PipelineOrchestrator, _ForkJob, _UnitDay
from canvodpy.orchestrator.resources import MemoryMonitor
from test_cross_group_batch_write import (
    _SIDS,
    store,  # noqa: F401 (fixture)
)
from test_day_block_write import _config, _DayBlockProcessor, _inputs

from canvod.config.models import PreprocessingConfig, TemporalAggregationConfig
from canvod.ops import preprocess_files
from canvod.store import MyIcechunkStore
from canvod.store.day_blocks import ChunkOwnershipError
from canvod.store.store import StoredOverlapError
from canvod.store_metadata.io import read_metadata
from canvod.utils.tools import YYYYDOY

pytestmark = pytest.mark.slow

_DATE_KEY = "2025087"
_NEXT_DATE_KEY = "2025088"
_GROUP = "canopy_01"
# 15-minute files at 30 s: 30 epochs each, so the store's 180-epoch chunks
# hold six files each and a day of 96 files fills 16 chunks.
_FILES_PER_DAY = 96
_EPOCHS_PER_FILE = 30


def _name(index: int, date_key: str = _DATE_KEY) -> str:
    minutes = index * 15
    return f"FANR35INK_R_{date_key}{minutes // 60:02d}{minutes % 60:02d}_15M_30S_AA.rnx"


def _dataset(index: int, offset: float = 0.0, date_key: str = _DATE_KEY) -> xr.Dataset:
    """File ``index`` of the day: 30 epochs at 30 s, values from its index."""
    day = np.datetime64(YYYYDOY.from_str(date_key).date, "s")
    start = day + np.timedelta64(index * 15 * 60, "s")
    epochs = start + np.arange(_EPOCHS_PER_FILE) * np.timedelta64(30, "s")
    values = np.full((_EPOCHS_PER_FILE, len(_SIDS)), 30.0 + index + offset, np.float32)
    file_hash = hashlib.sha256(f"{date_key}/{index}/{offset}".encode()).hexdigest()[:16]
    return xr.Dataset(
        {"S1C": xr.DataArray(values, dims=["epoch", "sid"])},
        coords={"epoch": ("epoch", epochs, {"time_system": "GPS"}), "sid": _SIDS},
        attrs={
            "File Hash": file_hash,
            "Source Format": "rinex3",
            "canonical_name": _name(index, date_key),
            "physical_path": _name(index, date_key),
        },
    )


class _Processor(_DayBlockProcessor):
    """One day's processor of a run, without reading files."""

    @classmethod
    def for_day(
        cls,
        gnss_store: MyIcechunkStore,
        strategy: str = "skip",
        date_key: str = _DATE_KEY,
    ) -> Self:
        config = _config()
        # The real section: tasks carry it to the workers, pickled.
        config.processing.preprocessing = PreprocessingConfig()
        return cls.build(
            gnss_store,
            strategy=strategy,
            config=config,
            matched_data_dirs=SimpleNamespace(yyyydoy=YYYYDOY.from_str(date_key)),
        )

    def _canonical_name(self, fname: Path) -> str:
        return fname.name


def _descriptors(indices, date_key: str = _DATE_KEY) -> list[tuple]:
    """The day's task descriptors as ``prepare_batch_tasks`` gives them."""
    return [
        (Path(_name(i, date_key)), None, None, None, _GROUP, False) for i in indices
    ]


@pytest.fixture
def files(monkeypatch) -> dict[str, xr.Dataset]:
    """The file a task reads, by name; tests change it to change the data."""
    by_name = {
        _name(i, date_key): _dataset(i, date_key=date_key)
        for date_key in (_DATE_KEY, _NEXT_DATE_KEY)
        for i in range(_FILES_PER_DAY)
    }

    def read(file_task, groups):
        fname = Path(file_task[0])
        return fname, {groups[0]: by_name[fname.name]}, {}

    monkeypatch.setattr(forked_writes, "_read", read)
    return by_name


@pytest.fixture
def seeded(store: MyIcechunkStore, files) -> MyIcechunkStore:  # noqa: F811
    """The store with the day's first file written, so the day has its block."""
    _Processor.for_day(store)._write_day_blocks(
        _inputs(_GROUP, [(Path(_name(0)), files[_name(0)])])
    )
    return store


def _day(files: dict[str, xr.Dataset], date_key: str = _DATE_KEY) -> xr.Dataset:
    """The files of one day, joined."""
    names = [_name(i, date_key) for i in range(_FILES_PER_DAY)]
    return xr.concat([files[name] for name in names], dim="epoch")


def _run_task(job: _ForkJob) -> ForkResult:
    """Run a fork job as the worker pool does, across a pickle round trip."""
    fork, task = pickle.loads(pickle.dumps((job.fork, job.task)))
    return pickle.loads(pickle.dumps(write_files_into_fork(fork, task)))


def _submit(job: _ForkJob) -> Future:
    future: Future = Future()
    future.set_result(_run_task(job))
    return future


def _write_day(proc: _Processor) -> dict:
    planned = proc.plan_forked_day(_descriptors(range(_FILES_PER_DAY)))
    assert planned is not None
    results = [_run_task(_ForkJob(task, fork)) for task, fork in planned.tasks]
    return proc._commit_forked_day(planned, results)


def _commits(gnss_store: MyIcechunkStore) -> int:
    return len(list(gnss_store.repo.ancestry(branch="main")))


def _log_book(gnss_store: MyIcechunkStore):
    with gnss_store.readonly_session("main") as session:
        return gnss_store.load_metadata(session.store, _GROUP)


def test_files_sharing_a_chunk_go_to_one_task(seeded) -> None:
    planned = _Processor.for_day(seeded).plan_forked_day(
        _descriptors(range(_FILES_PER_DAY))
    )

    assert planned is not None
    assert len(planned.tasks) == 16
    owned = [task.chunks[_GROUP] for task, _ in planned.tasks]
    assert all(len(task.file_tasks) == 6 for task, _ in planned.tasks)
    assert all(len(chunks) == 1 for chunks in owned)
    assert len(frozenset.union(*owned)) == 16


def test_a_forked_day_keeps_every_epoch_in_one_commit(seeded, files) -> None:
    # Without the grouping, the forks of a chunk's six files replace each
    # other's chunk when merged and five sixths of the day are lost.
    n_commits = _commits(seeded)

    out = _write_day(_Processor.for_day(seeded))

    assert _commits(seeded) == n_commits + 1
    assert out[_GROUP].actions["written"] == _FILES_PER_DAY - 1
    assert out[_GROUP].actions["skipped"] == 1
    stored = seeded.read_group(_GROUP, drop_empty=True)
    expected = _day(files)
    assert stored.sizes["epoch"] == _FILES_PER_DAY * _EPOCHS_PER_FILE
    np.testing.assert_array_equal(stored.epoch.values, expected.epoch.values)
    np.testing.assert_array_equal(stored["S1C"].values, expected["S1C"].values)
    log = _log_book(seeded)
    # The seed's row, then a row for every file of the day, skipped ones too.
    assert log.height == 1 + _FILES_PER_DAY
    assert log["epochs"].to_list()[1:] == [-1] + [_EPOCHS_PER_FILE] * 95
    summary = read_metadata(seeded.store_path).summaries
    assert summary.total_epochs == stored.sizes["epoch"]


def test_the_group_holds_no_file_hash_the_log_book_holds_each(seeded, files) -> None:
    # File Hash describes one file: on the group it named the first file only.
    _write_day(_Processor.for_day(seeded))

    assert "File Hash" not in seeded.read_group(_GROUP).attrs
    day = {files[_name(i)].attrs["File Hash"] for i in range(_FILES_PER_DAY)}
    assert set(_log_book(seeded)["rinex_hash"].to_list()) == day


def test_an_overwrite_rerun_gives_the_same_data_in_one_commit(seeded, files) -> None:
    _write_day(_Processor.for_day(seeded))
    before = seeded.read_group(_GROUP, drop_empty=True)
    n_commits = _commits(seeded)

    out = _write_day(_Processor.for_day(seeded, strategy="overwrite"))

    assert _commits(seeded) == n_commits + 1
    assert out[_GROUP].actions["overwritten"] == _FILES_PER_DAY
    after = seeded.read_group(_GROUP, drop_empty=True)
    xr.testing.assert_identical(after, before)
    summary = read_metadata(seeded.store_path).summaries
    assert summary.total_epochs == after.sizes["epoch"]


def test_a_changed_file_with_fewer_epochs_leaves_nothing_of_before(
    seeded, files
) -> None:
    _write_day(_Processor.for_day(seeded))
    # File 5 again, changed (a new hash) and with fewer epochs at its start
    # and end.
    name = _name(5)
    files[name] = _dataset(5, offset=100.0).isel(epoch=slice(3, 25))

    _write_day(_Processor.for_day(seeded, strategy="overwrite"))

    stored = seeded.read_group(_GROUP, drop_empty=True)
    np.testing.assert_array_equal(stored.epoch.values, _day(files).epoch.values)
    np.testing.assert_array_equal(stored["S1C"].values, _day(files)["S1C"].values)
    summary = read_metadata(seeded.store_path).summaries
    assert summary.total_epochs == stored.sizes["epoch"]


def test_a_first_write_leaves_the_rest_of_its_period_alone(seeded, files) -> None:
    # A receiver restart: file 5 ends at 01:25 and the file after the
    # restart, named for 01:25, was stored first. Writing file 5 for the
    # first time must not empty its named period's last five minutes.
    restart = _dataset(5).isel(epoch=slice(20, None))
    restart_name = _name(5).replace("0115_15M", "0125_15M")
    restart.attrs |= {"canonical_name": restart_name, "physical_path": restart_name}
    restart.attrs["File Hash"] = "restart"
    _Processor.for_day(seeded)._write_day_blocks(
        _inputs(_GROUP, [(Path(restart_name), restart)])
    )
    files[_name(5)] = _dataset(5).isel(epoch=slice(0, 20))

    _write_day(_Processor.for_day(seeded))

    stored = seeded.read_group(_GROUP, drop_empty=True)
    expected = xr.concat([_day(files), restart], dim="epoch").sortby("epoch")
    np.testing.assert_array_equal(stored.epoch.values, expected.epoch.values)
    np.testing.assert_array_equal(stored["S1C"].values, expected["S1C"].values)


def test_a_rerun_with_skip_writes_no_data(seeded) -> None:
    _write_day(_Processor.for_day(seeded))
    before = seeded.read_group(_GROUP, drop_empty=True)

    out = _write_day(_Processor.for_day(seeded))

    assert out[_GROUP].actions["skipped"] == _FILES_PER_DAY
    assert out[_GROUP].total_nbytes == 0
    xr.testing.assert_identical(seeded.read_group(_GROUP, drop_empty=True), before)


def test_two_days_planned_together_both_commit(seeded, files) -> None:
    # A batch grows its days' blocks, then plans all its days before the
    # writer commits the first one.
    next_day = np.datetime64(YYYYDOY.from_str(_NEXT_DATE_KEY).date, "D")
    seeded.grow_day_blocks({_GROUP: {next_day: 30.0}}, message="grow")
    days = []
    for date_key in (_DATE_KEY, _NEXT_DATE_KEY):
        proc = _Processor.for_day(seeded, date_key=date_key)
        planned = proc.plan_forked_day(_descriptors(range(_FILES_PER_DAY), date_key))
        assert planned is not None
        days.append((proc, planned))
    for proc, planned in days:
        results = [_run_task(_ForkJob(task, fork)) for task, fork in planned.tasks]
        proc._commit_forked_day(planned, results)

    stored = seeded.read_group(_GROUP, drop_empty=True)
    expected = xr.concat([_day(files), _day(files, _NEXT_DATE_KEY)], dim="epoch")
    np.testing.assert_array_equal(stored.epoch.values, expected.epoch.values)
    np.testing.assert_array_equal(stored["S1C"].values, expected["S1C"].values)
    summary = read_metadata(seeded.store_path).summaries
    assert summary.total_epochs == stored.sizes["epoch"]


def test_a_changed_file_over_a_stored_file_stops_the_day(seeded, files) -> None:
    # The day's first file came again with other content (another hash).
    files[_name(0)] = _dataset(0, offset=100.0)
    n_commits = _commits(seeded)

    with pytest.raises(StoredOverlapError, match=_name(0)):
        _write_day(_Processor.for_day(seeded))

    assert _commits(seeded) == n_commits
    assert _log_book(seeded).height == 1


def test_overwrite_replaces_another_stored_file_and_says_so(seeded, files) -> None:
    files[_name(0)] = _dataset(0, offset=100.0)

    out = _write_day(_Processor.for_day(seeded, strategy="overwrite"))

    assert out[_GROUP].actions["overwritten"] == 1
    assert out[_GROUP].actions["written"] == _FILES_PER_DAY - 1
    log = _log_book(seeded)
    assert log.filter(log["rinex_hash"] == files[_name(0)].attrs["File Hash"])[
        "action"
    ].to_list() == ["overwritten"]
    stored = seeded.read_group(_GROUP, drop_empty=True)
    np.testing.assert_array_equal(stored["S1C"].values, _day(files)["S1C"].values)


def test_a_forked_day_of_two_receivers_records_its_writing_once(
    seeded, files, monkeypatch
) -> None:
    # Both receivers' files go into one commit; its time is one "writing"
    # record, not one per receiver, so the run's stages add up (#423).
    other = "reference_01"

    def other_name(index: int) -> str:
        return _name(index).replace("FANR35", "FANR36")

    for index in range(_FILES_PER_DAY):
        files[other_name(index)] = _dataset(index, offset=0.5).assign_attrs(
            canonical_name=other_name(index), physical_path=other_name(index)
        )
    _Processor.for_day(seeded)._write_day_blocks(
        _inputs(other, [(Path(other_name(0)), files[other_name(0)])])
    )
    proc = _Processor.for_day(seeded)
    planned = proc.plan_forked_day(
        _descriptors(range(1, _FILES_PER_DAY))
        + [
            (Path(other_name(i)), None, None, None, other, False)
            for i in range(1, _FILES_PER_DAY)
        ]
    )
    assert planned is not None
    results = [_run_task(_ForkJob(task, fork)) for task, fork in planned.tasks]

    # The calls, not the log: structlog may hold a logger cached by an
    # earlier test, which capture_logs does not reach.
    stages: list[dict] = []
    monkeypatch.setattr(
        processor_module,
        "record_stage_timing",
        lambda stage, seconds, **context: stages.append({"stage": stage, **context}),
    )
    out = proc._commit_forked_day(planned, results)

    assert set(out) == {_GROUP, other}
    writing = [s for s in stages if s["stage"] == "writing"]
    assert len(writing) == 1
    assert writing[0]["receivers"] == f"{_GROUP},{other}"


def _write_unit(pipe, proc, planned, results, submit) -> dict:
    """Commit one day as a unit of its own, as the writer thread does."""
    day = _UnitDay(proc, planned, _descriptors(range(_FILES_PER_DAY)), results)
    return pipe._write_forked_unit([day], submit, 1)[planned.date_key]


def _orchestrator(gnss_store: MyIcechunkStore) -> PipelineOrchestrator:
    pipe = PipelineOrchestrator.__new__(PipelineOrchestrator)
    pipe.site = SimpleNamespace(
        gnss_store=gnss_store, gnss_store_path=gnss_store.store_path
    )
    pipe._logger = structlog.get_logger(__name__)
    pipe._on_group_written = None
    pipe._run = _Recorder()
    pipe._workers = None
    return pipe


class _Recorder:
    """The run history's receiver-day results."""

    def __init__(self) -> None:
        self.days: list[tuple[str, str, str]] = []

    def finish(self, receiver, day, result, *, bytes_added=None) -> None:
        self.days.append((receiver, day, result))


def test_a_day_that_lost_a_conflict_is_written_again(seeded, files) -> None:
    # Two runs plan the same day; the other commits first.
    proc = _Processor.for_day(seeded, strategy="overwrite")
    planned = proc.plan_forked_day(_descriptors(range(_FILES_PER_DAY)))
    assert planned is not None
    results = [_run_task(_ForkJob(task, fork)) for task, fork in planned.tasks]
    for index in range(_FILES_PER_DAY):
        files[_name(index)] = _dataset(index, offset=100.0)
    _write_day(_Processor.for_day(seeded, strategy="overwrite"))
    for index in range(_FILES_PER_DAY):
        files[_name(index)] = _dataset(index)
    with pytest.raises(icechunk.ConflictError):
        proc._commit_forked_day(planned, results)

    out = _write_unit(_orchestrator(seeded), proc, planned, results, _submit)

    # The seed's file by its hash; the others write over the other run's
    # files of other hashes, and the log book says so (#351).
    assert out[_GROUP].actions["overwritten"] == _FILES_PER_DAY
    assert out[_GROUP].actions["written"] == 0
    stored = seeded.read_group(_GROUP, drop_empty=True)
    expected = _day(files)
    np.testing.assert_array_equal(stored["S1C"].values, expected["S1C"].values)


def test_a_day_whose_files_another_run_stored_first_stops_after_the_replan(
    seeded, files
) -> None:
    # Two runs plan the same day with different files for its epochs; the
    # other commits first. After the lost conflict this run plans the day
    # again at the new tip and stops (#351).
    proc = _Processor.for_day(seeded)
    planned = proc.plan_forked_day(_descriptors(range(_FILES_PER_DAY)))
    assert planned is not None
    results = [_run_task(_ForkJob(task, fork)) for task, fork in planned.tasks]
    for index in range(1, _FILES_PER_DAY):
        files[_name(index)] = _dataset(index, offset=100.0)
    _write_day(_Processor.for_day(seeded))
    for index in range(1, _FILES_PER_DAY):
        files[_name(index)] = _dataset(index)
    n_commits = _commits(seeded)

    with pytest.raises(StoredOverlapError, match="gnss_store_strategy: overwrite"):
        _write_unit(_orchestrator(seeded), proc, planned, results, _submit)

    assert _commits(seeded) == n_commits


def test_a_day_another_process_stored_first_stops_at_the_tip(seeded, files) -> None:
    # As above, but the other run is another process with its own store
    # object: this run's log book, read when it planned, must take the
    # other run's rows at the tip (#351, #421).
    proc = _Processor.for_day(seeded)
    planned = proc.plan_forked_day(_descriptors(range(_FILES_PER_DAY)))
    assert planned is not None
    results = [_run_task(_ForkJob(task, fork)) for task, fork in planned.tasks]
    for index in range(1, _FILES_PER_DAY):
        files[_name(index)] = _dataset(index, offset=100.0)
    _write_day(_Processor.for_day(MyIcechunkStore(seeded.store_path)))
    for index in range(1, _FILES_PER_DAY):
        files[_name(index)] = _dataset(index)

    with pytest.raises(StoredOverlapError, match="gnss_store_strategy: overwrite"):
        _write_unit(_orchestrator(seeded), proc, planned, results, _submit)


def test_a_day_that_lost_several_conflicts_is_stored_once(
    seeded, files, monkeypatch
) -> None:
    # Another run commits the day just before each of this run's first three
    # commits; the fourth wins (#339).
    sleeps: list[float] = []
    monkeypatch.setattr(store_retry._time, "sleep", sleeps.append)
    proc = _Processor.for_day(seeded, strategy="overwrite")
    planned = proc.plan_forked_day(_descriptors(range(_FILES_PER_DAY)))
    assert planned is not None
    results = [_run_task(_ForkJob(task, fork)) for task, fork in planned.tasks]
    commit = proc._commit_forked_unit
    lost: list[icechunk.ConflictError] = []

    def commit_after_the_other_run(days):
        if len(lost) < 3:
            _write_day(_Processor.for_day(seeded, strategy="overwrite"))
            try:
                return commit(days)
            except icechunk.ConflictError as exc:
                lost.append(exc)
                raise
        return commit(days)

    monkeypatch.setattr(proc, "_commit_forked_unit", commit_after_the_other_run)

    out = _write_unit(_orchestrator(seeded), proc, planned, results, _submit)

    assert len(lost) == 3
    assert len(sleeps) == 3
    assert out[_GROUP].failed_files == 0
    assert sum(out[_GROUP].actions.values()) == _FILES_PER_DAY
    stored = seeded.read_group(_GROUP, drop_empty=True)
    expected = _day(files)
    np.testing.assert_array_equal(stored.epoch.values, expected.epoch.values)
    np.testing.assert_array_equal(stored["S1C"].values, expected["S1C"].values)


def test_a_day_that_loses_every_try_fails_after_five(seeded, monkeypatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(store_retry._time, "sleep", sleeps.append)
    proc = _Processor.for_day(seeded)
    planned = proc.plan_forked_day(_descriptors(range(_FILES_PER_DAY)))
    assert planned is not None
    results = [_run_task(_ForkJob(task, fork)) for task, fork in planned.tasks]
    tries: list[int] = []

    def always_lost(_days):
        tries.append(1)
        msg = "another run committed first"
        raise icechunk.ConflictError(msg)

    monkeypatch.setattr(proc, "_commit_forked_unit", always_lost)
    pipe = _orchestrator(seeded)
    errors: list[tuple[str, dict]] = []
    pipe._logger = SimpleNamespace(
        warning=lambda *_a, **_k: None,
        error=lambda event, **kw: errors.append((event, kw)),
    )

    with pytest.raises(icechunk.ConflictError, match="another run"):
        _write_unit(pipe, proc, planned, results, _submit)
    assert len(tries) == 5
    assert len(sleeps) == 4
    assert [event for event, _ in errors] == ["store_conflict_lost"]
    assert errors[0][1]["date"] == _DATE_KEY
    assert errors[0][1]["op"] == "write_unit"


def test_a_unit_that_lost_its_conflict_is_not_logged_twice(seeded) -> None:
    pipe = _orchestrator(seeded)
    pipe._logger = SimpleNamespace(
        exception=lambda *_a, **_k: pytest.fail("logged a second time")
    )
    lost: Future = Future()
    lost.set_exception(icechunk.ConflictError("lost five times"))

    assert isinstance(pipe._unit_outcome(lost), icechunk.ConflictError)


def test_a_day_whose_write_failed_is_recorded_failed(seeded) -> None:
    proc = _Processor.for_day(seeded)
    planned = proc.plan_forked_day(_descriptors(range(_FILES_PER_DAY)))
    assert planned is not None
    pipe = _orchestrator(seeded)

    done = pipe._finish_forked_day(
        _DATE_KEY, planned, icechunk.ConflictError("lost twice")
    )

    assert done == {}
    assert pipe._run.days == [(_GROUP, _DATE_KEY, "failed")]


def test_a_failed_growth_fails_the_batch_days_and_the_run_goes_on(
    seeded, monkeypatch
) -> None:
    pipe = _orchestrator(seeded)
    pipe.unit_days = 1
    pipe.n_max_workers = 1
    pipe._threads_per_worker = 1
    pipe._memory_monitor = MemoryMonitor()
    resources = {"nice_priority": None, "cpu_affinity": None}
    pipe._config = SimpleNamespace(
        processing=SimpleNamespace(
            params=SimpleNamespace(resolve_resources=lambda: resources)
        )
    )

    def prepare(date_key, _receivers, _keep_vars):
        file_map = [(_GROUP, [Path(_name(0))])]
        return _Processor.for_day(seeded), _descriptors([0]), file_map

    def grow(_doy_contexts, _batch_index):
        msg = "Could not grow the day blocks: other commits conflicted 3 times."
        raise RuntimeError(msg)

    monkeypatch.setattr(pipe, "_prepare_single_date", prepare)
    monkeypatch.setattr(pipe, "_grow_day_blocks", grow)
    monkeypatch.setattr(pipeline_module, "_loky_reusable", lambda **_: None)

    batch = [(_DATE_KEY, {}), ("2025088", {})]
    assert list(pipe._process_multi_day_batches(batch, None, threading.Event())) == []
    assert pipe._run.days == [
        (_GROUP, _DATE_KEY, "failed"),
        (_GROUP, "2025088", "failed"),
    ]


def test_a_group_keeps_its_chunks_when_the_settings_change(store, files) -> None:  # noqa: F811
    # The group was created with chunks of 90 epochs; the settings now say
    # 180. Tasks own the chunks the group has, so no file is left to the
    # writer thread.
    store.chunk_strategy = {**store.chunk_strategy, "epoch": 90}
    _Processor.for_day(store)._write_day_blocks(
        _inputs(_GROUP, [(Path(_name(0)), files[_name(0)])])
    )
    store.chunk_strategy = {**store.chunk_strategy, "epoch": 180}
    before = _commits(store)
    proc = _Processor.for_day(store)
    planned = proc.plan_forked_day(_descriptors(range(_FILES_PER_DAY)))
    assert planned is not None
    results = [_run_task(_ForkJob(task, fork)) for task, fork in planned.tasks]
    assert not [n for r in results for n in r.files if n.deferred is not None]

    proc._commit_forked_day(planned, results)

    # Three 30-epoch files per 90-epoch chunk.
    assert len(planned.tasks) == _FILES_PER_DAY // 3
    assert _commits(store) == before + 1
    stored = store.read_group(_GROUP, drop_empty=True)
    np.testing.assert_array_equal(stored["S1C"].values, _day(files)["S1C"].values)


def _finished(pipe, planned, out) -> list[tuple[str, str, str]]:
    """The run history's receiver-days after finishing a written day."""
    pipe._finish_forked_day(_DATE_KEY, planned, out)
    return pipe._run.days


def test_files_that_fail_in_the_retry_round_fail_the_day(seeded, files) -> None:
    proc = _Processor.for_day(seeded, strategy="overwrite")
    planned = proc.plan_forked_day(_descriptors(range(_FILES_PER_DAY)))
    assert planned is not None
    results = [_run_task(_ForkJob(task, fork)) for task, fork in planned.tasks]
    _write_day(_Processor.for_day(seeded, strategy="overwrite"))

    def failing(_job: _ForkJob) -> Future:
        future: Future = Future()
        future.set_exception(OSError("the worker lost the data drive"))
        return future

    pipe = _orchestrator(seeded)
    out = _write_unit(pipe, proc, planned, results, failing)

    assert out[_GROUP].failed_files == _FILES_PER_DAY
    assert _finished(pipe, planned, out) == [(_GROUP, _DATE_KEY, "failed")]


def test_a_deferred_file_that_fails_fails_the_day(seeded, monkeypatch) -> None:
    def beyond(*_args, **_kwargs):
        msg = "beyond the task's chunks"
        raise ChunkOwnershipError(msg)

    def broken(_session, _numbers, _stored):
        msg = "the writer thread could not write it"
        raise RuntimeError(msg)

    monkeypatch.setattr(forked_writes, "write_file_region", beyond)
    proc = _Processor.for_day(seeded)
    monkeypatch.setattr(proc, "_write_deferred", broken)
    # Without the seed's file, which would be skipped and so give a row.
    planned = proc.plan_forked_day(_descriptors(range(1, _FILES_PER_DAY)))
    assert planned is not None
    results = [_run_task(_ForkJob(task, fork)) for task, fork in planned.tasks]

    out = proc._commit_forked_day(planned, results)

    assert out[_GROUP].failed_files == _FILES_PER_DAY - 1
    pipe = _orchestrator(seeded)
    assert _finished(pipe, planned, out) == [(_GROUP, _DATE_KEY, "failed")]


def test_a_forked_day_whose_fork_jobs_all_fail_is_a_failed_receiver_day(
    seeded,
) -> None:
    # The #334 contract on the forked path: the day ends in
    # failed_receiver_days, which makes `canvodpy run` exit 3.
    proc = _Processor.for_day(seeded)
    # Without the seed's file, which would be skipped and so give a row.
    planned = proc.plan_forked_day(_descriptors(range(1, _FILES_PER_DAY)))
    assert planned is not None
    pipe = _orchestrator(seeded)
    broken: Future = Future()
    broken.set_exception(OSError("the worker lost the data drive"))
    results = [
        pipe._fork_result(_DATE_KEY, _ForkJob(task, fork), broken, 1)
        for task, fork in planned.tasks
    ]

    out = proc._commit_forked_day(planned, results)
    _finished(pipe, planned, out)

    assert pipe.failed_receiver_days == ((_GROUP, _DATE_KEY),)


def test_a_forked_day_whose_write_raises_is_a_failed_receiver_day(seeded) -> None:
    proc = _Processor.for_day(seeded)
    planned = proc.plan_forked_day(_descriptors(range(_FILES_PER_DAY)))
    assert planned is not None
    pipe = _orchestrator(seeded)

    pipe._finish_forked_day(
        _DATE_KEY, planned, icechunk.IcechunkError("the store went away")
    )

    assert pipe.failed_receiver_days == ((_GROUP, _DATE_KEY),)


def _aggregated_day(gnss_store: MyIcechunkStore, files, freq: str, epoch_chunk: int):
    """The day written by forks with aggregation, and the day aggregated whole.

    The day's last file is written first, in one session, so the day has
    its block; the forks write the others.
    """
    gnss_store.chunk_strategy = {**gnss_store.chunk_strategy, "epoch": epoch_chunk}
    preprocessing = PreprocessingConfig(
        temporal_aggregation=TemporalAggregationConfig(
            freq=freq, method="mean", integer_method="first"
        )
    )
    proc = _Processor.for_day(gnss_store)
    proc._config.processing.preprocessing = preprocessing
    proc._config.processing.temporal_aggregation = preprocessing.temporal_aggregation
    last = _FILES_PER_DAY - 1
    proc._write_day_blocks(
        _inputs(
            _GROUP,
            preprocess_files([(Path(_name(last)), files[_name(last)])], preprocessing),
        )
    )
    planned = proc.plan_forked_day(_descriptors(range(last)))
    assert planned is not None
    results = [_run_task(_ForkJob(task, fork)) for task, fork in planned.tasks]
    proc._commit_forked_day(planned, results)
    whole = preprocess_files(
        [(Path(_name(i)), files[_name(i)]) for i in range(_FILES_PER_DAY)],
        preprocessing,
    )
    expected = xr.concat([ds for _, ds in whole], dim="epoch")
    return planned, gnss_store.read_group(_GROUP, drop_empty=True), expected


def test_with_aggregation_the_files_of_a_chunk_are_one_task(store, files) -> None:  # noqa: F811
    # 1-minute bins, chunks of 180 bins: three hours, twelve files per task,
    # not the whole day in one task (#417).
    planned, stored, expected = _aggregated_day(store, files, "1min", 180)

    assert len(planned.tasks) == 8
    np.testing.assert_array_equal(stored.epoch.values, expected.epoch.values)
    np.testing.assert_array_equal(stored["S1C"].values, expected["S1C"].values)


def test_a_time_bin_two_files_share_is_aggregated_from_both(store, files) -> None:  # noqa: F811
    # 48 s bins: the bin from 00:14:24 holds the first file's last epoch
    # (00:14:30) and the second file's first (00:15:00). 00:15:00 is
    # nearest to the next slot, which starts a chunk of 19 bins; the two
    # files still go to one task, so the bin is aggregated from both.
    _planned, stored, expected = _aggregated_day(store, files, "48s", 19)

    np.testing.assert_array_equal(stored.epoch.values, expected.epoch.values)
    np.testing.assert_array_equal(stored["S1C"].values, expected["S1C"].values)


def test_a_day_without_a_calendar_date_is_refused_when_planned(seeded) -> None:
    # Refused before any fork runs, not when the writer thread finishes it.
    proc = _Processor.for_day(seeded)
    proc.matched_data_dirs = SimpleNamespace(
        yyyydoy=SimpleNamespace(date=None, to_str=lambda: _DATE_KEY)
    )

    with pytest.raises(ValueError, match="no calendar date"):
        proc.plan_forked_day(_descriptors(range(_FILES_PER_DAY)))


def test_a_batch_that_breaks_waits_for_the_unit_being_committed(
    seeded, monkeypatch
) -> None:
    # The unit's commit is running in the writer thread when the batch
    # breaks: the error leaves the batch only after the commit finished.
    pipe = _orchestrator(seeded)
    pipe.unit_days = 1
    pipe.n_max_workers = 1
    pipe._threads_per_worker = 1
    pipe._memory_monitor = MemoryMonitor()
    resources = {"nice_priority": None, "cpu_affinity": None}
    pipe._config = SimpleNamespace(
        processing=SimpleNamespace(
            params=SimpleNamespace(resolve_resources=lambda: resources)
        )
    )

    def prepare(date_key, _receivers, _keep_vars):
        file_map = [(_GROUP, [Path(_name(i)) for i in range(_FILES_PER_DAY)])]
        return _Processor.for_day(seeded), _descriptors(range(_FILES_PER_DAY)), file_map

    def completions(_submit_task, tasks, _window):
        for task in tasks:
            if isinstance(task[1], _ForkJob):
                yield task, _submit(task[1])
        msg = "the worker pool broke"
        raise RuntimeError(msg)

    committed: list[str] = []

    def commit(days, *_args):
        time.sleep(0.5)
        committed.extend(day.planned.date_key for day in days)
        return {}

    monkeypatch.setattr(pipe, "_prepare_single_date", prepare)
    monkeypatch.setattr(pipe, "_grow_day_blocks", lambda *_: None)
    monkeypatch.setattr(pipe, "_write_forked_unit", commit)
    monkeypatch.setattr(pipeline_module, "_loky_reusable", lambda **_: None)
    monkeypatch.setattr(pipeline_module, "_windowed_completions", completions)

    with pytest.raises(RuntimeError, match="worker pool broke"):
        list(
            pipe._process_multi_day_batches([(_DATE_KEY, {})], None, threading.Event())
        )
    assert committed == [_DATE_KEY]


def _write_day_in_process(store_path: str, barrier, outcomes) -> None:
    """One run's forked write of the day, in a process of its own.

    Plans and writes the forks, waits until the other run did too, then
    commits; puts ``"written"`` or the lost conflict into ``outcomes``.
    """
    by_name = {_name(i): _dataset(i) for i in range(_FILES_PER_DAY)}

    def read(file_task, groups):
        fname = Path(file_task[0])
        return fname, {groups[0]: by_name[fname.name]}, {}

    forked_writes._read = read
    gnss_store = MyIcechunkStore(Path(store_path))
    proc = _Processor.for_day(gnss_store)
    descriptors = _descriptors(range(_FILES_PER_DAY))
    planned = proc.plan_forked_day(descriptors)
    results = [_run_task(_ForkJob(task, fork)) for task, fork in planned.tasks]
    barrier.wait(timeout=120)
    try:
        _write_unit(_orchestrator(gnss_store), proc, planned, results, _submit)
    except icechunk.ConflictError as exc:
        outcomes.put(f"conflict: {exc}")
    else:
        outcomes.put("written")


@pytest.mark.integration
def test_two_processes_writing_one_day_both_finish(seeded, files) -> None:
    # Two runs on one machine write the same day of one store at the same
    # time. The commit lock lets one commit first; the other loses the
    # conflict, plans the day again and finds every file stored. Either it
    # finishes or it fails loudly; no epoch is lost or doubled.
    context = multiprocessing.get_context("spawn")
    barrier = context.Barrier(2)
    outcomes = context.Queue()
    runs = [
        context.Process(
            target=_write_day_in_process,
            args=(str(seeded.store_path), barrier, outcomes),
        )
        for _ in range(2)
    ]
    for run in runs:
        run.start()
    for run in runs:
        run.join(timeout=300)

    assert [run.exitcode for run in runs] == [0, 0]
    results = sorted(outcomes.get(timeout=10) for _ in runs)
    assert results[-1] == "written"
    assert results[0] == "written" or results[0].startswith("conflict: ")
    stored = seeded.read_group(_GROUP, drop_empty=True)
    np.testing.assert_array_equal(stored["S1C"].values, _day(files)["S1C"].values)
    log_book = _log_book(seeded)
    assert log_book["rinex_hash"].n_unique() == _FILES_PER_DAY


def test_only_log_book_rows_around_a_day_hold_its_files() -> None:
    import polars as pl

    def times(*stamps: str) -> np.ndarray:
        return np.array(stamps, dtype="datetime64[ns]")

    log_book = pl.DataFrame(
        {
            "canonical_name": ["near", "far", "skipped"],
            "rinex_hash": ["a", "b", "c"],
            "start": times("2025-01-02T23:45", "2025-01-10T00:00", "2025-01-02T00:00"),
            "end": times("2025-01-03T00:00", "2025-01-10T00:15", "2025-01-02T00:15"),
            "action": ["written", "written", "skipped"],
        }
    )

    # A file copied into the folder of another day is not held there, so
    # the run reads that day instead of skipping it.
    spans = forked_writes.stored_spans_around(log_book, np.datetime64("2025-01-02"))
    assert [name for name, _, _, _ in spans] == ["near"]
