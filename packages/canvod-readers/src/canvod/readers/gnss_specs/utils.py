"""Utility functions for RINEX readers."""

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

from canvod.utils.tools import deprecated, removed


@deprecated(
    "`canvod.readers.gnss_specs.utils.get_version_from_pyproject` returns the "
    "version of canvod-readers, not that of canvodpy, and will be removed with "
    "the next major version. Use `canvod.utils.tools.canvodpy_version` instead."
)
def get_version_from_pyproject(pyproject_path: Path | None = None) -> str:
    """Get the installed version of canvod-readers.

    Parameters
    ----------
    pyproject_path : Path, optional
        Ignored. Kept for backwards compatibility.

    Returns
    -------
    str
        Version string from installed package metadata, or ``"unknown"``
        if the package is not installed in the active environment.

    """
    try:
        return version("canvod-readers")
    except PackageNotFoundError:
        return "unknown"


@removed(
    "`canvod.readers.gnss_specs.utils.file_hash` was deprecated in v1.0.0 and removed"
    " in v2.0.0. Use `canvod.utils.tools.file_hash` instead."
)
def file_hash(*args: Any, **kwargs: Any) -> Any:
    """Removed in v2.0.0. Use `canvod.utils.tools.file_hash` instead."""


@removed(
    "`canvod.readers.gnss_specs.utils.isfloat` was deprecated in v1.0.0 and removed "
    "in v2.0.0. Use `canvod.utils.tools.isfloat` instead."
)
def isfloat(*args: Any, **kwargs: Any) -> Any:
    """Removed in v2.0.0. Use `canvod.utils.tools.isfloat` instead."""
