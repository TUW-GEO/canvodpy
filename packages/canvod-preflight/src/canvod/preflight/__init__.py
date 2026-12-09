"""canvod-preflight: the canVOD filename convention.

``CanVODFilename`` parses and builds canonical canVOD filenames, and
``find_overlaps`` finds files whose named time spans overlap. Both are used
by the file discovery of ``canvodpy run``.

The mapping and validation API and the ``canvod-preflight`` command were
removed in v2.0.0 (ADR 0027): their names raise ``RemovedError``. Use
naming recipes (``canvod-filemap``) and ``canvodpy config validate``.
"""

from importlib.metadata import version as _version
from typing import Any

from canvod.utils.tools import RemovedError, removed

# Convention types — needed when callers inspect matched files
from .convention import (
    AgencyId,
    CanVODFilename,
    ContentCode,
    Duration,
    FileType,
    ReceiverType,
    SiteId,
    find_overlaps,
)

__version__ = _version("canvod-preflight")


def _message(name: str, use: str) -> str:
    return f"canvod.preflight.{name} was deprecated in v1.0.0 and removed in v2.0.0. {use}."


@removed(_message("DirectoryLayout", "Use naming recipes (canvod-filemap) instead"))
class DirectoryLayout:
    """Removed in v2.0.0."""


@removed(
    _message("ReceiverNamingConfig", "Use naming recipes (canvod-filemap) instead")
)
class ReceiverNamingConfig:
    """Removed in v2.0.0."""


@removed(_message("SiteNamingConfig", "Use naming recipes (canvod-filemap) instead"))
class SiteNamingConfig:
    """Removed in v2.0.0."""


@removed(_message("FilenameMapper", "Use naming recipes (canvod-filemap) instead"))
class FilenameMapper:
    """Removed in v2.0.0."""


@removed(_message("VirtualFile", "Use naming recipes (canvod-filemap) instead"))
class VirtualFile:
    """Removed in v2.0.0."""


@removed(_message("SourcePattern", "Use naming recipes (canvod-filemap) instead"))
class SourcePattern:
    """Removed in v2.0.0."""


@removed(_message("DataDirectoryValidator", "Use canvodpy config validate instead"))
class DataDirectoryValidator:
    """Removed in v2.0.0."""


@removed(_message("ValidationReport", "Use canvodpy config validate instead"))
class ValidationReport:
    """Removed in v2.0.0."""


@removed(_message("match_pattern", "Use naming recipes (canvod-filemap) instead"))
def match_pattern(*args: Any, **kwargs: Any) -> Any:
    """Removed in v2.0.0."""


def __getattr__(name: str) -> Any:
    if name == "BUILTIN_PATTERNS":
        raise RemovedError(
            _message(name, "Use naming recipes (canvod-filemap) instead")
        )
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "AgencyId",
    "CanVODFilename",
    "ContentCode",
    "DataDirectoryValidator",
    "DirectoryLayout",
    "Duration",
    "FileType",
    "FilenameMapper",
    "ReceiverNamingConfig",
    "ReceiverType",
    "SiteId",
    "SiteNamingConfig",
    "SourcePattern",
    "ValidationReport",
    "VirtualFile",
    "find_overlaps",
    "match_pattern",
]
