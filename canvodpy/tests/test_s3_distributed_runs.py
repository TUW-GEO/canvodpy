"""Two machines of a distributed run share one S3 store (ADR 0029).

The second test does the same with VOD: the machines then also share the
VOD analysis, and its day-2 VOD is computed once.

A first run without ``--distributed`` creates the store with day 1; then
two ``canvodpy run --distributed`` processes, each with its own machine
name, store day 2 of both receivers. The store must hold every
day once, as one run's would, and each log-book row of the distributed
runs carries the name of the machine that wrote it.

Day 2 is synthetic (``synthetic_days``): the test day's files with every
date moved one day on. Against a real S3 service and locally only, as
``test_s3_two_runs.py``, whose docstring says what to set.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from synthetic_days import (
    EPOCHS_PER_FILE,
    FILES_PER_DAY,
    RECEIVERS,
    ROSALIA,
    site_data,
)
from test_s3_two_runs import _gnss_store, _log_book, _settings

from canvod.store import MyIcechunkStore
from canvod.store.claims import live_claims
from canvod.utils import testing

S3_URL = os.environ.get("CANVOD_TEST_S3_URL", "")

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not S3_URL,
        reason=(
            "No S3 service: set CANVOD_TEST_S3_URL=s3://bucket/prefix and the "
            "AWS_* variables to run the S3 tests (see test_s3_two_runs.py)."
        ),
    ),
    pytest.mark.skipif(not ROSALIA.exists(), reason="Test data missing"),
]

DAYS = ("2025001", "2025002")


def _start(
    config_dir: Path, start: str, end: str, machine: str | None, vod: bool = False
) -> subprocess.Popen[str]:
    """Start ``canvodpy run`` as a process of its own."""
    canvodpy = Path(sys.executable).with_name("canvodpy")
    env = {**os.environ, "CANVOD_CONFIG_DIR": str(config_dir)}
    command = [str(canvodpy), "run", "--site", testing.SITE_KEY]
    command += ["--start", start, "--end", end]
    if not vod:
        command.append("--no-vod")
    if machine is not None:
        command.append("--distributed")
        env["CANVOD__PROCESSING__STORAGE__MACHINE_NAME"] = machine
    return subprocess.Popen(
        command,
        env=env,
        cwd=config_dir,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def _finish(run: subprocess.Popen[str]) -> str:
    output, _ = run.communicate(timeout=900)
    assert run.returncode == 0, output
    return output


def _claim_records(config_dir: Path) -> list[dict]:
    """The claim log records of a run, in order."""
    records = []
    for log in sorted((config_dir / "logs").rglob("agent*.json*")):
        for line in log.read_text().splitlines():
            record = json.loads(line)
            event = record.get("event", "")
            if event.startswith("claim") or event == "distributed_run_done":
                records.append(record)
    return records


def _claim_events(config_dir: Path) -> list[str]:
    """The claim events a run logged, in order."""
    return [record["event"] for record in _claim_records(config_dir)]


def test_two_machines_share_the_days_of_one_s3_store(tmp_path, monkeypatch) -> None:
    stores = f"{S3_URL.rstrip('/')}/distributed-{uuid.uuid4().hex}"
    every_file = dict.fromkeys(RECEIVERS, slice(None))
    data = site_data(
        tmp_path / "data", dict.fromkeys(DAYS, every_file), tmp_path / "synthetic"
    )
    first, alpha, beta = (
        _settings(tmp_path / name, data, stores) for name in ("first", "a", "b")
    )
    monkeypatch.setenv("CANVOD_CONFIG_DIR", str(first))

    _finish(_start(first, DAYS[0], DAYS[0], machine=None))
    runs = [
        _start(alpha, DAYS[0], DAYS[-1], machine="alpha"),
        _start(beta, DAYS[0], DAYS[-1], machine="beta"),
    ]
    for run in runs:
        _finish(run)

    store = _gnss_store(stores)
    # The reference receiver's group is named after its canopy pair.
    groups = store.list_groups()
    assert len(groups) == len(RECEIVERS)
    machines = set()
    for group in groups:
        epochs = store.read_group(group, drop_empty=True)["epoch"].values
        assert len(epochs) == len(set(epochs)) == 2 * FILES_PER_DAY * EPOCHS_PER_FILE
        rows = _log_book(store, group)
        written = rows.filter(rows["action"] != "skipped")
        assert written["rinex_hash"].len() == written["rinex_hash"].n_unique()
        assert written["rinex_hash"].len() == 2 * FILES_PER_DAY
        # Day 1 by the first run, without a machine name; day 2 by a
        # machine of the distributed run.
        names = dict(zip(written["rinex_hash"], written["machine_name"], strict=True))
        assert sorted(names.values()).count("") == FILES_PER_DAY
        machines |= set(names.values()) - {""}
    assert machines <= {"alpha", "beta"}
    assert machines

    # Every claim was released; each machine logged what it did.
    assert live_claims(store.repo) == []
    for config_dir in (alpha, beta):
        events = _claim_events(config_dir)
        assert events[-1] == "distributed_run_done"
        assert events.count("claimed") == events.count("claim_released")


def test_two_machines_share_the_gnss_and_vod_days_of_one_s3_site(
    tmp_path, monkeypatch
) -> None:
    stores = f"{S3_URL.rstrip('/')}/distributed-vod-{uuid.uuid4().hex}"
    every_file = dict.fromkeys(RECEIVERS, slice(None))
    data = site_data(
        tmp_path / "data", dict.fromkeys(DAYS, every_file), tmp_path / "synthetic"
    )
    first, alpha, beta = (
        _settings(tmp_path / name, data, stores) for name in ("first", "a", "b")
    )
    monkeypatch.setenv("CANVOD_CONFIG_DIR", str(first))

    # The first run creates both stores, with day 1 and its VOD.
    _finish(_start(first, DAYS[0], DAYS[0], machine=None, vod=True))
    runs = [
        _start(alpha, DAYS[0], DAYS[-1], machine="alpha", vod=True),
        _start(beta, DAYS[0], DAYS[-1], machine="beta", vod=True),
    ]
    for run in runs:
        _finish(run)

    vod_store = MyIcechunkStore(f"{stores}/{testing.SITE_KEY}/vod")
    (group,) = [g for g in vod_store.list_data_groups() if not g.startswith("grids")]
    rows = vod_store.log_books.rows(vod_store.repo.readonly_session("main"), group)
    written = rows.filter(rows["action"] != "skipped")
    # Day 1 by the first run, day 2 once, by one of the machines.
    assert written.height == len(DAYS), written
    epochs = vod_store.read_group(group, drop_empty=True)["epoch"].values
    assert len(epochs) == len(set(epochs))
    assert {str(day)[:10] for day in epochs.astype("M8[D]")} == {
        "2025-01-01",
        "2025-01-02",
    }

    # Every claim of both stores was released; one machine claimed the
    # analysis's open day once the receivers were stored.
    assert live_claims(_gnss_store(stores).repo) == []
    assert live_claims(vod_store.repo) == []
    vod_claims = []
    for config_dir in (alpha, beta):
        records = _claim_records(config_dir)
        events = [record["event"] for record in records]
        assert events[-1] == "distributed_run_done"
        assert events.count("claimed") == events.count("claim_released")
        vod_claims += [
            record
            for record in records
            if record["event"] == "claimed" and "analysis" in record
        ]
    assert [record["days"] for record in vod_claims] == [[DAYS[-1]]]
