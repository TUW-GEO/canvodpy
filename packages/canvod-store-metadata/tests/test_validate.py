"""Test metadata validation against standards."""

from canvod.store_metadata.schema import (
    Creator,
    FundingRef,
    Publisher,
    References,
    SiteInfo,
    SpatialExtent,
    StoreIdentity,
    StoreMetadata,
    TemporalExtent,
)
from canvod.store_metadata.validate import (
    ACDD_LEFT_OUT,
    ACDD_RECOMMENDED,
    COVERAGE_CONTENT_TYPES,
    root_attributes,
    validate_acdd,
    validate_all,
    validate_datacite,
    validate_fair,
    validate_stac,
    validate_zarr_conventions,
)
from canvod.utils import testing


def _make_complete_metadata() -> StoreMetadata:
    return StoreMetadata(
        identity=StoreIdentity(
            id="fangorn-gnss",
            uuid="00000000-0000-4000-8000-000000000001",
            naming_authority="org.middle-earth",
            stac_link=(
                "../../gnss-observations/org.middle-earth.fangorn-gnss/"
                "org.middle-earth.fangorn-gnss.json"
            ),
            title="Fangorn GNSS Store",
            description="GNSS observations from Fangorn research site",
            store_type="gnss_store",
            source_format="rinex3",
            keywords=["GNSS", "VOD"],
        ),
        creator=Creator(
            name="Test User",
            email="test@example.com",
            institution=testing.INSTITUTION,
        ),
        publisher=Publisher(
            name=testing.PUBLISHER,
            license="CC-BY-4.0",
            license_uri="https://creativecommons.org/licenses/by/4.0/",
        ),
        temporal=TemporalExtent(
            created="2026-01-01T00:00:00Z",
            updated="2026-01-01T00:00:00Z",
            collected_start="2025-01-01T00:00:00Z",
            collected_end="2025-12-31T23:59:55Z",
        ),
        spatial=SpatialExtent(
            site=SiteInfo(name="Fangorn", description="Forest site", country="AT"),
            geospatial_lat=testing.LATITUDE,
            geospatial_lon=testing.LONGITUDE,
            geospatial_alt_m=testing.ALTITUDE_M,
            bbox=[
                testing.LONGITUDE,
                testing.LATITUDE,
                testing.LONGITUDE,
                testing.LATITUDE,
            ],
            extent_temporal_interval=[["2025-01-01T00:00:00Z", "2025-12-31T23:59:55Z"]],
        ),
    )


class TestValidation:
    def test_complete_metadata_passes_datacite(self):
        meta = _make_complete_metadata()
        issues = validate_datacite(meta)
        assert issues == []

    def test_complete_metadata_has_no_acdd_failures(self):
        meta = _make_complete_metadata()
        assert validate_acdd(meta, recommended=False) == []

    def test_complete_metadata_passes_the_zarr_conventions(self):
        assert validate_zarr_conventions(_make_complete_metadata()) == []

    def test_complete_metadata_passes_stac(self):
        meta = _make_complete_metadata()
        issues = validate_stac(meta)
        assert issues == []

    def test_minimal_metadata_has_datacite_issues(self):
        meta = StoreMetadata(
            identity=StoreIdentity(
                id="test/store",
                title="Test",
                store_type="gnss_store",
                source_format="rinex3",
            ),
            creator=Creator(
                name="Test",
                email="test@example.com",
                institution="TestU",
            ),
            temporal=TemporalExtent(
                created="2026-01-01T00:00:00Z",
                updated="2026-01-01T00:00:00Z",
            ),
            spatial=SpatialExtent(site=SiteInfo(name="Test")),
        )
        issues = validate_datacite(meta)
        assert any("publisher" in i for i in issues)

    def test_validate_all_returns_all_standards(self):
        meta = _make_complete_metadata()
        result = validate_all(meta)
        assert set(result) == {
            "rules",
            "zarr_conventions",
            "acdd",
            "datacite",
            "stac",
            "fair",
        }

    def test_fair_complete_metadata_reports_expected_issues(self):
        meta = _make_complete_metadata()
        issues = validate_fair(meta)
        # Complete metadata should still flag missing DOI, access URL, etc.
        tags = [i.split("]")[0] + "]" for i in issues]
        assert "[F1]" in tags  # no persistent_identifier
        assert "[A1]" in tags  # no access_url
        assert "[R1.2]" in tags  # no uv_lock_hash

    def test_fair_fully_satisfied(self):
        from canvod.store_metadata.schema import (
            Environment,
            ProcessingProvenance,
            References,
        )

        meta = _make_complete_metadata()
        meta.identity.persistent_identifier = "10.5281/zenodo.1234567"
        meta.references = References(
            access_url="https://example.com/store",
            related_stores=["Fangorn/sbf_store"],
            publications=[],
        )
        meta.processing = ProcessingProvenance(
            software={"canvodpy": "0.1.0"},
        )
        meta.environment = Environment(uv_lock_hash="a" * 64)
        issues = validate_fair(meta)
        assert issues == []


class TestPassRule:
    """A store in the current form passes; recommendations are only listed."""

    def test_complete_metadata_has_no_failures(self):
        result = validate_all(_make_complete_metadata(), recommended=False)
        assert result == {
            "rules": [],
            "zarr_conventions": [],
            "acdd": [],
            "datacite": [],
            "stac": [],
            "fair": [],
        }

    def test_a_missing_summary_fails_acdd_and_names_its_field(self):
        meta = _make_complete_metadata()
        meta.identity.description = None

        issues = validate_acdd(meta, recommended=False)

        assert issues == [
            "ACDD 1.3 highly recommended attribute `summary` is missing "
            "(from identity.description)"
        ]

    def test_recommendations_are_listed_and_marked(self):
        issues = validate_acdd(_make_complete_metadata())

        # Each comes from an optional setting, or from the data (time coverage).
        assert issues == [
            (
                "[recommended] ACDD 1.3 recommended attribute `acknowledgement` is "
                "missing (from references.funding)"
            ),
            (
                "[recommended] ACDD 1.3 recommended attribute `creator_url` is "
                "missing (from creator.website)"
            ),
            (
                "[recommended] ACDD 1.3 recommended attribute `project` is missing "
                "(from references.funding[].award_title)"
            ),
            (
                "[recommended] ACDD 1.3 recommended attribute `publisher_email` is "
                "missing (from publisher.email)"
            ),
            (
                "[recommended] ACDD 1.3 recommended attribute `publisher_url` is "
                "missing (from publisher.url)"
            ),
            *(
                f"[recommended] ACDD 1.3 recommended attribute `{name}` is missing"
                for name in (
                    "time_coverage_start",
                    "time_coverage_end",
                    "time_coverage_duration",
                    "time_coverage_resolution",
                )
            ),
        ]

    def test_a_store_with_every_optional_setting_has_no_recommendations(self):
        meta = _make_complete_metadata()
        meta.creator.website = "https://middle-earth.org/ents"
        meta.publisher.url = "https://middle-earth.org"
        meta.publisher.email = "data@middle-earth.org"
        meta.temporal.time_coverage_start = "2025-01-01T00:00:00Z"
        meta.temporal.time_coverage_end = "2025-12-31T23:59:55Z"
        meta.temporal.time_coverage_duration = "P364DT23H59M55S"
        meta.temporal.time_coverage_resolution = "PT5S"
        meta.references = References(
            funding=[FundingRef(funder="Ents Council", award_title="Old Forest")]
        )

        assert validate_acdd(meta) == []

    def test_the_attributes_left_out_are_never_recommended(self):
        issues = " ".join(validate_acdd(_make_complete_metadata()))

        assert set(ACDD_LEFT_OUT) == {
            "history",
            "processing_level",
            "comment",
            "geospatial_bounds_vertical_crs",
        }
        assert set(ACDD_LEFT_OUT) <= set(ACDD_RECOMMENDED)
        assert not any(f"`{name}`" in issues for name in ACDD_LEFT_OUT)

    def test_fair_advice_only_with_recommendations(self):
        meta = _make_complete_metadata()
        assert validate_all(meta)["fair"]
        assert validate_all(meta, recommended=False)["fair"] == []

    def test_metadata_from_before_the_migration_is_reported(self):
        meta = _make_complete_metadata()
        meta.identity.uuid = None

        result = validate_all(meta, recommended=False)

        assert "canvodpy store migrate" in result["acdd"][0]
        assert "canvodpy store migrate" in result["zarr_conventions"][0]

    def test_the_root_attributes_are_what_a_commit_writes(self):
        attrs = root_attributes(_make_complete_metadata())
        assert attrs["Conventions"] == "CF-1.11, ACDD-1.3"
        assert attrs["summary"] == "GNSS observations from Fangorn research site"
        assert attrs["license"]["spdx"] == "CC-BY-4.0"

    def test_funding_gives_project_and_acknowledgement(self):
        meta = _make_complete_metadata()
        meta.references = References(
            funding=[
                FundingRef(
                    funder="Ents Council", grant_number="E-1", award_title="Old Forest"
                ),
                FundingRef(funder="Shire Trust"),
                FundingRef(funder="Rohan Fund", award_title="Riders"),
            ]
        )

        attrs = root_attributes(meta)

        assert attrs["project"] == "Old Forest, Riders"
        assert attrs["acknowledgement"] == (
            "Funded by Ents Council (grant E-1); Shire Trust; Rohan Fund."
        )

    def test_publisher_email_is_written(self):
        meta = _make_complete_metadata()
        meta.publisher.email = "data@middle-earth.org"

        assert root_attributes(meta)["publisher_email"] == "data@middle-earth.org"

    def test_the_bounds_are_the_site_position_latitude_first(self):
        attrs = root_attributes(_make_complete_metadata())

        assert attrs["geospatial_bounds"] == (
            f"POINT Z ({testing.LATITUDE} {testing.LONGITUDE} {testing.ALTITUDE_M})"
        )
        assert attrs["geospatial_bounds_crs"] == "EPSG:4979"
        assert "geospatial_bounds_vertical_crs" not in attrs

    def test_without_altitude_the_bounds_are_two_dimensional(self):
        meta = _make_complete_metadata()
        meta.spatial.geospatial_alt_m = None

        attrs = root_attributes(meta)

        assert attrs["geospatial_bounds"] == (
            f"POINT ({testing.LATITUDE} {testing.LONGITUDE})"
        )
        assert attrs["geospatial_bounds_crs"] == "EPSG:4326"

    def test_source_names_the_format_and_the_vocabulary_the_table(self):
        gnss = root_attributes(_make_complete_metadata())
        vod_meta = _make_complete_metadata()
        vod_meta.identity.store_type = "vod_store"
        vod_meta.identity.source_format = "tau_omega_zeroth"

        assert gnss["source"] == (
            "GNSS receiver observations read from rinex3 files by canVODpy"
        )
        assert root_attributes(vod_meta)["source"] == (
            "VOD computed by canVODpy with the tau_omega_zeroth calculator from "
            "GNSS receiver observations"
        )
        assert gnss["standard_name_vocabulary"] == "CF Standard Name Table v95"

    def test_the_acdd_lists_are_complete(self):
        # ACDD 1.3 lists 32 recommended global attributes and eight values
        # of coverage_content_type.
        assert len(ACDD_RECOMMENDED) == len(set(ACDD_RECOMMENDED)) == 32
        assert len(COVERAGE_CONTENT_TYPES) == 8
