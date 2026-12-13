"""What canVODpy sends with every request to a store's storage (#701)."""

import subprocess
import sys
from importlib.metadata import version

import pytest

from canvod.store_metadata import get_workload, open_repository, set_workload


@pytest.fixture(autouse=True)
def _workload_as_before():
    before = get_workload()
    yield
    set_workload(before)


def test_a_store_names_canvodpy_and_its_version(tmp_path):
    created = open_repository(tmp_path / "store", create=True)
    opened = open_repository(tmp_path / "store")

    for repo in (created, opened):
        assert repo.attribution.client == f"canvodpy/{version('canvodpy')}"


def test_canvodpy_used_from_python_is_the_workload_python(tmp_path):
    # A new process: tests that run commands leave this one at "cli".
    code = (
        "import sys; from canvod.store_metadata import open_repository; "
        "print(open_repository(sys.argv[1], create=True).attribution.workload)"
    )
    done = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path / "store")],
        capture_output=True,
        text=True,
        check=True,
    )

    assert done.stdout.strip() == "python"


def test_the_workload_is_what_opened_the_store(tmp_path):
    set_workload("airflow")

    repo = open_repository(tmp_path / "store", create=True)

    assert repo.attribution.workload == "airflow"


def test_no_one_is_named_in_the_requests(tmp_path):
    repo = open_repository(tmp_path / "store", create=True)

    assert repo.attribution.principal is None


def test_an_unknown_workload_is_refused():
    set_workload("run")

    with pytest.raises(ValueError, match="run, airflow, cli, python"):
        set_workload("jrrt@fangorn")

    assert get_workload() == "run"
