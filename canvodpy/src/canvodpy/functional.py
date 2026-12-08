"""Removed in v2.0.0: the functional API ``canvodpy.functional`` (ADR 0027).

Importing this module raises ``RemovedError``. Use the terminal command
``canvodpy run`` or ``canvodpy.Site(<site>).pipeline()``; for grids,
``canvod.grids.create_hemigrid()`` and ``add_cell_ids_to_ds_fast()``.
"""

from canvod.utils.tools import RemovedError

raise RemovedError(
    "canvodpy.functional was deprecated in v1.0.0 and removed in v2.0.0. Use "
    "the terminal command `canvodpy run` or "
    "canvodpy.Site(<site>).pipeline() instead; for grids, "
    "canvod.grids.create_hemigrid() and canvod.grids.add_cell_ids_to_ds_fast()."
)
