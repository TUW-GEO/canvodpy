"""Log-book rows carry the machine name of a distributed run (ADR 0029).

Rows of other runs leave it empty, and a log book written before the
column existed stays readable: the column is filled with "" for its rows.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import zarr
from _helpers import make_synthetic_vod_dataset, new_gnss_store, new_vod_store

from canvod.store.store import VodWriteItem
from canvod.store_metadata.log_book import read_log_book
from canvod.utils.logging import reset_machine_name, set_machine_name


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


@pytest.fixture
def machine_alpha():
    token = set_machine_name("alpha")
    yield
    reset_machine_name(token)


@pytest.fixture
def gnss(tmp_path: Path):
    return new_gnss_store(tmp_path / "gnss")


def _log_book(store, group: str):
    with store.readonly_session("main") as session:
        return read_log_book(session.store, group)


def _machine_names(store, group: str) -> list[str]:
    return _log_book(store, group)["machine_name"].to_list()


def test_a_distributed_run_writes_its_machine_name_into_gnss_rows(gnss):
    gnss.append_metadata_bulk("canopy_01", [_row("h1", 1)])
    token = set_machine_name("alpha")
    try:
        gnss.append_metadata_bulk("canopy_01", [_row("h2", 2)])
    finally:
        reset_machine_name(token)

    assert _machine_names(gnss, "canopy_01") == ["", "alpha"]


VOD_GROUP = "tau_omega/canopy_01_vs_reference_01"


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


def test_a_distributed_run_writes_its_machine_name_into_vod_rows(
    tmp_path: Path, machine_alpha
):
    """The first write creates the group, the second appends through a fork."""
    store = new_vod_store(tmp_path / "vod")
    for slot, source in enumerate(("hash_a", "hash_b")):
        _write_vod(store, slot, source)

    assert _machine_names(store, VOD_GROUP) == ["alpha", "alpha"]


def test_a_vod_log_book_without_the_column_stays_readable(tmp_path: Path):
    """A VOD log book of a store written before the column existed."""
    store = new_vod_store(tmp_path / "vod")
    _write_vod(store, 0, "hash_a")
    with store.writable_session() as session:
        table = zarr.open_group(session.store, mode="a")[f"{VOD_GROUP}/metadata/table"]
        del table["machine_name"]
        session.commit("a log book from before the machine name")
    assert "machine_name" not in _log_book(store, VOD_GROUP).columns

    token = set_machine_name("alpha")
    try:
        _write_vod(store, 1, "hash_b")
    finally:
        reset_machine_name(token)

    assert _machine_names(store, VOD_GROUP) == ["", "alpha"]


def test_a_log_book_without_the_column_stays_readable(gnss):
    """A log book of a store written before the column existed."""
    gnss.append_metadata_bulk("canopy_01", [_row("h1", 1)])
    with gnss.writable_session() as session:
        table = zarr.open_group(session.store, mode="a")["canopy_01/metadata/table"]
        del table["machine_name"]
        session.commit("a log book from before the machine name")
    assert "machine_name" not in _log_book(gnss, "canopy_01").columns

    token = set_machine_name("alpha")
    try:
        gnss.append_metadata_bulk("canopy_01", [_row("h2", 2)])
    finally:
        reset_machine_name(token)

    book = _log_book(gnss, "canopy_01")
    assert book["rinex_hash"].to_list() == ["h1", "h2"]
    assert book["machine_name"].to_list() == ["", "alpha"]
