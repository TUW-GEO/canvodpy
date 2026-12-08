"""The one commit function: root copy, group summaries, commit metadata (ADR 0014, 0026)."""

from pathlib import Path
from typing import ClassVar

import icechunk
import numpy as np
import pytest
import zarr

from canvod.store_metadata import commit_with_rebase, write_metadata
from canvod.store_metadata.figures import GROUP_SUMMARY_ATTR, summarize_group
from canvod.store_metadata.schema import (
    Creator,
    Instruments,
    Publisher,
    ReceiverInfo,
    SiteInfo,
    SpatialExtent,
    StoreIdentity,
    StoreMetadata,
    TemporalExtent,
)
from canvod.store_metadata.snapshot import store_summary, write_attributes
from canvod.utils import testing

_CONFIG = {"processing": {"batch_hours": 24}}
_UUID = "00000000-0000-4000-8000-000000000001"


def _metadata() -> StoreMetadata:
    return StoreMetadata(
        identity=StoreIdentity(
            id="fangorn-gnss",
            uuid=_UUID,
            naming_authority="org.middle-earth",
            stac_link=(
                "../../gnss-observations/org.middle-earth.fangorn-gnss/"
                "org.middle-earth.fangorn-gnss.json"
            ),
            title="Fangorn GNSS Store",
            description="GNSS observations at Fangorn",
            store_type="gnss_store",
            source_format="rinex3",
            keywords=["GNSS", "VOD"],
        ),
        creator=Creator(
            name="Jane Doe", email="jane@example.org", institution=testing.INSTITUTION
        ),
        publisher=Publisher(name=testing.PUBLISHER, license="CC-BY-4.0"),
        temporal=TemporalExtent(
            created="2026-01-01T00:00:00+00:00", updated="2026-01-01T00:00:00+00:00"
        ),
        spatial=SpatialExtent(
            site=SiteInfo(name="Fangorn"),
            geospatial_lat=testing.LATITUDE,
            geospatial_lon=testing.LONGITUDE,
            geospatial_alt_m=testing.ALTITUDE_M,
        ),
        instruments=Instruments(
            receivers={
                "canopy_01": ReceiverInfo(type="canopy", directory="canopy"),
                "reference_01": ReceiverInfo(type="reference", directory="reference"),
            }
        ),
    )


def _store(tmp_path: Path) -> Path:
    path = tmp_path / "store"
    repo = icechunk.Repository.create(
        storage=icechunk.local_filesystem_storage(str(path))
    )
    session = repo.writable_session("main")
    zarr.open_group(session.store, mode="w")
    session.commit("init")
    write_metadata(path, _metadata())
    return path


def _repo(path: Path) -> icechunk.Repository:
    return icechunk.Repository.open(
        storage=icechunk.local_filesystem_storage(str(path))
    )


def _write_receiver(session: icechunk.Session, name: str, start: str, n: int) -> None:
    group = zarr.open_group(session.store, mode="a").require_group(name)
    epochs = np.arange(
        np.datetime64(start, "ns"), np.timedelta64(n * 5, "s"), np.timedelta64(5, "s")
    )
    group.create_array("epoch", data=epochs.astype("M8[ns]"))
    group.create_array("sid", data=np.array(["G01|L1|C", "E05|E1|C"]))
    group.create_array("SNR", data=np.zeros((n, 2), dtype="f4"))


def _commit(path: Path, write, message: str = "write") -> str:
    session = _repo(path).writable_session("main")
    write(session)
    return commit_with_rebase(session, message, store_path=path, config=_CONFIG)


def _root_attrs(path: Path) -> dict:
    session = _repo(path).readonly_session(branch="main")
    return dict(zarr.open_group(session.store, mode="r").attrs)


def _commit_metadata(path: Path) -> dict:
    repo = _repo(path)
    tip = repo.lookup_branch("main")
    return next(iter(repo.ancestry(snapshot_id=tip))).metadata


class TestRootCopy:
    def test_root_group_carries_cf_and_acdd_attributes(self, tmp_path):
        path = _store(tmp_path)
        _commit(path, lambda s: _write_receiver(s, "canopy_01", "2025-01-01", 4))

        attrs = _root_attrs(path)
        assert attrs["Conventions"] == "CF-1.11, ACDD-1.3"
        assert attrs["featureType"] == "timeSeries"
        assert attrs["title"] == "Fangorn GNSS Store"
        assert attrs["summary"] == "GNSS observations at Fangorn"
        assert attrs["id"] == "fangorn-gnss"
        assert attrs["naming_authority"] == "org.middle-earth"
        assert attrs["keywords"] == "GNSS, VOD"
        assert attrs["creator_name"] == "Jane Doe"
        assert attrs["creator_type"] == "person"
        assert attrs["publisher_type"] == "institution"
        assert attrs["date_created"] == "2026-01-01T00:00:00+00:00"
        assert (
            attrs["geospatial_lat_min"]
            == attrs["geospatial_lat_max"]
            == testing.LATITUDE
        )
        assert (
            attrs["geospatial_lon_min"]
            == attrs["geospatial_lon_max"]
            == testing.LONGITUDE
        )

    def test_root_group_declares_the_zarr_conventions(self, tmp_path):
        path = _store(tmp_path)
        _commit(path, lambda s: _write_receiver(s, "canopy_01", "2025-01-01", 4))

        attrs = _root_attrs(path)
        names = {c["name"] for c in attrs["zarr_conventions"]}
        assert names == {"proj", "license", "stac:"}
        assert attrs["proj:code"] == "EPSG:4979"
        assert attrs["license"] == {"spdx": "CC-BY-4.0"}
        assert attrs["stac:link"]["href"] == _metadata().identity.stac_link
        assert attrs["canvod:uuid"] == _UUID

    def test_root_copy_holds_the_repository_metadata(self, tmp_path):
        path = _store(tmp_path)
        _commit(path, lambda s: _write_receiver(s, "canopy_01", "2025-01-01", 4))

        assert (
            _root_attrs(path)["canvod:repository_metadata"]
            == _repo(path).get_metadata()
        )

    def test_old_metadata_attribute_is_not_written(self, tmp_path):
        path = _store(tmp_path)
        _commit(path, lambda s: _write_receiver(s, "canopy_01", "2025-01-01", 4))

        assert "canvod_metadata" not in _root_attrs(path)


def _summary(path) -> dict:
    """The snapshot summary at the tip, as read (ADR 0026)."""
    root = zarr.open_group(_repo(path).readonly_session(branch="main").store, mode="r")
    return store_summary(root, _repo(path).get_metadata(), "2026-01-01T00:00:00Z")


class TestSnapshotSummary:
    def test_summary_describes_the_committed_data(self, tmp_path):
        path = _store(tmp_path)
        _commit(
            path, lambda s: _write_receiver(s, "canopy_01", "2025-01-01T00:00:00", 4)
        )

        summary = _summary(path)
        assert summary["temporal"]["time_coverage_start"] == "2025-01-01T00:00:00Z"
        assert summary["temporal"]["time_coverage_end"] == "2025-01-01T00:00:15Z"
        assert summary["summaries"]["total_epochs"] == 4
        assert summary["receivers"]["canopy_01"]["epochs"] == 4
        assert summary["receivers"]["canopy_01"]["sids"] == 2

    def test_each_group_holds_its_summary_and_time_coverage(self, tmp_path):
        path = _store(tmp_path)
        _commit(
            path, lambda s: _write_receiver(s, "canopy_01", "2025-01-01T00:00:00", 4)
        )

        root = zarr.open_group(
            _repo(path).readonly_session(branch="main").store, mode="r"
        )
        group = root["canopy_01"]
        assert group.attrs[GROUP_SUMMARY_ATTR] == summarize_group(group)
        assert group.attrs["time_coverage_start"] == "2025-01-01T00:00:00Z"
        assert group.attrs["time_coverage_end"] == "2025-01-01T00:00:15Z"
        for name in ("canvod:snapshot_summary", "date_modified", "time_coverage_start"):
            assert name not in root.attrs

    def test_a_data_commit_leaves_the_root_group_alone(self, tmp_path):
        path = _store(tmp_path)
        _commit(path, lambda s: _write_receiver(s, "canopy_01", "2025-01-01", 4))
        session = _repo(path).writable_session("main")
        _write_receiver(session, "reference_01", "2025-01-01", 6)

        commit_with_rebase(session, "reference", store_path=path, config=_CONFIG)

        log = list(_repo(path).ancestry(branch="main"))
        diff = _repo(path).diff(from_snapshot_id=log[1].id, to_snapshot_id=log[0].id)
        assert "/" not in diff.updated_groups
        assert "/reference_01" in diff.new_groups

    def test_concurrent_writers_of_two_receivers_both_commit(self, tmp_path):
        path = _store(tmp_path)
        repo = _repo(path)
        first, second = repo.writable_session("main"), repo.writable_session("main")
        _write_receiver(first, "canopy_01", "2025-01-01T00:00:00", 4)
        _write_receiver(second, "reference_01", "2025-01-01T00:00:00", 6)

        commit_with_rebase(first, "canopy", store_path=path, config=_CONFIG)
        commit_with_rebase(second, "reference", store_path=path, config=_CONFIG)

        receivers = _summary(path)["receivers"]
        assert receivers["canopy_01"]["epochs"] == 4
        assert receivers["reference_01"]["epochs"] == 6


def _write_log_book(session: icechunk.Session, name: str, positions, actions) -> None:
    """A log book with one row per file, the header position in its attrs."""
    import json

    table = zarr.open_group(session.store, mode="a").require_group(
        f"{name}/metadata/table"
    )
    n = len(positions)
    table.create_array("rinex_hash", data=np.array([f"h{i}" for i in range(n)]))
    table.create_array("action", data=np.array(actions))
    attrs = [
        json.dumps(
            {"APPROX POSITION X": x, "APPROX POSITION Y": y, "APPROX POSITION Z": z}
            if x is not None
            else {}
        )
        for x, y, z in positions
    ]
    table.create_array("attrs", data=np.array(attrs))


class TestReceiverPosition:
    def test_position_is_the_median_of_the_stored_files_header_positions(
        self, tmp_path
    ):
        path = _store(tmp_path)

        def write(session):
            _write_receiver(session, "canopy_01", "2025-01-01", 4)
            _write_log_book(
                session,
                "canopy_01",
                [
                    (4100000.0, 1200000.0, 4700000.0),
                    (4100002.0, 1200002.0, 4700002.0),
                    (4100010.0, 1200010.0, 4700010.0),
                    (9.0, 9.0, 9.0),  # skipped: not stored
                    (None, None, None),  # no header position
                ],
                ["initial", "appended", "appended", "skipped", "appended"],
            )

        _commit(path, write)

        receiver = _summary(path)["receivers"]["canopy_01"]
        assert receiver["position_ecef_m"] == [4100002.0, 1200002.0, 4700002.0]

    def test_rinex_approximate_position_text_is_read(self, tmp_path):
        import json

        path = _store(tmp_path)

        def write(session):
            _write_receiver(session, "canopy_01", "2025-01-01", 4)
            table = zarr.open_group(session.store, mode="a").require_group(
                "canopy_01/metadata/table"
            )
            table.create_array("rinex_hash", data=np.array(["h0"]))
            table.create_array("action", data=np.array(["initial"]))
            text = "(X = 4100000.5 m, Y = 1200000.25 m, Z = 4700000.0 m)"
            table.create_array(
                "attrs", data=np.array([json.dumps({"Approximate Position": text})])
            )

        _commit(path, write)

        receiver = _summary(path)["receivers"]["canopy_01"]
        assert receiver["position_ecef_m"] == [4100000.5, 1200000.25, 4700000.0]


class TestCommitMetadata:
    def test_commit_records_software_environment_and_settings(self, tmp_path):
        path = _store(tmp_path)
        _commit(path, lambda s: _write_receiver(s, "canopy_01", "2025-01-01", 4))

        meta = _commit_metadata(path)
        assert "canvod-store-metadata" in meta["processing"]["software"]
        assert meta["environment"]["hostname"] is None
        assert meta["environment"]["os"]
        assert "uv_lock_text" not in meta["environment"]
        assert meta["config"]["processing"] == {"batch_hours": 24}
        assert len(meta["config"]["config_hash"]) == 64

    def test_a_store_that_records_no_machine_has_none_in_its_commits(self, tmp_path):
        path = _store(tmp_path)
        before = {snapshot.id for snapshot in _repo(path).ancestry(branch="main")}
        config = {"processing": {"metadata": {"record_machine": False}}}
        session = _repo(path).writable_session("main")
        _write_receiver(session, "canopy_01", "2025-01-01", 4)
        commit_with_rebase(session, "write", store_path=path, config=config)

        new = [
            snapshot.metadata
            for snapshot in _repo(path).ancestry(branch="main")
            if snapshot.id not in before
        ]
        assert new
        for metadata in new:
            environment = metadata["environment"]
            for field in ("os", "arch", "cpu_count", "memory_gb", "disk_free_gb"):
                assert environment[field] is None, field
            assert "uv_lock_hash" in environment

    def test_callers_commit_metadata_is_kept(self, tmp_path):
        path = _store(tmp_path)
        session = _repo(path).writable_session("main")
        _write_receiver(session, "canopy_01", "2025-01-01", 4)
        commit_with_rebase(
            session, "write", {"run_id": "r1"}, store_path=path, config=_CONFIG
        )

        assert _commit_metadata(path)["run_id"] == "r1"

    def test_lockfile_text_is_stored_once_per_hash(self, tmp_path):
        path = _store(tmp_path)
        _commit(path, lambda s: _write_receiver(s, "canopy_01", "2025-01-01", 4))
        lock_hash = _commit_metadata(path)["environment"]["uv_lock_hash"]
        if lock_hash is None:
            pytest.skip("no uv.lock next to this checkout")

        _commit(path, lambda s: _write_receiver(s, "reference_01", "2025-01-01", 4))

        session = _repo(path).readonly_session(branch="main")
        environments = zarr.open_group(session.store, mode="r")["canvod/environments"]
        assert [name for name, _ in environments.groups()] == [lock_hash]
        lock_text = bytes(environments[f"{lock_hash}/uv_lock"][...]).decode()
        assert "version = 1" in lock_text
        assert bytes(environments[f"{lock_hash}/pyproject_toml"][...]).decode()


def _project(tmp_path: Path, name: str) -> Path:
    """A uv project with its own lockfile; a run from it records that lockfile."""
    project = tmp_path / name
    project.mkdir()
    (project / "pyproject.toml").write_text(f'[project]\nname = "{name}"\n')
    (project / "uv.lock").write_text(f"version = 1\n# {name}\n")
    return project


def _history(path: Path) -> list:
    """The commits of ``main``, newest first, without the initial one."""
    repo = _repo(path)
    return list(repo.ancestry(snapshot_id=repo.lookup_branch("main")))[:-1]


def _environments(path: Path, snapshot_id: str) -> list[str]:
    session = _repo(path).readonly_session(snapshot_id=snapshot_id)
    root = zarr.open_group(session.store, mode="r")
    if "canvod/environments" not in root:
        return []
    return sorted(name for name, _ in root["canvod/environments"].groups())


class TestLockfileCommit:
    """The lockfile text goes into the store in its own commit (#352)."""

    def test_a_new_lockfile_is_stored_in_its_own_commit_before_the_data(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.chdir(_project(tmp_path, "first"))
        path = _store(tmp_path)
        monkeypatch.chdir(_project(tmp_path, "second"))

        _commit(path, lambda s: _write_receiver(s, "canopy_01", "2025-01-01", 4))

        data, lockfile, *_ = _history(path)
        assert data.message == "write"
        assert lockfile.message == "Store the lockfile in use"
        new_hash = data.metadata["environment"]["uv_lock_hash"]
        assert lockfile.metadata["environment"]["uv_lock_hash"] == new_hash
        assert new_hash in _environments(path, lockfile.id)
        # The lockfile commit holds no data; the data commit writes no lockfile.
        lockfile_root = zarr.open_group(
            _repo(path).readonly_session(snapshot_id=lockfile.id).store, mode="r"
        )
        assert "canopy_01" not in lockfile_root
        assert _environments(path, data.id) == _environments(path, lockfile.id)

    def test_a_lockfile_already_stored_makes_no_commit(self, tmp_path, monkeypatch):
        monkeypatch.chdir(_project(tmp_path, "first"))
        path = _store(tmp_path)
        monkeypatch.chdir(_project(tmp_path, "second"))
        _commit(path, lambda s: _write_receiver(s, "canopy_01", "2025-01-01", 4))

        _commit(path, lambda s: _write_receiver(s, "reference_01", "2025-01-01", 4))

        messages = [commit.message for commit in _history(path)]
        assert messages.count("Store the lockfile in use") == 1
        assert messages[0] == "write"

    def test_two_runs_with_the_same_new_lockfile_store_it_once(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.chdir(_project(tmp_path, "first"))
        path = _store(tmp_path)
        monkeypatch.chdir(_project(tmp_path, "second"))
        repo = _repo(path)
        first, second = repo.writable_session("main"), repo.writable_session("main")
        _write_receiver(first, "canopy_01", "2025-01-01T00:00:00", 4)
        _write_receiver(second, "reference_01", "2025-01-01T00:00:00", 6)

        commit_with_rebase(first, "canopy", store_path=path, config=_CONFIG)
        commit_with_rebase(second, "reference", store_path=path, config=_CONFIG)

        messages = [commit.message for commit in _history(path)]
        assert messages[:3] == ["reference", "canopy", "Store the lockfile in use"]
        # The creation's lockfile and the new one, each stored once.
        assert len(_environments(path, _history(path)[0].id)) == 2

    def test_a_store_created_from_a_new_lockfile_keeps_it_in_the_creation_commit(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.chdir(_project(tmp_path, "first"))
        path = _store(tmp_path)

        creation = _history(path)[0]
        assert creation.message == "Write store metadata"
        assert creation.metadata["environment"]["uv_lock_hash"] in _environments(
            path, creation.id
        )


class TestCheck:
    def test_a_root_copy_edited_by_hand_refuses_the_next_commit(self, tmp_path):
        path = _store(tmp_path)
        _commit(path, lambda s: _write_receiver(s, "canopy_01", "2025-01-01", 4))
        session = _repo(path).writable_session("main")
        root = zarr.open_group(session.store, mode="r+")
        copy = dict(root.attrs["canvod:repository_metadata"])
        copy["identity"] = {**copy["identity"], "title": "Edited"}
        root.attrs["canvod:repository_metadata"] = copy
        session.commit("hand edit")

        with pytest.raises(ValueError, match="older canvodpy or edited by hand"):
            _commit(path, lambda s: _write_receiver(s, "reference_01", "2025-01-01", 4))

    def test_an_amendment_since_the_last_commit_carries_into_the_next(self, tmp_path):
        path = _store(tmp_path)
        _commit(path, lambda s: _write_receiver(s, "canopy_01", "2025-01-01", 4))
        repo = _repo(path)
        amended = repo.get_metadata()
        amended["identity"] = {**amended["identity"], "title": "Fangorn GNSS"}
        amended["amendments"] = [
            {
                "field": "identity.title",
                "old": "Fangorn GNSS Store",
                "new": "Fangorn GNSS",
                "reason": "shorter",
                "who": "jane@host",
                "when": "2026-02-01T00:00:00+00:00",
            }
        ]
        repo.set_metadata(amended)

        _commit(path, lambda s: _write_receiver(s, "reference_01", "2025-01-01", 4))

        assert _root_attrs(path)["title"] == "Fangorn GNSS"

    def test_a_store_without_repository_metadata_takes_no_data(self, tmp_path):
        path = tmp_path / "plain"
        repo = icechunk.Repository.create(
            storage=icechunk.local_filesystem_storage(str(path))
        )
        before = repo.lookup_branch("main")
        session = repo.writable_session("main")
        _write_receiver(session, "canopy_01", "2025-01-01", 4)

        with pytest.raises(ValueError, match="no repository metadata"):
            commit_with_rebase(session, "write", store_path=path, config=_CONFIG)

        assert repo.lookup_branch("main") == before


class TestCommitParts:
    """Each commit logs the seconds of its parts (JSON log only, not a stage)."""

    PARTS = (
        "lock_wait_seconds",
        "open_seconds",
        "content_check_seconds",
        "lockfile_check_seconds",
        "rebase_seconds",
        "summary_seconds",
        "icechunk_commit_seconds",
        "lock_release_seconds",
    )

    def test_a_commit_logs_its_parts_and_its_number_in_the_process(
        self, tmp_path, monkeypatch
    ):
        import structlog
        from structlog.testing import capture_logs

        from canvod.store_metadata import io

        path = _store(tmp_path)
        with capture_logs() as logs:
            # A logger made now logs into the capture, also when an earlier
            # test configured structlog to cache its loggers.
            monkeypatch.setattr(io, "_logger", structlog.get_logger(io.__name__))
            _commit(path, lambda s: _write_receiver(s, "canopy_01", "2025-01-01", 4))
            _commit(path, lambda s: _write_receiver(s, "reference_01", "2025-01-01", 4))

        events = [e for e in logs if e["event"] == "commit_parts"]
        assert [e["message"] for e in events] == ["write", "write"]
        first, second = events
        assert second["commit_number"] == first["commit_number"] + 1
        for event in events:
            assert event["store"] == str(path)
            assert all(event[part] >= 0 for part in self.PARTS)
            # The parts make up the commit (each rounded to 0.1 ms).
            assert sum(event[part] for part in self.PARTS) == pytest.approx(
                event["duration_seconds"], abs=1e-3
            )
            assert "stage" not in event  # not a stage_timing row


class TestRootAttributesWrite:
    """The root group is written only when its attributes change (#735, ADR 0026)."""

    ATTRS: ClassVar[dict] = {
        "title": "Fangorn GNSS Store",
        "geospatial_lat_min": 48.1,
        "nested": {"b": 2, "a": 1},
    }

    @staticmethod
    def _repo_with_root(attrs: dict) -> icechunk.Repository:
        repo = icechunk.Repository.create(icechunk.in_memory_storage())
        session = repo.writable_session("main")
        write_attributes(zarr.open_group(session.store, mode="w"), attrs)
        session.commit("init")
        return repo

    @staticmethod
    def _root_changed(session: icechunk.Session) -> bool:
        return "/" in session.status().updated_groups

    def test_the_same_attributes_leave_the_root_group_unchanged(self):
        repo = self._repo_with_root(self.ATTRS)
        session = repo.writable_session("main")

        written = write_attributes(
            zarr.open_group(session.store, mode="a"),
            {
                "nested": {"a": 1, "b": 2},
                **{k: v for k, v in self.ATTRS.items() if k != "nested"},
            },
        )

        assert not written
        assert not self._root_changed(session)

    def test_changed_attributes_are_written(self):
        repo = self._repo_with_root(self.ATTRS)
        session = repo.writable_session("main")

        written = write_attributes(
            zarr.open_group(session.store, mode="a"), {**self.ATTRS, "title": "Amended"}
        )

        assert written
        assert self._root_changed(session)

    def test_attributes_are_written_with_sorted_keys(self):
        repo = self._repo_with_root(self.ATTRS)
        root = zarr.open_group(repo.readonly_session(branch="main").store, mode="r")

        assert list(root.attrs) == sorted(self.ATTRS)
        assert list(root.attrs["nested"]) == ["a", "b"]

    def test_two_sessions_with_the_same_root_copy_both_commit(self):
        repo = self._repo_with_root(self.ATTRS)
        first, second = repo.writable_session("main"), repo.writable_session("main")
        for session, group in ((first, "canopy_01"), (second, "reference_01")):
            root = zarr.open_group(session.store, mode="a")
            write_attributes(root, dict(self.ATTRS))
            root.require_group(group)

        first.commit("canopy", rebase_with=icechunk.ConflictDetector())
        second.commit("reference", rebase_with=icechunk.ConflictDetector())

        root = zarr.open_group(repo.readonly_session(branch="main").store, mode="r")
        assert {"canopy_01", "reference_01"} <= set(root.group_keys())
        assert dict(root.attrs) == self.ATTRS
