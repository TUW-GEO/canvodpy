"""The store-wide figures, combined from the group summaries (#736, ADR 0026)."""

import icechunk
import numpy as np
import pytest
import zarr
from test_summary import _DAY, _day_block_store, _make_store

from canvod.store_metadata.figures import (
    GROUP_SUMMARY_ATTR,
    group_summaries,
    store_updates,
    summarize_group,
)
from canvod.store_metadata.snapshot import SNAPSHOT_SUMMARY_ATTR, store_summary
from canvod.store_metadata.summary import _observation_groups, summarize_root

_RECEIVERS = {
    "canopy_01": "canopy",
    "canopy_02": "canopy",
    "reference_01": "reference",
}
_REPOSITORY = {
    "instruments": {"receivers": {n: {"type": t} for n, t in _RECEIVERS.items()}},
    "spatial": {},
}


def _repo(path) -> icechunk.Repository:
    return icechunk.Repository.open(icechunk.local_filesystem_storage(str(path)))


def _give_group_summaries(path) -> None:
    """Write each data group's summary, as a commit of its data would."""
    session = _repo(path).writable_session("main")
    root = zarr.open_group(session.store, mode="a")
    for group in _observation_groups(root).values():
        group.attrs[GROUP_SUMMARY_ATTR] = summarize_group(group)
    session.commit("group summaries")


def _root(path) -> zarr.Group:
    return zarr.open_group(_repo(path).readonly_session(branch="main").store, mode="r")


def _figures(path, receivers) -> dict:
    _give_group_summaries(path)
    return store_updates(group_summaries(_root(path)), receivers)


def _two_canopies_one_reference(tmp_path, reference_02=None):
    reference = ({0: 5, 1: 5}, [("r", "initial", 0, 895, 180)])
    return _day_block_store(
        tmp_path,
        {
            "canopy_01": (
                {0: 5, 1: 5},
                [
                    ("c1", "initial", 0, 895, 170),
                    # A file over midnight.
                    ("c1b", "initial", _DAY - 300, _DAY + 295, 115),
                ],
            ),
            "canopy_02": ({0: 30}, [("c2", "initial", 0, 870, 25)]),
            "reference_01_canopy_01": reference,
            "reference_01_canopy_02": reference_02 or reference,
        },
    )


def test_day_block_figures_equal_a_full_recompute(tmp_path):
    path = _two_canopies_one_reference(tmp_path)

    figures = _figures(path, _RECEIVERS)

    assert figures == summarize_root(_root(path), _RECEIVERS)
    assert figures["summaries.total_epochs"] == 170 + 115 + 25 + 180
    assert figures["instruments.receivers.reference_01.epochs"] == 180


def test_appended_figures_equal_a_full_recompute(tmp_path):
    path = _make_store(tmp_path / "store")
    receivers = {"canopy_01": "canopy", "reference_01": "reference"}

    figures = _figures(path, receivers)

    assert figures == summarize_root(_root(path), receivers)


def test_a_reference_day_counts_its_fullest_group(tmp_path):
    # The reference's second pairing group holds another file on the same
    # day: a full recompute counts both files, the figures the fuller group.
    other = ({0: 5, 1: 5}, [("r-other", "initial", 0, 445, 90)])
    path = _two_canopies_one_reference(tmp_path, reference_02=other)

    figures = _figures(path, _RECEIVERS)
    full = summarize_root(_root(path), _RECEIVERS)

    assert figures["instruments.receivers.reference_01.epochs"] == 180
    assert full["instruments.receivers.reference_01.epochs"] == 180 + 90
    assert figures["summaries.total_epochs"] == 170 + 115 + 25 + 180


def test_a_group_summary_reads_back_exactly(tmp_path):
    path = _two_canopies_one_reference(tmp_path)
    _give_group_summaries(path)

    group = _root(path)["canopy_01"]
    assert group.attrs[GROUP_SUMMARY_ATTR] == summarize_group(group)


def test_a_group_without_data_has_no_summary(tmp_path):
    path = _day_block_store(
        tmp_path, {"canopy_01": ({0: 5}, [("a", "failed", 0, 895, 0)])}
    )

    assert summarize_group(_root(path)["canopy_01"]) is None
    assert _figures(path, {"canopy_01": "canopy"}) == {}


def test_a_snapshot_with_a_root_summary_is_read_as_it_is(tmp_path):
    path = _two_canopies_one_reference(tmp_path)
    kept = {"temporal": {"updated": "2025-06-01T00:00:00+00:00"}, "summaries": {}}
    session = _repo(path).writable_session("main")
    zarr.open_group(session.store, mode="a").attrs[SNAPSHOT_SUMMARY_ATTR] = kept
    session.commit("root summary")

    assert store_summary(_root(path), {}, "2026-01-01T00:00:00+00:00") == kept


def test_complete_group_summaries_replace_an_old_root_summary(tmp_path):
    path = _two_canopies_one_reference(tmp_path)
    _give_group_summaries(path)
    stale = {"temporal": {"updated": "2025-06-01T00:00:00+00:00"}, "summaries": {}}
    session = _repo(path).writable_session("main")
    zarr.open_group(session.store, mode="a").attrs[SNAPSHOT_SUMMARY_ATTR] = stale
    session.commit("root summary left from before")

    summary = store_summary(_root(path), _REPOSITORY, "2026-01-01T00:00:00+00:00")

    assert summary["temporal"]["updated"] == "2026-01-01T00:00:00+00:00"
    assert summary["summaries"]["total_epochs"] == 170 + 115 + 25 + 180


def test_a_kept_root_summary_does_not_measure_the_store(tmp_path):
    path = _two_canopies_one_reference(tmp_path)
    kept = {"temporal": {}, "summaries": {}}
    session = _repo(path).writable_session("main")
    zarr.open_group(session.store, mode="a").attrs[SNAPSHOT_SUMMARY_ATTR] = kept
    session.commit("root summary")

    def size() -> float:
        raise AssertionError("measured")

    assert store_summary(_root(path), {}, "2026-01-01T00:00:00+00:00", size) == kept


def test_a_data_group_without_a_summary_is_refused(tmp_path):
    path = _two_canopies_one_reference(tmp_path)

    with pytest.raises(ValueError, match="canopy_01"):
        store_summary(_root(path), {}, "2026-01-01T00:00:00+00:00")


def test_the_summary_from_groups_has_the_commit_time_and_size(tmp_path):
    path = _two_canopies_one_reference(tmp_path)
    _give_group_summaries(path)
    summary = store_summary(
        _root(path), _REPOSITORY, "2026-01-01T00:00:00+00:00", store_size_mb=lambda: 1.5
    )

    assert summary["temporal"]["updated"] == "2026-01-01T00:00:00+00:00"
    assert summary["temporal"]["time_coverage_start"] == "2025-01-01T00:00:00Z"
    assert summary["summaries"]["store_size_mb"] == 1.5
    assert summary["receivers"]["canopy_02"]["epochs"] == 25
    assert np.isclose(summary["summaries"]["temporal_resolution_s"], 5.0)
