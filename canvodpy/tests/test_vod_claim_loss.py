"""How a distributed run ends a VOD unit whose claim is lost (ADR 0029).

With stand-ins for the claim and the computation, no store: the claim is
lost either before a commit (the check raises) or only after the unit's
last commit or failure (the heartbeat finds it).
"""

from __future__ import annotations

import threading
from collections import defaultdict
from datetime import timedelta
from types import SimpleNamespace

import pytest
import structlog
from canvodpy.orchestrator.distributed import ClaimUnit, VodWork
from canvodpy.orchestrator.pipeline import PipelineOrchestrator

from canvod.store.claims import ClaimLostError
from canvod.store_metadata.layout import LayoutError

DAYS = ("2025001", "2025002")
ANALYSIS = "fangorn_vs_jrrt"


class Held:
    """A held claim; the heartbeat is refused once ``taken`` is set."""

    group = ANALYSIS
    days = ("2025-01-01", "2025-01-02")

    def __init__(self, *, taken_before_commit: bool = False) -> None:
        self.taken = threading.Event()
        self.taken_before_commit = taken_before_commit
        self.released = False

    def heartbeat(self) -> None:
        if self.taken.is_set():
            raise ClaimLostError

    def check(self) -> None:
        if self.taken_before_commit:
            raise ClaimLostError

    def release(self) -> None:
        self.released = True


def _run(held: Held, compute) -> tuple[list, set[str], list[str]]:
    vod = VodWork(
        claims=SimpleNamespace(claim=lambda group, span: held),
        open_days=lambda days: {},
        compute=compute,
    )
    tried: dict[str, set[str]] = defaultdict(set)
    me = SimpleNamespace(_logger=structlog.get_logger())
    with structlog.testing.capture_logs() as logs:
        done = list(
            PipelineOrchestrator._vod_claimed(
                me,
                ClaimUnit(ANALYSIS, DAYS, store="vod"),
                vod,
                timedelta(milliseconds=10),
                tried,
            )
        )
    return done, tried[ANALYSIS], [e["event"] for e in logs]


def _lose_claim_then(held: Held, result):
    """A computation during which the heartbeat finds the claim lost."""

    def compute(analysis, days, check_claim):
        check_claim()
        held.taken.set()
        threading.Event().wait(0.1)  # a few heartbeats
        if isinstance(result, Exception):
            raise result
        return result

    return compute


def test_a_claim_lost_before_a_commit_drops_the_unit():
    held = Held(taken_before_commit=True)

    done, tried, events = _run(held, _lose_claim_then(held, "report"))

    assert done == []
    assert tried == set()
    assert "claim_dropped" in events
    assert not held.released


def test_a_claim_lost_after_the_last_commit_reports_the_unit():
    held = Held()

    done, tried, events = _run(held, _lose_claim_then(held, "report"))

    assert [d.report for d in done] == ["report"]
    assert tried == set(DAYS)
    assert "claim_lost" in events
    assert "claim_dropped" not in events
    assert not held.released


def test_a_failed_unit_whose_claim_is_lost_is_not_claimed_again():
    held = Held()

    done, tried, events = _run(held, _lose_claim_then(held, ValueError("broken")))

    assert [type(d.error) for d in done] == [ValueError]
    assert tried == set(DAYS)
    assert "claim_dropped" not in events
    assert not held.released


def test_a_unit_that_keeps_its_claim_releases_it():
    held = Held()

    done, tried, _ = _run(held, lambda analysis, days, check_claim: "report")

    assert [d.report for d in done] == ["report"]
    assert tried == set(DAYS)
    assert held.released


def test_a_store_refusal_releases_the_claim_and_stops_the_run():
    held = Held()

    def refused(analysis, days, check_claim):
        raise LayoutError("the VOD group is not made of day blocks")

    # Every later unit would be refused too (#826).
    with pytest.raises(LayoutError, match="day blocks"):
        _run(held, refused)

    assert held.released
