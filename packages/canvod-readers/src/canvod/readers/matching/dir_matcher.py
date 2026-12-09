"""Directory matching for RINEX data files.

Scans filesystem to identify directories containing RINEX files for
canopy and reference receivers across multiple dates.
"""

from canvod.readers.gnss_specs.constants import RINEX_OBS_GLOB_PATTERNS
from canvod.utils.tools import removed

DATE_DIR_LEN = 5

#: Files that make a directory count as holding GNSS data: RINEX and
#: Septentrio short names, canonical canVOD names, and their compressed forms.
_GNSS_FILE_GLOBS: tuple[str, ...] = (
    *RINEX_OBS_GLOB_PATTERNS,
    "*_R_*_*_*_*.rnx*",
    "*_R_*_*_*_*.crx*",
    "*_R_*_*_*_*.sbf*",
    "*_R_*_*_*_*.ubx*",
    "*_R_*_*_*_*.nmea*",
    "*.[0-9][0-9][oOdD]",
    "*.[0-9][0-9][oOdD].*",
    "*.[0-9][0-9]_.*",
)


@removed(
    "DataDirMatcher was deprecated in v1.0.0 and removed in v2.0.0. Use "
    "canvodpy.Site(<site>).pipeline() or the `canvodpy run` command instead."
)
class DataDirMatcher:
    """Removed in v2.0.0. Use canvodpy.Site(<site>).pipeline() or the `canvodpy run`
    command instead.
    """


@removed(
    "PairDataDirMatcher was deprecated in v1.0.0 and removed in v2.0.0. It only found"
    " data in YYDDD day folders. Use canvodpy.Site(<site>).pipeline() or the "
    "`canvodpy run` command instead, which find each file's day from its name in any "
    "folder layout."
)
class PairDataDirMatcher:
    """Removed in v2.0.0. It only found data in YYDDD day folders. Use
    canvodpy.Site(<site>).pipeline() or the `canvodpy run` command instead,
    which find each file's day from its name in any folder layout.
    """
