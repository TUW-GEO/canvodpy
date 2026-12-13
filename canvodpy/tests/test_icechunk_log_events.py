"""Icechunk's log events reach canvodpy's log files, with the run (#701)."""

import json
import sys

import icechunk
import pytest
from canvodpy.logging import configure_logging, reset_run_id, set_run_id

from canvod.store_metadata.icechunk_logs import ICECHUNK_LOG_FILTER

LOCAL_STORAGE_WARNING = "not safe for concurrent commits"


@pytest.fixture(autouse=True)
def _restore_excepthook():
    """configure_logging() replaces sys.excepthook; put it back."""
    original = sys.excepthook
    yield
    sys.excepthook = original


@pytest.fixture
def warning_shown():
    """Show Icechunk's warning about local stores, which canVODpy hides."""
    icechunk.set_logs_filter("warn")
    yield
    icechunk.set_logs_filter(ICECHUNK_LOG_FILTER)


def _events(log_dir) -> list[dict]:
    # Icechunk hands its events to Python from a thread of its own.
    icechunk._icechunk_python._flush_python_logs(5)
    path = log_dir / "machine" / "agent.json"
    if not path.exists():  # opened at the first event
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def test_an_icechunk_warning_is_in_the_log_file_with_the_run(tmp_path, warning_shown):
    log_dir = tmp_path / ".logs"
    configure_logging(log_dir=log_dir)
    token = set_run_id("Fangorn-20250101-000000-abcdef")
    try:
        icechunk.Repository.create(
            icechunk.local_filesystem_storage(str(tmp_path / "store"))
        )
        events = _events(log_dir)
    finally:
        reset_run_id(token)

    [event] = [e for e in events if LOCAL_STORAGE_WARNING in e["event"]]
    assert event["level"] == "warning"
    assert event["logger"].startswith("icechunk")
    assert event["run_id"] == "Fangorn-20250101-000000-abcdef"


def test_icechunk_logs_no_more_than_before(tmp_path):
    # canVODpy's filter stays: no debug or info events of Icechunk.
    log_dir = tmp_path / ".logs"
    configure_logging(log_dir=log_dir)
    repo = icechunk.Repository.create(
        icechunk.local_filesystem_storage(str(tmp_path / "store"))
    )
    session = repo.writable_session("main")
    session.commit("nothing", allow_empty=True)

    events = _events(log_dir)

    assert not [e for e in events if str(e.get("logger", "")).startswith("icechunk")]
