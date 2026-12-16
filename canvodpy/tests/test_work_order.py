"""What a machine of a distributed run claims next (ADR 0029).

Without a store: from the open days of each group and the live claims.
GNSS groups come before VOD analyses; a VOD day is offered once its
receivers are stored.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from canvodpy.orchestrator.distributed import (
    DONE,
    WAIT,
    ClaimUnit,
    VodOpen,
    next_work,
)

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


# ── VOD analyses ─────────────────────────────────────────────────────────

INPUTS = ("canopy_01", "reference_01_canopy_01")


def test_gnss_groups_come_before_vod_analyses():
    open_days = {"canopy_01": ["2025009"]}
    vod = {"canopy_01_vs_reference_01": VodOpen(INPUTS, ready=("2025001",))}

    assert next_work(open_days, [], unit_days=7, vod=vod) == ClaimUnit(
        "canopy_01", ("2025009",)
    )


def test_a_vod_analysis_is_offered_its_ready_days_once_gnss_is_held():
    open_days = {"canopy_01": ["2025009"]}
    vod = {
        "canopy_01_vs_reference_01": VodOpen(
            INPUTS, ready=("2025003", "2025001", "2025002"), missing=("2025009",)
        )
    }

    assert next_work(open_days, [held("canopy_01")], unit_days=2, vod=vod) == ClaimUnit(
        "canopy_01_vs_reference_01", ("2025001", "2025002"), store="vod"
    )


def test_the_analysis_with_the_oldest_ready_day_comes_first():
    vod = {
        "a": VodOpen(INPUTS, ready=("2025004",)),
        "b": VodOpen(INPUTS, ready=("2025002",)),
    }

    assert next_work({}, [], unit_days=7, vod=vod) == ClaimUnit(
        "b", ("2025002",), store="vod"
    )


def test_analyses_other_machines_hold_are_skipped():
    vod = {
        "a": VodOpen(INPUTS, ready=("2025002",)),
        "b": VodOpen(INPUTS, ready=("2025004",)),
    }

    assert next_work({}, [], unit_days=7, vod=vod, vod_claims=[held("a")]) == (
        ClaimUnit("b", ("2025004",), store="vod")
    )


def test_a_vod_day_waits_while_its_inputs_are_open():
    # The reference day is still to store, by another machine.
    open_days = {"reference_01_canopy_01": ["2025005"]}
    vod = {"a": VodOpen(INPUTS, missing=("2025005",))}

    assert (
        next_work(open_days, [held("reference_01_canopy_01")], unit_days=7, vod=vod)
        is WAIT
    )


def test_with_every_ready_analysis_held_the_machine_waits():
    vod = {"a": VodOpen(INPUTS, ready=("2025002",))}

    assert next_work({}, [], unit_days=7, vod=vod, vod_claims=[held("a")]) is WAIT


def test_vod_days_whose_inputs_never_come_dont_keep_the_run_waiting():
    # No files of the day, or they failed on this machine: not open.
    vod = {"a": VodOpen(INPUTS, missing=("2025005", "2025006"))}

    assert next_work({"canopy_01": []}, [], unit_days=7, vod=vod) is DONE


def test_with_nothing_open_in_either_store_the_run_is_done():
    vod = {"a": VodOpen(INPUTS)}

    assert next_work({"canopy_01": []}, [], unit_days=7, vod=vod) is DONE
