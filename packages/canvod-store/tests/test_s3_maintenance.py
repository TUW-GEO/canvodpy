"""Maintenance on a store on S3 runs for real (ADR 0026, #741).

Against a real S3 service, like ``canvodpy/tests/test_s3_run.py`` and the
store tests of canvod-store-metadata (``test_s3_store.py``): CI runs them
against an S3 emulator (RustFS, ``.github/workflows/test_s3.yml``). They
need ``CANVOD_TEST_S3_URL`` (``s3://bucket/prefix``, a bucket that exists)
and the ``AWS_*`` variables the service needs; without the URL they are
skipped.

A store on S3 may have writers on several machines. Expiry and garbage
collection take the store's maintenance claim (ADR 0030, #838) and keep
at least ``MIN_MAINTENANCE_DAYS`` of history, and a write session opened
before a rewrite of the manifests still commits after it.
"""

from __future__ import annotations

import os
import uuid

import icechunk
import pytest
import zarr

from canvod.store import MyIcechunkStore
from canvod.store.claims import MAINTENANCE_BRANCH
from canvod.store_metadata import open_repository, store_location
from canvod.store_metadata.location import S3StoreLocation

S3_URL = os.environ.get("CANVOD_TEST_S3_URL", "")

pytestmark = pytest.mark.integration
needs_s3 = pytest.mark.skipif(
    not S3_URL,
    reason=(
        "No S3 service: set CANVOD_TEST_S3_URL=s3://bucket/prefix and the "
        "AWS_* variables to run the S3 tests (see the module docstring)."
    ),
)


@pytest.fixture
def s3_location() -> S3StoreLocation:
    """A new, empty store location under ``CANVOD_TEST_S3_URL``."""
    root = store_location(S3_URL)
    assert isinstance(root, S3StoreLocation)
    return root / f"maint-{uuid.uuid4().hex}"


@pytest.fixture
def s3_store(s3_location: S3StoreLocation) -> MyIcechunkStore:
    """An opened store on S3 with one commit, so it has a history."""
    repo = open_repository(s3_location, create=True)
    session = repo.writable_session("main")
    zarr.open_group(session.store, mode="a").attrs["writer"] = "seed"
    session.commit("seed")
    store = MyIcechunkStore(s3_location, store_type="gnss_store")
    settings = store.settings.model_copy(deep=True)
    settings.processing.storage.machine_name = "rivendell"
    store._settings = settings
    return store


def _ops(store: MyIcechunkStore) -> list[str]:
    return [type(update.kind).__name__ for update in store.repo.ops_log()]


@needs_s3
def test_maintenance_on_s3_expires_and_collects(s3_store) -> None:
    results = s3_store.maintenance(expire_days=30)

    assert results["gc_summary"]["dry_run"] is False
    ops = _ops(s3_store)
    assert "ExpirationRan" in ops
    assert "GCRan" in ops
    due = s3_store.maintenance_due(expire_interval_days=45, gc_delay_days=20)
    assert due["expire_due"] is False
    tip = s3_store.repo.lookup_branch(MAINTENANCE_BRANCH)
    assert s3_store.repo.lookup_snapshot(tip).metadata["claim"] == "released"


@needs_s3
def test_a_write_session_commits_over_a_rewrite_of_the_manifests(
    s3_store, s3_location
) -> None:
    # A run on another machine opened its session before the rewrite.
    run = open_repository(s3_location).writable_session("main")
    zarr.open_group(run.store, mode="a").create_group("canopy_01")

    s3_store.compact_manifests()
    run.commit("a run's commit", rebase_with=icechunk.ConflictDetector())

    messages = [s.message for s in s3_store.repo.ancestry(branch="main")]
    assert messages[0] == "a run's commit"
    assert messages[1].startswith("Compact manifests")


@needs_s3
def test_gc_dry_run_changes_nothing_on_s3(s3_store) -> None:
    before = _ops(s3_store)

    summary = s3_store.garbage_collect(days=30, dry_run=True)

    assert summary["dry_run"] is True
    assert _ops(s3_store) == before
