"""Every path that writes data gives a new store its metadata first (#214).

Runs from the command line, Python and the task functions for
orchestrators take the same step: a new store gets its repository metadata
from the settings, and receivers or VOD analyses the metadata doesn't list
are refused with the amend command.
"""

from __future__ import annotations

import pytest

from canvod.store import GnssResearchSite
from canvod.utils import testing


class TestResearchSite:
    def test_a_new_site_has_no_stores_until_a_run_creates_them(self, site_settings):
        site = GnssResearchSite(testing.SITE_KEY)

        assert not site.gnss_store_path.exists()
        assert not site.vod_store_path.exists()
        with pytest.raises(FileNotFoundError, match="a run creates a store"):
            _ = site.gnss_store

    def test_a_site_names_its_store_paths_and_keeps_them(self, site_settings):
        from canvod.config import load_config
        from canvodpy import Site

        storage = load_config().processing.storage
        site = Site(testing.SITE_KEY)

        assert site.gnss_store_path == storage.get_gnss_store_path(testing.SITE_KEY)
        assert site.vod_store_path == storage.get_vod_store_path(testing.SITE_KEY)
        with pytest.raises(AttributeError):
            site.vod_store_path = site_settings  # ty: ignore[invalid-assignment]


class TestFirstRun:
    """The checks a run makes before its first write find no store yet."""

    def test_a_new_site_has_no_vod_gaps(self, site_settings):
        from canvodpy.orchestrator.vod_reconcile import find_vod_backfill_gaps

        from canvodpy import Site

        site = Site(testing.SITE_KEY)

        for analysis_name in site.vod_analyses:
            assert find_vod_backfill_gaps(site, analysis_name, "tau_omega") == []
        assert not site.gnss_store_path.exists()

    def test_an_update_without_a_gnss_store_creates_none(self, site_settings):
        from canvodpy.orchestrator.run_dates import NothingStoredError

        from canvodpy import Site

        site = Site(testing.SITE_KEY)

        with site.pipeline(dry_run=True) as pipeline:
            with pytest.raises(NothingStoredError):
                pipeline.update_range()
        assert not site.gnss_store_path.exists()

    def test_the_pipeline_content_settings_check_passes_without_a_gnss_store(
        self, site_settings
    ):
        from canvodpy.orchestrator.pipeline import PipelineOrchestrator

        from canvod.config import load_config

        orchestrator = PipelineOrchestrator.__new__(PipelineOrchestrator)
        orchestrator.site = GnssResearchSite(testing.SITE_KEY)
        orchestrator._config = load_config()

        orchestrator._check_content_settings_before_run()

        assert not orchestrator.site.gnss_store_path.exists()
