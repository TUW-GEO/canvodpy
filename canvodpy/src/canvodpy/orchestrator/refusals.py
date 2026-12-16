"""Store refusals that stop a run (#826).

The store refuses these writes because the run's settings don't fit the
store or the group, not because of one file: every later file and day
would be refused the same way. A run therefore stops on them, with the
store's message, instead of counting the receiver-day as failed and going
on. None of them is a ``ValueError``, ``RuntimeError`` or ``OSError``, the
errors that count a day as failed. A distributed run releases its claim
before it stops.
"""

from __future__ import annotations

from canvod.config.models import PreprocessingMismatchError
from canvod.store.day_blocks import CadenceError
from canvod.store.prepare import (
    EpochTimeSystemError,
    GroupCoordinatesMismatchError,
    GroupVariablesMismatchError,
)
from canvod.store.time_encoding import TimeEncodingError
from canvod.store_metadata import ContentSettingsError
from canvod.store_metadata.layout import LayoutError

#: The refusals that stop a run, wherever in the run they are raised.
STORE_REFUSALS: tuple[type[Exception], ...] = (
    # The content settings of the store (ADR 0019), at the start and at
    # the tip before each commit.
    ContentSettingsError,
    # Preprocessing other than the group's log book records.
    PreprocessingMismatchError,
    # Other variables than the group's, e.g. grid cells
    # (processing.preprocessing.grid_assignment) added or left out.
    GroupVariablesMismatchError,
    # Other labels than the group's (sid selection, GLONASS aggregation).
    GroupCoordinatesMismatchError,
    # Epochs that are not GPS time, or a group not known to be.
    EpochTimeSystemError,
    # Times the group's time unit can't hold.
    TimeEncodingError,
    # A day block's cadence the new data don't fit.
    CadenceError,
    # A write that doesn't fit the layout of a group's epoch axis, e.g.
    # day blocks into a group written by appending.
    LayoutError,
)
