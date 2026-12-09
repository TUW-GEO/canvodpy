"""Removed in v2.0.0: ``FluentWorkflow`` and its module (ADR 0027).

Importing this module raises ``RemovedError``. Use
``canvodpy.Site(<site>).pipeline()`` to process data and
``canvodpy.Site(<site>).vod`` to compute VOD.
"""

from canvod.utils.tools import RemovedError

raise RemovedError(
    "canvodpy.fluent (FluentWorkflow) was deprecated in v0.4.0 and removed in "
    "v2.0.0. Use canvodpy.Site(<site>).pipeline() to process data and "
    "canvodpy.Site(<site>).vod to compute VOD instead."
)
