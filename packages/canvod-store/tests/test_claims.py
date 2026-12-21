"""Claims of distributed runs (ADR 0029): who holds a group of a store.

On an in-memory Icechunk repository; the clock is passed in, so a test
moves time without waiting.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta

import icechunk
import pytest

from canvod.store import open_vod_store
from canvod.store import store as store_module
from canvod.store.claims import (
    ClaimLostError,
    Claims,
    claim_branch,
    live_claims,
    store_stale_after,
)
from canvod.store.store import MIN_MAINTENANCE_DAYS
from canvod.store_metadata.testing import create_test_store

DAYS = (date(2025, 1, 1), date(2025, 1, 7))
STALE = timedelta(minutes=15)


class Clock:
    """A clock a test moves by hand, starting at the real time."""

    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def repo() -> icechunk.Repository:
    return icechunk.Repository.create(icechunk.in_memory_storage())


@pytest.fixture
def clock() -> Clock:
    return Clock()


def machine(repo, clock, name: str, run_id: str | None = None) -> Claims:
    """One machine's view of the claims of ``repo``."""
    return Claims(
        repo,
        machine_name=name,
        location="in-memory test store",
        run_id=run_id or f"site-{name}",
        stale_after=STALE,
        clock=clock,
    )


def test_of_two_machines_racing_for_a_group_exactly_one_holds_it(repo, clock):
    a = machine(repo, clock, "alpha")
    b = machine(repo, clock, "beta")

    first = a.claim("canopy", DAYS)
    second = b.claim("canopy", DAYS)

    assert first is not None
    assert second is None
    [live] = a.live()
    assert (live.group, live.machine_name) == ("canopy", "alpha")


def test_of_machines_claiming_at_the_same_moment_exactly_one_holds_the_group(
    repo, clock
):
    """Each machine reads the free tip before any commits: the conditional
    commit decides."""
    machines = [machine(repo, clock, f"m{i}") for i in range(8)]
    machines[0].claim("reference", DAYS)  # creates the claim branch
    clock.now += STALE + timedelta(seconds=1)  # m0 missed its heartbeats

    barrier = threading.Barrier(len(machines) - 1)

    def race(claims: Claims):
        barrier.wait()
        return claims.claim("reference", DAYS)

    with ThreadPoolExecutor(len(machines) - 1) as pool:
        held = list(pool.map(race, machines[1:]))

    assert sum(h is not None for h in held) == 1


def test_a_claim_without_heartbeat_for_the_stale_time_is_taken_over(repo, clock):
    a = machine(repo, clock, "alpha")
    b = machine(repo, clock, "beta")
    a.claim("canopy", DAYS)

    clock.now += STALE - timedelta(seconds=1)
    assert b.claim("canopy", DAYS) is None

    clock.now += timedelta(seconds=2)
    assert b.claim("canopy", DAYS) is not None
    assert [c.machine_name for c in b.live()] == ["beta"]


def test_a_heartbeat_keeps_the_claim_alive(repo, clock):
    a = machine(repo, clock, "alpha")
    b = machine(repo, clock, "beta")
    held = a.claim("canopy", DAYS)

    clock.now += STALE - timedelta(seconds=1)
    held.heartbeat()
    clock.now += timedelta(seconds=2)

    assert b.claim("canopy", DAYS) is None


def test_a_released_claim_can_be_claimed_again(repo, clock):
    a = machine(repo, clock, "alpha")
    b = machine(repo, clock, "beta")
    held = a.claim("canopy", DAYS)
    held.release()

    assert a.live() == []
    with pytest.raises(RuntimeError, match="released"):
        held.heartbeat()
    assert b.claim("canopy", DAYS) is not None


def test_after_a_takeover_the_old_holder_has_lost_the_claim(repo, clock):
    a = machine(repo, clock, "alpha")
    b = machine(repo, clock, "beta")
    held = a.claim("canopy", DAYS)
    clock.now += STALE + timedelta(seconds=1)
    b.claim("canopy", DAYS)

    with pytest.raises(ClaimLostError, match="canopy"):
        held.heartbeat()
    with pytest.raises(ClaimLostError):
        held.release()
    assert [c.machine_name for c in b.live()] == ["beta"]


def test_a_holder_checks_its_claim_before_a_data_commit(repo, clock):
    a = machine(repo, clock, "alpha")
    b = machine(repo, clock, "beta")
    held = a.claim("canopy", DAYS)

    held.check()
    held.heartbeat()
    held.check()

    clock.now += STALE + timedelta(seconds=1)
    b.claim("canopy", DAYS)
    with pytest.raises(ClaimLostError, match="canopy"):
        held.check()


def test_a_lost_claim_is_no_runtime_error():
    """Runs count a RuntimeError of a commit as a failed day; a lost claim
    only drops the unit."""
    assert not issubclass(ClaimLostError, RuntimeError)


def test_live_claims_show_group_days_machine_run_and_last_heartbeat(repo, clock):
    a = machine(repo, clock, "alpha", run_id="site-run-1")
    a.claim("canopy", DAYS)
    a.claim("reference", (date(2025, 1, 8), date(2025, 1, 8)))

    canopy, reference = a.live()

    assert (canopy.group, canopy.first_day, canopy.last_day) == ("canopy", *DAYS)
    assert (canopy.machine_name, canopy.run_id) == ("alpha", "site-run-1")
    assert canopy.last_heartbeat == clock.now
    assert (reference.first_day, reference.last_day) == (date(2025, 1, 8),) * 2


def test_a_machine_name_in_a_live_claim_of_another_run_is_reported(repo, clock):
    machine(repo, clock, "alpha", run_id="site-run-1").claim("canopy", DAYS)

    same_run = machine(repo, clock, "alpha", run_id="site-run-1")
    other_run = machine(repo, clock, "alpha", run_id="site-run-2")
    other_name = machine(repo, clock, "beta", run_id="site-run-3")

    assert same_run.machine_name_in_use() == []
    assert [c.run_id for c in other_run.machine_name_in_use()] == ["site-run-1"]
    assert other_name.machine_name_in_use() == []
    shouted = machine(repo, clock, "ALPHA", run_id="site-run-4")
    assert [c.run_id for c in shouted.machine_name_in_use()] == ["site-run-1"]


# ── Maintenance beside claims ────────────────────────────────────────────


@pytest.fixture
def store(tmp_path):
    """A store with a claim on a group whose name holds ``_temp``."""
    path = tmp_path / "test_site" / "vod_store"
    store = open_vod_store(create_test_store(path))
    claims = Claims(
        store.repo,
        location=path,
        machine_name="alpha",
        run_id="site-run-1",
        stale_after=STALE,
    )
    held = claims.claim("canopy_temperature", DAYS)
    held.heartbeat()
    held.heartbeat()
    return store


def test_branch_clean_up_never_deletes_a_claim_branch(store):
    store.repo.create_branch("_rechunked_temp_abc", store.repo.lookup_branch("main"))

    deleted = store.cleanup_stale_branches()

    assert deleted == ["_rechunked_temp_abc"]
    assert claim_branch("canopy_temperature") in store.repo.list_branches()


def test_a_claim_branch_cannot_be_deleted(store):
    with pytest.raises(ValueError, match="claim branch"):
        store.delete_branch(claim_branch("canopy_temperature"))


def test_expiry_refuses_to_delete_expired_branches_on_a_store_with_claims(store):
    for action in (
        lambda: store.expire_old_snapshots(delete_expired_branches=True),
        lambda: store.maintenance(delete_expired_branches=True, run_gc=False),
    ):
        with pytest.raises(ValueError, match="claim branches"):
            action()
    assert claim_branch("canopy_temperature") in store.repo.list_branches()


def test_expiry_keeps_the_claim_tip_and_removes_older_claim_commits(store, monkeypatch):
    """Eight days later every claim commit is older than the cutoff."""

    class EightDaysLater(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(days=8)

    monkeypatch.setattr(store_module, "datetime", EightDaysLater)
    branch = claim_branch("canopy_temperature")
    tip = store.repo.lookup_branch(branch)
    before = [s.id for s in store.repo.ancestry(branch=branch)]

    store.expire_old_snapshots(days=MIN_MAINTENANCE_DAYS)

    after = [s.id for s in store.repo.ancestry(branch=branch)]
    assert store.repo.lookup_branch(branch) == tip
    assert after[0] == tip
    assert len(after) < len(before)
    assert store.repo.lookup_snapshot(tip).metadata["claim"] == "heartbeat"


# ── The store's stale time (#827) ────────────────────────────────────────


def test_a_store_without_a_stale_time_has_the_default(repo):
    assert store_stale_after(repo) == timedelta(minutes=15)


def test_claims_are_judged_by_the_stale_time_of_the_store(repo, clock):
    repo.set_metadata({"claims": {"stale_after_minutes": 30}})

    def machine_of_store(name: str) -> Claims:
        return Claims(
            repo,
            machine_name=name,
            location="in-memory test store",
            run_id=f"site-{name}",
            clock=clock,
        )

    alpha, beta = machine_of_store("alpha"), machine_of_store("beta")
    assert alpha.stale_after == timedelta(minutes=30)
    assert alpha.claim("canopy", DAYS) is not None

    clock.now += timedelta(minutes=20)
    assert beta.claim("canopy", DAYS) is None
    assert [c.machine_name for c in live_claims(repo, clock=clock)] == ["alpha"]

    clock.now += timedelta(minutes=11)
    assert live_claims(repo, clock=clock) == []
    assert beta.claim("canopy", DAYS) is not None
