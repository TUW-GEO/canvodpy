"""canvodpy: GNSS Vegetation Optical Depth Analysis.

A modern Python package for processing GNSS data and calculating
vegetation optical depth (VOD) using the tau-omega model.

Quick Start
-----------
**Site processing, from the terminal** (production runs, resumable)::

    canvodpy run

**Site processing, from Python** (same logic as ``canvodpy run``)
    >>> from canvodpy import Site
    >>> site = Site("ExampleSite")
    >>> with site.pipeline() as pipeline:
    ...     units = list(pipeline.run("2025001", "2025001"))  # GNSS, then VOD

Community Extensions
--------------------
Extend canvodpy with custom components using factories:

    >>> from canvodpy import VODFactory
    >>> from my_package import CustomCalculator
    >>> VODFactory.register("custom", CustomCalculator)
    >>> calc = VODFactory.create("custom", **params)

Package Structure
-----------------
- canvod.readers - RINEX file parsing
- canvod.auxiliary - Auxiliary data (ephemeris, clocks)
- canvod.grids - Hemisphere grid structures
- canvod.vod - VOD calculation algorithms
- canvod.viz - 2D/3D visualization
- canvod.store - Icechunk data storage

Configuration
-------------
Site configurations are stored in the ``sites:`` section of
``config/canvod-settings.yaml``.
Default variables and settings are in `globals.py`.

Examples
--------
Process a week, then compute VOD for every configured analysis:
    >>> from canvodpy import Site
    >>> site = Site("ExampleSite")
    >>> with site.pipeline() as pipeline:
    ...     for unit in pipeline.run("2025001", "2025007"):
    ...         print(sorted(unit.days), unit.vod.written)

"""

from canvod.utils.tools import removed
from canvodpy.api import (
    Pipeline,
    Site,
    calculate_vod,
    preview_processing,
    process_date,
)
from canvodpy.demo import demo_data

# Factories (for community extensions)
from canvodpy.factories import (
    AugmentationFactory,
    GridFactory,
    ReaderFactory,
    VODFactory,
    register_plugins,
)

# Logging (for all users)
from canvodpy.logging import get_logger, setup_logging

# VOD computation helper
from canvodpy.vod_computer import VodComputer

# ============================================================================
# Removed in v2.0.0 (ADR 0027). The modules canvodpy.fluent,
# canvodpy.functional and canvodpy.workflow raise when imported; their names
# stay here as stubs, so that importing canvodpy still works.
# ============================================================================

_PIPELINE_AND_VOD = (
    "Use canvodpy.Site(<site>).pipeline() to process data and "
    "canvodpy.Site(<site>).vod to compute VOD instead."
)
_PROCESS = (
    "Use the terminal command `canvodpy run` or "
    "canvodpy.Site(<site>).pipeline().process_date(<date>) instead."
)
_CREATE_GRID = "Use canvod.grids.create_hemigrid() instead."
_ASSIGN_CELLS = "Use canvod.grids.add_cell_ids_to_ds_fast() instead."
_COMPUTE_VOD = (
    "Use the terminal command `canvodpy run` or "
    "canvodpy.Site(<site>).vod.compute_day(<datasets>, <analysis>, "
    "write=False) instead."
)


def _functional(name: str) -> str:
    return (
        f"canvodpy.{name}() (canvodpy.functional) was deprecated in v1.0.0 "
        "and removed in v2.0.0."
    )


@removed(
    "FluentWorkflow was deprecated in v0.4.0 and removed in v2.0.0. "
    + _PIPELINE_AND_VOD
)
class FluentWorkflow:
    """Removed in v2.0.0; raises ``RemovedError``.

    Use ``Site(<site>).pipeline()`` and ``Site(<site>).vod``.
    """


@removed(
    "VODWorkflow was deprecated in v0.4.0 and removed in v2.0.0. " + _PIPELINE_AND_VOD
)
class VODWorkflow:
    """Removed in v2.0.0; raises ``RemovedError``.

    Use ``Site(<site>).pipeline()`` and ``Site(<site>).vod``.
    """


@removed(
    "canvodpy.workflow() returned a FluentWorkflow, which was deprecated in "
    "v0.4.0, and was removed in v2.0.0. " + _PIPELINE_AND_VOD
)
def workflow(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``.

    Use ``Site(<site>).pipeline()`` and ``Site(<site>).vod``.
    """


@removed(f"{_functional('read_rinex')} {_PROCESS}")
def read_rinex(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``."""


@removed(f"{_functional('read_rinex_to_file')} {_PROCESS}")
def read_rinex_to_file(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``."""


@removed(f"{_functional('augment_with_ephemeris')} {_PROCESS}")
def augment_with_ephemeris(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``."""


@removed(f"{_functional('create_grid')} {_CREATE_GRID}")
def create_grid(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``."""


@removed(f"{_functional('create_grid_to_file')} {_CREATE_GRID}")
def create_grid_to_file(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``."""


@removed(f"{_functional('assign_grid_cells')} {_ASSIGN_CELLS}")
def assign_grid_cells(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``."""


@removed(f"{_functional('assign_grid_cells_to_file')} {_ASSIGN_CELLS}")
def assign_grid_cells_to_file(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``."""


@removed(f"{_functional('calculate_vod_to_file')} {_COMPUTE_VOD}")
def calculate_vod_to_file(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``."""


# ============================================================================
# Level 3 API: Re-export subpackages for advanced users
# ============================================================================


# Lazy import subpackages on access to avoid circular dependencies
def __getattr__(name: str):
    """Lazy import subpackages when accessed."""
    _subpackages = {
        "auxiliary": "canvod.auxiliary",
        "grids": "canvod.grids",
        "readers": "canvod.readers",
        "store": "canvod.store",
        "viz": "canvod.viz",
        "vod": "canvod.vod",
    }

    if name in _subpackages:
        import importlib
        import sys

        module = importlib.import_module(_subpackages[name])
        # Cache the imported module (can't use globals() as it's shadowed by canvodpy.globals)
        setattr(sys.modules[__name__], name, module)
        return module

    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# Type-checker stubs so that static analysis tools (CodeQL, mypy, pyright) can
# resolve the subpackage names that are lazily loaded via __getattr__ at runtime.
from typing import TYPE_CHECKING

import structlog

if TYPE_CHECKING:
    import canvod.auxiliary as auxiliary
    import canvod.grids as grids
    import canvod.readers as readers
    import canvod.store as store
    import canvod.viz as viz
    import canvod.vod as vod


# ============================================================================
# Version
# ============================================================================

try:
    from importlib.metadata import version as _pkg_version

    __version__ = _pkg_version("canvodpy")
except Exception:  # pragma: no cover — not installed as a package (rare)
    __version__ = "0.0.0+unknown"

# ============================================================================
# Public API
# ============================================================================

__all__ = [  # noqa: RUF022
    # Version
    "__version__",
    # High-level API (most users)
    "Site",
    "Pipeline",
    # Demo data
    "demo_data",
    # Logging
    "setup_logging",
    "get_logger",
    # Factories (community extensions)
    "ReaderFactory",
    "GridFactory",
    "VODFactory",
    # Subpackages (advanced users — lazy-loaded via __getattr__)
    "readers",
    "auxiliary",
    "grids",
    "vod",
    "viz",
    "store",
]


# ============================================================================
# Auto-register built-in components
# ============================================================================


def _register_builtin_components() -> None:
    """
    Register built-in component implementations.

    Called automatically on package import. Registers the readers
    ``rinex3``, ``rinex3_stripped``, ``rinex2``, ``sbf`` and ``nmea``, the
    grid builders ``equal_area``, ``equal_angle``, ``equirectangular``,
    ``htm``, ``geodesic``, ``healpix`` and ``fibonacci`` (the values of
    :class:`canvod.grids.GridType`, with the builders of
    :data:`canvod.grids.GRID_BUILDERS`, which ``create_hemigrid`` also uses)
    and the VOD calculator ``tau_omega``. All
    of them come from declared dependencies of canvodpy, so a failed
    import raises instead of leaving a component unregistered.
    """
    log = structlog.get_logger(__name__)

    # Set ABC classes for validation
    ReaderFactory._set_abc_class()
    GridFactory._set_abc_class()
    VODFactory._set_abc_class()

    from canvod.grids import GRID_BUILDERS
    from canvod.readers import Rnxv3Obs
    from canvod.readers.nmea import NmeaObs
    from canvod.readers.rinex import Rnxv2Obs, Rnxv3StrippedObs
    from canvod.readers.sbf import SbfReader
    from canvod.vod.calculator import TauOmegaZerothOrder

    ReaderFactory.register("rinex3", Rnxv3Obs)
    ReaderFactory.register("rinex3_stripped", Rnxv3StrippedObs)
    ReaderFactory.register("sbf", SbfReader)
    ReaderFactory.register("rinex2", Rnxv2Obs)
    ReaderFactory.register("nmea", NmeaObs)
    # The same builders create_hemigrid uses, under the values of GridType
    for grid_type, builder in GRID_BUILDERS.items():
        GridFactory.register(grid_type.value, builder)
    VODFactory.register("tau_omega", TauOmegaZerothOrder)

    log.info("builtin_components_registered")


# Auto-register on import; plugins after the built-ins, so a name clash fails
_register_builtin_components()
register_plugins()
