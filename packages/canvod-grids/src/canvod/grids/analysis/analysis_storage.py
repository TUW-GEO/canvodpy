"""Old location of ``AnalysisStorage``, which now lives in canvod-store.

``canvod.grids.analysis.AnalysisStorage`` calls
``canvod.store.AnalysisStorage`` and needs ``canvod-store`` installed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from canvod.utils.tools import removed

if TYPE_CHECKING:
    pass


@removed(
    "canvod.grids.analysis.AnalysisStorage was deprecated in v1.0.0 and removed in "
    "v2.0.0. Use canvod.store.AnalysisStorage instead."
)
def AnalysisStorage(*args: Any, **kwargs: Any) -> Any:
    """Removed in v2.0.0. Use canvod.store.AnalysisStorage instead."""
