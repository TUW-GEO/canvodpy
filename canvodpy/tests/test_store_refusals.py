"""A store refusal stops the run (#826).

When the store refuses a write because the run's settings don't fit it,
every later day would be refused the same way: the run stops with the
store's message instead of counting the day as failed and going on.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future
from pathlib import Path
from typing import Any

import pytest
from canvodpy.orchestrator.pipeline import _ForkJob
from test_concurrent_units import _CANOPY, _Unit, seeded  # noqa: F401 (fixture)
from test_cross_group_batch_write import store  # noqa: F401 (fixture)
from test_forked_day_writes import (  # noqa: F401 (fixture)
    _DATE_KEY,
    _FILES_PER_DAY,
    _descriptors,
    _name,
    _orchestrator,
    _Processor,
    _run_task,
    files,
)

from canvod.config import CanvodConfig, load_config
from canvod.store.prepare import GroupVariablesMismatchError
from canvod.store_metadata import ContentSettingsError
from canvod.store_metadata.content import new_content_settings
from canvod.store_metadata.testing import write_unchecked
from canvod.utils import testing

pytestmark = [
    pytest.mark.filterwarnings("ignore:The store at .* records the id"),
    pytest.mark.slow,
]


def store_records_other_content_settings(
    location: Path | str, config: CanvodConfig
) -> None:
    """The store's content settings, as another machine's run created them.

    Two machines start on a site without a GNSS store: neither has content
    settings to check at the start, and the first commit gives the store
    the other machine's (``compression_level`` differs from ``config``'s).
    """
    other = config.model_copy(deep=True)
    other.processing.icechunk.compression_level += 1
    write_unchecked(
        location,
        {"content_settings": new_content_settings(other, testing.SITE_KEY)},
    )


def _future(work: Callable[[], Any]) -> Future:
    """The future of ``work``, as a worker thread or pool gives it."""
    future: Future = Future()
    try:
        future.set_result(work())
    except BaseException as exc:
        future.set_exception(exc)
    return future


def test_content_settings_refused_at_the_tip_stop_the_run(
    site_settings,
    seeded,  # noqa: F811
) -> None:
    unit = _Unit(seeded, _CANOPY, _DATE_KEY)
    unit.proc._config = load_config()
    store_records_other_content_settings(seeded.store_path, unit.proc._config)

    # The unit's commit, as the writer thread runs it.
    write = _future(unit.commit)

    with pytest.raises(ContentSettingsError, match="compression_level"):
        _orchestrator(seeded)._unit_outcome(write)


def test_a_refusal_in_a_fork_job_stops_the_run(
    seeded,  # noqa: F811
    files,  # noqa: F811
) -> None:
    # A setting changed since the group was written: the files now carry
    # one more variable, and every later file would be refused the same way.
    for index in range(_FILES_PER_DAY):
        name = _name(index)
        files[name] = files[name].assign(S2W=files[name]["S1C"])
    proc = _Processor.for_day(seeded)
    planned = proc.plan_forked_day(_descriptors(range(_FILES_PER_DAY)))
    assert planned is not None
    task, fork = planned.tasks[0]
    job = _ForkJob(task, fork)

    with pytest.raises(GroupVariablesMismatchError):
        _orchestrator(seeded)._fork_result(
            _DATE_KEY, job, _future(lambda: _run_task(job)), 1
        )
