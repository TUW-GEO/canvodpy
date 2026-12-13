"""Writes to a read-only store are refused with the reason (#701).

Seams: ``write_appended`` through ``MyIcechunkStore``'s writable session,
the session every data write of the store opens; and the store's branch,
tag and maintenance methods, which change the repository without one.
"""

from __future__ import annotations

import numpy as np
import pytest
import xarray as xr
from _helpers import make_synthetic_dataset, new_gnss_store

from canvod.store.testing import write_appended
from canvod.store_metadata import StoreReadOnlyError, clear_read_only, set_read_only

GROUP = "canopy_01"


def _new_variable(store) -> xr.Dataset:
    group = store.read_group(GROUP)
    return xr.Dataset(
        {
            "cell_id_x": (
                ("epoch", "sid"),
                np.ones((group.sizes["epoch"], group.sizes["sid"])),
            )
        },
        coords={
            "epoch": ("epoch", group["epoch"].values, {"time_system": "GPS"}),
            "sid": group["sid"].values,
        },
    )


def _add_variable(store) -> None:
    store.add_group_variables(
        GROUP,
        _new_variable(store),
        {"op": "grid_assign", "settings": {}, "result": {}},
        {"canvod-ops": "1.0.0"},
    )


def test_a_data_write_to_a_read_only_store_names_the_reason_and_the_command(
    tmp_path,
):
    store = new_gnss_store(tmp_path / "gnss")
    write_appended(store, GROUP, make_synthetic_dataset(slot=0))
    set_read_only(store.store_path, "published")

    with pytest.raises(StoreReadOnlyError) as refused:
        write_appended(store, GROUP, make_synthetic_dataset(slot=1))

    assert "published" in str(refused.value)
    assert "canvodpy store read-only --path" in str(refused.value)
    assert (
        store.read_group(GROUP).sizes["epoch"]
        == (make_synthetic_dataset(slot=0).sizes["epoch"])
    )


def test_after_clearing_the_status_data_is_written_again(tmp_path):
    store = new_gnss_store(tmp_path / "gnss")
    write_appended(store, GROUP, make_synthetic_dataset(slot=0))
    set_read_only(store.store_path, "published")
    clear_read_only(store.store_path, "a correction is due")

    write_appended(store, GROUP, make_synthetic_dataset(slot=1))

    assert (
        store.read_group(GROUP).sizes["epoch"]
        == 2 * (make_synthetic_dataset(slot=0).sizes["epoch"])
    )


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(
            lambda store, tip: store.create_branch("explore", tip), id="create_branch"
        ),
        pytest.param(
            lambda store, tip: store.delete_branch("explore"), id="delete_branch"
        ),
        pytest.param(
            lambda store, tip: store.create_release_tag("v1", tip),
            id="create_release_tag",
        ),
        pytest.param(lambda store, tip: store.delete_tag("v0"), id="delete_tag"),
        pytest.param(lambda store, tip: _add_variable(store), id="add_group_variables"),
        pytest.param(
            lambda store, tip: store.rechunk_group(GROUP, {"sid": 1}),
            id="rechunk_group",
        ),
        pytest.param(
            lambda store, tip: store.expire_old_snapshots(days=7),
            id="expire_old_snapshots",
        ),
        pytest.param(
            lambda store, tip: store.garbage_collect(days=7, dry_run=True),
            id="garbage_collect_dry_run",
        ),
    ],
)
def test_a_branch_tag_or_maintenance_change_to_a_read_only_store_names_the_reason(
    tmp_path, change
):
    store = new_gnss_store(tmp_path / "gnss")
    write_appended(store, GROUP, make_synthetic_dataset(slot=0))
    tip = store.repo.lookup_branch("main")
    store.create_branch("explore", tip)
    store.create_release_tag("v0", tip)
    set_read_only(store.store_path, "published")

    with pytest.raises(StoreReadOnlyError) as refused:
        change(store, tip)

    assert "published" in str(refused.value)
    assert "canvodpy store read-only --path" in str(refused.value)
    assert sorted(store.repo.list_branches()) == ["explore", "main"]
    assert sorted(store.list_tags()) == ["v0"]
