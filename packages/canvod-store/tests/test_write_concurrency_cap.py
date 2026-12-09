"""The store's writes leave Zarr's concurrency alone (#188).

``MyIcechunkStore._to_icechunk_throttled`` and the setting
``processing.icechunk.zarr_async_concurrency`` it read were removed in
v2.0.0.
"""

from __future__ import annotations

from pathlib import Path
from unittest import mock

import pytest
import xarray as xr
import zarr

from canvod.store import open_vod_store
from canvod.store_metadata.testing import create_test_store
from canvod.utils.tools import RemovedError


def test_the_throttled_write_names_its_replacement(tmp_path: Path) -> None:
    store = open_vod_store(create_test_store(tmp_path / "site" / "vod_store"))
    with pytest.raises(
        RemovedError, match=r"deprecated in v1\.1\.0 .*Use `_to_icechunk`"
    ):
        store._to_icechunk_throttled(xr.Dataset(), None, group="x", mode="w")


def test_store_writes_leave_zarr_concurrency_alone(tmp_path: Path) -> None:
    store = open_vod_store(create_test_store(tmp_path / "site" / "vod_store"))
    before = zarr.config.get("async.concurrency")
    observed: dict[str, int] = {}

    def fake_to_icechunk(dataset, session, **kwargs) -> None:
        observed["during"] = zarr.config.get("async.concurrency")

    with mock.patch("canvod.store.store.to_icechunk", fake_to_icechunk):
        with store.writable_session() as session:
            store._to_icechunk(xr.Dataset(), session, group="x", mode="w")

    assert observed["during"] == before
