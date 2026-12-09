"""Tests for assigning the data already in a store group to grid cells (A22).

Covers the two cases of adding cells to stored data: all data at once, and
data appended afterwards by a run, which must carry the same cells.
"""

from __future__ import annotations

import numpy as np
import pytest
import xarray as xr

from canvod.config.models import (
    GridAssignmentConfig,
    PreprocessingConfig,
    PreprocessingMismatchError,
)
from canvod.grids import add_cell_ids_to_ds_fast, create_hemigrid
from canvod.ops import assign_grid_cells_in_store, preprocess_files
from canvod.store import add_grid, grid_storage, load_grid, open_gnss_store
from canvod.store.prepare import GroupVariablesMismatchError
from canvod.store_metadata.testing import create_test_store, give_test_metadata

_GROUP = "canopy_01"
_CELLS = "cell_id_equal_area_10.0deg"
_GRID = PreprocessingConfig(
    grid_assignment=GridAssignmentConfig(
        grid_type="equal_area", angular_resolution=10.0
    )
)


def _file(day: int, preprocessing: PreprocessingConfig | None) -> xr.Dataset:
    """One file of a day, preprocessed as a run with ``preprocessing`` does."""
    rng = np.random.default_rng(day)
    n, sids = 6, ["G01|L1|C", "G02|L1|C", "G05|L1|C"]
    epochs = np.datetime64(f"2025-01-0{day}T00:00:00", "ns") + np.arange(
        n
    ) * np.timedelta64(5, "s")
    ds = xr.Dataset(
        {
            "SNR": (("epoch", "sid"), rng.uniform(20, 50, (n, 3))),
            "phi": (("epoch", "sid"), rng.uniform(0, 2 * np.pi, (n, 3))),
            "theta": (("epoch", "sid"), rng.uniform(0, np.pi / 2.2, (n, 3))),
        },
        coords={"epoch": ("epoch", epochs, {"time_system": "GPS"}), "sid": sids},
        attrs={"File Hash": f"hash{day}"},
    )
    [(_, out)] = preprocess_files([(f"day{day}", ds)], preprocessing)
    return out


def _write(store, ds: xr.Dataset) -> None:
    """Write one file into the block of its day, with its log-book row."""
    from canvod.store.day_blocks import add_day_block, write_file_region
    from canvod.store_metadata.io import commit_with_rebase

    day = ds["epoch"].values[0].astype("M8[D]")
    with store.writable_session("main") as session:
        add_day_block(session, _GROUP, day, 5.0, template=ds)
        region = write_file_region(session, _GROUP, ds)
        store.append_metadata_bulk(
            _GROUP,
            [
                {
                    "fname": f"/data/day{day}.rnx",
                    "rinex_hash": ds.attrs["File Hash"],
                    "start": region.start,
                    "end": region.end,
                    "epochs": region.epochs,
                    "dataset_attrs": ds.attrs,
                    "exists": False,
                    "rel_path": f"data/day{day}.rnx",
                    "canonical_name": "",
                    "physical_path": f"/data/day{day}.rnx",
                    "action": "initial",
                    "write_strategy": "skip",
                    "run_id": "",
                    "commit_msg": "",
                    "snapshot_id": "",
                }
            ],
            session=session,
        )
        commit_with_rebase(
            session, f"day {day}", store_path=store.store_path, config=store.settings
        )


@pytest.fixture
def store(tmp_path):
    store = open_gnss_store(create_test_store(tmp_path / "site" / "gnss_store"))
    give_test_metadata(store.store_path)
    _write(store, _file(1, None))
    _write(store, _file(2, None))
    return store


def test_assigns_all_stored_observations(store) -> None:
    rows_before = store.metadata_row_count(_GROUP)

    assign_grid_cells_in_store(store, _GROUP, "equal_area", 10.0)

    group = store.read_group(_GROUP).compute()
    grid = create_hemigrid("equal_area", angular_resolution=10.0)
    expected = add_cell_ids_to_ds_fast(group[["phi", "theta"]], grid, "x")
    np.testing.assert_array_equal(group[_CELLS].values, expected["cell_id_x"].values)
    assert store.metadata_row_count(_GROUP) == rows_before + 1


def test_run_with_the_same_grid_appends(store) -> None:
    assign_grid_cells_in_store(store, _GROUP, "equal_area", 10.0)
    new = _file(3, _GRID)

    store.check_preprocessing_matches(_GROUP, new)
    _write(store, new)

    group = store.read_group(_GROUP)
    assert group[_CELLS].shape == group["SNR"].shape
    cells = group[_CELLS].sel(epoch=new["epoch"].values)
    assert np.isfinite(cells.values).all()


def test_run_without_the_grid_refused(store) -> None:
    assign_grid_cells_in_store(store, _GROUP, "equal_area", 10.0)
    new = _file(3, None)

    with pytest.raises(PreprocessingMismatchError):
        store.check_preprocessing_matches(_GROUP, new)
    with pytest.raises(GroupVariablesMismatchError):
        _write(store, new)


def test_second_assignment_of_the_same_grid_refused(store) -> None:
    assign_grid_cells_in_store(store, _GROUP, "equal_area", 10.0)
    with pytest.raises(ValueError, match="already has"):
        assign_grid_cells_in_store(store, _GROUP, "equal_area", 10.0)


def _drop_grids(store) -> None:
    """The store as one written before stores held their grid."""
    import zarr

    from canvod.store_metadata.io import commit_with_rebase

    with store.writable_session() as session:
        del zarr.open_group(session.store, mode="a")["grids"]
        commit_with_rebase(session, "drop the grids", store_path=store.store_path)


def test_assignment_writes_the_grid(store) -> None:
    assign_grid_cells_in_store(store, _GROUP, "equal_area", 10.0)

    grid = load_grid(store, _CELLS.removeprefix("cell_id_"))
    assert grid.ncells == create_hemigrid("equal_area", angular_resolution=10.0).ncells


def test_add_grid_writes_the_grid_of_an_older_store(store) -> None:
    assign_grid_cells_in_store(store, _GROUP, "equal_area", 10.0)
    _drop_grids(store)

    assert add_grid(store) == ["equal_area_10.0deg"]
    assert add_grid(store) == []
    assert load_grid(store, "equal_area_10.0deg").grid_type == "equal_area"


def test_add_grid_refuses_a_grid_that_assigns_other_cells(store, monkeypatch) -> None:
    assign_grid_cells_in_store(store, _GROUP, "equal_area", 10.0)
    _drop_grids(store)
    other = create_hemigrid("equal_angle", angular_resolution=10.0)
    monkeypatch.setattr(grid_storage, "create_hemigrid", lambda *a, **k: other)

    with pytest.raises(ValueError, match="other cells"):
        add_grid(store)
    assert "grids" not in store.list_groups()


def _without_cells_before(store, monkeypatch, epochs: int | None) -> None:
    """Let add_grid read the group padded in its first ``epochs`` (all: None).

    Padded epochs have no direction and no cell ID.
    """
    real = store.read_group

    def read_group(group, **kwargs):
        ds = real(group, **kwargs).compute()
        n = epochs if epochs is not None else ds.sizes["epoch"]
        padded = {}
        for name in ("phi", "theta", _CELLS):
            values = ds[name].copy()
            values[:n] = np.nan
            padded[name] = values
        return ds.assign(padded)

    monkeypatch.setattr(store, "read_group", read_group)


def test_add_grid_refuses_a_group_without_cell_ids(store, monkeypatch) -> None:
    assign_grid_cells_in_store(store, _GROUP, "equal_area", 10.0)
    _drop_grids(store)
    _without_cells_before(store, monkeypatch, None)

    with pytest.raises(ValueError, match="no observation has a cell ID"):
        add_grid(store)
    assert "grids" not in store.list_groups()


def test_add_grid_checks_from_the_first_epoch_with_cell_ids(store, monkeypatch) -> None:
    assign_grid_cells_in_store(store, _GROUP, "equal_area", 10.0)
    _drop_grids(store)
    _without_cells_before(store, monkeypatch, 6)  # the first day
    # Checking the first 6 epochs only would compare padding with padding.
    monkeypatch.setattr(grid_storage, "_CHECKED_EPOCHS", 6)
    other = create_hemigrid("equal_angle", angular_resolution=10.0)
    monkeypatch.setattr(grid_storage, "create_hemigrid", lambda *a, **k: other)

    with pytest.raises(ValueError, match="other cells"):
        add_grid(store)
