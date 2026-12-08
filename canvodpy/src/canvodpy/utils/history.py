"""Entries of the store history (``summaries.history`` of the store metadata).

Removed in v2.0.0 (ADR 0027): the history of a store is its commit log
(ADR 0014), and canVODpy no longer writes ``summaries.history``.
"""

from __future__ import annotations

from canvod.utils.tools import removed


@removed(
    "history_entry() was deprecated in v1.0.0 and removed in v2.0.0. The "
    "history of a store is its commit log; canvod.store_metadata.show_metadata "
    "lists it."
)
def history_entry(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``."""
