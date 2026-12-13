"""Log books hold no absolute local path (#692).

New rows record a file by its path below the site's data root and a GNSS
store by its id and UUID. ``relative_log_book_paths`` and
``gnss_store_ids_in_log_books`` rewrite the rows of stores written before.
"""

import json
import os
from pathlib import Path

import pytest
import zarr
from test_drop_clock import _gnss, _vod
from test_writers import _settings

from canvod.store_metadata import (
    StoreReadOnlyError,
    commit_with_rebase,
    open_repository,
    set_read_only,
)
from canvod.store_metadata.migration import (
    MIGRATED_BY,
    absolute_log_book_paths,
    gnss_store_ids_in_log_books,
    relative_log_book_paths,
    vod_log_books_with_paths,
)
from canvod.store_metadata.paths import (
    gnss_store_reference,
    is_absolute,
    path_below_root,
)

# Absolute on every system: on Windows, abspath gives the path a drive.
ROOT = Path(os.path.abspath("/home/jrrt/fangorn"))


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        (ROOT / "canopy" / "25001" / "FANG001a00.25o", "canopy/25001/FANG001a00.25o"),
        (Path(os.path.abspath("/elsewhere/canopy/FANG001a00.25o")), "FANG001a00.25o"),
        ("canopy/25001/FANG001a00.25o", "canopy/25001/FANG001a00.25o"),
        (r"C:\Users\jrrt\canopy\FANG001a00.25o", "FANG001a00.25o"),
    ],
)
def test_a_path_is_written_below_the_data_root(path, expected):
    assert path_below_root(path, ROOT) == expected


def test_a_path_of_another_system_keeps_its_file_name_only(tmp_path, monkeypatch):
    # Run from inside the data root: a Windows path read on POSIX (or the
    # other way round) must not be joined to the current folder.
    monkeypatch.chdir(tmp_path)
    foreign = (
        "/home/jrrt/canopy/FANG001a00.25o"
        if os.name == "nt"
        else r"C:\Users\jrrt\canopy\FANG001a00.25o"
    )

    assert path_below_root(foreign, tmp_path) == "FANG001a00.25o"


def test_absolute_paths_of_posix_and_windows_are_recognized():
    assert is_absolute("/home/jrrt/a.rnx")
    assert is_absolute(r"C:\Users\jrrt\a.rnx")
    assert not is_absolute("canopy/a.rnx")
    assert not is_absolute("")


def test_a_gnss_store_is_named_by_its_id_and_uuid():
    repository = {"identity": {"id": "fangorn-gnss", "uuid": "u-1", "title": "x"}}

    assert gnss_store_reference(repository) == {"id": "fangorn-gnss", "uuid": "u-1"}


def _table(path: Path, settings, group: str, columns: dict[str, list[str]]) -> None:
    """A log book of text columns in ``group``, committed."""
    session = open_repository(path).writable_session("main")
    table = zarr.open_group(session.store, mode="a").require_group(
        f"{group}/metadata/table"
    )
    for name, values in columns.items():
        array = table.create_array(name, shape=(len(values),), dtype=str)
        array[:] = values
    commit_with_rebase(session, "log book", store_path=path, config=settings)


def _column(path: Path, group: str, column: str) -> list[str]:
    session = open_repository(path).readonly_session(branch="main")
    table = zarr.open_group(session.store, mode="r", path=f"{group}/metadata/table")
    return [str(v) for v in table[column][...]]


@pytest.fixture
def settings(tmp_path):
    return _settings(tmp_path)


@pytest.fixture
def gnss(tmp_path, settings) -> Path:
    path = tmp_path / "gnss"
    _gnss(path, settings)
    inside = str(ROOT / "canopy" / "25001" / "FANG001a00.25o")
    elsewhere = "/mnt/other/FANG002a00.25o"
    _table(
        path,
        settings,
        "canopy_01",
        {
            "fname": [inside, elsewhere],
            "rel_path": ["jrrt/fangorn/canopy/25001/FANG001a00.25o", "x"],
            "physical_path": [inside, elsewhere],
            "attrs": [json.dumps({"physical_path": inside, "a": 1}), "{}"],
            "canonical_name": ["FANA01INK_R_20250010000_01D_05S_AA.rnx", ""],
        },
    )
    return path


def test_the_paths_of_a_gnss_log_book_are_written_below_the_data_root(gnss, settings):
    assert absolute_log_book_paths(gnss) == ["canopy_01"]

    snapshot = relative_log_book_paths(
        gnss, data_root=ROOT, who="JRRT", config=settings
    )

    assert snapshot is not None
    below = "canopy/25001/FANG001a00.25o"
    assert _column(gnss, "canopy_01", "fname") == [below, "FANG002a00.25o"]
    assert _column(gnss, "canopy_01", "rel_path") == [below, "FANG002a00.25o"]
    assert _column(gnss, "canopy_01", "physical_path") == [below, "FANG002a00.25o"]
    attrs = [json.loads(a) for a in _column(gnss, "canopy_01", "attrs")]
    assert attrs == [{"physical_path": below, "a": 1}, {}]
    assert _column(gnss, "canopy_01", "canonical_name")[0].startswith("FANA01INK")
    assert absolute_log_book_paths(gnss) == []
    commit = next(open_repository(gnss).ancestry(branch="main"))
    assert commit.metadata[MIGRATED_BY] == "JRRT"


def test_a_gnss_log_book_without_absolute_paths_is_left_alone(gnss, settings):
    relative_log_book_paths(gnss, data_root=ROOT, who="JRRT", config=settings)

    assert (
        relative_log_book_paths(gnss, data_root=ROOT, who="JRRT", config=settings)
        is None
    )


def test_a_read_only_store_keeps_its_paths(gnss, settings):
    set_read_only(gnss, "published as the reference store of 2025-001")

    with pytest.raises(StoreReadOnlyError, match="reference store of 2025-001"):
        relative_log_book_paths(gnss, data_root=ROOT, who="JRRT", config=settings)

    assert absolute_log_book_paths(gnss) == ["canopy_01"]


def test_the_older_snapshots_keep_the_absolute_paths(gnss, settings):
    before = next(open_repository(gnss).ancestry(branch="main")).id

    relative_log_book_paths(gnss, data_root=ROOT, who="JRRT", config=settings)

    session = open_repository(gnss).readonly_session(snapshot_id=before)
    table = zarr.open_group(session.store, mode="r", path="canopy_01/metadata/table")
    assert str(table["fname"][0]).startswith(str(ROOT))


def _vod_store(tmp_path: Path, settings, gnss_repository: dict) -> Path:
    path = tmp_path / "vod"
    _vod(path, settings, gnss_repository)
    stores = json.dumps({"canopy_01": "/home/jrrt/stores/fangorn/gnss"})
    _table(
        path,
        settings,
        "tau_omega/canopy_01_vs_reference_01",
        {"source_gnss_stores": [stores, stores]},
    )
    return path


def test_a_vod_log_book_names_the_gnss_store_by_id_and_uuid(tmp_path, settings):
    gnss_path = tmp_path / "gnss"
    gnss_repository = _gnss(gnss_path, settings)
    vod = _vod_store(tmp_path, settings, gnss_repository)
    group = "tau_omega/canopy_01_vs_reference_01"
    assert vod_log_books_with_paths(vod) == [group]

    assert gnss_store_ids_in_log_books(vod, gnss_path, who="JRRT", config=settings)

    reference = gnss_store_reference(open_repository(gnss_path).get_metadata())
    assert reference["uuid"]
    stores = [json.loads(v) for v in _column(vod, group, "source_gnss_stores")]
    assert stores == [{"canopy_01": reference}, {"canopy_01": reference}]
    assert vod_log_books_with_paths(vod) == []


def test_a_vod_group_imported_from_another_tool_is_left_alone(tmp_path, settings):
    # canvod-adapters keys the imported file by the tool's name: it names
    # no GNSS store, so its value is not replaced by the GNSS store's id.
    gnss_path = tmp_path / "gnss"
    vod = _vod_store(tmp_path, settings, _gnss(gnss_path, settings))
    imported = json.dumps({"gnssvod": "/home/jrrt/gnssvod/vod.nc"})
    _table(
        vod,
        settings,
        "gnssvod/canopy_01_vs_reference_01",
        {"source_gnss_stores": [imported]},
    )

    assert vod_log_books_with_paths(vod) == ["tau_omega/canopy_01_vs_reference_01"]
    gnss_store_ids_in_log_books(vod, gnss_path, who="JRRT", config=settings)

    group = "gnssvod/canopy_01_vs_reference_01"
    assert _column(vod, group, "source_gnss_stores") == [imported]


def test_a_vod_store_from_other_gnss_data_keeps_its_paths(tmp_path, settings):
    gnss_repository = _gnss(tmp_path / "gnss", settings)
    vod = _vod_store(tmp_path, settings, gnss_repository)
    other = tmp_path / "gnss-other"
    _gnss(other, settings)
    repo = open_repository(other)
    changed = repo.get_metadata()
    changed["content_settings"] = {**changed["content_settings"], "hash": "0" * 64}
    repo.set_metadata(changed)

    with pytest.raises(ValueError, match="not computed from this GNSS store"):
        gnss_store_ids_in_log_books(vod, other, who="JRRT", config=settings)

    assert vod_log_books_with_paths(vod) == ["tau_omega/canopy_01_vs_reference_01"]
