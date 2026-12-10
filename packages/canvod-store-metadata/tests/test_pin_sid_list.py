"""Stores of ``sids.mode: all`` keep the SID list they hold (#728).

``sids.mode: all`` keeps every SID of the global list of the canvodpy that
writes. v2.0.0 adds SIDs to it, and a group keeps its SID labels once for
all its data, so a v2.0.0 run with ``all`` is refused at its first write.
``pin_sid_list`` records ``sids.mode: custom`` with the SIDs the store
holds; runs with that ``sids`` section write on, and the VOD store follows
the new content-settings hash.
"""

from pathlib import Path

import numpy as np
import pytest
import xarray as xr
from icechunk.xarray import to_icechunk
from test_drop_clock import _gnss, _vod
from test_writers import _settings

from canvod.store_metadata import (
    commit_with_rebase,
    open_repository,
    read_repository_metadata,
)
from canvod.store_metadata.content import ContentSettingsError
from canvod.store_metadata.migration import (
    follow_gnss_content_hash,
    pin_sid_list,
    sids_to_pin,
)

HELD = ["E11|E1|C", "G01|L1|C", "R25|G1|C"]


def _write_group(path: Path, settings, group: str, sids: list[str]) -> None:
    epochs = np.array(
        ["2025-01-01T00:00:00", "2025-01-01T00:00:05"], dtype="datetime64[ns]"
    )
    ds = xr.Dataset(
        {"SNR": (("epoch", "sid"), np.full((2, len(sids)), 40.0))},
        coords={"epoch": epochs, "sid": sids},
    )
    session = open_repository(path).writable_session("main")
    to_icechunk(ds, session, group=group)
    commit_with_rebase(session, "data", store_path=path, config=settings)


def _custom(tmp_path: Path, sids: list[str]):
    settings = _settings(tmp_path)
    settings.sids.mode = "custom"
    settings.sids.preset = None
    settings.sids.custom_sids = list(sids)
    return settings


@pytest.fixture
def all_settings(tmp_path):
    settings = _settings(tmp_path)
    settings.sids.mode = "all"
    settings.sids.preset = None
    return settings


@pytest.fixture
def gnss(tmp_path, all_settings) -> Path:
    path = tmp_path / "gnss"
    _gnss(path, all_settings)
    _write_group(path, all_settings, "canopy_01", HELD)
    _write_group(path, all_settings, "reference_01", HELD)
    return path


def test_the_plan_names_the_sids_the_store_holds(gnss):
    assert sids_to_pin(gnss) == HELD


def test_the_store_records_custom_with_the_sids_it_holds(gnss, all_settings):
    pin_sid_list(gnss, who="NFB", config=all_settings)

    content = read_repository_metadata(gnss)["content_settings"]
    assert content["settings"]["sids"]["mode"] == "custom"
    assert content["settings"]["sids"]["custom_sids"] == HELD
    assert content["resolved_sids"] == HELD
    change = content["changes"][-1]
    assert (change["key"], change["old"]["mode"], change["who"]) == (
        "sids",
        "all",
        "NFB",
    )


def test_runs_with_the_pinned_sids_write_and_runs_with_all_are_refused(
    gnss, all_settings, tmp_path
):
    pin_sid_list(gnss, who="NFB", config=all_settings)
    custom = _custom(tmp_path, HELD)

    _gnss(gnss, custom)
    _write_group(gnss, custom, "canopy_02", HELD)
    with pytest.raises(ContentSettingsError, match="sids"):
        _gnss(gnss, all_settings)


def test_the_new_hash_is_the_hash_of_a_new_store_with_those_sids(
    gnss, all_settings, tmp_path
):
    pin_sid_list(gnss, who="NFB", config=all_settings)
    fresh = _gnss(tmp_path / "gnss-fresh", _custom(tmp_path, HELD))

    pinned = read_repository_metadata(gnss)["content_settings"]["hash"]
    assert pinned == fresh["content_settings"]["hash"]


def test_a_store_that_picks_its_sids_has_nothing_to_pin(tmp_path):
    custom = _custom(tmp_path, HELD)
    path = tmp_path / "gnss"
    _gnss(path, custom)
    _write_group(path, custom, "canopy_01", HELD)

    assert sids_to_pin(path) is None
    assert pin_sid_list(path, who="NFB", config=custom) is None


def test_a_store_without_data_has_nothing_to_pin(tmp_path, all_settings):
    path = tmp_path / "gnss"
    _gnss(path, all_settings)

    assert sids_to_pin(path) is None
    assert pin_sid_list(path, who="NFB", config=all_settings) is None


def test_groups_with_different_sid_lists_are_refused(tmp_path, all_settings):
    path = tmp_path / "gnss"
    _gnss(path, all_settings)
    _write_group(path, all_settings, "canopy_01", HELD)
    _write_group(path, all_settings, "reference_01", HELD[:2])

    with pytest.raises(ValueError, match="different SID lists"):
        pin_sid_list(path, who="NFB", config=all_settings)
    content = read_repository_metadata(path)["content_settings"]
    assert content["settings"]["sids"]["mode"] == "all"


def test_the_vod_store_follows_the_new_gnss_hash(gnss, all_settings, tmp_path):
    vod = tmp_path / "vod"
    _vod(vod, all_settings, read_repository_metadata(gnss))
    pin_sid_list(gnss, who="NFB", config=all_settings)
    custom = _custom(tmp_path, HELD)

    follow_gnss_content_hash(vod, gnss, who="NFB", config=custom)

    _vod(vod, custom, read_repository_metadata(gnss))


def test_the_refusal_of_a_run_with_all_says_what_to_copy(gnss, all_settings):
    pin_sid_list(gnss, who="NFB", config=all_settings)

    with pytest.raises(
        ContentSettingsError, match="recorded the SIDs this store holds"
    ):
        _gnss(gnss, all_settings)
