"""Two concurrent runs write one store on S3 (#740, ADR 0026).

Two ``canvodpy run`` processes write one store on an S3 service at the
same time, first different receivers, then the same receivers on
different days. Their files are made up on the fly (``made_up_files``),
so the test runs in CI, which has no test data (``test_s3_two_runs.py``
runs the same on the test data, locally).

It needs ``CANVOD_TEST_S3_URL`` (``s3://bucket/prefix``, a bucket that
exists) and the ``AWS_*`` variables the service needs; without the URL it
is skipped. ``.github/workflows/test_s3.yml`` runs it against RustFS.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import uuid
from datetime import timedelta
from pathlib import Path

import made_up_files
import pytest
import zarr

from canvod.store import MyIcechunkStore
from canvod.store_metadata import store_exists
from canvod.store_metadata.figures import GROUP_SUMMARY_ATTR, summarize_group
from canvod.store_metadata.layout import DAY_BLOCK_INDEX_ATTR
from canvod.utils import testing

S3_URL = os.environ.get("CANVOD_TEST_S3_URL", "")

pytestmark = pytest.mark.skipif(
    not S3_URL,
    reason=(
        "No S3 service: set CANVOD_TEST_S3_URL=s3://bucket/prefix and the "
        "AWS_* variables to run the S3 tests (see the module docstring)."
    ),
)

RECEIVERS = {
    "canopy_01": "ROSA01TUW",
    "canopy_02": "ROSA02TUW",
    "reference_01": "ROSR01TUW",
}
DAYS = ("2025001", "2025002")
FILES_PER_DAY = 4
VOD_GROUP = "tau_omega/canopy_01_vs_reference_01"
# The canopy's signals weaker than the reference's, so VOD is positive.
SNR_OFFSET = {"canopy_01": -5.0, "canopy_02": -4.0, "reference_01": 0.0}


def _run_folder(folder: Path, stores: str, files: dict[str, list[str]]) -> Path:
    """Settings, orbits, clocks and receiver files of one run.

    ``files`` names the days of each receiver the run holds.
    """
    path = testing.write_settings(folder)
    made_up_files.aux_files(folder / "aux", DAYS)
    data = folder / "data"
    for receiver, days in files.items():
        for day in days:
            for k in range(FILES_PER_DAY):
                made_up_files.observation_file(
                    data / receiver / day[2:],
                    made_up_files.day_start(day) + timedelta(minutes=15 * k),
                    latitude=testing.LATITUDE,
                    longitude=testing.LONGITUDE,
                    receiver=RECEIVERS[receiver],
                    snr_offset=SNR_OFFSET[receiver],
                )
    settings = json.loads(path.read_text())
    settings["processing"]["storage"]["stores_root_dir"] = stores
    site = settings["sites"][testing.SITE_KEY]
    site["gnss_site_data_root"] = str(data)
    site["store_description"] = "Two concurrent runs on made-up files."
    site["latitude"] = testing.LATITUDE
    site["longitude"] = testing.LONGITUDE
    site["receivers"] = {
        "reference_01": {
            "type": "reference",
            "directory": "reference_01",
            "paired_canopies": ["canopy_01", "canopy_02"],
        },
        "canopy_01": {"type": "canopy", "directory": "canopy_01"},
        "canopy_02": {"type": "canopy", "directory": "canopy_02"},
    }
    path.write_text(json.dumps(settings))
    return folder


def _start(config_dir: Path, start: str, end: str, *extra: str) -> subprocess.Popen:
    """Start ``canvodpy run`` as a process of its own."""
    canvodpy = Path(sys.executable).with_name("canvodpy")
    return subprocess.Popen(
        [
            str(canvodpy),
            "run",
            "--site",
            testing.SITE_KEY,
            "--start",
            start,
            "--end",
            end,
            *extra,
        ],
        env={**os.environ, "CANVOD_CONFIG_DIR": str(config_dir)},
        cwd=config_dir,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def _run_both(*runs: subprocess.Popen) -> None:
    for run in runs:
        output, _ = run.communicate(timeout=900)
        assert run.returncode == 0, output


def _events(config_dir: Path, name: str) -> list[dict]:
    """The events ``name`` of a run's log."""
    found = []
    for log in (config_dir / "logs").rglob("agent*.json*"):
        lines = log.read_text().splitlines()
        for i, line in enumerate(lines):
            try:
                event = json.loads(line)
            except ValueError:
                if i == len(lines) - 1:
                    continue  # a running run is still writing this line
                raise
            if event.get("event") == name:
                found.append(event)
    return found


def _check_store(store: MyIcechunkStore, days: dict[str, int]) -> None:
    """Every file of ``days`` (group: days) stored once; summaries recomputed."""
    session = store.repo.readonly_session(branch="main")
    assert set(store.list_groups()) == set(days)
    for group, count in days.items():
        epochs = store.read_group(group, drop_empty=True)["epoch"].values
        expected = count * FILES_PER_DAY * made_up_files.EPOCHS_PER_FILE
        assert len(epochs) == len(set(epochs)) == expected
        with store.readonly_session("main") as read:
            rows = store.read_metadata_table(read, group)
        stored = rows.filter(rows["action"] != "skipped")["rinex_hash"]
        assert stored.len() == stored.n_unique() == count * FILES_PER_DAY
        node = zarr.open_group(session.store, mode="r", path=group)
        assert node.attrs[GROUP_SUMMARY_ATTR] == summarize_group(node)


def _stores() -> str:
    return f"{S3_URL.rstrip('/')}/concurrent-{uuid.uuid4().hex}"


def _gnss_store(stores: str) -> MyIcechunkStore:
    return MyIcechunkStore(f"{stores}/{testing.SITE_KEY}/gnss")


def test_two_runs_on_different_receivers(tmp_path, monkeypatch) -> None:
    stores = _stores()
    day = DAYS[0]
    # Each run its own canopy receiver and the reference: no group in common.
    a = _run_folder(tmp_path / "a", stores, {"canopy_01": [day], "reference_01": [day]})
    b = _run_folder(tmp_path / "b", stores, {"canopy_02": [day], "reference_01": [day]})
    monkeypatch.setenv("CANVOD_CONFIG_DIR", str(a))

    _run_both(_start(a, day, day, "--no-vod"), _start(b, day, day, "--no-vod"))

    _check_store(
        _gnss_store(stores),
        {
            "canopy_01": 1,
            "canopy_02": 1,
            "reference_01_canopy_01": 1,
            "reference_01_canopy_02": 1,
        },
    )
    # Different groups: each run commits after a rebase, no unit planned again.
    for run in (a, b):
        assert not _events(run, "forked_unit_conflict_retrying")


def test_two_runs_on_one_receiver_on_different_days(tmp_path, monkeypatch) -> None:
    stores = _stores()
    pair = ("canopy_01", "reference_01")
    a = _run_folder(tmp_path / "a", stores, {r: [DAYS[0]] for r in pair})
    b = _run_folder(tmp_path / "b", stores, {r: [DAYS[1]] for r in pair})
    monkeypatch.setenv("CANVOD_CONFIG_DIR", str(a))

    _run_both(_start(a, DAYS[0], DAYS[0]), _start(b, DAYS[1], DAYS[1]))

    # Both runs' days are kept, in the GNSS store and in the VOD store.
    _check_store(_gnss_store(stores), {"canopy_01": 2, "reference_01_canopy_01": 2})
    vod = MyIcechunkStore(f"{stores}/{testing.SITE_KEY}/vod")
    session = vod.repo.readonly_session(branch="main")
    group = zarr.open_group(session.store, mode="r", path=VOD_GROUP)
    index = group.attrs[DAY_BLOCK_INDEX_ATTR]
    assert isinstance(index, dict)
    assert set(index) == {"2025-01-01", "2025-01-02"}
    assert group.attrs[GROUP_SUMMARY_ATTR] == summarize_group(group)


def _maintain(config_dir: Path) -> subprocess.CompletedProcess:
    """``canvodpy store maintain --execute`` on the GNSS store, confirmed."""
    canvodpy = Path(sys.executable).with_name("canvodpy")
    return subprocess.run(
        [
            str(canvodpy),
            "store",
            "maintain",
            testing.SITE_KEY,
            "--store",
            "gnss",
            "--execute",
            "--expire-days",
            "7",
        ],
        env={
            **os.environ,
            "CANVOD_CONFIG_DIR": str(config_dir),
            "CANVOD__PROCESSING__STORAGE__MACHINE_NAME": "rivendell",
        },
        cwd=config_dir,
        input="y\n",
        capture_output=True,
        text=True,
        timeout=300,
    )


def test_maintenance_while_two_runs_write(tmp_path, monkeypatch) -> None:
    # #741, #360, #838: while two runs write one store on S3, maintenance
    # runs over and over: expiry and garbage collection (CLI, under the
    # maintenance claim; runs without --distributed hold no claim, so the
    # store counts as quiet), and rewrites of the manifests. No run fails
    # and no commit is lost.
    stores = _stores()
    pair = ("canopy_01", "reference_01")
    a = _run_folder(tmp_path / "a", stores, {r: [DAYS[0]] for r in pair})
    b = _run_folder(tmp_path / "b", stores, {r: [DAYS[1]] for r in pair})
    monkeypatch.setenv("CANVOD_CONFIG_DIR", str(a))

    # Run b starts once run a has committed and a rewrite of the manifests
    # followed that commit: then maintenance lies between the runs'
    # commits for sure, not only if a half-second loop happens to hit the
    # window between them.
    runs = [_start(a, DAYS[0], DAYS[0], "--no-vod")]
    writing = lambda: len(runs) < 2 or any(run.poll() is None for run in runs)  # noqa: E731
    while runs[0].poll() is None:  # until run a has created the store
        if store_exists(f"{stores}/{testing.SITE_KEY}/gnss"):
            break
        time.sleep(0.2)
    store = _gnss_store(stores)
    maintained: list[subprocess.CompletedProcess] = []
    compactions = 0

    def maintain() -> None:
        while writing():
            maintained.append(_maintain(a))

    # Expiry and garbage collection (CLI) on one thread, rewrites of the
    # manifests on this one, every half second: not so often that the S3
    # emulator gives up (back to back, RustFS answers some with
    # InternalError).
    thread = threading.Thread(target=maintain)
    thread.start()
    a_committed = False
    while writing():
        store.compact_manifests()
        compactions += 1
        if len(runs) < 2 and a_committed:
            runs.append(_start(b, DAYS[1], DAYS[1], "--no-vod"))
        # read after the rewrite: the next rewrite follows a's commit
        a_committed = a_committed or bool(_events(a, "batch_write_complete"))
        if len(runs) < 2 and runs[0].poll() is not None and not a_committed:
            break  # run a ended without a commit: its output says why
        time.sleep(0.5)
    thread.join(timeout=600)
    for run in runs:
        output, _ = run.communicate(timeout=900)
        assert run.returncode == 0, output
    assert maintained and compactions
    for done in maintained:
        assert done.returncode == 0, done.stdout + done.stderr

    store = _gnss_store(stores)
    _check_store(store, {"canopy_01": 2, "reference_01_canopy_01": 2})
    history = list(store.repo.ancestry(branch="main"))
    # Every commit a run reported is on main.
    reported = {
        e["snapshot_id"] for run in (a, b) for e in _events(run, "batch_write_complete")
    }
    assert reported
    assert reported <= {snapshot.id[:12] for snapshot in history}
    # Maintenance ran between the runs' commits, not only before or after.
    order = [
        "compact" if s.message.startswith("Compact manifests") else "run"
        for s in reversed(history)
        if s.message.startswith("Compact manifests") or s.id[:12] in reported
    ]
    first_run, last_run = order.index("run"), len(order) - 1 - order[::-1].index("run")
    assert "compact" in order[first_run:last_run]
