"""Derived-store updaters: plugins that runs call after each commit (#688).

An installed package declares an updater (entry point group
``canvodpy.derived_store_updaters``, ADR 0028). After each unit of days a
run commits to the GNSS store or the VOD store, canvodpy calls every
updater once with the commit. A failing updater is reported with its
package's name; the run goes on and exits with code 3.
"""

from __future__ import annotations

import textwrap
import threading
from datetime import date
from importlib.metadata import EntryPoint
from types import SimpleNamespace

import pytest
import structlog
from canvodpy.factories import register_plugins
from canvodpy.orchestrator.derived_updates import (
    UpdateFailure,
    update_derived_stores,
)
from canvodpy.orchestrator.pipeline import PipelineOrchestrator

from canvod.store.derived import DerivedStoreUpdater, StoreCommit
from canvod.utils import plugins
from canvod.utils.plugins import DERIVED_STORE_UPDATER_GROUP, PluginError

_UPDATER_MODULE = """
from canvod.store.derived import DerivedStoreUpdater

CALLS = []


class Recorder(DerivedStoreUpdater):
    def update(self, commit):
        CALLS.append(commit)


class Broken(DerivedStoreUpdater):
    def update(self, commit):
        raise OSError("rollup store is full")


class Abstract(DerivedStoreUpdater):
    pass


class NotAnUpdater:
    def update(self, commit):
        pass
"""

COMMIT = StoreCommit(
    site="Rosalia",
    store="gnss",
    store_path="/stores/gnss",
    snapshot_id="SNAP",
    days=(date(2025, 1, 1), date(2025, 1, 2)),
    groups=("canopy_01",),
)


@pytest.fixture
def installed(monkeypatch, tmp_path):
    """Install fake updater entry points: ``installed(name, value)``.

    Returns the module of the updaters, whose ``CALLS`` lists the commits
    ``Recorder`` was called with.
    """
    module = f"my_updaters_{tmp_path.name.replace('-', '_')}"
    (tmp_path / f"{module}.py").write_text(textwrap.dedent(_UPDATER_MODULE))
    monkeypatch.syspath_prepend(str(tmp_path))
    eps: list[EntryPoint] = []
    monkeypatch.setattr(
        plugins,
        "entry_points",
        lambda group: [ep for ep in eps if ep.group == group],
    )
    plugins.load_plugins.cache_clear()

    def install(name: str, cls: str) -> None:
        eps.append(
            EntryPoint(
                name=name, value=f"{module}:{cls}", group=DERIVED_STORE_UPDATER_GROUP
            )
        )
        plugins.load_plugins.cache_clear()

    install.module = module
    yield install
    plugins.load_plugins.cache_clear()


def _calls(installed) -> list[StoreCommit]:
    import importlib

    return importlib.import_module(installed.module).CALLS


# ── The runner ────────────────────────────────────────────────────────────


def test_no_updater_installed_calls_nothing(installed) -> None:
    assert update_derived_stores(COMMIT, log=structlog.get_logger()) == []


def test_each_updater_gets_the_commit(installed) -> None:
    installed("rollup", "Recorder")
    installed("statistics", "Recorder")

    failures = update_derived_stores(COMMIT, log=structlog.get_logger())

    assert failures == []
    assert _calls(installed) == [COMMIT, COMMIT]


def test_a_failing_updater_is_named_and_the_others_still_run(installed) -> None:
    installed("a_broken", "Broken")
    installed("b_rollup", "Recorder")

    with structlog.testing.capture_logs() as logs:
        failures = update_derived_stores(COMMIT, log=structlog.get_logger())

    assert _calls(installed) == [COMMIT]
    [failure] = failures
    assert failure.updater == "a_broken"
    assert failure.error == "OSError: rollup store is full"
    # Without package metadata (as here) the entry point value stands in.
    assert installed.module in failure.package
    assert "2025-01-01 to 2025-01-02" in failure.describe()
    [logged] = [e for e in logs if e["event"] == "derived_store_update_failed"]
    assert logged["updater"] == "a_broken"
    assert logged["package"] == failure.package


# ── Checks when canvodpy is imported ──────────────────────────────────────


def test_an_updater_plugin_registers(installed) -> None:
    installed("rollup", "Recorder")
    register_plugins()


@pytest.mark.parametrize(
    ("cls", "message"),
    [
        ("NotAnUpdater", "must inherit"),
        ("Abstract", "does not implement update"),
        ("NoSuchClass", "cannot be imported"),
    ],
)
def test_a_broken_updater_plugin_fails_loudly(installed, cls, message) -> None:
    installed("bad", cls)
    with pytest.raises(PluginError, match=message):
        register_plugins()


def test_the_contract_is_an_abstract_class() -> None:
    with pytest.raises(TypeError):
        DerivedStoreUpdater()  # type: ignore[abstract]


# ── The GNSS phase: once per unit that wrote data ─────────────────────────


def _orchestrator() -> PipelineOrchestrator:
    """An orchestrator with only what ``_update_derived_stores`` uses."""
    orchestrator = object.__new__(PipelineOrchestrator)
    store = SimpleNamespace(
        store_path="/stores/gnss",
        repo=SimpleNamespace(lookup_branch=lambda branch: f"tip-of-{branch}"),
    )
    orchestrator.site = SimpleNamespace(site_name="Rosalia", gnss_store=store)
    orchestrator._logger = structlog.get_logger()
    orchestrator._run = None
    orchestrator._finish_lock = threading.Lock()
    return orchestrator


def test_a_unit_that_wrote_days_is_one_commit(installed) -> None:
    installed("rollup", "Recorder")
    orchestrator = _orchestrator()
    orchestrator._finish_receiver_day("canopy_01", "2025002", "written")
    orchestrator._finish_receiver_day("reference_01", "2025001", "written")
    orchestrator._finish_receiver_day("canopy_01", "2025001", "skipped")
    orchestrator._finish_receiver_day("canopy_01", "2025003", "written")

    orchestrator._update_derived_stores(["2025001", "2025002"])

    assert _calls(installed) == [
        StoreCommit(
            site="Rosalia",
            store="gnss",
            store_path="/stores/gnss",
            snapshot_id="tip-of-main",
            days=(date(2025, 1, 1), date(2025, 1, 2)),
            groups=("canopy_01", "reference_01"),
        )
    ]
    # The next unit's day is passed with the next unit.
    orchestrator._update_derived_stores(["2025003"])
    assert _calls(installed)[-1].days == (date(2025, 1, 3),)
    assert orchestrator.failed_updates == ()


def test_a_unit_that_wrote_nothing_calls_nothing(installed) -> None:
    installed("rollup", "Recorder")
    orchestrator = _orchestrator()
    orchestrator._finish_receiver_day("canopy_01", "2025001", "skipped")
    orchestrator._finish_receiver_day("reference_01", "2025001", "failed")

    orchestrator._update_derived_stores(["2025001"])

    assert _calls(installed) == []


def test_a_failed_gnss_update_is_kept(installed) -> None:
    installed("broken", "Broken")
    orchestrator = _orchestrator()
    orchestrator._finish_receiver_day("canopy_01", "2025001", "written")

    orchestrator._update_derived_stores(["2025001"])

    [failure] = orchestrator.failed_updates
    assert failure.commit.store == "gnss"
    assert failure.updater == "broken"


# ── What a run reports ────────────────────────────────────────────────────

DAY = "2025001"


@pytest.fixture
def site(tmp_path, monkeypatch):
    """The made-up test site with one day of files, settings in tmp_path."""
    from canvodpy.orchestrator.discovery import clear_discovery_cache
    from test_run_discovery_messages import _write_site

    import canvod.config.loader as loader_module

    monkeypatch.setenv("CANVOD_CONFIG_DIR", str(_write_site(tmp_path)))
    loader_module.load_config.cache_clear()
    clear_discovery_cache()
    yield
    loader_module.load_config.cache_clear()
    clear_discovery_cache()


def _a_failed_update(self, **_kwargs):
    """The run of DAY: both receivers are written, the updater fails."""
    self._finish_receiver_day("canopy_01", DAY, "written", bytes_added=1)
    self._finish_receiver_day("reference_01", DAY, "written", bytes_added=1)
    self._failed_updates = (
        UpdateFailure(
            updater="rollup",
            package="my-rollup",
            commit=COMMIT,
            error="OSError: rollup store is full",
        ),
    )
    yield {DAY: ("canopy_01", "reference_01")}


def test_a_failed_update_makes_the_exit_code_3(site, monkeypatch) -> None:
    from canvodpy.cli.app import main_app
    from typer.testing import CliRunner

    from canvod.utils import testing

    monkeypatch.setattr(PipelineOrchestrator, "store_by_unit", _a_failed_update)

    result = CliRunner().invoke(
        main_app,
        ["run", "--site", testing.SITE_KEY, "--start", DAY, "--end", DAY, "--no-vod"],
    )

    assert result.exit_code == 3, result.output
    output = " ".join(result.output.split())
    assert "1 derived-store update failed" in output
    assert "'rollup' of my-rollup" in output
    assert "receiver-day" not in output


def test_process_day_raises_when_an_update_failed(site, monkeypatch) -> None:
    from canvodpy.workflows.tasks import process_day

    from canvod.utils import testing

    monkeypatch.setattr(PipelineOrchestrator, "store_by_unit", _a_failed_update)

    with pytest.raises(RuntimeError, match="'rollup' of my-rollup"):
        process_day(testing.SITE_KEY, DAY)


# ── A real run on the Rosalia test data ───────────────────────────────────


@pytest.fixture
def one_day(rosalia_site, tmp_path):
    """The Rosalia site on 2025001, with its VOD analysis."""
    from synthetic_days import RECEIVERS, site_data

    from canvod.utils import testing

    config, test_site = rosalia_site
    site = config.sites.sites[testing.SITE_KEY]
    site.receivers = dict(test_site._site_config.receivers)
    site.vod_analyses = dict(test_site._site_config.vod_analyses)
    every_file = dict.fromkeys(RECEIVERS, slice(None))
    data = site_data(tmp_path / "data", {DAY: every_file}, tmp_path / "synthetic")
    config.processing.storage.stores_root_dir = tmp_path / "stores"
    site.gnss_site_data_root = str(data)
    return config


@pytest.mark.integration
def test_a_run_calls_the_updater_once_per_commit(one_day, installed) -> None:
    from canvod.store.day_blocks import load_group
    from canvod.utils import testing
    from canvodpy import Site

    installed("rollup", "Recorder")
    site = Site(testing.SITE_KEY)
    with site.pipeline(n_workers=2) as pipeline:
        units = list(pipeline.run(DAY, DAY))

    assert [sorted(unit.days) for unit in units] == [[DAY]]
    assert pipeline.failed_updates == ()
    gnss, vod = _calls(installed)
    assert (gnss.site, gnss.store, gnss.days) == (
        testing.SITE_KEY,
        "gnss",
        (date(2025, 1, 1),),
    )
    assert set(gnss.groups) == set(units[0].days[DAY])
    assert (vod.store, vod.days) == ("vod", (date(2025, 1, 1),))
    assert vod.groups == ("tau_omega/canopy_01_vs_reference_01",)
    assert vod.snapshot_id == units[0].vod.snapshot_id

    # The updater can read what the commit wrote, at the commit's snapshot.
    session = site._site.gnss_store.repo.readonly_session(snapshot_id=gnss.snapshot_id)
    day = load_group(session.store, gnss.groups[0], drop_empty=True)
    assert day.sizes["epoch"] > 0


@pytest.mark.integration
def test_a_failing_updater_leaves_the_stores_written(one_day, installed) -> None:
    from canvod.utils import testing
    from canvodpy import Site

    installed("broken", "Broken")
    with Site(testing.SITE_KEY).pipeline(n_workers=2) as pipeline:
        units = list(pipeline.run(DAY, DAY))

    assert pipeline.failed_receiver_days == ()
    assert [f.commit.store for f in pipeline.failed_updates] == ["gnss", "vod"]
    assert all(f.updater == "broken" for f in pipeline.failed_updates)
    assert units[0].vod.written["canopy_01_vs_reference_01"]
