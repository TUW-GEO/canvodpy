"""Removed in v2.0.0: ``canvodpy.orchestrator.matcher`` (ADR 0027).

Importing this module raises ``RemovedError``. Use
:class:`canvod.auxiliary.matching.DatasetMatcher`.
"""

from canvod.utils.tools import RemovedError

raise RemovedError(
    "canvodpy.orchestrator.matcher.DatasetMatcher was deprecated in v0.4.0 and "
    "removed in v2.0.0. Use canvod.auxiliary.matching.DatasetMatcher instead."
)
