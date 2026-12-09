"""Removed in v2.0.0: the module ``canvod.preflight.validator`` (ADR 0027).

Importing this module raises ``RemovedError``. Use canvodpy config validate instead.
"""

from canvod.utils.tools import RemovedError

raise RemovedError(
    "canvod.preflight.validator, the directory validation (DataDirectoryValidator, ValidationReport), was deprecated in v1.0.0 and "
    "removed in v2.0.0. Use canvodpy config validate instead."
)
