"""What a machine of a distributed run claims next (ADR 0029).

Without a store: from the open days of each group and the live claims.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from canvodpy.orchestrator.distributed import DONE, WAIT, ClaimUnit, next_work

from canvod.store.claims import Claim


def held(group: str) -> Claim:
    """A live claim of another machine on ``group``."""
    return Claim(
        group=group,
        first_day=date(2025, 1, 1),
        last_day=date(2025, 1, 1),
        machine_name="beta",
        run_id="site-beta",
        last_heartbeat=datetime.now(UTC),
    )


def test_the_group_with_the_oldest_open_day_comes_first():
    open_days = {
        "canopy_01": ["2025003", "2025004"],
        "reference_01": ["2025001", "2025002", "2025005"],
    }

    assert next_work(open_days, [], unit_days=2) == ClaimUnit(
        "reference_01", ("2025001", "2025002")
    )


def test_a_unit_holds_at_most_unit_days_of_the_open_days_in_order():
    open_days = {"canopy_01": ["2025010", "2025002", "2025007", "2025003"]}

    assert next_work(open_days, [], unit_days=3) == ClaimUnit(
        "canopy_01", ("2025002", "2025003", "2025007")
    )


def test_groups_other_machines_hold_are_skipped():
    open_days = {"canopy_01": ["2025003"], "reference_01": ["2025001"]}

    assert next_work(open_days, [held("reference_01")], unit_days=7) == ClaimUnit(
        "canopy_01", ("2025003",)
    )


def test_with_every_open_group_held_the_machine_waits():
    open_days = {"canopy_01": ["2025003"], "reference_01": ["2025001"]}
    claims = [held("canopy_01"), held("reference_01")]

    assert next_work(open_days, claims, unit_days=7) is WAIT


def test_with_no_open_day_the_run_is_done():
    assert next_work({"canopy_01": [], "reference_01": []}, [], unit_days=7) is DONE
    assert next_work({}, [held("canopy_01")], unit_days=7) is DONE
