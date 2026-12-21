"""canvod-store: Icechunk storage for GNSS VOD data.

This package provides versioned storage for GNSS VOD data using Icechunk.
Manages both RINEX observation storage and VOD analysis results, and
stores hemisphere grids and the analysis results computed on them.
"""

from importlib.metadata import version as _version

from canvod.store.analysis_storage import AnalysisStorage
from canvod.store.comparison import (
    FLOAT_TOLERANCES,
    VOLATILE_ATTRIBUTES,
    DiffKind,
    StoreComparison,
    compare_stores,
)
from canvod.store.derived import DerivedStoreUpdater, StoreCommit
from canvod.store.grid_storage import (
    add_grid,
    load_grid,
    store_grid,
    write_grid_once,
    write_settings_grid,
)
from canvod.store.maintenance_claim import (
    MachineNameNeededError,
    MaintenanceClaimedError,
    StoreBusyError,
)
from canvod.store.manager import GnssResearchSite
from canvod.store.reader import IcechunkDataReader
from canvod.store.store import (
    MaintenanceOnS3Error,
    MyIcechunkStore,
    create_gnss_store,
    create_vod_store,
    open_gnss_store,
    open_vod_store,
)
from canvod.store.zarr_concurrency import scoped_zarr_concurrency

__version__ = _version("canvod-store")

__all__ = [
    "FLOAT_TOLERANCES",
    "VOLATILE_ATTRIBUTES",
    "AnalysisStorage",
    "DerivedStoreUpdater",
    "DiffKind",
    "GnssResearchSite",
    "IcechunkDataReader",
    "MachineNameNeededError",
    "MaintenanceClaimedError",
    "MaintenanceOnS3Error",
    "MyIcechunkStore",
    "StoreBusyError",
    "StoreCommit",
    "StoreComparison",
    "add_grid",
    "compare_stores",
    "create_gnss_store",
    "create_vod_store",
    "load_grid",
    "open_gnss_store",
    "open_vod_store",
    "scoped_zarr_concurrency",
    "store_grid",
    "write_grid_once",
    "write_settings_grid",
]
