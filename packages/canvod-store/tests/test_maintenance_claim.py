"""One expiry or garbage collection at a time, and no commit of an old session (#838).

The claim itself on an in-memory Icechunk repository, with a clock the test
moves. The store's side on a local store that answers like one on S3
(``needs_commit_lock`` false): the real S3 run is in ``test_s3_maintenance.py``.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import icechunk
import pytest
import zarr

from canvod.store import (
    MachineNameNeededError,
    MaintenanceClaimedError,
    StoreBusyError,
    open_vod_store,
)
from canvod.store import maintenance_claim as claim_module
from canvod.store import store as store_module
from canvod.store.claims import MAINTENANCE_BRANCH, Claims, live_claims
from canvod.store.maintenance_claim import live_maintenance_claim, maintenance_claim
from canvod.store.store import MIN_MAINTENANCE_DAYS
from canvod.store_metadata import (
    MAX_SESSION_AGE,
    SessionTooOldError,
    StoreReadOnlyError,
    commit_with_rebase,
    open_repository,
)
from canvod.store_metadata.status import (
    _OPENED_AT,
    refuse_old_session,
    set_read_only,
    writable_session,
)
from canvod.store_metadata.testing import create_test_store, give_test_metadata

LEASE = timedelta(hours=6)


class Clock:
    """A clock a test moves by hand, starting at the real time."""

    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def repo() -> icechunk.Repository:
    repo = icechunk.Repository.create(icechunk.in_memory_storage())
    session = repo.writable_session("main")
    zarr.open_group(session.store, mode="a").attrs["writer"] = "seed"
    session.commit("seed")
    return repo


@pytest.fixture
def clock() -> Clock:
    return Clock()


def _claim(repo, clock, name: str):
    return maintenance_claim(
        repo,
        location="in-memory test store",
        machine_name=name,
        lease=LEASE,
        clock=clock,
    )


def _tip_kind(repo) -> str:
    return repo.lookup_snapshot(repo.lookup_branch(MAINTENANCE_BRANCH)).metadata[
        "claim"
    ]


# ── The claim ────────────────────────────────────────────────────────────


def test_a_second_machine_is_refused_while_the_lease_holds(repo, clock):
    with _claim(repo, clock, "rivendell"):
        held = live_maintenance_claim(repo, clock)
        assert held is not None
        assert held.machine_name == "rivendell"
        assert held.lease_until == clock.now + LEASE
        with (
            pytest.raises(MaintenanceClaimedError, match="'rivendell'"),
            _claim(repo, clock, "lothlorien"),
        ):
            pass

    assert _tip_kind(repo) == "released"
    assert live_maintenance_claim(repo, clock) is None
    with _claim(repo, clock, "lothlorien"):
        assert live_maintenance_claim(repo, clock).machine_name == "lothlorien"


def test_a_claim_past_its_lease_can_be_taken_over(repo, clock):
    with _claim(repo, clock, "rivendell"):
        clock.now += LEASE + timedelta(seconds=1)
        assert live_maintenance_claim(repo, clock) is None
        with _claim(repo, clock, "lothlorien"):
            pass
    # The late release found the claim taken over and left it alone.
    tip = repo.lookup_snapshot(repo.lookup_branch(MAINTENANCE_BRANCH))
    assert (tip.metadata["claim"], tip.metadata["machine_name"]) == (
        "released",
        "lothlorien",
    )


def test_the_maintenance_claim_is_not_a_claim_of_a_run(repo, clock):
    with _claim(repo, clock, "rivendell"):
        assert live_claims(repo) == []


class Log:
    """Records the warnings the claim module logs."""

    def __init__(self) -> None:
        self.warnings: list[str] = []

    def info(self, event: str, **_: object) -> None:
        pass

    def warning(self, event: str, **_: object) -> None:
        self.warnings.append(event)


@pytest.fixture
def warnings(monkeypatch) -> list[str]:
    log = Log()
    monkeypatch.setattr(claim_module, "log", log)
    return log.warnings


def test_a_release_that_fails_leaves_the_error_of_the_maintenance(
    repo, clock, monkeypatch, warnings
):
    def unreachable(*_: object) -> bool:
        raise OSError("S3 timed out")

    monkeypatch.setattr(claim_module, "_release_if_ours", unreachable)

    def failing_maintenance() -> None:
        with _claim(repo, clock, "rivendell"):
            raise ValueError("garbage collection failed")

    with pytest.raises(ValueError, match="garbage collection failed"):
        failing_maintenance()
    assert warnings == ["maintenance_release_failed"]
    assert _tip_kind(repo) == "claimed"  # holds until its lease ends


def test_a_release_whose_commit_conflicts_but_still_holds_says_so(
    repo, clock, monkeypatch, warnings
):
    """A conflict with the claim still ours is a failed release, not a takeover."""
    real = claim_module.writable_session

    def conflicting(*args: object):
        session = real(*args)

        class Conflicting:
            snapshot_id = session.snapshot_id

            def commit(self, *_: object, **__: object) -> str:
                raise icechunk.ConflictError

        return Conflicting()

    with _claim(repo, clock, "rivendell"):
        monkeypatch.setattr(claim_module, "writable_session", conflicting)

    assert warnings == ["maintenance_release_failed"]
    assert _tip_kind(repo) == "claimed"


def test_a_release_after_the_lease_ran_out_warns(repo, clock, warnings):
    with _claim(repo, clock, "rivendell"):
        clock.now += LEASE + timedelta(seconds=1)

    assert _tip_kind(repo) == "released"
    assert warnings == ["maintenance_ran_past_its_lease"]


def test_a_release_in_time_warns_of_nothing(repo, clock, warnings):
    with _claim(repo, clock, "rivendell"):
        pass

    assert warnings == []


def test_a_read_only_store_refuses_the_first_claim(tmp_path):
    path = give_test_metadata(tmp_path / "test_site" / "gnss")
    set_read_only(path, "moving the store")

    with (
        pytest.raises(StoreReadOnlyError),
        maintenance_claim(
            open_repository(path), location=path, machine_name="rivendell"
        ),
    ):
        pass


# ── The store's maintenance ──────────────────────────────────────────────


@pytest.fixture
def store(tmp_path):
    """A store that maintains itself like one on S3, with a machine name."""
    store = open_vod_store(create_test_store(tmp_path / "test_site" / "vod"))
    store.location = SimpleNamespace(needs_commit_lock=False)
    settings = store.settings.model_copy(deep=True)
    settings.processing.storage.machine_name = "rivendell"
    store._settings = settings
    return store


def _maintenance_commits(store) -> list[str]:
    return [
        s.metadata["claim"]
        for s in store.repo.ancestry(branch=MAINTENANCE_BRANCH)
        if s.metadata.get("claim")
    ]


def test_maintenance_on_s3_holds_one_claim_for_all_its_steps(store):
    store.maintenance(expire_days=MIN_MAINTENANCE_DAYS)

    assert _maintenance_commits(store) == ["released", "claimed"]


def test_maintenance_on_s3_waits_for_a_quiet_store(store):
    Claims(
        store.repo,
        location=store.store_path,
        machine_name="lothlorien",
        run_id="site-run-1",
    ).claim("canopy_01", (date(2025, 1, 1), date(2025, 1, 1)))

    for action in (
        lambda: store.expire_old_snapshots(days=MIN_MAINTENANCE_DAYS),
        lambda: store.garbage_collect(days=MIN_MAINTENANCE_DAYS),
        lambda: store.maintenance(expire_days=MIN_MAINTENANCE_DAYS),
    ):
        with pytest.raises(StoreBusyError, match="canopy_01 by machine 'lothlorien'"):
            action()
    assert MAINTENANCE_BRANCH not in store.repo.list_branches()


def test_maintenance_on_s3_is_refused_while_another_machine_maintains(store):
    with (
        maintenance_claim(
            store.repo, location=store.store_path, machine_name="lothlorien"
        ),
        pytest.raises(MaintenanceClaimedError, match="'lothlorien'"),
    ):
        store.expire_old_snapshots(days=MIN_MAINTENANCE_DAYS)


def test_maintenance_on_s3_needs_a_machine_name(store):
    store._settings.processing.storage.machine_name = None

    with pytest.raises(MachineNameNeededError, match="machine_name"):
        store.expire_old_snapshots(days=MIN_MAINTENANCE_DAYS)


def test_a_garbage_collection_dry_run_takes_no_claim(store):
    store.garbage_collect(days=MIN_MAINTENANCE_DAYS, dry_run=True)

    assert MAINTENANCE_BRANCH not in store.repo.list_branches()


def test_a_local_store_takes_no_claim(tmp_path):
    store = open_vod_store(create_test_store(tmp_path / "test_site" / "vod"))

    store.maintenance(expire_days=MIN_MAINTENANCE_DAYS)

    assert MAINTENANCE_BRANCH not in store.repo.list_branches()


def test_the_dry_run_counts_what_expiry_expires_on_every_branch(tmp_path, monkeypatch):
    """Old snapshots on main, on a claim branch and on a tag all count."""
    store = open_vod_store(create_test_store(tmp_path / "test_site" / "vod"))
    repo = store.repo
    for n in range(3):
        session = repo.writable_session("main")
        zarr.open_group(session.store, mode="a").attrs["n"] = n
        session.commit(f"main {n}")
    claims = Claims(
        repo, location=store.store_path, machine_name="rivendell", run_id="r1"
    )
    held = claims.claim("canopy_01", (date(2025, 1, 1), date(2025, 1, 1)))
    held.heartbeat()
    held.release()
    repo.create_branch("side", repo.lookup_branch("main"))
    for n in range(2):
        session = repo.writable_session("side")
        zarr.open_group(session.store, mode="a").attrs["side"] = n
        session.commit(f"side {n}")
    repo.create_tag("kept", repo.lookup_branch("side"))

    class EightDaysLater(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(days=8)

    monkeypatch.setattr(store_module, "datetime", EightDaysLater)
    counted = store.expirable_snapshots(MIN_MAINTENANCE_DAYS)
    expired = store.expire_old_snapshots(days=MIN_MAINTENANCE_DAYS)

    assert counted == len(expired) > 0


# ── Old sessions ─────────────────────────────────────────────────────────


def test_the_oldest_session_is_far_younger_than_maintenance_keeps():
    assert MAX_SESSION_AGE * 6 <= timedelta(days=MIN_MAINTENANCE_DAYS)


def test_a_session_older_than_a_day_is_refused(repo):
    session = writable_session(repo, "main", "in-memory test store")
    opened = getattr(session, _OPENED_AT)

    refuse_old_session(session, "in-memory test store", opened + MAX_SESSION_AGE)
    with pytest.raises(SessionTooOldError, match="run the days again"):
        refuse_old_session(
            session,
            "in-memory test store",
            opened + MAX_SESSION_AGE + timedelta(seconds=1),
        )


def test_a_commit_of_an_old_session_is_refused_and_changes_nothing(tmp_path):
    path = give_test_metadata(tmp_path / "test_site" / "gnss")
    repo = open_repository(path)
    tip = repo.lookup_branch("main")
    session = writable_session(repo, "main", path)
    zarr.open_group(session.store, mode="a").attrs["late"] = True
    setattr(session, _OPENED_AT, datetime.now(UTC) - timedelta(days=2))

    with pytest.raises(SessionTooOldError):
        commit_with_rebase(session, "late", store_path=path)
    assert repo.lookup_branch("main") == tip


@pytest.mark.parametrize(
    "call",
    [
        lambda store: store.expire_old_snapshots(7, "main"),
        lambda store: store.expire_old_snapshots(days=7, branch="main"),
    ],
)
def test_the_removed_branch_argument_names_why(tmp_path, call):
    from canvod.utils.tools import RemovedError

    store = open_vod_store(create_test_store(tmp_path / "test_site" / "vod"))

    with pytest.raises(RemovedError, match="every branch and tag"):
        call(store)
