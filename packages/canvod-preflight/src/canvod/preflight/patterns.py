"""Removed in v2.0.0: the module ``canvod.preflight.patterns`` (ADR 0027).

Importing this module raises ``RemovedError``. Use naming recipes (canvod-filemap) instead.
"""

from canvod.utils.tools import RemovedError

raise RemovedError(
    "canvod.preflight.patterns, the filename pattern registry (BUILTIN_PATTERNS, SourcePattern, match_pattern), was deprecated in v1.0.0 and "
    "removed in v2.0.0. Use naming recipes (canvod-filemap) instead."
)
