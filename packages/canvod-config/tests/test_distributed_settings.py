"""Settings of distributed runs (ADR 0029): machine name, heartbeat, stale time."""

from __future__ import annotations

from datetime import timedelta

import pytest
from pydantic import ValidationError

from canvod.config.models import StorageConfig


def storage(tmp_path, **kwargs) -> StorageConfig:
    return StorageConfig(stores_root_dir=tmp_path, **kwargs)


def test_defaults_have_no_machine_name_a_minute_heartbeat_and_15_minutes_stale(
    tmp_path,
):
    settings = storage(tmp_path)

    assert settings.machine_name is None
    assert settings.heartbeat_interval == timedelta(seconds=60)
    assert settings.stale_after == timedelta(minutes=15)


@pytest.mark.parametrize("name", ["rivendell", "lothlorien-02", "Mordor_1"])
def test_a_machine_name_follows_the_rule_of_site_names(tmp_path, name):
    assert storage(tmp_path, machine_name=name).machine_name == name


@pytest.mark.parametrize("name", ["", "two words", "a--b", "-edge", "x/y", "ö"])
def test_a_machine_name_breaking_the_rule_is_refused(tmp_path, name):
    with pytest.raises(ValidationError, match="machine_name"):
        storage(tmp_path, machine_name=name)


@pytest.mark.parametrize(("heartbeat", "stale"), [(60, 1), (120, 2), (900, 15)])
def test_a_stale_time_not_longer_than_the_heartbeat_is_refused(
    tmp_path, heartbeat, stale
):
    with pytest.raises(ValidationError, match="longer than"):
        storage(
            tmp_path,
            heartbeat_interval_seconds=heartbeat,
            stale_after_minutes=stale,
        )


def test_a_stale_time_longer_than_the_heartbeat_is_accepted(tmp_path):
    settings = storage(tmp_path, heartbeat_interval_seconds=10, stale_after_minutes=1)

    assert settings.stale_after > settings.heartbeat_interval
