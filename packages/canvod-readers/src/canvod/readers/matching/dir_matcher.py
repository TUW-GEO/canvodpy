"""Directory matching for RINEX data files.

Scans filesystem to identify directories containing RINEX files for
canopy and reference receivers across multiple dates.
"""

from canvod.utils.tools import removed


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
