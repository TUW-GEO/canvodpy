"""grid_to_dataset and dataset_to_grid give back the same grid (canvodpy #717)."""

from pathlib import Path

import numpy as np
import polars as pl
import pytest
import xarray as xr
from polars.testing import assert_frame_equal

from canvod.grids import create_hemigrid, dataset_to_grid, grid_to_dataset
from canvod.grids._internal.cell_lookup import cell_lookup

GRID_TYPES = [
    "equal_area",
    "equal_angle",
    "equirectangular",
    "htm",
    "geodesic",
    "healpix",
    "fibonacci",
]


def _build(grid_type: str):
    if grid_type == "healpix":
        pytest.importorskip("healpy")
    return create_hemigrid(grid_type=grid_type, angular_resolution=10.0)


def _directions() -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(717)
    phi = rng.uniform(0, 2 * np.pi, 20_000)
    theta = np.arccos(rng.uniform(0, 1, 20_000))  # uniform over the hemisphere
    return phi, theta


def _through_zarr(ds: xr.Dataset, tmp_path: Path) -> xr.Dataset:
    ds.to_zarr(tmp_path / "grid.zarr", mode="w", consolidated=False)
    return xr.open_zarr(tmp_path / "grid.zarr", consolidated=False).load()


@pytest.mark.parametrize("grid_type", GRID_TYPES)
def test_a_stored_grid_finds_the_same_cells(grid_type: str, tmp_path: Path) -> None:
    grid = _build(grid_type)
    back = dataset_to_grid(_through_zarr(grid_to_dataset(grid), tmp_path))

    phi, theta = _directions()
    np.testing.assert_array_equal(
        cell_lookup(back)(phi, theta), cell_lookup(grid)(phi, theta)
    )


@pytest.mark.parametrize("grid_type", GRID_TYPES)
def test_a_stored_grid_holds_everything(grid_type: str, tmp_path: Path) -> None:
    grid = _build(grid_type)
    back = dataset_to_grid(_through_zarr(grid_to_dataset(grid), tmp_path))

    assert back.grid_type == grid.grid_type
    assert back.metadata == grid.metadata
    assert_frame_equal(back.grid, grid.grid)
    np.testing.assert_array_equal(back.theta_lims, grid.theta_lims)
    for got, want in zip(back.phi_lims, grid.phi_lims, strict=True):
        np.testing.assert_array_equal(got, want)
    for got, want in zip(back.cell_ids, grid.cell_ids, strict=True):
        np.testing.assert_array_equal(got, want)
    np.testing.assert_array_equal(back.get_solid_angles(), grid.get_solid_angles())
    for field in ("vertices", "points_xyz", "vertex_phi", "vertex_theta"):
        want = getattr(grid, field)
        got = getattr(back, field)
        assert (got is None) == (want is None), field
        if want is not None:
            np.testing.assert_array_equal(got, want)
    assert (back.voronoi is None) == (grid.voronoi is None)
    if grid.voronoi is not None:
        np.testing.assert_array_equal(back.voronoi.points, grid.voronoi.points)
        np.testing.assert_array_equal(back.voronoi.vertices, grid.voronoi.vertices)
        assert back.voronoi.regions == [list(r) for r in grid.voronoi.regions]


def test_a_dataset_without_the_whole_grid_is_refused() -> None:
    ds = grid_to_dataset(
        create_hemigrid(grid_type="equal_area", angular_resolution=10.0)
    )
    old = ds.drop_vars([v for v in ds.data_vars if v.startswith("table_")])
    old.attrs.pop("grid_format_version")
    with pytest.raises(ValueError, match=r"before 1\.1\.0"):
        dataset_to_grid(old)


def test_a_cell_table_column_of_text_is_refused() -> None:
    grid = create_hemigrid(grid_type="equal_area", angular_resolution=10.0)
    table = grid.grid.with_columns(pl.lit("x").alias("label"))
    with pytest.raises(ValueError, match="'label'"):
        grid_to_dataset(type(grid)(**{**grid.__dict__, "grid": table}))
