"""Removed in v2.0.0: the module ``canvodpy.logging.stage_timer`` (ADR 0027).

Importing this module raises ``RemovedError``. Use :mod:`canvod.utils.logging.stage_timer`.
"""

from canvod.utils.tools import RemovedError

raise RemovedError(
    "canvodpy.logging.stage_timer was deprecated in v1.0.0 and removed in "
    "v2.0.0. Use canvod.utils.logging.stage_timer instead."
)
