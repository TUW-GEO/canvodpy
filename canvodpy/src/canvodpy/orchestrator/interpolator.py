"""Removed in v2.0.0: ``canvodpy.orchestrator.interpolator`` (ADR 0027).

Importing this module raises ``RemovedError``. The interpolation
strategies are in :mod:`canvod.auxiliary.interpolation`, under the same
names.
"""

from canvod.utils.tools import RemovedError

raise RemovedError(
    "canvodpy.orchestrator.interpolator was deprecated in v1.0.0 and removed "
    "in v2.0.0. Use canvod.auxiliary.interpolation, which has the same names, "
    "instead."
)
