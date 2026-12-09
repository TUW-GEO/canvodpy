"""Removed in v2.0.0: the module ``canvodpy.logging.run_context`` (ADR 0027).

Importing this module raises ``RemovedError``. Use :mod:`canvod.utils.logging.run_context`.
"""

from canvod.utils.tools import RemovedError

raise RemovedError(
    "canvodpy.logging.run_context was deprecated in v1.0.0 and removed in "
    "v2.0.0. Use canvod.utils.logging.run_context instead."
)
