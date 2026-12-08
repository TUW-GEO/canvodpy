"""A gridded store holds the grid of its cell IDs (canvodpy #717)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import icechunk
import numpy as np
import pytest
from _helpers import make_synthetic_dataset, new_gnss_store

from canvod.config.models import GridAssignmentConfig, PreprocessingConfig
from canvod.grids import create_hemigrid
from canvod.grids._internal.cell_lookup import cell_lookup
from canvod.store import (
    compare_stores,
    grid_storage,
    load_grid,
    store_grid,
    write_grid_once,
    write_settings_grid,
)

NAME = "equal_area_10.0deg"


def _settings(grid: bool) -> SimpleNamespace:
    assignment = (
        GridAssignmentConfig(grid_type="equal_area", angular_resolution=10.0)
        if grid
        else None
    )
    preprocessing = PreprocessingConfig(grid_assignment=assignment)
    return SimpleNamespace(
        processing=SimpleNamespace(
            preprocessing=preprocessing,
            model_dump=lambda mode: {
                "preprocessing": preprocessing.model_dump(mode=mode)
            },
        )
    )


@pytest.fixture
def store(tmp_path: Path):
    return new_gnss_store(tmp_path / "site" / "gnss_store")


def _snapshots(store) -> int:
    return len(list(store.repo.ancestry(branch="main")))


@pytest.mark.parametrize("grid_type", ["equal_area", "htm", "geodesic", "fibonacci"])
def test_a_stored_grid_finds_the_same_cells(store, grid_type: str) -> None:
    grid = create_hemigrid(grid_type, angular_resolution=10.0)
    store_grid(grid, store, "g")

    rng = np.random.default_rng(717)
    phi = rng.uniform(0, 2 * np.pi, 5000)
    theta = np.arccos(rng.uniform(0, 1, 5000))
    np.testing.assert_array_equal(
        cell_lookup(load_grid(store, "g"))(phi, theta), cell_lookup(grid)(phi, theta)
    )


def test_a_run_with_grid_assignment_writes_the_grid_once(store) -> None:
    first = write_settings_grid(store, _settings(grid=True))
    before = _snapshots(store)
    second = write_settings_grid(store, _settings(grid=True))

    assert first is not None
    assert second is None
    assert _snapshots(store) == before
    assert (
        load_grid(store, NAME).ncells
        == create_hemigrid("equal_area", angular_resolution=10.0).ncells
    )


def test_a_run_without_grid_assignment_writes_no_grid(store) -> None:
    assert write_settings_grid(store, _settings(grid=False)) is None
    assert "grids" not in store.list_groups()


def test_a_grid_another_run_wrote_meanwhile_is_kept(store, monkeypatch) -> None:
    grid = create_hemigrid("equal_area", angular_resolution=10.0)
    # The other run's commit lands between this run's check and its commit.
    real_store_grid = grid_storage.store_grid

    def racing_store_grid(*args, **kwargs):
        real_store_grid(grid, store, NAME)
        raise icechunk.ConflictError("simulated")  # ty: ignore[call-non-callable]

    monkeypatch.setattr(grid_storage, "store_grid", racing_store_grid)
    assert write_grid_once(grid, store, NAME) is None


def test_the_grids_are_no_data_groups(store) -> None:
    store.write_initial_group(make_synthetic_dataset(0), "canopy_01")
    write_settings_grid(store, _settings(grid=True))

    assert "grids" in store.list_groups()
    assert store.list_data_groups() == ["canopy_01"]


def test_compare_stores_names_a_grid_only_one_store_has(tmp_path: Path) -> None:
    reference = new_gnss_store(tmp_path / "a" / "gnss_store")
    new = new_gnss_store(tmp_path / "b" / "gnss_store")
    write_settings_grid(new, _settings(grid=True))

    report = compare_stores(reference, new)
    assert report.groups_only_in_new == [f"grids/{NAME}"]


def test_compare_stores_compares_the_grids(tmp_path: Path) -> None:
    reference = new_gnss_store(tmp_path / "a" / "gnss_store")
    new = new_gnss_store(tmp_path / "b" / "gnss_store")
    store_grid(create_hemigrid("equal_area", angular_resolution=10.0), reference, "g")
    store_grid(create_hemigrid("equal_area", angular_resolution=10.0), new, "g")
    assert compare_stores(reference, new).differences == []

    store_grid(create_hemigrid("equal_angle", angular_resolution=10.0), new, "g")
    assert any(d.group == "grids/g" for d in compare_stores(reference, new).differences)
