"""SingleReceiverProcessor was removed in v2.0.0 (ADR 0027)."""

from __future__ import annotations

import pytest
from canvodpy.orchestrator.pipeline import SingleReceiverProcessor

from canvod.utils.tools import RemovedError


def test_single_receiver_processor_names_the_replacement() -> None:
    with pytest.raises(RemovedError, match=r"pipeline\(\)\.process_date"):
        SingleReceiverProcessor(receiver_name="canopy_01")
