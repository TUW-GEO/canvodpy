"""Settings of distributed runs (ADR 0029): machine name, heartbeat, stale time."""

from __future__ import annotations

from datetime import timedelta

import pytest
from pydantic import ValidationError

from canvod.config.models import ReceiverConfig, SiteConfig, StorageConfig


def storage(tmp_path, **kwargs) -> StorageConfig:
    return StorageConfig(stores_root_dir=tmp_path, **kwargs)


def test_defaults_have_no_machine_name_and_a_minute_heartbeat(tmp_path):
    settings = storage(tmp_path)

    assert settings.machine_name is None
    assert settings.heartbeat_interval == timedelta(seconds=60)


@pytest.mark.parametrize("name", ["rivendell", "lothlorien-02", "Mordor_1"])
def test_a_machine_name_follows_the_rule_of_site_names(tmp_path, name):
    assert storage(tmp_path, machine_name=name).machine_name == name


@pytest.mark.parametrize("name", ["", "two words", "a--b", "-edge", "x/y", "ö"])
def test_a_machine_name_breaking_the_rule_is_refused(tmp_path, name):
    with pytest.raises(ValidationError, match="machine_name"):
        storage(tmp_path, machine_name=name)


def test_storage_settings_take_no_stale_time(tmp_path):
    """The stale time is the store's (#827): the site sets it for a new store."""
    with pytest.raises(ValidationError, match="claim_stale_after_minutes"):
        storage(tmp_path, stale_after_minutes=15)


def _site(**kwargs) -> SiteConfig:
    return SiteConfig(
        gnss_site_data_root="/data/fangorn",
        receivers={"canopy_01": ReceiverConfig(type="canopy", directory="c")},
        **kwargs,
    )


def test_a_site_gives_its_new_stores_a_stale_time_of_15_minutes_by_default():
    assert _site().claim_stale_after_minutes == 15
    assert _site(claim_stale_after_minutes=30).claim_stale_after_minutes == 30


@pytest.mark.parametrize("minutes", [0, -1])
def test_a_site_stale_time_not_above_zero_is_refused(minutes):
    with pytest.raises(ValidationError, match="claim_stale_after_minutes"):
        _site(claim_stale_after_minutes=minutes)
