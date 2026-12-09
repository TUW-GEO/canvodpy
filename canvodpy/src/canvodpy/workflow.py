"""Removed in v2.0.0: the module ``canvodpy.workflow`` (ADR 0027).

This is the module of ``VODWorkflow``, not the function
``canvodpy.workflow()``, which is a stub of its own. Importing this module
raises ``RemovedError``. Use ``canvodpy.Site(<site>).pipeline()`` to
process data and ``canvodpy.Site(<site>).vod`` to compute VOD.
"""

from canvod.utils.tools import RemovedError

raise RemovedError(
    "The module canvodpy.workflow (VODWorkflow) was deprecated in v0.4.0 and "
    "removed in v2.0.0. Use canvodpy.Site(<site>).pipeline() to process data "
    "and canvodpy.Site(<site>).vod to compute VOD instead."
)
