"""Settings removed in v2.0.0 fail with their replacement (ADR 0027)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from canvod.config import load_config
from canvod.config.loader import ConfigValidationError
from canvod.config.models import (
    IcechunkConfig,
    LoggingConfig,
    MetadataConfig,
    ProcessingConfig,
    ProcessingParams,
    ReceiverConfig,
    SiteConfig,
    StorageConfig,
)
from canvod.utils import testing
from canvod.utils.tools import RemovedError

RECEIVER = {"type": "canopy", "directory": "can/raw"}
SITE = {"gnss_site_data_root": "/data", "receivers": {"canopy_01": RECEIVER}}
METADATA = {
    "author": testing.PERSON_NAME,
    "email": testing.PERSON_EMAIL,
    "institution": testing.INSTITUTION,
}


@pytest.mark.parametrize(
    ("model", "settings", "key", "since", "replacement"),
    [
        (ProcessingParams, {}, "days_per_batch", "v1.0.0", "max_memory_gb"),
        (
            IcechunkConfig,
            {},
            "zarr_async_concurrency",
            "v1.1.0",
            "aux_data.zarr_async_concurrency",
        ),
        (LoggingConfig, {}, "log_file_name", "v1.0.0", "fixed names under 'log_dir'"),
        (StorageConfig, {}, "vod_store_strategy", "v1.0.0", "vod_store_name"),
        (
            MetadataConfig,
            METADATA,
            "store_description",
            "v1.0.0",
            "sites.<name>.store_description",
        ),
        (ReceiverConfig, RECEIVER, "scs_from", "v0.4.0", "paired_canopies"),
        (ReceiverConfig, RECEIVER, "naming", "v1.0.0", "'recipe'"),
        (SiteConfig, SITE, "naming", "v1.0.0", "'recipe' on each receiver"),
    ],
)
def test_a_removed_key_names_its_replacement(model, settings, key, since, replacement):
    with pytest.raises(ValidationError) as error:
        model(**settings, **{key: "anything"})
    [detail] = [e for e in error.value.errors() if e["loc"] == (key,)]
    assert detail["type"] == "removed_setting"
    assert detail["loc"] == (key,)
    assert f"deprecated in {since} and removed in v2.0.0" in detail["msg"]
    assert replacement in detail["msg"]


def test_a_removed_key_with_no_value_fails_too():
    with pytest.raises(ValidationError, match=r"removed in v2\.0\.0"):
        ProcessingParams(days_per_batch=None)


def test_final_ephemeris_names_precise():
    with pytest.raises(
        ValidationError, match=r"'final' was deprecated in v1.1.0 .*'precise'"
    ):
        ProcessingParams(ephemeris_source="final")


def test_a_settings_file_with_a_removed_key_fails_with_its_replacement(
    tmp_path: Path, monkeypatch
):
    path = testing.write_settings(tmp_path / "config")
    settings = json.loads(path.read_text())
    settings["processing"]["params"] = {"days_per_batch": 3}
    path.write_text(json.dumps(settings))
    load_config.cache_clear()
    try:
        with pytest.raises(ConfigValidationError) as error:
            load_config(config_dir=path.parent)
    finally:
        load_config.cache_clear()
    message = str(error.value)
    assert "days_per_batch" in message
    assert "removed in v2.0.0" in message
    assert "max_memory_gb" in message


@pytest.mark.parametrize(
    ("call", "replacement"),
    [
        (lambda: LoggingConfig().get_log_file(), "get_log_dir"),
        (
            lambda: object.__new__(ProcessingConfig).processing,
            "ProcessingConfig.params",
        ),
        (lambda: object.__new__(ProcessingConfig).compression, "netcdf_compression"),
        (
            lambda: SiteConfig(**SITE).resolve_scs_from("canopy_01"),
            "resolve_paired_canopies",
        ),
        (
            lambda: StorageConfig.model_construct().get_rinex_store_path("fangorn"),
            "get_gnss_store_path",
        ),
    ],
)
def test_a_removed_method_names_its_replacement(call, replacement):
    with pytest.raises(
        RemovedError,
        match=rf"deprecated in v1.0.0 and removed in v2.0.0\. Use .*{replacement}",
    ):
        call()
