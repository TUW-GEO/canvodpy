"""Tests for the receiver data check behind ``canvodpy config validate``."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest
from canvodpy.orchestrator.data_check import (
    check_receiver_data,
    file_type,
    group_by_file_type,
)
from canvodpy.orchestrator.discovery import clear_discovery_cache

DAY1 = "FANA01INK_R_20250010000_15M_05S_AA.rnx"
DAY1_LATE = "FANA01INK_R_20250010015_15M_05S_AA.rnx"
DAY2 = "FANA01INK_R_20250020000_15M_05S_AA.rnx"


@pytest.fixture(autouse=True)
def _fresh_index():
    clear_discovery_cache()
    yield
    clear_discovery_cache()


def _touch(directory: Path, *names: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name in names:
        (directory / name).write_text("")


def _check(tmp_path: Path, sampling_s: float | None = None, **cfg):
    cfg = {"directory": "rx", "reader_format": "rinex3", **cfg}
    with mock.patch(
        "canvodpy.orchestrator.data_check.data_sampling_seconds",
        return_value=sampling_s,
    ) as read:
        report = check_receiver_data(
            "canopy_01",
            cfg,
            tmp_path,
            "fangorn",
            check_sampling=sampling_s is not None,
        )
    return report, read


def test_counts_what_a_run_reads(tmp_path: Path) -> None:
    _touch(tmp_path / "rx" / "25001", DAY1, DAY1_LATE)
    _touch(tmp_path / "rx" / "25002", DAY2)
    report, _ = _check(tmp_path)
    assert report.errors == []
    assert report.days == ["2025001", "2025002"]
    assert report.files == 3
    assert report.identity == "FANA01INK"
    assert report.unrecognized == []


def test_missing_directory_is_an_error(tmp_path: Path) -> None:
    report, _ = _check(tmp_path)
    assert report.errors == [f"Directory not found: {tmp_path / 'rx'}"]


def test_empty_directory_is_a_warning(tmp_path: Path) -> None:
    (tmp_path / "rx").mkdir()
    report, _ = _check(tmp_path)
    assert report.errors == []
    assert report.warnings == [f"{tmp_path / 'rx'} holds no files."]


def test_files_but_none_recognized_is_an_error(tmp_path: Path) -> None:
    _touch(tmp_path / "rx", "rref001a00.25o", "rref001a15.25o")
    report, _ = _check(tmp_path)
    assert len(report.errors) == 1
    assert "holds 2 file(s), but none of them is recognized" in report.errors[0]


def test_unrecognized_and_other_format_files_are_reported(tmp_path: Path) -> None:
    sbf = DAY1.replace(".rnx", ".sbf")
    _touch(tmp_path / "rx", DAY1, "notes.txt", sbf)
    report, _ = _check(tmp_path)
    assert report.errors == []
    assert report.files == 1
    assert {p.name for p in report.unrecognized} == {"notes.txt", sbf}
    assert "2 file(s)" in report.warnings[0]


def test_compressed_files_are_reported_apart(tmp_path: Path) -> None:
    _touch(tmp_path / "rx", DAY1, DAY2 + ".gz", "notes.txt")
    report, _ = _check(tmp_path)
    assert report.errors == []
    assert report.files == 1
    assert [p.name for p in report.compressed] == [DAY2 + ".gz"]
    assert [p.name for p in report.unrecognized] == ["notes.txt"]
    assert any(
        "1 compressed file(s)" in w and "does not decompress" in w
        for w in report.warnings
    )


def test_only_compressed_files_is_an_error(tmp_path: Path) -> None:
    _touch(tmp_path / "rx", DAY1 + ".gz", DAY2 + ".gz")
    report, _ = _check(tmp_path)
    assert len(report.errors) == 1
    assert "2 compressed file(s)" in report.errors[0]
    assert "Nothing would be processed" in report.errors[0]
    assert report.warnings == []


def test_discovery_errors_are_reported(tmp_path: Path) -> None:
    _touch(tmp_path / "rx" / "a", DAY1)
    _touch(tmp_path / "rx" / "b", DAY1)
    report, _ = _check(tmp_path)
    assert "same canonical name" in report.errors[0]


def test_auto_reader_format_is_resolved(tmp_path: Path) -> None:
    _touch(tmp_path / "rx", DAY1.replace(".rnx", ".sbf"))
    report, _ = _check(tmp_path, reader_format="auto")
    assert report.reader_format == "sbf"


def test_matching_sampling_passes(tmp_path: Path) -> None:
    _touch(tmp_path / "rx", DAY1, DAY1_LATE, DAY2)
    report, read = _check(tmp_path, sampling_s=5.0)
    assert report.errors == []
    assert report.sampling_checked == [5.0, 5.0]
    # The first file of the first and of the last day
    assert [c.args[0].name for c in read.call_args_list] == [DAY1, DAY2]


def test_sampling_mismatch_is_an_error(tmp_path: Path) -> None:
    _touch(tmp_path / "rx", DAY1)
    report, _ = _check(tmp_path, sampling_s=1.0)
    assert report.errors == [
        f"{tmp_path / 'rx' / DAY1} is named with sampling 05S by its file "
        f"name, but its data are sampled every 1 s."
    ]


def test_unreadable_file_is_a_warning(tmp_path: Path) -> None:
    _touch(tmp_path / "rx", DAY1)
    with mock.patch(
        "canvodpy.orchestrator.data_check.data_sampling_seconds",
        side_effect=ValueError("broken"),
    ):
        report = check_receiver_data(
            "canopy_01",
            {"directory": "rx", "reader_format": "rinex3"},
            tmp_path,
            "fangorn",
        )
    assert report.errors == []
    assert "Could not read" in report.warnings[0]


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("rref129p45.24_", ".##_"),
        ("rref129p45.25p", ".##p"),
        ("rref0000.001", ".###"),
        ("FANA01INK_R_20250010000_15M_05S_AA.rnx.gz", ".rnx.gz"),
        ("README", "(no extension)"),
    ],
)
def test_file_type_ignores_digits(name: str, kind: str) -> None:
    assert file_type(Path(name)) == kind


def test_unprocessed_files_are_grouped_by_type() -> None:
    paths = [Path(n) for n in ("a.24_", "b.25_", "c.24p", "d.txt", "e.25_")]
    assert group_by_file_type(paths) == [
        (".##_", 3, Path("a.24_")),
        (".##p", 1, Path("c.24p")),
        (".txt", 1, Path("d.txt")),
    ]


def test_unrecognized_recipe_fields_are_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("canvod.filemap.recipe_files")
    recipe = tmp_path / "recipes" / "fangorn" / "rx.yaml"
    recipe.parent.mkdir(parents=True)
    recipe.write_text(
        "name: rx\nsite: FAN\nagency: INK\nreceiver_number: 1\n"
        "glob: '*.rnx'\nfields:\n  - skip: 3\nlayout: flat\n"
    )
    monkeypatch.setenv("CANVOD_CONFIG_DIR", str(tmp_path))
    _touch(tmp_path / "rx")
    report, _ = _check(tmp_path, recipe="rx")
    assert (
        f"Recipe {recipe}: field 'layout' is unrecognized and ignored."
        in report.warnings
    )


DAY3 = "FANA01INK_R_20250030000_15M_05S_AA.rnx"


def test_only_the_days_from_start_to_end_are_checked(tmp_path: Path) -> None:
    """#540: an overlay for some days is validated over those days only."""
    _touch(tmp_path / "rx", DAY1, DAY1_LATE, DAY2, DAY3)
    with mock.patch(
        "canvodpy.orchestrator.data_check.data_sampling_seconds", return_value=5.0
    ) as read:
        report = check_receiver_data(
            "canopy_01",
            {"directory": "rx", "reader_format": "rinex3"},
            tmp_path,
            "fangorn",
            start="2025002",
            end="2025003",
        )
    assert report.errors == []
    assert report.days == ["2025002", "2025003"]
    assert report.files == 2
    assert [c.args[0].name for c in read.call_args_list] == [DAY2, DAY3]


def test_no_files_from_start_to_end_is_a_warning(tmp_path: Path) -> None:
    _touch(tmp_path / "rx", DAY1, DAY2)
    report = check_receiver_data(
        "canopy_01",
        {"directory": "rx", "reader_format": "rinex3"},
        tmp_path,
        "fangorn",
        check_sampling=False,
        start="2025005",
        end="2025009",
    )
    assert report.errors == []
    assert report.days == []
    assert report.warnings == [
        f"{tmp_path / 'rx'} has no files to process from 2025005 to 2025009."
    ]


def test_files_never_processed_are_listed_without_files_in_the_range(
    tmp_path: Path,
) -> None:
    _touch(tmp_path / "rx", DAY1, DAY2 + ".gz")
    report = check_receiver_data(
        "canopy_01",
        {"directory": "rx", "reader_format": "rinex3"},
        tmp_path,
        "fangorn",
        start="2025005",
        end="2025009",
    )
    assert report.errors == []
    assert [p.name for p in report.compressed] == [DAY2 + ".gz"]
    assert report.warnings[0] == (
        f"{tmp_path / 'rx'} has no files to process from 2025005 to 2025009."
    )
    assert "1 compressed file(s)" in report.warnings[1]
    assert "Nothing would be processed" not in report.warnings[1]
    assert report.sampling_checked == []


DAY5 = "FANA01INK_R_20250050000_15M_05S_AA.rnx"
DAY9 = "FANA01INK_R_20250090000_15M_05S_AA.rnx"
NEW_YEAR = "FANA01INK_R_20263650000_15M_05S_AA.rnx"


def test_days_without_files_between_the_first_and_last_day_are_listed(
    tmp_path: Path,
) -> None:
    """#125: the gaps of a receiver's data, in plain language."""
    _touch(tmp_path / "rx", DAY1, DAY2, DAY5, DAY9)
    report, _ = _check(tmp_path)
    assert report.errors == []
    assert report.missing_days == [
        "2025003",
        "2025004",
        "2025006",
        "2025007",
        "2025008",
    ]
    assert (
        f"{tmp_path / 'rx'} has no files on 5 days: 2025003 to 2025004, "
        "2025006 to 2025008." in report.warnings
    )


def test_days_without_files_from_start_to_end_are_listed(tmp_path: Path) -> None:
    _touch(tmp_path / "rx", DAY2)
    report = check_receiver_data(
        "canopy_01",
        {"directory": "rx", "reader_format": "rinex3"},
        tmp_path,
        "fangorn",
        check_sampling=False,
        start="2025001",
        end="2025003",
    )
    assert report.missing_days == ["2025001", "2025003"]
    assert (
        f"{tmp_path / 'rx'} has no files on 2 days: 2025001, 2025003."
        in report.warnings
    )


def test_days_without_files_cross_the_new_year(tmp_path: Path) -> None:
    _touch(tmp_path / "rx", NEW_YEAR, "FANA01INK_R_20270020000_15M_05S_AA.rnx")
    report, _ = _check(tmp_path)
    assert report.missing_days == ["2027001"]


def test_no_gaps_no_warning(tmp_path: Path) -> None:
    _touch(tmp_path / "rx", DAY1, DAY2)
    report, _ = _check(tmp_path)
    assert report.missing_days == []
    assert report.warnings == []


def test_a_receiver_that_stops_early_misses_the_site_s_last_days(
    tmp_path: Path,
) -> None:
    """Without --end, each receiver's range ends at the site's last day."""
    from canvodpy.orchestrator.data_check import extend_to_site_days

    _touch(tmp_path / "rx", DAY1, DAY2)
    _touch(tmp_path / "ref", DAY1, DAY2, DAY5)
    canopy, _ = _check(tmp_path)
    reference, _ = _check(tmp_path, directory="ref")

    extend_to_site_days({"canopy_01": canopy, "reference_01": reference})

    assert canopy.missing_days == ["2025003", "2025004", "2025005"]
    assert canopy.warnings == [
        f"{tmp_path / 'rx'} has no files on 3 days: 2025003 to 2025005."
    ]
    assert reference.missing_days == ["2025003", "2025004"]


def _sids_config(mode: str, custom_sids: list[str]):
    return SimpleNamespace(
        sids=SimpleNamespace(mode=mode, custom_sids=custom_sids),
        processing=SimpleNamespace(params=SimpleNamespace(aggregate_glonass_fdma=True)),
    )


def test_custom_sid_warnings_name_unknown_and_malformed_sids():
    from canvodpy.orchestrator.data_check import custom_sid_warnings

    config = _sids_config("custom", ["G01|L1|C", "G01|L1C", "G01|L9|C"])
    warnings = custom_sid_warnings(config)
    assert len(warnings) == 2
    assert "'G01|L1C' is not of the form sv|band|code" in warnings[0]
    assert "'G01|L9|C' is not a SID canvodpy knows" in warnings[1]
    assert all("nothing is stored for it" in w for w in warnings)


def test_custom_sid_warnings_say_when_no_sid_is_known():
    from canvodpy.orchestrator.data_check import custom_sid_warnings

    warnings = custom_sid_warnings(_sids_config("custom", ["G01|L1C", "X99|L1|C"]))
    assert len(warnings) == 3
    assert "stores no SIDs at all" in warnings[-1]


@pytest.mark.parametrize(
    ("mode", "custom_sids"),
    [("custom", ["G01|L1|C", "E01|E1|C"]), ("custom", []), ("all", ["G01|L1C"])],
)
def test_no_custom_sid_warnings(mode, custom_sids):
    from canvodpy.orchestrator.data_check import custom_sid_warnings

    assert custom_sid_warnings(_sids_config(mode, custom_sids)) == []


def test_a_run_warns_of_each_custom_sid_once_at_its_start(monkeypatch, tmp_path):
    """The warning comes once per run, not once per day (#855)."""
    import structlog
    from canvodpy.orchestrator import pipeline as pipeline_module
    from canvodpy.orchestrator.pipeline import PipelineOrchestrator

    pipe = PipelineOrchestrator.__new__(PipelineOrchestrator)
    pipe.dry_run = False
    pipe.site = SimpleNamespace(gnss_store_path=tmp_path)
    pipe._config = _sids_config("custom", ["G01|L1|C", "G01|L1C"])
    monkeypatch.setattr(pipeline_module, "refuse_read_only", lambda path: None)
    for name in ("_check_new_store_settings", "_check_content_settings_before_run"):
        monkeypatch.setattr(pipe, name, lambda: None)
    monkeypatch.setattr(
        pipe,
        "_group_by_date_and_receiver",
        lambda start, end: {"2025001": {}, "2025002": {}},
    )
    monkeypatch.setattr(pipe, "_filter_dates", lambda grouped, start, end: [])
    monkeypatch.setattr(pipe, "_warn_days_without_vod", lambda start, end: None)
    monkeypatch.setattr(pipe, "_warn_incomplete_days", lambda dates: None)

    with structlog.testing.capture_logs() as logs:
        # A fresh logger: a cached one may miss capture_logs.
        pipe._logger = structlog.get_logger()
        list(pipe._units_stored(None, "2025001", "2025002", read_back=False))

    warned = [e for e in logs if e["event"] == "custom_sid_not_stored"]
    assert len(warned) == 1
    assert "'G01|L1C'" in warned[0]["message"]
