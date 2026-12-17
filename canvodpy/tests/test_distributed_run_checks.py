"""The checks before a distributed run starts (ADR 0029).

Each refusal names the reason and the fix. The run itself, two machines
on one store on S3, is in ``test_s3_distributed_runs.py``.
"""

from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

import icechunk
import pytest
from canvodpy.orchestrator.discovery import clear_discovery_cache
from canvodpy.orchestrator.distributed import (
    DistributedRunError,
    refuse_machine_name_in_use,
)
from test_run_discovery_messages import _write_site
from typer.testing import CliRunner

import canvod.config.loader as loader_module
from canvod.store.claims import Claims
from canvod.utils import testing

DAY = "2025001"
MACHINE_NAME = "CANVOD__PROCESSING__STORAGE__MACHINE_NAME"


@pytest.fixture
def site(tmp_path, monkeypatch):
    """The made-up test site with one day of files and a local store."""
    monkeypatch.setenv("CANVOD_CONFIG_DIR", str(_write_site(tmp_path)))
    loader_module.load_config.cache_clear()
    clear_discovery_cache()
    yield
    loader_module.load_config.cache_clear()
    clear_discovery_cache()


def _cli_run():
    from canvodpy.cli.app import main_app

    return CliRunner().invoke(
        main_app,
        [
            *("run", "--site", testing.SITE_KEY, "--start", DAY, "--end", DAY),
            *("--no-vod", "--distributed"),
        ],
    )


def _said(result) -> str:
    return " ".join(result.output.split())


def test_a_distributed_run_needs_a_machine_name(site, monkeypatch):
    monkeypatch.delenv(MACHINE_NAME, raising=False)

    result = _cli_run()

    assert result.exit_code == 1, result.output
    assert "needs a name for this machine" in _said(result)
    assert "processing.storage.machine_name" in _said(result)


def test_a_distributed_run_refuses_a_store_not_on_s3(site, monkeypatch):
    monkeypatch.setenv(MACHINE_NAME, "rivendell")
    loader_module.load_config.cache_clear()

    result = _cli_run()

    assert result.exit_code == 1, result.output
    assert "needs its stores on S3" in _said(result)
    assert "s3://bucket/prefix" in _said(result)


def _claims(repo, run_id: str) -> Claims:
    return Claims(
        repo,
        location="in-memory test store",
        machine_name="rivendell",
        run_id=run_id,
        stale_after=timedelta(minutes=15),
    )


def test_a_machine_name_in_a_live_claim_of_another_run_is_refused():
    repo = icechunk.Repository.create(icechunk.in_memory_storage())

    _claims(repo, "site-run-1").claim("canopy_01", (date(2025, 1, 1),) * 2)

    refuse_machine_name_in_use(_claims(repo, "site-run-1"))
    with pytest.raises(DistributedRunError, match="'rivendell' is in use") as error:
        refuse_machine_name_in_use(_claims(repo, "site-run-2"))
    assert "canopy_01" in str(error.value)
    assert "its own processing.storage.machine_name" in str(error.value)


class _SiteOnS3:
    """A site whose stores are on S3; only the paths are looked at."""

    gnss_store_path = "s3://bucket/sites/fangorn/gnss"
    vod_store_path = "s3://bucket/sites/fangorn/vod"


def test_a_distributed_run_with_vod_refuses_a_vod_store_that_doesnt_exist(
    monkeypatch,
):
    from canvodpy.orchestrator import distributed

    monkeypatch.setattr(distributed, "store_exists", lambda path: False)

    with pytest.raises(DistributedRunError, match="VOD store") as error:
        distributed.open_vod_claims(
            _SiteOnS3(),
            machine_name="rivendell",
            run_id="site-run-1",
            heartbeat_interval=timedelta(seconds=60),
        )
    assert _SiteOnS3.vod_store_path in str(error.value)
    assert "a run of one day on one machine, without --distributed" in str(error.value)


def test_a_distributed_run_with_vod_refuses_a_vod_store_not_on_s3(tmp_path):
    from canvodpy.orchestrator import distributed

    class _LocalVod(_SiteOnS3):
        vod_store_path = str(tmp_path / "vod")

    with pytest.raises(DistributedRunError, match="the VOD store is"):
        distributed.open_vod_claims(
            _LocalVod(),
            machine_name="rivendell",
            run_id="site-run-1",
            heartbeat_interval=timedelta(seconds=60),
        )


def _vod_site_on_s3(monkeypatch, stale_after_minutes: int | None):
    """A site on S3 whose VOD store exists and keeps ``stale_after_minutes``."""
    from canvodpy.orchestrator import distributed

    monkeypatch.setattr(distributed, "store_exists", lambda path: True)
    repo = icechunk.Repository.create(icechunk.in_memory_storage())
    if stale_after_minutes is not None:
        repo.set_metadata({"claims": {"stale_after_minutes": stale_after_minutes}})

    class _Site(_SiteOnS3):
        vod_store = SimpleNamespace(repo=repo)

    return _Site()


def test_claims_of_a_run_go_by_the_stale_time_of_the_store(monkeypatch):
    from canvodpy.orchestrator import distributed

    claims = distributed.open_vod_claims(
        _vod_site_on_s3(monkeypatch, 30),
        machine_name="rivendell",
        run_id="site-run-1",
        heartbeat_interval=timedelta(seconds=60),
    )

    assert claims.stale_after == timedelta(minutes=30)


def test_a_store_without_a_stale_time_has_the_default_for_a_run(monkeypatch):
    from canvodpy.orchestrator import distributed

    claims = distributed.open_vod_claims(
        _vod_site_on_s3(monkeypatch, None),
        machine_name="rivendell",
        run_id="site-run-1",
        heartbeat_interval=timedelta(seconds=60),
    )

    assert claims.stale_after == timedelta(minutes=15)


@pytest.mark.parametrize("heartbeat_seconds", [60, 120])
def test_a_heartbeat_not_shorter_than_the_stores_stale_time_is_refused(
    monkeypatch, heartbeat_seconds
):
    from canvodpy.orchestrator import distributed

    with pytest.raises(DistributedRunError) as error:
        distributed.open_vod_claims(
            _vod_site_on_s3(monkeypatch, 1),
            machine_name="rivendell",
            run_id="site-run-1",
            heartbeat_interval=timedelta(seconds=heartbeat_seconds),
        )
    said = str(error.value)
    assert f"heartbeat_interval_seconds ({heartbeat_seconds} s)" in said
    assert "stale time of claims (1 min)" in said
    assert "claims.stale_after_minutes" in said
