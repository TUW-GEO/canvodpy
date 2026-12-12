"""A store in the form before ADR 0026: refused (#737), and moved (#738).

Through the steps every writer takes: ``ensure_store_metadata`` when a run
starts, before it reads a file, and ``commit_with_rebase``.
"""

from pathlib import Path

import pytest
import zarr
from test_content_settings import _commit, _start
from test_summary import _write_group
from test_writers import _settings

from canvod.store_metadata import open_repository
from canvod.store_metadata.figures import GROUP_SUMMARY_ATTR
from canvod.store_metadata.migration import move_to_group_summaries
from canvod.store_metadata.schema import FORM_VERSION
from canvod.store_metadata.snapshot import (
    ROOT_COPY_KEYS_SINCE_3,
    SNAPSHOT_SUMMARY_ATTR,
    root_copy,
    store_summary,
)
from canvod.store_metadata.summary import _observation_groups
from canvod.store_metadata.testing import FORM_2, give_test_metadata, write_form_2


@pytest.fixture
def settings(tmp_path):
    return _settings(tmp_path)


@pytest.fixture
def old_store(tmp_path, settings) -> Path:
    """A store whose repository metadata is in the form before ADR 0026."""
    path = tmp_path / "gnss"
    _start(path, settings)
    repo = open_repository(path)
    repo.set_metadata({**repo.get_metadata(), "metadata_version": "2.0.0"})
    return path


def test_a_new_store_is_in_the_current_form(tmp_path, settings):
    repository = _start(tmp_path / "gnss", settings)

    assert repository["metadata_version"] == FORM_VERSION


def test_a_run_refuses_a_store_in_an_older_form(old_store, settings):
    with pytest.raises(ValueError, match="canvodpy store migrate"):
        _start(old_store, settings)


def test_a_commit_to_a_store_in_an_older_form_is_refused(old_store, settings):
    tip = open_repository(old_store).lookup_branch("main")

    with pytest.raises(ValueError, match=r"form 2\.0\.0"):
        _commit(old_store, settings)

    assert open_repository(old_store).lookup_branch("main") == tip


# ── The move to the current form (#738) ─────────────────────────────────────


def _old_form_store(tmp_path) -> Path:
    """A store with data, its summary in the root group (form 2.0.0).

    Written as canvodpy 1.x left it: no group summaries, the snapshot
    summary and the time coverage in the root group, the root copy and the
    repository metadata in the form 2.0.0.
    """
    path = give_test_metadata(tmp_path / "store")
    session = open_repository(path).writable_session("main")
    root = zarr.open_group(session.store, mode="a")
    _write_group(root, "canopy_01", 720, ["G01|L1|C", "E11|E1|C"])
    _write_group(root, "reference_01_canopy_01", 360, ["G01|L1|C", "C11|B1I|I"])
    session.commit("data")
    return write_form_2(path)


def _tip(path) -> zarr.Group:
    session = open_repository(path).readonly_session(branch="main")
    return zarr.open_group(session.store, mode="r")


def _figures(summary: dict) -> dict:
    """What a snapshot summary says about the data."""
    return {
        "temporal": {k: v for k, v in summary["temporal"].items() if k != "updated"},
        "receivers": summary["receivers"],
        "summaries": {
            k: v for k, v in summary["summaries"].items() if k != "store_size_mb"
        },
    }


def test_the_move_gives_each_group_its_summary(tmp_path):
    path = _old_form_store(tmp_path)
    old = _tip(path).attrs[SNAPSHOT_SUMMARY_ATTR]

    move_to_group_summaries(path, config=_settings(tmp_path))

    root = _tip(path)
    repository = open_repository(path).get_metadata()
    assert repository["metadata_version"] == FORM_VERSION
    assert all(
        GROUP_SUMMARY_ATTR in group.attrs
        for group in _observation_groups(root).values()
    )
    assert SNAPSHOT_SUMMARY_ATTR not in root.attrs
    assert "date_modified" not in root.attrs
    moved = store_summary(root, repository, "2026-12-08T00:00:00+00:00")
    assert _figures(moved) == _figures(old)


def test_the_move_writes_the_acdd_attributes_the_old_form_lacked(tmp_path):
    path = _old_form_store(tmp_path)
    assert not set(ROOT_COPY_KEYS_SINCE_3) & set(_tip(path).attrs)

    move_to_group_summaries(path, config=_settings(tmp_path))

    attrs = _tip(path).attrs
    assert attrs["source"] == (
        "GNSS receiver observations read from rinex3 files by canVODpy"
    )
    assert attrs["standard_name_vocabulary"] == "CF Standard Name Table v95"
    assert attrs["geospatial_bounds_crs"] == "EPSG:4979"


def test_snapshots_from_before_the_move_read_unchanged(tmp_path):
    path = _old_form_store(tmp_path)
    repo = open_repository(path)
    before = repo.lookup_branch("main")
    attrs = dict(_tip(path).attrs)

    move_to_group_summaries(path, config=_settings(tmp_path))

    session = repo.readonly_session(snapshot_id=before)
    assert dict(zarr.open_group(session.store, mode="r").attrs) == attrs


def test_a_run_takes_the_moved_store(tmp_path):
    path = _old_form_store(tmp_path)
    settings = _settings(tmp_path)

    move_to_group_summaries(path, config=settings)

    _commit(path, settings)


def test_a_store_in_the_current_form_is_not_moved(tmp_path, settings):
    path = tmp_path / "gnss"
    _start(path, settings)
    tip = open_repository(path).lookup_branch("main")

    assert move_to_group_summaries(path, config=settings) is None
    assert open_repository(path).lookup_branch("main") == tip


def test_a_root_copy_put_back_to_the_old_form_is_refused(tmp_path):
    """After the move, a root group in the old form is refused again.

    canvodpy 1.0.0 and 1.1.0 stop before committing to a moved store (no
    root summary to check against); a root copy in the form 2.0.0 written
    any other way is refused. Only the move's own commit may change the
    form of the root copy.
    """
    path = _old_form_store(tmp_path)
    settings = _settings(tmp_path)
    move_to_group_summaries(path, config=settings)
    repo = open_repository(path)
    session = repo.writable_session("main")
    root = zarr.open_group(session.store, mode="a")
    old = {**repo.get_metadata(), "metadata_version": FORM_2}
    root.attrs.put({**dict(root.attrs), **root_copy(old)})
    session.commit("Root copy in the form 2.0.0 (test)")
    tip = repo.lookup_branch("main")

    with pytest.raises(ValueError, match="differs from its repository metadata"):
        _commit(path, settings)

    assert open_repository(path).lookup_branch("main") == tip
