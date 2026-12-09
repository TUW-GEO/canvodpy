"""Tests for VodComputer — inline and bulk VOD computation strategies."""

from __future__ import annotations

import unittest.mock
from datetime import datetime

import numpy as np
import pandas as pd
import pytest
import xarray as xr
from canvodpy.factories import VODFactory
from canvodpy.vod_computer import VodComputer

from canvod.config.models import (
    preprocessing_record,
)
from canvod.vod import VODCalculator


class _ParamCalculator(VODCalculator):
    """A test calculator with defaulted parameters (#355/#375)."""

    alpha: float = 1.0
    beta: float = 2.0

    def calculate_vod(self):  # pragma: no cover - never run
        raise NotImplementedError


class _RequiredParamCalculator(VODCalculator):
    """A test calculator with a required parameter without a default."""

    gamma: float

    def calculate_vod(self):  # pragma: no cover - never run
        raise NotImplementedError


VODFactory.register("param_test", _ParamCalculator)
VODFactory.register("required_param_test", _RequiredParamCalculator)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


NO_PREPROCESSING = preprocessing_record([], {"canvod-ops": "1.0.0"})


def _make_site(vod_analyses: dict | None = None):
    site = unittest.mock.MagicMock()
    site.name = "TestSite"
    site.vod_analyses = vod_analyses or {}
    site._site.preprocessing_records_for.return_value = [NO_PREPROCESSING]
    return site


def _make_ds(n_epochs: int = 5, n_sids: int = 3) -> xr.Dataset:
    epochs = pd.date_range("2025-01-01", periods=n_epochs, freq="30s")
    sids = [f"G0{i}|L1|C" for i in range(1, n_sids + 1)]
    return xr.Dataset(
        {
            "SNR": (["epoch", "sid"], np.ones((n_epochs, n_sids))),
            "theta": (["epoch", "sid"], np.full((n_epochs, n_sids), 0.5)),
            "phi": (["epoch", "sid"], np.zeros((n_epochs, n_sids))),
        },
        coords={"epoch": epochs, "sid": sids},
    )


def _make_analysis_cfg(canopy: str = "canopy_01", reference: str = "reference_01"):
    cfg = unittest.mock.MagicMock()
    cfg.canopy_receiver = canopy
    cfg.reference_receiver = reference
    cfg.reference_store_group = f"{reference}_{canopy}"
    return cfg


# ---------------------------------------------------------------------------
# Construction and repr
# ---------------------------------------------------------------------------


class TestVodComputerInit:
    def test_default_rechunk(self):
        vc = VodComputer(_make_site())
        assert vc._rechunk == {"epoch": 17280, "sid": -1}

    def test_custom_rechunk(self):
        vc = VodComputer(_make_site(), rechunk={"epoch": 1000, "sid": -1})
        assert vc._rechunk["epoch"] == 1000

    def test_repr(self):
        vc = VodComputer(_make_site(), calculator="tau_omega_zeroth")
        r = repr(vc)
        assert "TestSite" in r
        assert "tau_omega_zeroth" in r


# ---------------------------------------------------------------------------
# Static helpers
# ---------------------------------------------------------------------------


class TestVodComputerStaticHelpers:
    def test_filter_time_start_only(self):
        ds = _make_ds(n_epochs=10)
        cutoff = ds.epoch.values[5]
        result = VodComputer._filter_time(ds, start=cutoff, end=None)
        assert result.sizes["epoch"] == 5

    def test_filter_time_end_only(self):
        ds = _make_ds(n_epochs=10)
        cutoff = ds.epoch.values[4]
        result = VodComputer._filter_time(ds, start=None, end=cutoff)
        assert result.sizes["epoch"] == 5

    def test_filter_time_both_bounds(self):
        ds = _make_ds(n_epochs=10)
        start = ds.epoch.values[2]
        end = ds.epoch.values[6]
        result = VodComputer._filter_time(ds, start=start, end=end)
        assert result.sizes["epoch"] == 5

    def test_filter_time_no_bounds_returns_unchanged(self):
        ds = _make_ds(n_epochs=10)
        result = VodComputer._filter_time(ds, start=None, end=None)
        assert result.sizes["epoch"] == 10

    def test_dedup_sort_removes_duplicate_epochs(self):
        epochs = pd.date_range("2025-01-01", periods=3, freq="30s")
        # Repeat the middle epoch
        dup_epochs = [epochs[0], epochs[1], epochs[1], epochs[2]]
        ds = xr.Dataset(
            {"x": (["epoch"], np.arange(4))},
            coords={"epoch": dup_epochs},
        )
        result = VodComputer._dedup_sort(ds)
        assert result.sizes["epoch"] == 3
        assert len(np.unique(result.epoch.values)) == 3

    def test_dedup_sort_preserves_sorted_unique(self):
        ds = _make_ds(n_epochs=5)
        result = VodComputer._dedup_sort(ds)
        assert result.sizes["epoch"] == 5
        assert np.all(np.diff(result.epoch.values.astype(np.int64)) > 0)

    def test_dedup_sort_sorts_unsorted_epochs(self):
        epochs = pd.date_range("2025-01-01", periods=5, freq="30s")
        shuffled = [epochs[2], epochs[0], epochs[4], epochs[1], epochs[3]]
        ds = xr.Dataset({"x": (["epoch"], np.arange(5))}, coords={"epoch": shuffled})
        result = VodComputer._dedup_sort(ds)
        assert np.all(np.diff(result.epoch.values.astype(np.int64)) > 0)


# ---------------------------------------------------------------------------
# Config and pair extraction
# ---------------------------------------------------------------------------


class TestVodComputerConfig:
    def test_get_analysis_config_known(self):
        cfg = _make_analysis_cfg()
        vc = VodComputer(_make_site({"my_analysis": cfg}))
        result = vc._get_analysis_config("my_analysis")
        assert result is cfg

    def test_get_analysis_config_unknown_raises(self):
        vc = VodComputer(_make_site({}))
        with pytest.raises(ValueError, match="not configured"):
            vc._get_analysis_config("nonexistent")

    def test_aligned_pair_happy_path(self):
        cfg = _make_analysis_cfg(canopy="c", reference="r")
        vc = VodComputer(_make_site({"a": cfg}))
        canopy_ds = _make_ds()
        ref_ds = _make_ds()
        # Reference data lives under the paired store group "r_c", never "r".
        c, r = vc._aligned_pair({"c": canopy_ds, "r_c": ref_ds}, "a")
        xr.testing.assert_identical(c, canopy_ds)
        xr.testing.assert_identical(r, ref_ds)

    def test_aligned_pair_restricts_to_shared_coords(self):
        cfg = _make_analysis_cfg(canopy="c", reference="r")
        vc = VodComputer(_make_site({"a": cfg}))
        c, r = vc._aligned_pair(
            {
                "c": _make_ds(n_epochs=5, n_sids=3),
                "r_c": _make_ds(n_epochs=4, n_sids=2),
            },
            "a",
        )
        assert dict(c.sizes) == dict(r.sizes) == {"epoch": 4, "sid": 2}

    def test_aligned_pair_missing_canopy_raises(self):
        cfg = _make_analysis_cfg(canopy="canopy_01", reference="ref_01")
        vc = VodComputer(_make_site({"a": cfg}))
        with pytest.raises(KeyError, match="canopy_01"):
            vc._aligned_pair({"ref_01": _make_ds()}, "a")

    def test_aligned_pair_missing_reference_raises(self):
        cfg = _make_analysis_cfg(canopy="canopy_01", reference="ref_01")
        vc = VodComputer(_make_site({"a": cfg}))
        with pytest.raises(KeyError, match="ref_01"):
            vc._aligned_pair({"canopy_01": _make_ds()}, "a")


# ---------------------------------------------------------------------------
# Computing and writing
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _vod_output_params(monkeypatch):
    """Default VOD output options, without reading a config file."""
    params = unittest.mock.MagicMock(store_delta_snr=False, store_radial_diff=False)
    config = unittest.mock.MagicMock()
    config.processing.params = params
    monkeypatch.setattr("canvod.config.load_config", lambda *a, **k: config)
    return params


def test_appended_gnss_groups_are_refused(monkeypatch) -> None:
    """VOD follows GNSS day blocks; a GNSS store not moved yet is named."""
    from types import SimpleNamespace

    import zarr
    from canvodpy.orchestrator import vod_phase

    from canvod.store_metadata.layout import LayoutError

    store = zarr.storage.MemoryStore()
    zarr.open_group(store, mode="w").create_group("canopy_01")
    monkeypatch.setattr(vod_phase, "holds_day_blocks", lambda store, group: False)
    pair = vod_phase.VodPair(
        "a", "canopy_01", "reference_01", "canopy_01", "reference_01_canopy_01"
    )

    with pytest.raises(LayoutError, match="canvodpy store migrate SITE"):
        vod_phase._gnss_cadences(
            SimpleNamespace(store=store), pair, [np.datetime64("2025-01-01", "D")]
        )


def _day_datasets(canopy_epochs: int = 6, ref_epochs: int = 4) -> dict:
    canopy = _make_ds(n_epochs=canopy_epochs, n_sids=3)
    canopy["SNR"] = canopy["SNR"] * 30.0
    ref = _make_ds(n_epochs=ref_epochs, n_sids=2)
    ref["SNR"] = ref["SNR"] * 40.0
    return {"canopy_01": canopy, "reference_01_canopy_01": ref}


class TestVodComputerCompute:
    def test_compute_day_without_write_returns_aligned_vod(self):
        site = _make_site({"a": _make_analysis_cfg()})
        vc = VodComputer(site)

        vod_ds = vc.compute_day(_day_datasets(), "a", write=False)

        # Only epochs and signals present in both receivers.
        assert dict(vod_ds.sizes) == {"epoch": 4, "sid": 2}
        assert not vod_ds["VOD"].isnull().any()
        site._site.store_vod_analyses_batch.assert_not_called()


class TestDayWriteRemoved:
    """Writing VOD from per-day datasets was removed in v2.0.0 (ADR 0027)."""

    @pytest.mark.parametrize("method", ["compute_day", "compute_day_all"])
    def test_writing_raises_with_the_replacement(self, method):
        from canvod.utils.tools import RemovedError

        vc = VodComputer(_make_site({"a": _make_analysis_cfg()}))
        args = (_day_datasets(), "a") if method == "compute_day" else (_day_datasets(),)
        with pytest.raises(RemovedError, match=r"compute_days\(<days>\)"):
            getattr(vc, method)(*args)

    @pytest.mark.parametrize("method", ["write_day", "check_preprocessing"])
    def test_removed_methods_raise(self, method):
        from canvod.utils.tools import RemovedError

        vc = VodComputer(_make_site({"a": _make_analysis_cfg()}))
        with pytest.raises(RemovedError, match=r"removed in v2\.0\.0"):
            getattr(vc, method)(["a"])

    def test_computing_without_writing_does_not_warn(self, recwarn):
        vc = VodComputer(_make_site({"a": _make_analysis_cfg()}))
        vc.compute_day(_day_datasets(), "a", write=False)
        vc.compute_day_all(_day_datasets(), write=False)
        assert not [w for w in recwarn if issubclass(w.category, FutureWarning)]


class TestCliVodUnitReport:
    """``canvodpy run`` says what the VOD phase did with a unit (#427)."""

    def test_written_and_missing_days_are_named(self):
        import numpy as np
        from canvodpy.api import RunUnit
        from canvodpy.cli.run import _report_vod_unit
        from canvodpy.orchestrator.vod_phase import VodUnitReport

        day = np.datetime64("2025-01-01", "D")
        report = VodUnitReport(
            written={"ok": [day]},
            missing={"missing": [(day, "no data in canopy_02")]},
        )
        reporter = unittest.mock.MagicMock()

        written = _report_vod_unit(RunUnit(days={"2025001": ()}, vod=report), reporter)

        assert written == 1
        # A day without VOD says which group has no data (#387).
        assert reporter.log.call_args_list == [
            unittest.mock.call("  VOD ok: 1 days written"),
            unittest.mock.call(
                "  VOD missing: no VOD on 2025-01-01: no data in canopy_02"
            ),
        ]

    def test_a_failed_vod_phase_names_its_days(self):
        from canvodpy.api import RunUnit
        from canvodpy.cli.run import _report_vod_unit

        unit = RunUnit(
            days={"2025001": (), "2025002": ()}, vod_error=ValueError("boom")
        )
        reporter = unittest.mock.MagicMock()

        assert _report_vod_unit(unit, reporter) == 0
        (line,), _ = reporter.log.call_args
        assert line.startswith("  VOD 2025001..2025002: FAILED: boom")


class TestVodOutputOptions:
    def test_delta_snr_dropped_by_default(self):
        vc = VodComputer(_make_site({"a": _make_analysis_cfg()}))
        vod_ds = vc.compute_day(_day_datasets(), "a", write=False)
        assert "delta_snr" not in vod_ds
        assert vod_ds.attrs["analysis_name"] == "a"
        assert vod_ds.attrs["calculator"] == "tau_omega"

    def test_delta_snr_kept_when_enabled(self, _vod_output_params):
        _vod_output_params.store_delta_snr = True
        vc = VodComputer(_make_site({"a": _make_analysis_cfg()}))
        vod_ds = vc.compute_day(_day_datasets(), "a", write=False)
        assert "delta_snr" in vod_ds

    def test_radial_diff_when_enabled(self, _vod_output_params):
        _vod_output_params.store_radial_diff = True
        datasets = _day_datasets()
        datasets["canopy_01"]["r"] = datasets["canopy_01"]["SNR"] * 0 + 2.0e7
        datasets["reference_01_canopy_01"]["r"] = (
            datasets["reference_01_canopy_01"]["SNR"] * 0 + 2.0e7 - 5.0
        )
        vc = VodComputer(_make_site({"a": _make_analysis_cfg()}))
        vod_ds = vc.compute_day(datasets, "a", write=False)
        np.testing.assert_allclose(vod_ds["radial_diff"].values, 5.0)


class TestComputeBulkAll:
    """Writes go through compute_days; the VOD is read back from the store."""

    @staticmethod
    def _run(vc, days, **kwargs):
        read = {}

        def load_group(store, group, **kw):
            read[group] = kw["time_slice"]
            return xr.Dataset(attrs={"group": group})

        with (
            unittest.mock.patch.object(
                vc, "gnss_days", side_effect=lambda name, *_: days[name]
            ),
            unittest.mock.patch.object(vc, "compute_days") as compute_days,
            unittest.mock.patch(
                "canvod.store.day_blocks.load_group", side_effect=load_group
            ),
        ):
            results = vc.compute_bulk_all(**kwargs)
        return results, compute_days, read

    def test_one_compute_days_call_for_all_analyses(self):
        vc = VodComputer(
            _make_site({"a": _make_analysis_cfg(), "b": _make_analysis_cfg()})
        )
        d1, d2, d3 = np.datetime64("2025-01-01") + np.arange(3)
        start = datetime(2025, 1, 1, 6)
        results, compute_days, read = self._run(
            vc, {"a": [d1, d2], "b": [d2, d3]}, start=start
        )

        compute_days.assert_called_once_with([d1, d2, d3], ["a", "b"])
        assert {name: ds.attrs["group"] for name, ds in results.items()} == {
            "a": "tau_omega/a",
            "b": "tau_omega/b",
        }
        assert read["tau_omega/a"] == slice(np.datetime64(start, "ns"), None)

    def test_an_analysis_without_days_raises_before_computing(self):
        vc = VodComputer(
            _make_site({"a": _make_analysis_cfg(), "c": _make_analysis_cfg()})
        )
        days = {"a": [np.datetime64("2025-01-01")], "c": []}
        with pytest.raises(ValueError, match="no day of analysis 'c'"):
            self._run(vc, days)

    def test_without_write_nothing_is_written(self):
        vc = VodComputer(_make_site({"a": _make_analysis_cfg()}))
        datasets = _day_datasets()

        def entry(name, start, end):
            c, r = vc._aligned_pair(datasets, name)
            return vc._compute(c, r, name), c, r

        with (
            unittest.mock.patch.object(vc, "_compute_bulk_entry", side_effect=entry),
            unittest.mock.patch.object(vc, "compute_days") as compute_days,
        ):
            results = vc.compute_bulk_all(write=False)

        assert "VOD" in results["a"]
        compute_days.assert_not_called()
        vc._site._site.store_vod_analyses_batch.assert_not_called()


class TestWorkflowVodTask:
    def test_calculate_vod_goes_through_vod_computer(self):
        from canvodpy.workflows import tasks

        vod_ds = xr.Dataset(
            {"VOD": (["epoch", "sid"], np.array([[1.0, 3.0], [np.nan, 2.0]]))}
        )
        site = unittest.mock.MagicMock()
        site.vod.compute_bulk_all.return_value = {"a": vod_ds}
        site.vod.failed_updates = ()
        with unittest.mock.patch("canvodpy.api.Site", return_value=site):
            result = tasks.calculate_vod("TestSite", "2025001")

        kwargs = site.vod.compute_bulk_all.call_args.kwargs
        assert kwargs["start"].isoformat() == "2025-01-01T00:00:00"
        assert kwargs["end"].date().isoformat() == "2025-01-01"
        assert result["analyses"]["a"] == {
            "mean_vod": 2.0,
            "std_vod": pytest.approx(np.std([1.0, 3.0, 2.0])),
            "n_epochs": 2,
        }


class TestComputeBulkFromDayBlocks:
    def test_padding_slots_never_reach_the_vod(self):
        # 15-min data: 96 slots padded to 180 per day, and the padding of the
        # canopy and the reference group has the same times.
        import contextlib

        import icechunk

        from canvod.store.day_blocks import add_day_block, write_file_region

        repo = icechunk.Repository.create(icechunk.in_memory_storage())
        session = repo.writable_session("main")
        cfg = _make_analysis_cfg()
        day = np.datetime64("2025-01-01", "D")
        epochs = day.astype("M8[ns]") + np.arange(4) * np.timedelta64(15, "m")
        for group in (cfg.canopy_receiver, cfg.reference_store_group):
            ds = _make_ds(n_epochs=4).assign_coords(
                epoch=("epoch", epochs, {"time_system": "GPS"})
            )
            add_day_block(session, group, day, 900, template=ds)
            write_file_region(session, group, ds)
        session.commit("two receivers, one day")

        class _Store:
            @contextlib.contextmanager
            def readonly_session(self, branch="main"):
                yield repo.readonly_session(branch)

        site = _make_site({"a": cfg})
        site.gnss_store = _Store()
        vc = VodComputer(site)

        with unittest.mock.patch.object(
            vc, "_compute", side_effect=lambda canopy, sky, name: canopy
        ):
            _, canopy, sky = vc._compute_bulk_entry("a", None, None)

        assert canopy.sizes["epoch"] == 96
        assert canopy.epoch.values[-1] < day + np.timedelta64(1, "D")
        np.testing.assert_array_equal(canopy.epoch.values[:4], epochs)


class TestEffectiveCalculatorParams:
    """#375 (review 5): passed parameters are merged over the model defaults."""

    def test_defaults_are_written_out_when_nothing_is_passed(self):
        site = _make_site()
        assert VodComputer(site, calculator="param_test").calculator_params == {
            "alpha": 1.0,
            "beta": 2.0,
        }

    def test_passed_parameters_merge_over_the_defaults(self):
        site = _make_site()
        partial = VodComputer(
            site, calculator="param_test", calculator_params={"alpha": 5.0}
        )
        explicit = VodComputer(
            site,
            calculator="param_test",
            calculator_params={"alpha": 5.0, "beta": 2.0},
        )
        # `{"a": 1}` and `{"a": 1, "b": 2}` (b defaulting to 2) are the same.
        assert partial.calculator_params == {"alpha": 5.0, "beta": 2.0}
        assert partial.calculator_params == explicit.calculator_params

    def test_a_required_field_without_a_default_raises(self):
        site = _make_site()
        with pytest.raises(ValueError, match="gamma"):
            _ = VodComputer(site, calculator="required_param_test").calculator_params
