"""Everything a ``GridData`` holds, as variables and attributes of a Dataset.

``grid_to_dataset`` adds these to the cell centers, vertices and solid
angles it writes for plotting, so that ``dataset_to_grid`` gives back the
same grid: the same cell table (every column, with its type), band limits,
shared vertices, point cloud and Voronoi tessellation. A grid read back
finds the same cell for every direction as the grid that was written, for
every grid type.

Layout
------
* ``table_<column>(cell_id)``: a column of the cell table. A list column
  is ``table_<column>(cell_id, <column>_item)``, padded with NaN (floats)
  or -1 (integers), with its lengths in ``table_<column>_length(cell_id)``.
* ``theta_lims``, ``phi_lims``, ``band_cell_ids``: the band limits and the
  cell IDs per band (lists of arrays: padded, with their lengths).
* ``shared_vertices``, ``points_xyz``, ``vertex_phi``, ``vertex_theta``:
  the optional arrays of ``GridData``, when the grid has them.
* ``voronoi_points``, ``voronoi_vertices``, ``voronoi_regions``: the
  Voronoi tessellation of a Fibonacci grid.
* Attributes ``grid_format_version``, ``grid_table_columns`` (name and
  type of each column, in order), ``grid_metadata`` (JSON),
  ``grid_solid_angles_given``, and ``voronoi_radius``/``voronoi_center``.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

import numpy as np
import polars as pl
import xarray as xr

from canvod.grids.core import GridData

#: Version of the layout above; ``dataset_to_grid`` refuses other versions.
GRID_FORMAT_VERSION = 1

_OPTIONAL_ARRAYS = {
    "vertices": "shared_vertices",
    "points_xyz": "points_xyz",
    "vertex_phi": "vertex_phi",
    "vertex_theta": "vertex_theta",
}


def _pad(rows: Sequence[Any], name: str) -> tuple[np.ndarray, np.ndarray]:
    """Ragged rows as one padded 2-D array and the length of each row."""
    arrays = [np.asarray(row if row is not None else []) for row in rows]
    lengths = np.array([len(a) for a in arrays], dtype=np.int64)
    width = int(lengths.max()) if len(arrays) else 0
    kinds = {a.dtype.kind for a in arrays if len(a)}
    if kinds <= {"i", "u"}:
        out = np.full((len(arrays), width), -1, dtype=np.int64)
    elif kinds <= {"i", "u", "f"}:
        out = np.full((len(arrays), width), np.nan, dtype=np.float64)
    else:
        raise ValueError(f"{name}: only numbers can be stored, not {sorted(kinds)}")
    for i, a in enumerate(arrays):
        out[i, : len(a)] = a
    return out, lengths


def _unpad(values: np.ndarray, lengths: np.ndarray) -> list[np.ndarray]:
    return [values[i, : int(n)] for i, n in enumerate(lengths)]


def _array_dims(name: str, array: np.ndarray) -> list[str]:
    return [f"{name}_{axis}" for axis in range(array.ndim)]


def grid_variables(grid: GridData) -> tuple[dict[str, Any], dict[str, Any]]:
    """The variables and attributes that hold all of ``grid``."""
    variables: dict[str, Any] = {}
    columns = []
    for name, dtype in grid.grid.schema.items():
        series = grid.grid[name]
        if isinstance(dtype, pl.List):
            values, lengths = _pad(series.to_list(), name)
            variables[f"table_{name}"] = (["cell_id", f"{name}_item"], values)
            variables[f"table_{name}_length"] = (["cell_id"], lengths)
        elif dtype.is_numeric() or dtype == pl.Boolean:
            variables[f"table_{name}"] = (["cell_id"], series.to_numpy())
        else:
            raise ValueError(
                f"The cell table column {name!r} ({dtype}) can't be stored: "
                "only numbers and lists of numbers can"
            )
        columns.append([name, str(dtype)])

    variables["theta_lims"] = (["theta_lim"], np.asarray(grid.theta_lims))
    for name, rows, band_dim in (
        ("phi_lims", grid.phi_lims, "phi_band"),
        ("band_cell_ids", grid.cell_ids, "id_band"),
    ):
        values, lengths = _pad(rows, name)
        variables[name] = ([band_dim, f"{name}_item"], values)
        variables[f"{name}_length"] = ([band_dim], lengths)

    for field, name in _OPTIONAL_ARRAYS.items():
        array = getattr(grid, field)
        if array is not None:
            array = np.asarray(array)
            variables[name] = (_array_dims(name, array), array)

    attrs: dict[str, Any] = {
        "grid_format_version": GRID_FORMAT_VERSION,
        "grid_table_columns": json.dumps(columns),
        "grid_metadata": json.dumps(grid.metadata or {}, sort_keys=True),
        "grid_solid_angles_given": int(grid.solid_angles is not None),
    }

    voronoi = grid.voronoi
    if voronoi is not None:
        variables["voronoi_points"] = (
            ["voronoi_point", "xyz"],
            np.asarray(voronoi.points),
        )
        variables["voronoi_vertices"] = (
            ["voronoi_vertex", "xyz"],
            np.asarray(voronoi.vertices),
        )
        values, lengths = _pad(voronoi.regions, "voronoi_regions")
        variables["voronoi_regions"] = (
            ["voronoi_point", "voronoi_region_item"],
            values,
        )
        variables["voronoi_regions_length"] = (["voronoi_point"], lengths)
        attrs["voronoi_radius"] = float(voronoi.radius)
        attrs["voronoi_center"] = json.dumps(np.asarray(voronoi.center).tolist())

    return variables, attrs


def _table(ds: xr.Dataset) -> pl.DataFrame:
    columns = []
    for name, dtype_name in json.loads(ds.attrs["grid_table_columns"]):
        values = ds[f"table_{name}"].values
        if dtype_name.startswith("List("):
            rows = _unpad(values, ds[f"table_{name}_length"].values)
            inner = pl.Int64 if dtype_name == "List(Int64)" else pl.Float64
            series = pl.Series(name, [r.tolist() for r in rows], dtype=pl.List(inner))
        else:
            series = pl.Series(name, values)
        if str(series.dtype) != dtype_name:
            raise ValueError(
                f"The stored cell table column {name!r} reads back as "
                f"{series.dtype}, not {dtype_name}"
            )
        columns.append(series)
    return pl.DataFrame(columns)


def _voronoi(ds: xr.Dataset) -> Any:
    """The stored tessellation, with its vertices and regions as stored."""
    from scipy.spatial import SphericalVoronoi

    voronoi = SphericalVoronoi(
        ds["voronoi_points"].values,
        radius=ds.attrs["voronoi_radius"],
        center=np.asarray(json.loads(ds.attrs["voronoi_center"])),
        threshold=1e-10,
    )
    voronoi.vertices = ds["voronoi_vertices"].values
    voronoi.regions = [
        r.astype(int).tolist()
        for r in _unpad(
            ds["voronoi_regions"].values, ds["voronoi_regions_length"].values
        )
    ]
    return voronoi


def has_grid_variables(ds: xr.Dataset) -> bool:
    """Whether ``ds`` holds a whole grid (written by this module)."""
    return "grid_format_version" in ds.attrs


def grid_from_variables(ds: xr.Dataset) -> GridData:
    """The grid whose variables ``grid_variables`` wrote into ``ds``."""
    version = ds.attrs["grid_format_version"]
    if version != GRID_FORMAT_VERSION:
        raise ValueError(
            f"The grid is stored in layout version {version}; this canvod-grids "
            f"reads version {GRID_FORMAT_VERSION}"
        )
    optional = {
        field: ds[name].values
        for field, name in _OPTIONAL_ARRAYS.items()
        if name in ds.variables
    }
    return GridData(
        grid=_table(ds),
        theta_lims=ds["theta_lims"].values,
        phi_lims=_unpad(ds["phi_lims"].values, ds["phi_lims_length"].values),
        cell_ids=[
            ids.astype(np.int64)
            for ids in _unpad(
                ds["band_cell_ids"].values, ds["band_cell_ids_length"].values
            )
        ],
        grid_type=ds.attrs["grid_type"],
        solid_angles=(
            ds["solid_angle"].values if ds.attrs["grid_solid_angles_given"] else None
        ),
        metadata=json.loads(ds.attrs["grid_metadata"]),
        voronoi=_voronoi(ds) if "voronoi_points" in ds.variables else None,
        **optional,
    )
