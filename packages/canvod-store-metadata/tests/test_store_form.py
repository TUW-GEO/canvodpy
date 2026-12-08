"""A store in the form before ADR 0026 is refused, naming the migration (#737).

Through the steps every writer takes: ``ensure_store_metadata`` when a run
starts, before it reads a file, and ``commit_with_rebase``.
"""

from pathlib import Path

import pytest
from test_content_settings import _commit, _start
from test_writers import _settings

from canvod.store_metadata import open_repository
from canvod.store_metadata.schema import FORM_VERSION


@pytest.fixture
def settings(tmp_path):
    return _settings(tmp_path)


@pytest.fixture
def old_store(tmp_path, settings) -> Path:
    """A store whose repository metadata is in the form before ADR 0026."""
    path = tmp_path / "gnss"
    _start(path, settings)
    repo = open_repository(path)
    repo.set_metadata({**repo.get_metadata(), "metadata_version": "2.0.0"})
    return path


def test_a_new_store_is_in_the_current_form(tmp_path, settings):
    repository = _start(tmp_path / "gnss", settings)

    assert repository["metadata_version"] == FORM_VERSION


def test_a_run_refuses_a_store_in_an_older_form(old_store, settings):
    with pytest.raises(ValueError, match="canvodpy store migrate"):
        _start(old_store, settings)


def test_a_commit_to_a_store_in_an_older_form_is_refused(old_store, settings):
    tip = open_repository(old_store).lookup_branch("main")

    with pytest.raises(ValueError, match=r"form 2\.0\.0"):
        _commit(old_store, settings)

    assert open_repository(old_store).lookup_branch("main") == tip
