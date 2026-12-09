"""history_entry() was removed in v2.0.0: the history of a store is its commit log."""

import pytest
from canvodpy.utils.history import history_entry

from canvod.utils.tools import RemovedError


def test_history_entry_raises_with_its_replacement() -> None:
    with pytest.raises(RemovedError, match="show_metadata"):
        history_entry("2026-01-01T00:00:00Z", "Ingest", {"canopy_01": "none"})
