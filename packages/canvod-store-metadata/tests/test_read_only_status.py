"""The read-only status of a published store (#701)."""

from pathlib import Path

import pytest
from test_writers import _settings

from canvod.store_metadata import (
    StoreReadOnlyError,
    amend_metadata,
    clear_read_only,
    ensure_store_metadata,
    read_repository_metadata,
    refuse_read_only,
    set_read_only,
    store_status,
)
from canvod.store_metadata.testing import give_test_metadata
from canvod.utils import testing

_CONFIG = {"processing": {"batch_hours": 24}}


def _amend_title(path: Path, title: str) -> str:
    return amend_metadata(
        path,
        {"identity.title": title},
        reason="a better title",
        who=testing.PERSON_INITIALS,
        config=_CONFIG,
    )


def _start(path: Path, tmp_path: Path) -> dict:
    """The step every run takes before it reads a file."""
    return ensure_store_metadata(
        path,
        config=_settings(tmp_path),
        site_name=testing.SITE_KEY,
        store_type="gnss_store",
        source_format="rinex3",
        names=["canopy_01"],
    )


def test_a_new_store_is_writable_without_a_reason(tmp_path):
    path = give_test_metadata(tmp_path / "store")

    status = store_status(path)

    assert not status.read_only
    assert status.reason is None


def test_a_read_only_store_refuses_a_write_with_the_reason_and_the_command(
    tmp_path,
):
    path = give_test_metadata(tmp_path / "store")
    set_read_only(path, "published as the reference store of 2025-001")

    with pytest.raises(StoreReadOnlyError) as refused:
        _amend_title(path, "Another title")

    message = str(refused.value)
    assert "published as the reference store of 2025-001" in message
    assert f"canvodpy store read-only --path {path} --clear" in message
    assert read_repository_metadata(path)["identity"]["title"] != "Another title"


def test_clearing_the_status_allows_the_write_again(tmp_path):
    path = give_test_metadata(tmp_path / "store")
    set_read_only(path, "published")

    status = clear_read_only(path, "a new release is due")
    _amend_title(path, "Another title")

    assert not status.read_only
    assert status.reason == "a new release is due"
    assert read_repository_metadata(path)["identity"]["title"] == "Another title"


def test_a_read_only_store_can_still_be_read(tmp_path):
    path = give_test_metadata(tmp_path / "store")
    before = read_repository_metadata(path)

    set_read_only(path, "published")

    assert read_repository_metadata(path) == before


@pytest.mark.parametrize("change", [set_read_only, clear_read_only])
@pytest.mark.parametrize("reason", ["", "   "])
def test_the_status_needs_a_reason(tmp_path, change, reason):
    path = give_test_metadata(tmp_path / "store")

    with pytest.raises(ValueError, match="reason is required"):
        change(path, reason)

    assert store_status(path).reason is None


def test_a_run_is_refused_before_it_reads_a_file(tmp_path):
    path = tmp_path / "gnss"
    _start(path, tmp_path)
    set_read_only(path, "published")

    with pytest.raises(StoreReadOnlyError, match="published"):
        _start(path, tmp_path)


def test_no_store_yet_is_not_read_only(tmp_path):
    refuse_read_only(tmp_path / "nowhere")
