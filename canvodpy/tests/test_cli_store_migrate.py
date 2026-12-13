"""canvodpy store migrate: a site's stores from canVODpy 0.x in one go (#456)."""

from __future__ import annotations

import pytest
import yaml
from canvodpy.cli.app import main_app
from test_cli_store import _env, _write_config, _write_old_form_store
from typer.testing import CliRunner

import canvod.config.loader as loader_module

runner = CliRunner()


@pytest.fixture(autouse=True)
def _clear_config_cache():
    loader_module.load_config.cache_clear()
    yield
    loader_module.load_config.cache_clear()


def _migrate(config_dir, *args, input=None):
    loader_module.load_config.cache_clear()
    yes = [] if input is not None else ["--yes"]
    return runner.invoke(
        main_app,
        ["store", "migrate", "TestSite", *yes, *args],
        env=_env(config_dir),
        input=input,
    )


def _setup(tmp_path, folder="rinex", **settings):
    config_dir = tmp_path / "config"
    stores_root = tmp_path / "stores"
    _write_config(config_dir, stores_root)
    if settings:
        _change_settings(config_dir, settings)
    store_path = stores_root / "TestSite" / folder
    _write_old_form_store(store_path)
    _add_log_book(store_path)
    return config_dir, stores_root / "TestSite"


def _add_log_book(store_path, group="canopy_01") -> None:
    """The log book of the old store's one file, as canVODpy 0.x kept it."""
    import numpy as np
    import zarr

    from canvod.store_metadata import open_repository

    session = open_repository(store_path).writable_session("main")
    table = zarr.open_group(session.store, mode="a").require_group(
        f"{group}/metadata/table"
    )
    start, end = np.array(
        ["2025-01-01T00:00:00", "2025-01-01T00:00:30"], dtype="datetime64[ns]"
    ).astype(np.int64)
    table.create_array("index", data=np.array([0]))
    table.create_array("rinex_hash", data=np.array(["hash0"]))
    table.create_array("action", data=np.array(["initial"]))
    table.create_array("start", data=np.array([start]))
    table.create_array("end", data=np.array([end]))
    session.commit("log book")


def _text(result) -> str:
    """The output in one line: the console wraps long lines."""
    return " ".join(result.output.split())


def _change_settings(config_dir, processing: dict) -> None:
    path = config_dir / "canvod-settings.yaml"
    data = yaml.safe_load(path.read_text())
    for section, values in processing.items():
        data["processing"].setdefault(section, {}).update(values)
    path.write_text(yaml.safe_dump(data))
    loader_module.load_config.cache_clear()


def _add_clock(store_path) -> None:
    """A clock variable, as runs with fetch_clock: true wrote it."""
    import numpy as np
    import zarr

    from canvod.store_metadata import open_repository

    session = open_repository(store_path).writable_session("main")
    group = zarr.open_group(session.store, mode="r+", path="canopy_01")
    clock = group.create_array(
        "clock", shape=(2, 2), dtype="float64", dimension_names=("epoch", "sid")
    )
    clock[:] = np.full((2, 2), 1e-4)
    session.commit("clock")


def _arrays(store_path) -> set[str]:
    import zarr

    from canvod.store_metadata import open_repository

    session = open_repository(store_path).readonly_session(branch="main")
    return set(zarr.open_group(session.store, mode="r", path="canopy_01").array_keys())


def test_a_0x_site_is_moved_to_gnss_and_migrated(tmp_path):
    from canvod.store_metadata import read_repository_metadata

    config_dir, site = _setup(tmp_path)

    result = _migrate(config_dir)

    assert result.exit_code == 0, result.output
    assert not (site / "rinex").exists()
    repository = read_repository_metadata(site / "gnss")
    assert repository["identity"]["id"] == "testsite-gnss"
    assert repository["content_settings"]["origin"] == "migrated"
    again = _migrate(config_dir)
    assert again.exit_code == 0, again.output
    assert "are migrated" in _text(again)


def test_the_plan_is_shown_and_nothing_happens_without_a_yes(tmp_path):
    config_dir, site = _setup(tmp_path)

    result = _migrate(config_dir, input="n\n")

    assert result.exit_code == 1
    assert "rinex/ -> gnss/" in _text(result)
    assert "history" in _text(result)
    assert (site / "rinex").exists()
    assert not (site / "gnss").exists()


def test_a_store_made_with_clk_files_loses_its_clock(tmp_path):
    from canvod.store_metadata import read_repository_metadata

    config_dir, site = _setup(tmp_path, aux_data={"fetch_clock": True})
    _add_clock(site / "rinex")
    _change_settings(config_dir, {"aux_data": {"fetch_clock": False}})

    plan = _migrate(config_dir, input="n\n")
    assert "'clock' of the groups canopy_01" in _text(plan)
    result = _migrate(config_dir)

    assert result.exit_code == 0, result.output
    assert "clock" not in _arrays(site / "gnss")
    content = read_repository_metadata(site / "gnss")["content_settings"]
    assert content["settings"]["processing"]["aux_data"]["fetch_clock"] is False


def test_another_folder_name_needs_the_new_name(tmp_path):
    from canvod.store_metadata import read_repository_metadata

    config_dir, site = _setup(tmp_path, folder="gnss_2024")

    refused = _migrate(config_dir)
    assert refused.exit_code == 1
    assert "--rename gnss_2024=gnss-SUFFIX" in _text(refused)

    bad = _migrate(config_dir, "--rename", "gnss_2024=GNSS-2024")
    assert bad.exit_code == 1
    assert "not allowed" in _text(bad)

    result = _migrate(config_dir, "--rename", "gnss_2024=gnss")
    assert result.exit_code == 0, result.output
    assert read_repository_metadata(site / "gnss")["identity"]["id"] == "testsite-gnss"


def test_rinex_next_to_gnss_is_refused(tmp_path):
    config_dir, site = _setup(tmp_path)
    _write_old_form_store(site / "gnss")

    result = _migrate(config_dir)

    assert result.exit_code == 1
    assert "exists already" in _text(result)
    assert (site / "rinex").exists()


def test_a_rerun_with_the_same_values_passes_the_migrated_stores(tmp_path):
    """A run stopped by the VOD store ends with the same line run again."""
    from canvod.store_metadata import read_repository_metadata

    config_dir, site = _setup(tmp_path)
    _write_old_form_store(site / "vod", store_type="vod_store")
    values = [
        "--gnss-set",
        "identity.description=Beech forest observations",
        "--vod-set",
        "identity.description=Beech forest VOD",
    ]

    first = _migrate(config_dir, *values)
    assert first.exit_code == 1, first.output
    assert "no log book" in _text(first)
    _add_log_book(site / "vod", "tau_omega/canopy_01_vs_reference_01")
    again = _migrate(config_dir, *values)

    assert again.exit_code == 0, again.output
    description = read_repository_metadata(site / "vod")["identity"]["description"]
    assert description == "Beech forest VOD"


def test_a_vod_store_left_behind_by_a_stopped_run_follows_on_a_rerun(
    tmp_path, monkeypatch
):
    """Stopped after the clock step, a rerun still moves the VOD store on."""
    from canvod.store_metadata import migration, read_repository_metadata

    config_dir, site = _setup(tmp_path, folder="gnss", aux_data={"fetch_clock": True})
    _add_clock(site / "gnss")
    _write_old_form_store(site / "vod", store_type="vod_store")
    _add_log_book(site / "vod", "tau_omega/canopy_01_vs_reference_01")
    for store in ("gnss", "vod"):
        loader_module.load_config.cache_clear()
        runner.invoke(
            main_app,
            ["store", "migrate-metadata", "TestSite", "--store", store, "--yes"],
            env=_env(config_dir),
        )
    _change_settings(config_dir, {"aux_data": {"fetch_clock": False}})

    def stopped(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(migration, "follow_gnss_content_hash", stopped)
    assert _migrate(config_dir).exit_code != 0
    monkeypatch.undo()
    plan = _migrate(config_dir, input="n\n")
    again = _migrate(config_dir)

    assert "new content-settings hash" in _text(plan)
    assert again.exit_code == 0, again.output
    gnss = read_repository_metadata(site / "gnss")["content_settings"]
    vod = read_repository_metadata(site / "vod")["content_settings"]
    assert vod["gnss_content_hash"] == gnss["hash"]


def test_a_missing_field_is_named_with_the_store_migrate_option(tmp_path):
    """The message names --gnss-set, the option of canvodpy store migrate."""
    config_dir = tmp_path / "config"
    _write_config(config_dir, tmp_path / "stores")
    _write_old_form_store(tmp_path / "stores" / "TestSite" / "rinex", complete=False)

    result = _migrate(config_dir)

    assert result.exit_code == 1, result.output
    assert "Give the missing fields with --gnss-set FIELD=VALUE" in _text(result)


def test_a_rerun_after_missing_content_settings_passes_the_written_fields(
    tmp_path, monkeypatch
):
    """Stopped at the content settings, the same line plus the setting ends it."""
    import copy

    from canvod.store_metadata import migration, read_repository_metadata

    real = migration.first_recorded_settings

    def without_parser(*args, **kwargs):
        """As a store whose first commit does not record rinex_v3_parser."""
        snapshot_id, recorded = real(*args, **kwargs)
        recorded = copy.deepcopy(recorded)
        del recorded["processing"]["params"]["rinex_v3_parser"]
        return snapshot_id, recorded

    monkeypatch.setattr(migration, "first_recorded_settings", without_parser)
    config_dir, site = _setup(tmp_path)
    description = ["--gnss-set", "identity.description=Beech forest observations"]

    first = _migrate(config_dir, *description)
    assert first.exit_code == 1, first.output
    assert (
        "canvodpy store migrate TestSite --gnss-set "
        "processing.params.rinex_v3_parser=VALUE"
    ) in _text(first)
    again = _migrate(
        config_dir,
        *description,
        "--gnss-set",
        "processing.params.rinex_v3_parser=validated",
    )

    assert again.exit_code == 0, again.output
    repository = read_repository_metadata(site / "gnss")
    assert repository["identity"]["description"] == "Beech forest observations"
    parser = repository["content_settings"]["settings"]["processing"]["params"]
    assert parser["rinex_v3_parser"] == "validated"


def test_a_store_the_settings_dont_name_is_only_moved_and_named(tmp_path):
    """vod_2024/ moves to vod-2024/; the settings point to vod/."""
    from canvod.store_metadata import read_repository_metadata

    config_dir, site = _setup(tmp_path)
    _write_old_form_store(site / "vod_2024", store_type="vod_store")

    result = _migrate(config_dir, "--rename", "vod_2024=vod-2024")
    again = _migrate(config_dir)

    assert result.exit_code == 0, result.output
    assert (site / "vod-2024").exists()
    assert not read_repository_metadata(site / "vod-2024")
    hint = "set processing.storage.vod_store_name: vod-2024 and run the command again"
    assert "vod-2024/ is not one of the stores your settings name" in _text(result)
    assert hint in _text(result)
    assert "are migrated" in _text(again)
    assert hint in _text(again)


# ── Stores of canVODpy 1.x: the move to group summaries (#738) ──────────────


def _v1_site(tmp_path):
    """A site whose GNSS store is in the form canVODpy 1.x left it in."""
    from canvod.store_metadata.testing import write_form_2

    config_dir, site = _setup(tmp_path)
    assert _migrate(config_dir).exit_code == 0
    write_form_2(site / "gnss")
    return config_dir, site


def _form(store_path) -> str:
    from canvod.store_metadata import read_repository_metadata

    return read_repository_metadata(store_path)["metadata_version"]


def test_a_v1_store_is_moved_to_group_summaries(tmp_path):
    from canvod.store_metadata.schema import FORM_VERSION

    config_dir, site = _v1_site(tmp_path)

    result = _migrate(config_dir)

    assert result.exit_code == 0, result.output
    assert "from the form 2.0.0" in _text(result)
    assert _form(site / "gnss") == FORM_VERSION
    assert "are migrated" in _text(_migrate(config_dir))


def test_a_dry_run_lists_the_steps_and_changes_nothing(tmp_path):
    from canvod.store_metadata import open_repository

    config_dir, site = _v1_site(tmp_path)
    tip = open_repository(site / "gnss").lookup_branch("main")

    result = _migrate(config_dir, "--dry-run")

    assert result.exit_code == 0, result.output
    assert "from the form 2.0.0" in _text(result)
    assert "nothing was changed" in _text(result)
    assert open_repository(site / "gnss").lookup_branch("main") == tip
    assert _form(site / "gnss") == "2.0.0"


@pytest.mark.parametrize("command", ["migrate-metadata", "migrate-layout"])
def test_the_single_step_commands_warn_and_still_work(tmp_path, command):
    config_dir, _ = _setup(tmp_path, folder="gnss")
    _migrate(config_dir)

    with pytest.warns(FutureWarning, match="canvodpy store migrate SITE"):
        result = runner.invoke(
            main_app,
            ["store", command, "TestSite", "--store", "gnss", "--yes"],
            env=_env(config_dir),
        )

    assert result.exit_code == 0, result.output
    assert "already" in _text(result)


# ── Stores of sids.mode: all keep the SIDs they hold (#728) ─────────────────


def test_a_store_of_sids_mode_all_records_the_sids_it_holds(tmp_path):
    from canvod.store_metadata import read_repository_metadata

    config_dir = tmp_path / "config"
    stores_root = tmp_path / "stores"
    _write_config(config_dir, stores_root)
    path = config_dir / "canvod-settings.yaml"
    data = yaml.safe_load(path.read_text())
    data["sids"] = {"mode": "all"}
    path.write_text(yaml.safe_dump(data))
    loader_module.load_config.cache_clear()
    _write_old_form_store(stores_root / "TestSite" / "rinex")
    _add_log_book(stores_root / "TestSite" / "rinex")
    gnss = stores_root / "TestSite" / "gnss"

    result = _migrate(config_dir)

    assert result.exit_code == 0, result.output
    assert "Recorded sids.mode: custom" in _text(result)
    content = read_repository_metadata(gnss)["content_settings"]
    assert content["settings"]["sids"]["mode"] == "custom"
    assert content["resolved_sids"] == content["settings"]["sids"]["custom_sids"]
    assert content["resolved_sids"]


def _add_paths(store_path, data_root) -> str:
    """The path columns of a v1.x log book: the file's absolute path (#692)."""
    import numpy as np
    import zarr

    from canvod.store_metadata import open_repository

    absolute = str(data_root / "canopy" / "25001" / "FANG001a00.25o")
    session = open_repository(store_path).writable_session("main")
    table = zarr.open_group(session.store, mode="a", path="canopy_01/metadata/table")
    for column, value in (
        ("fname", absolute),
        ("physical_path", absolute),
        ("rel_path", absolute[1:]),  # its last parts
    ):
        table.create_array(column, shape=(1,), dtype=str)[:] = np.array([value])
    session.commit("v1.x log book paths")
    return absolute


def test_a_v1_log_book_gets_paths_below_the_data_root(tmp_path):
    import zarr

    from canvod.store_metadata import open_repository

    config_dir, site = _v1_site(tmp_path)
    _add_paths(site / "gnss", tmp_path / "stores" / "raw")

    plan = _migrate(config_dir, "--dry-run")
    assert "below the site's data root" in _text(plan)

    result = _migrate(config_dir)

    assert result.exit_code == 0, result.output
    assert "Older snapshots still hold the absolute paths" in _text(result)
    session = open_repository(site / "gnss").readonly_session(branch="main")
    table = zarr.open_group(session.store, mode="r", path="canopy_01/metadata/table")
    below = "canopy/25001/FANG001a00.25o"
    for column in ("fname", "rel_path", "physical_path"):
        assert [str(v) for v in table[column][...]] == [below]
    assert "are migrated" in _text(_migrate(config_dir))
