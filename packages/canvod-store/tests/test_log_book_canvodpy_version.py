"""Log-book rows record the canvodpy release that wrote them (#828).

After a fix, the files an affected release wrote are found by this column.
A log book written before the column existed stays readable: the column is
filled with "" for its rows.
"""

from __future__ import annotations

from importlib.metadata import version
from pathlib import Path

import numpy as np
import pytest
import zarr
from _helpers import make_synthetic_vod_dataset, new_gnss_store, new_vod_store

from canvod.store.store import VodWriteItem
from canvod.store_metadata.log_book import read_log_book

#: The installed release, read from the distribution's metadata.
INSTALLED = version("canvodpy")

GNSS_GROUP = "canopy_01"
VOD_GROUP = "tau_omega/canopy_01_vs_reference_01"


def _row(file_hash: str, day: int) -> dict:
    start = np.datetime64(f"2025-01-{day:02d}T00:00:00", "ns")
    return {
        "rinex_hash": file_hash,
        "start": start,
        "end": start + np.timedelta64(15, "m"),
        "dataset_attrs": "{}",
        "action": "write",
        "write_strategy": "skip",
        "commit_msg": "msg",
        "snapshot_id": "",
    }


def _write_vod(store, slot: int, source: str) -> None:
    store.write_or_append_vod_groups_batch(
        [
            VodWriteItem(
                group_name=VOD_GROUP,
                dataset=make_synthetic_vod_dataset(slot=slot, day="2025-03-28"),
                source_file_hashes={"canopy_01": source},
                source_gnss_stores={"canopy_01": "/fake/gnss_store"},
                calculator_name="tau_omega",
                commit_message="VOD",
            )
        ]
    )


def _log_book(store, group: str):
    with store.readonly_session("main") as session:
        return read_log_book(session.store, group)


def _drop_column(store, group: str) -> None:
    """Make the log book look written before the column existed."""
    with store.writable_session() as session:
        table = zarr.open_group(session.store, mode="a")[f"{group}/metadata/table"]
        del table["canvodpy_version"]
        session.commit("a log book from before the canvodpy version")
    assert "canvodpy_version" not in _log_book(store, group).columns


@pytest.fixture
def gnss(tmp_path: Path):
    return new_gnss_store(tmp_path / "gnss")


@pytest.fixture
def vod(tmp_path: Path):
    return new_vod_store(tmp_path / "vod")


def test_gnss_rows_record_the_canvodpy_release(gnss):
    gnss.append_metadata_bulk(GNSS_GROUP, [_row("h1", 1), _row("h2", 2)])

    assert _log_book(gnss, GNSS_GROUP)["canvodpy_version"].to_list() == [
        INSTALLED,
        INSTALLED,
    ]


def test_vod_rows_record_the_canvodpy_release(vod):
    """The first write creates the group, the second appends through a fork."""
    for slot, source in enumerate(("hash_a", "hash_b")):
        _write_vod(vod, slot, source)

    assert _log_book(vod, VOD_GROUP)["canvodpy_version"].to_list() == [
        INSTALLED,
        INSTALLED,
    ]


def test_gnss_rows_from_before_the_column_read_as_empty(gnss):
    gnss.append_metadata_bulk(GNSS_GROUP, [_row("h1", 1)])
    _drop_column(gnss, GNSS_GROUP)

    gnss.append_metadata_bulk(GNSS_GROUP, [_row("h2", 2)])

    book = _log_book(gnss, GNSS_GROUP)
    assert book["rinex_hash"].to_list() == ["h1", "h2"]
    assert book["canvodpy_version"].to_list() == ["", INSTALLED]


def test_vod_rows_from_before_the_column_read_as_empty(vod):
    _write_vod(vod, 0, "hash_a")
    _drop_column(vod, VOD_GROUP)

    _write_vod(vod, 1, "hash_b")

    assert _log_book(vod, VOD_GROUP)["canvodpy_version"].to_list() == [
        "",
        INSTALLED,
    ]
