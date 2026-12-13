"""Each entry point names itself in the requests to a store's storage (#701)."""

import pytest
from canvodpy.cli.app import main_app
from canvodpy.orchestrator.file_worker import _worker_init_with_run_id
from canvodpy.workflows import tasks
from typer.testing import CliRunner

from canvod.store_metadata import get_workload, set_workload


@pytest.fixture(autouse=True)
def _workload_as_before():
    before = get_workload()
    yield
    set_workload(before)


def test_a_canvodpy_command_is_the_workload_cli(tmp_path):
    CliRunner().invoke(main_app, ["store", "info", "--path", str(tmp_path)])

    assert get_workload() == "cli"


def test_canvodpy_run_is_the_workload_run():
    # Two sites stop the run before it reads any settings.
    CliRunner().invoke(main_app, ["run", "--site", "a", "--site", "b"])

    assert get_workload() == "run"


@pytest.mark.parametrize(
    "task",
    [
        lambda: tasks.check_day("NoSuchSite", "2025001"),
        lambda: tasks.process_day("NoSuchSite", "2025001"),
        lambda: tasks.validate_ingest("NoSuchSite", "2025001"),
        lambda: tasks.calculate_vod("NoSuchSite", "2025001"),
        lambda: tasks.validate_data_dirs("NoSuchSite"),
    ],
    ids=[
        "check_day",
        "process_day",
        "validate_ingest",
        "calculate_vod",
        "validate_data_dirs",
    ],
)
def test_an_airflow_task_is_the_workload_airflow(task):
    # A made-up site stops the task before it opens a store.
    with pytest.raises(Exception):  # noqa: B017 - any refusal
        task()

    assert get_workload() == "airflow"


def test_a_worker_process_takes_its_runs_workload():
    _worker_init_with_run_id(0, None, None, None, "run")

    assert get_workload() == "run"
