"""
Public API tests — validates the three-tier API surface.

Tests the Site, Pipeline, and process_date public API along with
convenience functions, exports, configuration, and subpackage access.
"""

from unittest.mock import MagicMock, patch

import pytest


class TestSiteAPI:
    """Test Site class."""

    def test_site_import(self):
        """Should be able to import Site."""
        from canvodpy import Site

        assert Site is not None

    def test_site_creation(self):
        """Should create Site with name."""
        from canvodpy import Site

        mock_gnss_site = MagicMock()
        mock_gnss_site.receivers = {"canopy_01": {}}
        mock_gnss_site.active_receivers = {"canopy_01": {}}
        mock_gnss_site.active_vod_analyses = {}

        with patch("canvod.store.GnssResearchSite", return_value=mock_gnss_site):
            site = Site("Fangorn")
            assert site.name == "Fangorn"

    def test_site_has_receivers(self):
        """Site should have receivers property."""
        from canvodpy import Site

        mock_gnss_site = MagicMock()
        mock_gnss_site.receivers = {"canopy_01": {"active": True}}

        with patch("canvod.store.GnssResearchSite", return_value=mock_gnss_site):
            site = Site("Fangorn")
            assert hasattr(site, "receivers")
            assert isinstance(site.receivers, dict)

    def test_site_has_active_receivers(self):
        """Site should have active_receivers property."""
        from canvodpy import Site

        mock_gnss_site = MagicMock()
        mock_gnss_site.active_receivers = {"canopy_01": {"active": True}}

        with patch("canvod.store.GnssResearchSite", return_value=mock_gnss_site):
            site = Site("Fangorn")
            assert hasattr(site, "active_receivers")


class TestPipelineAPI:
    """Test Pipeline class."""

    def test_pipeline_import(self):
        """Should be able to import Pipeline."""
        from canvodpy import Pipeline

        assert Pipeline is not None

    def test_pipeline_creation_from_site(self, tmp_path):
        """Should create Pipeline from Site."""
        from canvodpy import Pipeline, Site

        mock_gnss_site = MagicMock()
        mock_gnss_site.receivers = {"canopy_01": {}}
        mock_gnss_site.active_receivers = {"canopy_01": {}}
        mock_gnss_site.active_vod_analyses = {}

        with (
            patch("canvod.store.GnssResearchSite", return_value=mock_gnss_site),
            patch("canvod.config.load_config") as mock_config,
            patch("canvodpy.orchestrator.PipelineOrchestrator"),
        ):
            # Set up config mock
            mock_proc = MagicMock()
            mock_proc.keep_gnss_observables = ["SNR"]
            mock_proc.days_per_batch = 1
            mock_proc.resolve_resources.return_value = {
                "n_workers": 2,
                "max_memory_gb": 8.0,
                "cpu_affinity": None,
                "nice_priority": 0,
                "threads_per_worker": 1,
            }
            mock_config.return_value.processing.params = mock_proc
            mock_config.return_value.processing.logging.get_log_dir.return_value = (
                tmp_path  # the run history of the pipeline
            )
            mock_config.return_value.processing.aux_data.agency = "COD"

            site = Site("Fangorn")
            pipeline = Pipeline(site)
            assert pipeline.site.name == "Fangorn"

    def test_pipeline_creation_from_string(self, tmp_path):
        """Should create Pipeline from site name."""
        from canvodpy import Pipeline

        mock_gnss_site = MagicMock()

        with (
            patch("canvod.store.GnssResearchSite", return_value=mock_gnss_site),
            patch("canvod.config.load_config") as mock_config,
            patch("canvodpy.orchestrator.PipelineOrchestrator"),
        ):
            mock_proc = MagicMock()
            mock_proc.keep_gnss_observables = ["SNR"]
            mock_proc.days_per_batch = 1
            mock_proc.resolve_resources.return_value = {
                "n_workers": 2,
                "max_memory_gb": 8.0,
                "cpu_affinity": None,
                "nice_priority": 0,
                "threads_per_worker": 1,
            }
            mock_config.return_value.processing.params = mock_proc
            mock_config.return_value.processing.logging.get_log_dir.return_value = (
                tmp_path  # the run history of the pipeline
            )
            mock_config.return_value.processing.aux_data.agency = "COD"

            pipeline = Pipeline("Fangorn")
            assert pipeline.site.name == "Fangorn"

    def test_pipeline_has_process_date(self, tmp_path):
        """Pipeline should have process_date method."""
        from canvodpy import Pipeline

        mock_gnss_site = MagicMock()

        with (
            patch("canvod.store.GnssResearchSite", return_value=mock_gnss_site),
            patch("canvod.config.load_config") as mock_config,
            patch("canvodpy.orchestrator.PipelineOrchestrator"),
        ):
            mock_proc = MagicMock()
            mock_proc.keep_gnss_observables = ["SNR"]
            mock_proc.days_per_batch = 1
            mock_proc.resolve_resources.return_value = {
                "n_workers": 2,
                "max_memory_gb": 8.0,
                "cpu_affinity": None,
                "nice_priority": 0,
                "threads_per_worker": 1,
            }
            mock_config.return_value.processing.params = mock_proc
            mock_config.return_value.processing.logging.get_log_dir.return_value = (
                tmp_path  # the run history of the pipeline
            )
            mock_config.return_value.processing.aux_data.agency = "COD"

            pipeline = Pipeline("Fangorn")
            assert hasattr(pipeline, "process_date")
            assert callable(pipeline.process_date)


class TestNoEffectResourceArguments:
    """The resource arguments that have no effect are deprecated."""

    @pytest.fixture
    def mocked_pipeline_setup(self, tmp_path):
        mock_gnss_site = MagicMock()
        with (
            patch("canvod.store.GnssResearchSite", return_value=mock_gnss_site),
            patch("canvod.config.load_config") as mock_config,
            patch("canvodpy.orchestrator.PipelineOrchestrator") as mock_orch,
        ):
            mock_proc = MagicMock()
            mock_proc.keep_gnss_observables = ["SNR"]
            mock_proc.days_per_batch = 1
            mock_proc.resolve_resources.return_value = {
                "n_workers": 2,
                "threads_per_worker": 1,
            }
            mock_config.return_value.processing.params = mock_proc
            mock_config.return_value.processing.logging.get_log_dir.return_value = (
                tmp_path  # the run history of the pipeline
            )
            mock_config.return_value.processing.aux_data.agency = "COD"
            yield mock_orch

    @pytest.mark.parametrize(
        ("name", "value"),
        [("cpu_affinity", [0, 1]), ("nice_priority", 10)],
    )
    def test_pipeline_argument_warns(self, mocked_pipeline_setup, name, value):
        from canvodpy import Pipeline

        with pytest.warns(FutureWarning, match=rf"'{name}' argument of Pipeline\(\)"):
            Pipeline("Fangorn", **{name: value})
        kwargs = mocked_pipeline_setup.call_args.kwargs
        assert name not in kwargs

    @pytest.mark.parametrize(
        ("name", "value"),
        [("cpu_affinity", [0, 1]), ("nice_priority", 10)],
    )
    def test_site_pipeline_argument_warns_once(
        self, mocked_pipeline_setup, name, value
    ):
        import warnings

        from canvodpy import Site

        site = Site("Fangorn")
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            site.pipeline(**{name: value})
        messages = [
            str(w.message) for w in caught if issubclass(w.category, FutureWarning)
        ]
        assert len(messages) == 1
        assert f"'{name}' argument of Site.pipeline()" in messages[0]

    def test_days_per_batch_warns_and_still_caps_the_unit(self, mocked_pipeline_setup):
        from canvodpy import Pipeline

        with pytest.warns(
            FutureWarning, match=r"'days_per_batch' argument of Pipeline\(\)"
        ):
            Pipeline("Fangorn", days_per_batch=3)
        assert mocked_pipeline_setup.call_args.kwargs["days_per_batch"] == 3

    def test_site_pipeline_days_per_batch_warns_once(self, mocked_pipeline_setup):
        import warnings

        from canvodpy import Site

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            Site("Fangorn").pipeline(days_per_batch=3)
        messages = [
            str(w.message) for w in caught if issubclass(w.category, FutureWarning)
        ]
        assert len(messages) == 1
        assert "'days_per_batch' argument of Site.pipeline()" in messages[0]
        assert mocked_pipeline_setup.call_args.kwargs["days_per_batch"] == 3

    def test_pipeline_without_them_does_not_warn(self, mocked_pipeline_setup):
        import warnings

        from canvodpy import Pipeline

        with warnings.catch_warnings():
            warnings.simplefilter("error", FutureWarning)
            Pipeline("Fangorn", n_workers=2)

    def test_pipeline_passes_the_memory_budget(self, mocked_pipeline_setup):
        import warnings

        from canvodpy import Pipeline

        with warnings.catch_warnings():
            warnings.simplefilter("error", FutureWarning)
            Pipeline("Fangorn", n_workers=2, max_memory_gb=16.0)
        assert mocked_pipeline_setup.call_args.kwargs["max_memory_gb"] == 16.0

    def test_orchestrator_argument_warns(self):
        from canvodpy.orchestrator.pipeline import PipelineOrchestrator

        site = MagicMock()
        with (
            patch("canvodpy.orchestrator.pipeline.ensure_file_logging"),
            patch("canvodpy.orchestrator.pipeline.clear_discovery_cache"),
            patch("canvodpy.orchestrator.pipeline.check_receivers"),
            pytest.warns(
                FutureWarning,
                match=r"'nice_priority' argument of PipelineOrchestrator\(\)",
            ),
        ):
            PipelineOrchestrator(site, nice_priority=10).close()


class TestAPICoexistence:
    """Test that all API tiers can coexist."""

    def test_pipeline_uses_factories(self, tmp_path):
        """Pipeline should use factory components."""
        from canvodpy import Pipeline

        mock_gnss_site = MagicMock()

        with (
            patch("canvod.store.GnssResearchSite", return_value=mock_gnss_site),
            patch("canvod.config.load_config") as mock_config,
            patch("canvodpy.orchestrator.PipelineOrchestrator"),
        ):
            mock_proc = MagicMock()
            mock_proc.keep_gnss_observables = ["SNR"]
            mock_proc.days_per_batch = 1
            mock_proc.resolve_resources.return_value = {
                "n_workers": 2,
                "max_memory_gb": 8.0,
                "cpu_affinity": None,
                "nice_priority": 0,
                "threads_per_worker": 1,
            }
            mock_config.return_value.processing.params = mock_proc
            mock_config.return_value.processing.logging.get_log_dir.return_value = (
                tmp_path  # the run history of the pipeline
            )
            mock_config.return_value.processing.aux_data.agency = "COD"

            pipeline = Pipeline("Fangorn")
            assert pipeline is not None


class TestAPIExports:
    """Test __all__ exports include all public API."""

    def test_all_contains_core_api(self):
        """__all__ should export core classes."""
        from canvodpy import __all__ as exported

        assert "Site" in exported
        assert "Pipeline" in exported
        assert "process_date" not in exported
        assert "calculate_vod" not in exported

    def test_all_contains_factory_api(self):
        """__all__ should export factory classes."""
        from canvodpy import __all__ as exported

        assert "ReaderFactory" in exported
        assert "GridFactory" in exported
        assert "VODFactory" in exported

    def test_all_leaves_out_the_removed_names(self):
        """The stubs of v2.0.0 are importable but not exported."""
        import canvodpy

        removed = {"FluentWorkflow", "VODWorkflow", "workflow", "read_rinex"}
        assert removed.isdisjoint(canvodpy.__all__)
        assert all(hasattr(canvodpy, name) for name in removed)


class TestConfigurationCompatibility:
    """Test configuration access via public API."""

    def test_keep_gnss_observables_available_via_config(self):
        """keep_gnss_observables should be available via load_config()."""
        from canvod.config import load_config

        try:
            cfg = load_config()
        except (FileNotFoundError, Exception) as e:
            pytest.skip(f"Config not available: {e}")
        else:
            keep_vars = cfg.processing.params.keep_gnss_observables
            assert keep_vars is not None
            assert isinstance(keep_vars, list)


class TestSubpackageCompatibility:
    """Test subpackage imports still work."""

    def test_lazy_import_readers(self):
        """Should lazy import readers."""
        from canvodpy import readers

        assert readers is not None

    def test_lazy_import_grids(self):
        """Should lazy import grids."""
        from canvodpy import grids

        assert grids is not None

    def test_lazy_import_vod(self):
        """Should lazy import vod."""
        from canvodpy import vod

        assert vod is not None

    def test_all_contains_subpackages(self):
        """__all__ should list subpackages."""
        from canvodpy import __all__ as exported

        assert "readers" in exported
        assert "grids" in exported
        assert "vod" in exported
        assert "viz" in exported
        assert "store" in exported
