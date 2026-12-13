"""Two runs commit units to one GNSS store at the same time (ADR 0026, #739).

The table of ADR 0026, "What concurrent runs can do": another run commits
first, either before this run's commit starts or while it is being built
(as a run on another machine can, with no lock between them). This run's
commit rebases with ``ConflictDetector`` first and plans its unit again
only when the rebase fails. In every case each group's summary equals one
computed again from the group.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest
import structlog
import zarr
from canvodpy.orchestrator.pipeline import _ForkJob, _UnitDay
from test_cross_group_batch_write import store  # noqa: F401 (fixture)
from test_day_block_write import _inputs
from test_forked_day_writes import (
    _DATE_KEY,
    _FILES_PER_DAY,
    _NEXT_DATE_KEY,
    _dataset,
    _log_book,
    _name,
    _orchestrator,
    _Processor,
    _run_task,
    _submit,
    files,  # noqa: F401 (fixture)
)

from canvod.store import MyIcechunkStore
from canvod.store.store import StoredOverlapError
from canvod.store_metadata import io as store_io
from canvod.store_metadata import log_book
from canvod.store_metadata.figures import GROUP_SUMMARY_ATTR, summarize_group

# The test store's id names another folder; a second store object says so.
pytestmark = [
    pytest.mark.filterwarnings("ignore:The store at .* records the id"),
    pytest.mark.slow,
]

_CANOPY = "canopy_01"
_REFERENCE = "reference_01"


def _descriptors(group: str, date_key: str) -> list[tuple]:
    return [
        (Path(_name(i, date_key)), None, None, None, group, False)
        for i in range(_FILES_PER_DAY)
    ]


class _Unit:
    """One run's unit of one day of one group, planned and forked."""

    def __init__(self, gnss_store: MyIcechunkStore, group: str, date_key: str):
        self.store = gnss_store
        self.proc = _Processor.for_day(gnss_store, date_key=date_key)
        self.descriptors = _descriptors(group, date_key)
        planned = self.proc.plan_forked_day(self.descriptors)
        assert planned is not None
        self.planned = planned
        self.results = [_run_task(_ForkJob(t, f)) for t, f in planned.tasks]

    def commit(self) -> dict:
        """Commit as the writer thread does; count the new plans."""
        pipe = _orchestrator(self.store)
        replan = pipe._replan_unit
        self.replans = 0

        def counted(*args, **kwargs):
            self.replans += 1
            return replan(*args, **kwargs)

        pipe._replan_unit = counted
        day = _UnitDay(self.proc, self.planned, self.descriptors, self.results)
        return pipe._write_forked_unit([day], _submit, 1)[self.planned.date_key]


@pytest.fixture
def seeded(store: MyIcechunkStore, files) -> MyIcechunkStore:  # noqa: F811
    """Both groups with a first file on both days, so every day has its block."""
    for date_key in (_DATE_KEY, _NEXT_DATE_KEY):
        first = Path(_name(0, date_key))
        for group in (_CANOPY, _REFERENCE):
            _Processor.for_day(store, date_key=date_key)._write_day_blocks(
                _inputs(group, [(first, files[first.name])])
            )
    return store


def _other_run(seeded: MyIcechunkStore, group: str, date_key: str) -> _Unit:
    """Another run, with its own store object, as another process has."""
    return _Unit(MyIcechunkStore(seeded.store_path), group, date_key)


def _commit_while_building(
    monkeypatch, run: Callable[[], object], *, data: bool = True
) -> Callable[[], int]:
    """Commit ``run`` while the next commit is being built.

    After this run's commit has its group summaries, before Icechunk
    commits it: the next commit of data, or with ``data=False`` the next
    commit of any kind (a day-block growth). Returns a count of the whole
    log books read from then on.
    """
    prepare = store_io.prepare_commit
    whole_reads = 0
    pending = [run]

    def prepare_then_other_run(*args, **kwargs):
        out = prepare(*args, **kwargs)
        if pending and (not data or kwargs.get("groups") != ()):
            pending.pop()()
            nonlocal whole_reads
            whole_reads = 0
        return out

    read = log_book.read_log_book

    def counted_read(*args, **kwargs):
        nonlocal whole_reads
        whole_reads += 1
        return read(*args, **kwargs)

    monkeypatch.setattr(store_io, "prepare_commit", prepare_then_other_run)
    monkeypatch.setattr(log_book, "read_log_book", counted_read)
    return lambda: whole_reads


def _summaries_are_recomputed(gnss_store: MyIcechunkStore) -> None:
    with gnss_store.readonly_session("main") as session:
        for name in (_CANOPY, _REFERENCE):
            group = zarr.open_group(session.store, mode="r", path=name)
            assert group.attrs[GROUP_SUMMARY_ATTR] == summarize_group(group)


def _stored_hashes(gnss_store: MyIcechunkStore, group: str) -> int:
    with gnss_store.readonly_session("main") as session:
        book = gnss_store.load_metadata(session.store, group)
    return book["rinex_hash"].n_unique()


@pytest.mark.parametrize("when", ["before", "while_building"])
def test_runs_on_different_groups_both_commit_without_a_new_plan(
    seeded,
    files,  # noqa: F811
    monkeypatch,
    when,
) -> None:
    unit = _Unit(seeded, _CANOPY, _DATE_KEY)
    other = _other_run(seeded, _REFERENCE, _DATE_KEY)
    if when == "before":
        other.commit()
    else:
        _commit_while_building(monkeypatch, other.commit)

    out = unit.commit()

    assert unit.replans == 0
    assert out[_CANOPY].actions["written"] == _FILES_PER_DAY - 1
    # Each group also holds the first file of the other day.
    assert _stored_hashes(seeded, _CANOPY) == _FILES_PER_DAY + 1
    assert _stored_hashes(seeded, _REFERENCE) == _FILES_PER_DAY + 1
    _summaries_are_recomputed(seeded)


@pytest.mark.parametrize("when", ["before", "while_building"])
def test_runs_on_different_days_of_one_group_keep_both_runs_rows(
    seeded,
    files,  # noqa: F811
    monkeypatch,
    when,
) -> None:
    unit = _Unit(seeded, _CANOPY, _DATE_KEY)
    other = _other_run(seeded, _CANOPY, _NEXT_DATE_KEY)
    if when == "before":
        other.commit()
    else:
        _commit_while_building(monkeypatch, other.commit)

    out = unit.commit()

    # Before: the days' blocks exist and the log-book rows are written
    # after the rebase, so it succeeds. While building: both runs added
    # rows to the same log book, so the unit is planned again.
    assert unit.replans == (0 if when == "before" else 1)
    assert out[_CANOPY].actions["written"] == _FILES_PER_DAY - 1
    assert _stored_hashes(seeded, _CANOPY) == 2 * _FILES_PER_DAY
    _summaries_are_recomputed(seeded)


def test_a_new_plan_reads_only_the_other_runs_rows(
    seeded,
    files,  # noqa: F811
    monkeypatch,
) -> None:
    # The summary state keeps what was committed: the commit that failed
    # leaves it as it was, and the new plan reads the rows past it.
    unit = _Unit(seeded, _CANOPY, _DATE_KEY)
    other = _other_run(seeded, _CANOPY, _NEXT_DATE_KEY)
    whole_reads = _commit_while_building(monkeypatch, other.commit)

    unit.commit()

    assert unit.replans == 1
    assert whole_reads() == 0
    _summaries_are_recomputed(seeded)


@pytest.mark.parametrize("when", ["before", "while_building"])
def test_a_file_the_other_run_stored_is_skipped(
    seeded,
    files,  # noqa: F811
    monkeypatch,
    when,
) -> None:
    unit = _Unit(seeded, _CANOPY, _DATE_KEY)
    other = _other_run(seeded, _CANOPY, _DATE_KEY)
    if when == "before":
        other.commit()
    else:
        _commit_while_building(monkeypatch, other.commit)

    out = unit.commit()

    assert unit.replans == 1
    assert out[_CANOPY].actions["written"] == 0
    assert _stored_hashes(seeded, _CANOPY) == _FILES_PER_DAY + 1
    assert _log_book(seeded).height == 2 * _FILES_PER_DAY + 2
    _summaries_are_recomputed(seeded)


@pytest.mark.parametrize("when", ["before", "while_building"])
def test_another_hash_for_the_same_epochs_stops_the_run(
    seeded,
    files,  # noqa: F811
    monkeypatch,
    when,
) -> None:
    unit = _Unit(seeded, _CANOPY, _DATE_KEY)
    for index in range(1, _FILES_PER_DAY):
        files[_name(index)] = _dataset(index, offset=100.0)
    other = _other_run(seeded, _CANOPY, _DATE_KEY)
    for index in range(1, _FILES_PER_DAY):
        files[_name(index)] = _dataset(index)
    if when == "before":
        other.commit()
    else:
        _commit_while_building(monkeypatch, other.commit)

    with pytest.raises(StoredOverlapError, match="gnss_store_strategy: overwrite"):
        unit.commit()

    assert unit.replans == 1
    _summaries_are_recomputed(seeded)


# The VOD store follows the same rules (ADR 0026). A VOD unit that lost
# its commit is planned again from the tips, as ``VodComputer`` does.


@pytest.fixture
def vod_stores(tmp_path, monkeypatch):
    """A GNSS store of both pairs on three days; a VOD store with the last."""
    from canvodpy.orchestrator import vod_phase as vod_phase_module
    from loky import get_reusable_executor
    from test_vod_phase import DAYS, _gnss_store, _patch_log_book, _phase

    from canvod.store import open_vod_store
    from canvod.store_metadata.testing import give_test_metadata

    gnss = _gnss_store(tmp_path / "gnss", skip=set())
    _patch_log_book(monkeypatch, gnss)
    vod = open_vod_store(give_test_metadata(tmp_path / "vod", "vod_store"))
    pool = get_reusable_executor(max_workers=2)
    # Both groups exist before the runs: creating one group is a conflict
    # of its own, as for GNSS groups.
    _phase(gnss, vod, pool).run_unit(DAYS[2:])
    return SimpleNamespace(
        gnss=gnss, vod=vod, pool=pool, days=DAYS, phase=_phase, module=vod_phase_module
    )


# The other run commits before this one plans, while this one grows its
# day blocks (after it planned), or while it commits its data.
_VOD_TIMINGS = ["before", "while_growing", "while_committing"]


def _vod_timing(monkeypatch, when: str, other: _VodRun) -> None:
    if when == "before":
        other.commit()
    else:
        _commit_while_building(
            monkeypatch, other.commit, data=when == "while_committing"
        )


class _VodRun:
    """One run of the VOD phase on its own VOD store object."""

    def __init__(self, stores, analyses: set[str], days):
        from test_vod_phase import PAIRS

        from canvod.store import open_vod_store

        vod = open_vod_store(stores.vod.store_path)
        self.phase = stores.phase(stores.gnss, vod, stores.pool)
        self.phase.pairs = [p for p in PAIRS if p.analysis in analyses]
        self.days = days
        self.plans = 0
        self._module = stores.module

    def commit(self):
        """Run the unit as ``VodComputer`` does; count its plans."""
        from canvodpy.orchestrator.store_retry import call_with_store_retries

        plan = self._module.plan_vod_unit

        def counted(gnss_store, vod_store, *args, **kwargs):
            if vod_store is self.phase.vod_store:
                self.plans += 1
            return plan(gnss_store, vod_store, *args, **kwargs)

        self._module.plan_vod_unit = counted
        try:
            return call_with_store_retries(
                lambda: self.phase.run_unit(self.days),
                logger=structlog.get_logger(__name__),
                op="vod_unit",
            )
        finally:
            self._module.plan_vod_unit = plan


def _vod_summaries_are_recomputed(vod: MyIcechunkStore) -> None:
    with vod.readonly_session("main") as session:
        for analysis in ("a", "b"):
            path = f"tau_omega/{analysis}"
            group = zarr.open_group(session.store, mode="r", path=path)
            assert group.attrs[GROUP_SUMMARY_ATTR] == summarize_group(group)


@pytest.mark.parametrize("when", _VOD_TIMINGS)
def test_vod_runs_on_different_groups_both_commit_without_a_new_plan(
    vod_stores, monkeypatch, when
) -> None:
    days = vod_stores.days[:1]
    unit = _VodRun(vod_stores, {"a"}, days)
    other = _VodRun(vod_stores, {"b"}, days)
    _vod_timing(monkeypatch, when, other)

    report = unit.commit()

    assert unit.plans == 1
    assert report.written == {"a": days}
    _vod_summaries_are_recomputed(vod_stores.vod)


@pytest.mark.parametrize("when", _VOD_TIMINGS)
def test_vod_runs_on_different_days_of_one_group_keep_both(
    vod_stores, monkeypatch, when
) -> None:
    unit = _VodRun(vod_stores, {"a"}, vod_stores.days[:1])
    other = _VodRun(vod_stores, {"a"}, vod_stores.days[1:2])
    _vod_timing(monkeypatch, when, other)

    report = unit.commit()

    # After this run planned, the other run changed the same group.
    assert unit.plans == (1 if when == "before" else 2)
    assert report.written == {"a": vod_stores.days[:1]}
    assert vod_stores.vod.metadata_row_count("tau_omega/a") == 3
    _vod_summaries_are_recomputed(vod_stores.vod)


@pytest.mark.parametrize("when", _VOD_TIMINGS)
def test_a_vod_day_the_other_run_stored_is_not_written_again(
    vod_stores, monkeypatch, when
) -> None:
    days = vod_stores.days[:1]
    unit = _VodRun(vod_stores, {"a"}, days)
    other = _VodRun(vod_stores, {"a"}, days)
    _vod_timing(monkeypatch, when, other)

    report = unit.commit()

    assert unit.plans == (1 if when == "before" else 2)
    assert report.written == {}
    assert report.stored == {"a": days}
    assert vod_stores.vod.metadata_row_count("tau_omega/a") == 2
    _vod_summaries_are_recomputed(vod_stores.vod)


# Maintenance takes no lock across machines (ADR 0026, #741): a rewrite of
# the manifests can land while a run builds its commit.


@pytest.mark.parametrize("when", ["before", "while_building"])
def test_a_run_commits_over_a_rewrite_of_the_manifests(
    seeded,
    files,  # noqa: F811
    monkeypatch,
    when,
) -> None:
    unit = _Unit(seeded, _CANOPY, _DATE_KEY)

    def compact() -> None:
        MyIcechunkStore(seeded.store_path).compact_manifests()

    if when == "before":
        compact()
    else:
        _commit_while_building(monkeypatch, compact)

    out = unit.commit()

    # The rewrite changes no data: the commit rebases, no new plan.
    assert unit.replans == 0
    assert out[_CANOPY].actions["written"] == _FILES_PER_DAY - 1
    assert _stored_hashes(seeded, _CANOPY) == _FILES_PER_DAY + 1
    messages = [s.message for s in seeded.repo.ancestry(branch="main")]
    assert any(m.startswith("Compact manifests") for m in messages[1:])
    _summaries_are_recomputed(seeded)
