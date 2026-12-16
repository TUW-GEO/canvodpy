"""A distributed run whose claim is taken over drops the unit (ADR 0029).

Another machine takes each claim over once, right after it is made, as
after a missed heartbeat. The run must commit nothing for that unit, fail
no day, and go on: it claims the group again once the other machine
releases it, and the store ends with every day once.

On a local store, with the test data: ``store_distributed`` is called
directly, since ``--distributed`` itself refuses a store not on S3. Local
only, as it reads the test data.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
import structlog
from synthetic_days import (
    EPOCHS_PER_FILE,
    FILES_PER_DAY,
    RECEIVERS,
    ROSALIA,
    site_data,
)
from test_s3_two_runs import _gnss_store, _log_book, _settings
from test_store_refusals import store_records_other_content_settings

import canvod.config.loader as loader_module
from canvod.config import CanvodConfig
from canvod.store.claims import Claims, HeldClaim, live_claims
from canvod.store_metadata import ContentSettingsError
from canvod.utils import testing

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not ROSALIA.exists(), reason="Test data missing"),
]

DAYS = ("2025001", "2025002")


class TakenOverOnce(Claims):
    """Claims of which another machine takes each group over once.

    The other machine's clock is ahead by more than the stale time, so it
    may take the fresh claim over; it releases the group at once.
    """

    def __init__(self, repo, location) -> None:
        super().__init__(
            repo,
            location=location,
            machine_name="alpha",
            run_id="site-run-alpha",
            stale_after=timedelta(minutes=15),
        )
        self._other = Claims(
            repo,
            location=location,
            machine_name="beta",
            run_id="site-run-beta",
            stale_after=timedelta(minutes=15),
            clock=lambda: datetime.now(UTC) + timedelta(hours=1),
        )
        self.taken: set[str] = set()

    def claim(self, group: str, days: tuple[date, date]) -> HeldClaim | None:
        held = super().claim(group, days)
        if held is not None and group not in self.taken:
            self.taken.add(group)
            taken = self._other.claim(group, days)
            assert taken is not None
            taken.release()
        return held


@pytest.fixture
def site(tmp_path, monkeypatch):
    """The test site with two days of files; day 1 stored by a plain run."""
    from canvodpy import Site

    stores = tmp_path / "stores"
    stores.mkdir()
    every_file = dict.fromkeys(RECEIVERS, slice(None))
    data = site_data(
        tmp_path / "data", dict.fromkeys(DAYS, every_file), tmp_path / "synthetic"
    )
    config = _settings(tmp_path / "config", data, str(stores))
    monkeypatch.setenv("CANVOD_CONFIG_DIR", str(config))
    loader_module.load_config.cache_clear()
    site = Site(testing.SITE_KEY)
    with site.pipeline() as pipeline:
        list(pipeline.run(DAYS[0], DAYS[0], vod_analyses=[]))
    yield site, _gnss_store(str(stores))
    loader_module.load_config.cache_clear()


def test_a_run_stopped_early_releases_its_claim(site):
    """As after Ctrl+C: the group is free for other machines at once."""
    site, store = site
    claims = Claims(
        store.repo,
        location=store.store_path,
        machine_name="alpha",
        run_id="site-run-alpha",
        stale_after=timedelta(minutes=15),
    )
    with site.pipeline() as pipeline:
        units = pipeline._orchestrator.store_distributed(
            DAYS[0], DAYS[-1], claims=claims, heartbeat_interval=timedelta(hours=1)
        )
        next(units)
        assert len(live_claims(store.repo)) == 1
        units.close()

    assert live_claims(store.repo) == []


def test_a_unit_whose_claim_is_taken_over_writes_nothing(site):
    site, store = site
    claims = TakenOverOnce(store.repo, store.store_path)

    with site.pipeline() as pipeline, structlog.testing.capture_logs() as logs:
        units = list(
            pipeline._orchestrator.store_distributed(
                DAYS[0],
                DAYS[-1],
                claims=claims,
                heartbeat_interval=timedelta(hours=1),
            )
        )
        failed = pipeline.failed_receiver_days

    assert claims.taken == set(store.list_groups())
    assert failed == ()
    assert any(DAYS[1] in unit for unit in units)
    events = [e["event"] for e in logs if str(e["event"]).startswith("claim")]
    # Each group: claimed, dropped, claimed again, released.
    assert events.count("claim_dropped") == len(RECEIVERS)
    assert events.count("claim_released") == len(RECEIVERS)
    assert live_claims(store.repo) == []

    for group in store.list_groups():
        epochs = store.read_group(group, drop_empty=True)["epoch"].values
        assert len(epochs) == len(set(epochs)) == 2 * FILES_PER_DAY * EPOCHS_PER_FILE
        rows = _log_book(store, group)
        # The dropped unit committed nothing: the files of day 2 were
        # written once, and no row says one was skipped as stored.
        assert (rows["action"] == "skipped").sum() == 0
        assert rows["rinex_hash"].n_unique() == rows.height == 2 * FILES_PER_DAY


class SettingsChangedAfterClaim(Claims):
    """Claims after which the store's content settings change.

    As when the store got another machine's settings after this run's start
    check: its first commit is refused at the tip (#826).
    """

    def __init__(self, repo, location: str, config: CanvodConfig) -> None:
        super().__init__(
            repo,
            location=location,
            machine_name="alpha",
            run_id="site-run-alpha",
            stale_after=timedelta(minutes=15),
        )
        self._store_path = location
        self._config = config

    def claim(self, group: str, days: tuple[date, date]) -> HeldClaim | None:
        held = super().claim(group, days)
        if held is not None:
            store_records_other_content_settings(self._store_path, self._config)
        return held


def test_a_refused_run_releases_its_claim_and_stops(site):
    site, store = site
    claims = SettingsChangedAfterClaim(
        store.repo, store.store_path, loader_module.load_config()
    )

    with site.pipeline() as pipeline:
        units = pipeline._orchestrator.store_distributed(
            DAYS[0], DAYS[-1], claims=claims, heartbeat_interval=timedelta(hours=1)
        )
        with pytest.raises(ContentSettingsError, match="compression_level"):
            list(units)

    assert live_claims(store.repo) == []
    for group in store.list_groups():
        # Day 2 was not written; day 1 is as the plain run stored it.
        assert _log_book(store, group)["rinex_hash"].n_unique() == FILES_PER_DAY
