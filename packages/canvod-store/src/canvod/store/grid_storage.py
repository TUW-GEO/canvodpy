"""Store hemisphere grids in an Icechunk store and read them back.

A grid is written to the ``grids/<grid_name>`` group of the store as an
xarray Dataset (``canvod.grids.grid_to_dataset``): the cell centers,
vertices and solid angles, for plotting, and everything else the grid
holds, so that :func:`load_grid` gives back the same grid for every grid
type.

A run with grid assignment writes the grid of its settings into every store
it writes cell IDs to, once (:func:`write_settings_grid`); the group name is
the suffix of the variable: ``cell_id_equal_area_2.0deg`` has its grid in
``grids/equal_area_2.0deg``. :func:`add_grid` writes the grids of a store
whose data were assigned to cells before runs wrote them.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import icechunk
import numpy as np
import structlog
import xarray as xr
import zarr
from zarr.errors import GroupNotFoundError

from canvod.grids import (
    add_cell_ids_to_ds_fast,
    create_hemigrid,
    dataset_to_grid,
    grid_name,
    grid_to_dataset,
)
from canvod.grids._internal.grid_dataset import has_grid_variables
from canvod.grids.core import GridData
from canvod.store.day_blocks import data_groups
from canvod.store_metadata.io import commit_with_rebase

if TYPE_CHECKING:
    from canvod.store.store import MyIcechunkStore

logger = structlog.get_logger(__name__)

#: The group that holds the grids of a store.
GRIDS_GROUP = "grids"
#: The variable that holds the cell IDs of the grid ``<name>``.
CELL_ID_PREFIX = "cell_id_"
#: Observations per group that :func:`add_grid` assigns again to check the grid.
_CHECKED_EPOCHS = 2880


def store_grid(
    grid: GridData,
    store: MyIcechunkStore,
    grid_name: str,
    *,
    branch: str = "main",
    config: Any = None,
) -> str:
    """Write ``grid`` to ``grids/<grid_name>`` in a commit of its own.

    Replaces a grid stored under that name, unless a data group holds
    ``cell_id_<grid_name>``: those cell IDs refer to the stored grid, so it
    is never replaced. To write a grid only when the store doesn't have it
    yet, use :func:`write_grid_once`.

    Parameters
    ----------
    grid : GridData
        Hemisphere grid instance to store.
    store : MyIcechunkStore
        Icechunk store to write to.
    grid_name : str
        Name of the grid (:func:`canvod.grids.grid_name`), e.g.
        ``'equal_area_2.0deg'``. A grid the store's data were assigned to
        must have the suffix of their ``cell_id_<grid_name>`` variable.
    branch : str, default "main"
        Branch to write to.
    config : optional
        The run's settings, recorded with the commit as every run's commit.

    Returns
    -------
    str
        Snapshot ID from the commit.

    Raises
    ------
    ValueError
        If the store holds the grid and a data group holds its cell IDs.

    Examples
    --------
    >>> from canvod.grids import create_hemigrid, grid_name
    >>> from canvod.store import store_grid
    >>> grid = create_hemigrid(angular_resolution=2.0, grid_type='equal_area')
    >>> snapshot_id = store_grid(grid, my_store, grid_name('equal_area', 2.0))

    """
    snapshot_id = _write_grid(
        grid, store, grid_name, branch=branch, config=config, keep_stored=False
    )
    if snapshot_id is None:  # keep_stored=False always commits
        msg = f"The grid {grid_name} was not written"
        raise RuntimeError(msg)
    return snapshot_id


def _write_grid(
    grid: GridData,
    store: MyIcechunkStore,
    grid_name: str,
    *,
    branch: str,
    config: Any,
    keep_stored: bool,
) -> str | None:
    """Write ``grid`` to ``grids/<grid_name>`` in a commit of its own.

    The store is checked in the writing session: a grid committed before
    it opened is seen there, one committed after makes the commit conflict.
    A stored grid is kept with ``keep_stored`` (``None`` is returned), and
    is never replaced while a data group holds its cell IDs.
    """
    from icechunk.xarray import to_icechunk

    group_path = f"{GRIDS_GROUP}/{grid_name}"
    with store.writable_session(branch) as session:
        if _grid_in(session.store, grid_name):
            if keep_stored:
                return None
            users = _groups_with_cells(session.store, grid_name)
            if users:
                msg = (
                    f"The store's grid {grid_name} is not replaced: the groups "
                    f"{users} hold {CELL_ID_PREFIX}{grid_name}, which refer to it"
                )
                raise ValueError(msg)
        to_icechunk(grid_to_dataset(grid), session, group=group_path, mode="w")
        snapshot_id = commit_with_rebase(
            session,
            f"Stored {grid_name} grid structure",
            store_path=store.store_path,
            config=config,
        )

    logger.info(
        "grid_stored",
        group=group_path,
        snapshot=snapshot_id,
        ncells=grid.ncells,
        grid_type=grid.grid_type,
    )
    return snapshot_id


def _grid_in(zarr_store: Any, grid_name: str) -> bool:
    """Whether ``zarr_store`` (a session's store) holds the grid."""
    try:
        root = zarr.open_group(zarr_store, mode="r")
    except FileNotFoundError, GroupNotFoundError:
        return False
    return f"{GRIDS_GROUP}/{grid_name}" in root


def grid_stored(store: MyIcechunkStore, grid_name: str, branch: str = "main") -> bool:
    """Whether the store holds the grid ``grid_name`` on ``branch``."""
    with store.readonly_session(branch) as session:
        return _grid_in(session.store, grid_name)


def _groups_with_cells(zarr_store: Any, grid_name: str) -> list[str]:
    """The data groups of ``zarr_store`` that hold ``cell_id_<grid_name>``."""
    variable = f"{CELL_ID_PREFIX}{grid_name}"
    root = zarr.open_group(zarr_store, mode="r")
    return [
        group
        for group in data_groups(zarr_store)
        if isinstance(member := root[group], zarr.Group)
        and variable in set(member.array_keys())
    ]


def write_grid_once(
    grid: GridData,
    store: MyIcechunkStore,
    grid_name: str,
    *,
    branch: str = "main",
    config: Any = None,
) -> str | None:
    """Write ``grid`` to ``grids/<grid_name>`` unless the store has it.

    The grid goes into a commit of its own, before the data: the writes of
    a run's data, in parallel sessions merged afterwards, then never touch
    the grid. Two runs that start on a store without the grid may both
    write it: the second finds the grid in its writing session, or its
    commit conflicts and it finds the grid then; either way it goes on and
    replaces nothing.

    Returns
    -------
    str | None
        Snapshot ID of the new commit; ``None`` if the store had the grid.
    """
    if grid_stored(store, grid_name, branch):
        return None
    try:
        return _write_grid(
            grid, store, grid_name, branch=branch, config=config, keep_stored=True
        )
    except icechunk.ConflictError, icechunk.RebaseFailedError:
        if grid_stored(store, grid_name, branch):
            return None
        raise


def _grid_assignment(config: Any) -> Any:
    """The enabled grid assignment of ``config``; ``None`` without one."""
    preprocessing = config.processing.preprocessing
    assignment = None if preprocessing is None else preprocessing.grid_assignment
    if assignment is None or not assignment.enabled:
        return None
    return assignment


def write_settings_grid(
    store: MyIcechunkStore, config: Any, branch: str = "main"
) -> str | None:
    """Write the grid of the run's grid assignment into ``store``, once.

    The step a run takes after giving the store its metadata and before
    writing data, for the GNSS store and the VOD store: every store that
    gets ``cell_id_<grid_name>`` holds ``grids/<grid_name>``. Nothing is
    written without grid assignment, or when the store has the grid.

    Returns
    -------
    str | None
        Snapshot ID of the new commit; ``None`` if nothing was written.
    """
    assignment = _grid_assignment(config)
    if assignment is None:
        return None
    name = grid_name(assignment.grid_type, assignment.angular_resolution)
    if grid_stored(store, name, branch):
        return None
    grid = create_hemigrid(
        assignment.grid_type, angular_resolution=assignment.angular_resolution
    )
    return write_grid_once(grid, store, name, branch=branch, config=config)


def load_grid(
    store: MyIcechunkStore,
    grid_name: str,
    branch: str = "main",
) -> GridData:
    """Read the grid ``grids/<grid_name>`` of a store.

    A grid written by canvod-store 2.0.0 or later comes back whole: it
    finds the same cell for every direction as the grid that was written,
    for every grid type. A grid written before holds only the cell centers
    and vertices: the grid read from it finds cells for the ring grids
    (``equal_area``, ``equal_angle``, ``equirectangular``) only.

    Parameters
    ----------
    store : MyIcechunkStore
        Icechunk store to read from.
    grid_name : str
        Name of the grid, e.g. ``'equal_area_2.0deg'``.
    branch : str, default "main"
        Branch to read.

    Returns
    -------
    GridData
        The grid.

    Examples
    --------
    >>> from canvod.store import load_grid
    >>> grid = load_grid(my_store, 'equal_area_2.0deg')
    >>> print(f"Loaded {grid.ncells} cells")

    """
    group_path = f"{GRIDS_GROUP}/{grid_name}"
    with store.readonly_session(branch) as session:
        ds_grid = xr.open_zarr(
            session.store, group=group_path, consolidated=False
        ).load()
    if has_grid_variables(ds_grid):
        grid = dataset_to_grid(ds_grid)
        logger.info(
            "grid_loaded",
            group=group_path,
            ncells=grid.ncells,
            grid_type=grid.grid_type,
        )
        return grid
    return _legacy_grid(ds_grid, grid_name, group_path)


def _grid_settings(store: MyIcechunkStore, group: str, branch: str) -> list[dict]:
    """The settings of every grid assignment in the records of ``group``."""
    from canvod.config.models import preprocessing_settings, vod_preprocessing_settings

    settings_of = (
        vod_preprocessing_settings
        if store.store_type == "vod_store"
        else preprocessing_settings
    )
    found = []
    for record in store.preprocessing_records(group, branch=branch):
        for step in settings_of(record):
            if step["op"] == "grid_assign" and step["settings"] not in found:
                found.append(step["settings"])
    return found


def add_grid(store: MyIcechunkStore, branch: str = "main") -> list[str]:
    """Write the grids of a store whose data were assigned to grid cells.

    For stores written before runs wrote the grid: for every
    ``cell_id_<grid_name>`` variable of a data group that the store has no
    grid for, the grid is built again from the settings in the group's
    preprocessing record. Before it is written, the observations of the
    group's first epochs that have cell IDs are assigned to its cells
    again; the grid is written only if they get the cells the store holds.

    Parameters
    ----------
    store : MyIcechunkStore
        GNSS or VOD store, opened with settings (it is written to).
    branch : str, default "main"
        Branch to read and write.

    Returns
    -------
    list[str]
        The names of the grids written.

    Raises
    ------
    ValueError
        If no preprocessing record names the settings of a grid, they
        name several, no observation of the group has a cell ID to check
        the grid with, or the grid built from them assigns the stored
        observations to other cells.
    """
    written: list[str] = []
    for group in store.list_data_groups(branch):
        ds = store.read_group(group, branch=branch)
        for variable in sorted(str(v) for v in ds.data_vars):
            if not variable.startswith(CELL_ID_PREFIX):
                continue
            name = variable.removeprefix(CELL_ID_PREFIX)
            if name in written or grid_stored(store, name, branch):
                continue
            candidates = [
                s
                for s in _grid_settings(store, group, branch)
                if grid_name(s["grid_type"], s["angular_resolution"]) == name
            ]
            if len(candidates) != 1:
                msg = (
                    f"Group '{group}' has {variable}, but its preprocessing "
                    f"records name {len(candidates)} grid assignments with "
                    "these settings, not one: the grid can't be built again"
                )
                raise ValueError(msg)
            settings = candidates[0]
            grid = create_hemigrid(
                settings["grid_type"],
                angular_resolution=settings["angular_resolution"],
            )
            _check_cells(ds, variable, grid, group)
            store_grid(grid, store, name, branch=branch)
            written.append(name)
    return written


def _check_cells(ds: xr.Dataset, variable: str, grid: GridData, group: str) -> None:
    """Refuse a grid that assigns stored observations to other cells.

    The check starts at the group's first epoch with a cell ID: the
    epochs before it (padding, no satellite above the horizon) would let
    any grid pass. The observations are assigned again as a run assigns
    them, with :func:`canvod.grids.add_cell_ids_to_ds_fast`.
    """
    assigned = np.asarray(ds[variable].notnull().any("sid").values)
    if not assigned.any():
        msg = (
            f"Group '{group}' has {variable}, but no observation has a cell "
            "ID: the grid built again can't be checked, so it is not written"
        )
        raise ValueError(msg)
    start = int(np.argmax(assigned))
    head = ds[["phi", "theta", variable]].isel(
        epoch=slice(start, start + _CHECKED_EPOCHS)
    )
    name = variable.removeprefix(CELL_ID_PREFIX)
    again = add_cell_ids_to_ds_fast(head[["phi", "theta"]], grid, name)[variable]
    stored = np.asarray(head[variable].transpose("epoch", "sid").values, dtype=float)
    again = np.asarray(again.transpose("epoch", "sid").values, dtype=float)
    differ = ~((again == stored) | (np.isnan(again) & np.isnan(stored)))
    if differ.any():
        msg = (
            f"The grid built again for {variable} of group '{group}' assigns "
            f"{int(differ.sum())} of {differ.size} stored observations to other "
            "cells: it is not the grid the data were assigned to, so it is "
            "not written"
        )
        raise ValueError(msg)


def _legacy_grid(ds_grid: xr.Dataset, grid_name: str, group_path: str) -> GridData:
    """The grid from a group written before canvod-store 2.0.0.

    Such a group holds the cell centers and vertices only: the grid finds
    cells for the ring grids only.
    """
    import polars as pl

    # Extract metadata (support both old and new attr names)
    grid_type = ds_grid.attrs.get("grid_type")
    angular_resolution = ds_grid.attrs.get(
        "angular_resolution_deg",
        ds_grid.attrs.get("angular_resolution", 0.0),
    )
    cutoff_theta = ds_grid.attrs.get(
        "cutoff_theta_deg",
        ds_grid.attrs.get("cutoff_theta", 0.0),
    )

    if not grid_type:
        raise ValueError(f"Grid '{grid_name}' missing grid_type attribute")

    # Reconstruct grid DataFrame from cell centers
    cell_phi = ds_grid["cell_phi"].values
    cell_theta = ds_grid["cell_theta"].values
    n_cells = len(cell_phi)

    # Build basic grid DataFrame
    grid_data: dict[str, Any] = {
        "cell_id": np.arange(n_cells),
        "phi": cell_phi,
        "theta": cell_theta,
    }

    # Add grid-type-specific columns
    if grid_type in ("equal_area", "equal_angle", "equirectangular"):
        # Reconstruct boundaries from vertices
        vertices_phi = ds_grid["vertices_phi"].values
        vertices_theta = ds_grid["vertices_theta"].values

        phi_min = vertices_phi[:, 0]  # All 4 vertices are corners
        phi_max = vertices_phi[:, 1]
        theta_min = vertices_theta[:, 0]
        theta_max = vertices_theta[:, 2]

        grid_data.update(
            {
                "phi_min": phi_min,
                "phi_max": phi_max,
                "theta_min": theta_min,
                "theta_max": theta_max,
            }
        )

    elif grid_type == "htm":
        # Reconstruct HTM vertices from spherical to Cartesian
        vertices_phi = ds_grid["vertices_phi"].values
        vertices_theta = ds_grid["vertices_theta"].values

        htm_v0 = []
        htm_v1 = []
        htm_v2 = []

        for i in range(n_cells):
            vertices = []
            for j in range(3):
                phi_v = vertices_phi[i, j]
                theta_v = vertices_theta[i, j]
                x = np.sin(theta_v) * np.cos(phi_v)
                y = np.sin(theta_v) * np.sin(phi_v)
                z = np.cos(theta_v)
                vertices.append([x, y, z])

            htm_v0.append(vertices[0])
            htm_v1.append(vertices[1])
            htm_v2.append(vertices[2])

        grid_data.update(
            {
                "htm_vertex_0": htm_v0,
                "htm_vertex_1": htm_v1,
                "htm_vertex_2": htm_v2,
            }
        )

    # Create Polars DataFrame
    df_grid = pl.DataFrame(grid_data)

    # Reconstruct theta_lims, phi_lims, and cell_ids from grid
    # These are required for GridData but not critical for basic usage
    unique_theta = sorted(df_grid["theta"].unique().to_list())
    theta_lims = np.array(unique_theta)

    # Group cells by theta bin
    phi_lims_list = []
    cell_ids_list = []
    for theta_val in unique_theta:
        theta_cells = df_grid.filter(pl.col("theta") == theta_val)
        phi_vals = sorted(theta_cells["phi"].to_list())
        cell_ids = theta_cells["cell_id"].to_list()

        phi_lims_list.append(np.array(phi_vals))
        cell_ids_list.append(np.array(cell_ids))

    # Create GridData instance
    grid = GridData(
        grid=df_grid,
        theta_lims=theta_lims,
        phi_lims=phi_lims_list,
        cell_ids=cell_ids_list,
        grid_type=grid_type,
        metadata={
            "angular_resolution": angular_resolution,
            "cutoff_theta": cutoff_theta,
            "phi_rotation": ds_grid.attrs.get("phi_rotation_deg", 0.0),
        },
    )

    logger.info(
        "grid_loaded",
        group=group_path,
        ncells=grid.ncells,
        grid_type=grid.grid_type,
    )

    return grid
