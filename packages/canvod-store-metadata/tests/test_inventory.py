"""Test inventory/scan_stores on temp directories."""

import icechunk
import pytest
import zarr

from canvod.store_metadata import inventory
from canvod.store_metadata.inventory import (
    scan_stores,
)
from canvod.store_metadata.io import write_metadata
from canvod.store_metadata.schema import (
    Creator,
    SiteInfo,
    SpatialExtent,
    StoreIdentity,
    StoreMetadata,
    TemporalExtent,
)

# The old STAC functions are deprecated (#243); the tests below still check
# what they return, TestOldStacFunctionsAreDeprecated checks the warnings.
pytestmark = pytest.mark.filterwarnings(
    "ignore:.*removed with the next major version:FutureWarning"
)


def _metadata(store_id: str) -> StoreMetadata:
    return StoreMetadata(
        identity=StoreIdentity(
            id=store_id,
            uuid="00000000-0000-4000-8000-000000000001",
            naming_authority="org.middle-earth",
            stac_link="../../gnss-observations/item/item.json",
            title=f"Store {store_id}",
            store_type="gnss_store",
            source_format="rinex3",
        ),
        creator=Creator(name="Test", email="t@e.com", institution="U"),
        temporal=TemporalExtent(
            created="2026-01-01T00:00:00Z",
            updated="2026-01-01T00:00:00Z",
        ),
        spatial=SpatialExtent(site=SiteInfo(name="Test")),
    )


def _create_store_with_metadata(path, store_id="test/store"):
    storage = icechunk.local_filesystem_storage(str(path))
    repo = icechunk.Repository.create(storage=storage)
    session = repo.writable_session("main")
    zarr.open_group(session.store, mode="w")
    session.commit("init")

    write_metadata(path, _metadata(store_id))
    return path


def _create_old_store(path, store_id="old/store", *, old_metadata=True):
    """A store written before stores kept repository metadata."""
    repo = icechunk.Repository.create(icechunk.local_filesystem_storage(str(path)))
    session = repo.writable_session("main")
    root = zarr.open_group(session.store, mode="w")
    root.require_group("canopy_01")
    if old_metadata:
        root.attrs["canvod_metadata"] = _metadata(store_id).model_dump(mode="json")
    session.commit("data before ADR 0014")
    return path


def _create_empty_store(path):
    icechunk.Repository.create(icechunk.local_filesystem_storage(str(path)))
    return path


class TestStoresNeedingMigration:
    def test_scan_marks_a_store_needing_migration(self, tmp_path):
        _create_store_with_metadata(tmp_path / "new", "fangorn/new")
        _create_old_store(tmp_path / "old", "fangorn/old")

        df = scan_stores(tmp_path).sort("path")

        assert df["id"].to_list() == ["fangorn/new", "fangorn/old"]
        assert df["needs_migration"].to_list() == [False, True]
        assert df["migrate_command"].to_list() == [
            None,
            "canvodpy store migrate Test",
        ]

    def test_scan_marks_a_store_with_data_but_no_metadata(self, tmp_path):
        _create_old_store(tmp_path / "old", old_metadata=False)

        (row,) = scan_stores(tmp_path).to_dicts()

        assert row["needs_migration"] is True
        assert row["migrate_command"] == "canvodpy store migrate SITE"
        assert row["path"] == str(tmp_path / "old")

    def test_an_empty_store_needs_no_migration(self, tmp_path):
        _create_empty_store(tmp_path / "empty")

        (row,) = scan_stores(tmp_path).to_dicts()

        assert row["needs_migration"] is False
        assert row["id"] is None

    @pytest.mark.parametrize("scan", [scan_stores])
    def test_metadata_that_fails_to_read_is_an_error(self, tmp_path, monkeypatch, scan):
        _create_store_with_metadata(tmp_path / "new", "fangorn/new")

        def fail(*args, **kwargs):
            msg = "broken root copy"
            raise ValueError(msg)

        monkeypatch.setattr(inventory, "read_metadata", fail)

        with pytest.raises(ValueError, match="broken root copy"):
            scan(tmp_path)


class TestInventory:
    def test_scan_empty_dir(self, tmp_path):
        df = scan_stores(tmp_path)
        assert len(df) == 0
        assert "id" in df.columns

    def test_scan_finds_store(self, tmp_path):
        _create_store_with_metadata(tmp_path / "site1" / "rinex", "site1/rinex")
        df = scan_stores(tmp_path)
        assert len(df) == 1
        assert df["id"][0] == "site1/rinex"

    def test_scan_multiple_stores(self, tmp_path):
        _create_store_with_metadata(tmp_path / "s1" / "rinex", "s1/rinex")
        _create_store_with_metadata(tmp_path / "s2" / "rinex", "s2/rinex")
        df = scan_stores(tmp_path)
        assert len(df) == 2

    def test_scan_nonexistent_dir(self, tmp_path):
        df = scan_stores(tmp_path / "nope")
        assert len(df) == 0
