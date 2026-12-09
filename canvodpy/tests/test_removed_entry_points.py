"""The old Python entry points removed in v2.0.0 raise, naming the replacement.

ADR 0027: each removed name stays as a stub that raises ``RemovedError``
with a message saying when it was deprecated and removed and what to use
instead; importing ``canvodpy`` still works (#745).
"""

from __future__ import annotations

import importlib

import pytest

import canvodpy
from canvod.utils.tools import RemovedError
from canvodpy import Pipeline

PIPELINE = r"Site\(<site>\)\.pipeline\(\)"


@pytest.mark.parametrize(
    ("name", "replacement"),
    [
        ("FluentWorkflow", PIPELINE),
        ("VODWorkflow", PIPELINE),
        ("workflow", PIPELINE),
        ("process_date", r"pipeline\(\)\.process_date"),
        ("calculate_vod", r"vod\.compute_bulk"),
        ("preview_processing", r"pipeline\(dry_run=True\)\.preview\(\)"),
        ("AugmentationFactory", r"canvod\.ops\.Op"),
        ("read_rinex", "canvodpy run"),
        ("read_rinex_to_file", "canvodpy run"),
        ("augment_with_ephemeris", "canvodpy run"),
        ("create_grid", r"create_hemigrid\(\)"),
        ("create_grid_to_file", r"create_hemigrid\(\)"),
        ("assign_grid_cells", r"add_cell_ids_to_ds_fast\(\)"),
        ("assign_grid_cells_to_file", r"add_cell_ids_to_ds_fast\(\)"),
        ("calculate_vod_to_file", r"vod\.compute_day"),
    ],
)
def test_removed_name_raises_with_its_replacement(name: str, replacement: str) -> None:
    stub = getattr(canvodpy, name)
    with pytest.raises(RemovedError, match=f"removed in v2.0.0.*{replacement}"):
        stub("Fangorn", "2025001")


@pytest.mark.parametrize(
    "module", ["canvodpy.fluent", "canvodpy.functional", "canvodpy.workflow"]
)
def test_removed_module_raises_when_imported(module: str) -> None:
    with pytest.raises(RemovedError, match=r"removed in v2\.0\.0\. Use"):
        importlib.import_module(module)


def test_pipeline_calculate_vod_raises() -> None:
    with pytest.raises(RemovedError, match=r"vod\.compute_bulk"):
        Pipeline.calculate_vod(object(), "canopy_01", "reference_01", "2025001")


def test_run_header_reads_the_unit_day_cap_from_the_setting_only(capsys) -> None:
    # The removed --days-per-batch option no longer sets args.days_per_batch.
    from types import SimpleNamespace

    from canvodpy.cli.dashboard import PlainReporter

    params = SimpleNamespace(
        ephemeris_source="precise",
        keep_gnss_observables=["SNR"],
        days_per_batch=3,
        resource_mode="auto",
    )
    storage = SimpleNamespace(
        gnss_store_strategy="skip", gnss_store_name="gnss", vod_store_name="vod"
    )
    config = SimpleNamespace(processing=SimpleNamespace(params=params, storage=storage))
    PlainReporter([]).print_header(
        "fangorn", "2025001", "2025001", config, SimpleNamespace(no_vod=False)
    )
    assert "unit_days_cap  3" in capsys.readouterr().out
