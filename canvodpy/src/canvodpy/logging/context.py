"""Removed in v2.0.0: the module ``canvodpy.logging.context`` (ADR 0027).

Importing this module raises ``RemovedError``. Use
``structlog.get_logger(__name__)`` and
``structlog.contextvars.bound_contextvars(file=...)``.
"""

from canvod.utils.tools import RemovedError

raise RemovedError(
    "canvodpy.logging.context was deprecated in v1.0.0 and removed in v2.0.0. "
    "Use structlog.get_logger and structlog.contextvars.bound_contextvars "
    "instead."
)
