"""
Utility tools for canVODpy packages.

This module provides common utilities used across all canVODpy packages:
- Version management
- Date/time utilities for GNSS data
- Validation helpers
- File hashing
- Deprecation warnings and stubs for removed code

Examples
--------
>>> from canvod.utils.tools import canvodpy_version
>>> version = canvodpy_version()

>>> from canvod.utils.tools import YYYYDOY
>>> date = YYYYDOY.from_str("2025024")
>>> print(date.to_datetime())

>>> from canvod.utils.tools import gpsweekday
>>> week, day = gpsweekday("15-01-2025")  # dd-mm-yyyy

>>> from canvod.utils.tools import isfloat
>>> isfloat("3.14")  # True

>>> from canvod.utils.tools import sanitize_directory
>>> sanitize_directory(store_path)  # removes stray .DS_Store files

>>> from canvod.utils.tools import deprecated
>>> @deprecated("Use new_function instead.")
... def old_function(): ...
"""

from .date_utils import YYDOY, YYYYDOY, get_gps_week_from_filename
from .deprecation import (
    RemovedError,
    deprecated,
    deprecated_argument,
    removed,
    removed_argument,
)
from .fs import directory_size_bytes
from .hashing import bytes_hash, file_hash
from .sanitize import sanitize_directory
from .validation import isfloat
from .version import canvodpy_version, get_version_from_pyproject
from .worker import _worker_init

# Backwards compatibility: gpsweekday is now a static method on YYYYDOY
# Provide as standalone function for backwards compatibility
gpsweekday = YYYYDOY.gpsweekday

__all__ = [
    "YYDOY",
    "YYYYDOY",
    "RemovedError",
    "_worker_init",
    "bytes_hash",
    "canvodpy_version",
    "deprecated",
    "deprecated_argument",
    "directory_size_bytes",
    "file_hash",
    "get_gps_week_from_filename",
    "get_version_from_pyproject",
    "gpsweekday",
    "isfloat",
    "removed",
    "removed_argument",
    "sanitize_directory",
]
