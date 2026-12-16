# canvodpy (umbrella package)

The CLI, `Site`/`Pipeline`, the orchestrator that runs one receiver-day
after another, the Airflow tasks and the single VOD implementation. Every
other package is a library this one composes.

## Where things live

| Path (under `src/canvodpy/`) | What |
|---|---|
| `cli/app.py` | The `canvodpy` console script: `run`, `vod`, `vod-reconcile`, `doctor`, `dashboard`, `config ...`, `store ...`, `stac ...`, `logs collect` |
| `cli/run.py` | `canvodpy run`: one site per run; needs `--start` or `--update-to-latest`, whose dates come from `PipelineOrchestrator.update_range` (`orchestrator/run_dates.py` holds the checks) |
| `api.py` | `Site`, `Pipeline` (`Site(site).pipeline()`); the deprecated flat functions |
| `orchestrator/discovery.py` | Which files of a receiver a day processes: naming recipe or canonical names, any folder layout; compressed files never (`is_compressed`). A run lists the folders of the days it processes (`days=`), the others come from the file index (ADR 0020); with every folder listed, results must equal a full scan |
| `orchestrator/pipeline.py` | `PipelineOrchestrator`: days, receivers, units of days; warns `files_not_processed` and `compressed_files_not_processed` |
| `orchestrator/distributed.py` | Distributed runs (ADR 0029): the work order `next_work` (what a machine claims next), the start checks (`open_claims`), the `Heartbeat` thread; `PipelineOrchestrator.store_distributed` runs the loop |
| `orchestrator/refusals.py` | `STORE_REFUSALS`: the store's refusals of a run's settings, which stop a run (#826) |
| `orchestrator/processor.py` | Runs the reading of a day's files in the worker pool, applies preprocessing, writes the GNSS store |
| `orchestrator/file_worker.py` | Reads one file in a worker and adds its geometry (`preprocess_with_hermite_aux`); used by the processor, the forked day writes (`orchestrator/forked_writes.py`) and the Airflow tasks |
| `orchestrator/data_check.py` | `canvodpy config validate`: same discovery as a run, but always lists every folder (no file index) |
| `vod_calculation.py` | `compute_vod`, the only code that runs a VOD calculator; called by `VodComputer` and the VOD phase |
| `vod_computer.py` | `VodComputer`, the only VOD implementation (`site.vod`, `canvodpy run`, `canvodpy vod`, `vod-reconcile`); `compute_days` runs the VOD phase (`orchestrator/vod_phase.py`), which `Pipeline.run` chains after each unit of the GNSS phase (`store_by_unit`, no read-back) |
| `workflows/tasks.py` | Airflow tasks; `check_day` and `process_day` run the code of `canvodpy run` |
| `run_history.py` | The run history (ADR 0018): one SQLite file per machine in the log folder; the only code that touches its tables; also holds the file index of discovery. Refuses a log folder on a network drive |
| `factories.py`, `__init__.py` | `ReaderFactory` and friends; built-in readers are registered in `_register_builtin_components`, then installed plugins in `register_plugins` (`docs/guides/plugins.md`) |

## Invariants

- **One code path.** CLI, `Site.pipeline()` and `process_day` share
  discovery, processing and VOD. A fix in one entry point that the others
  don't get is a bug. `fluent.py`, `functional.py`, `workflow.py`, the
  flat functions in `api.py`, the per-format Airflow tasks,
  `orchestrator/interpolator.py` and `orchestrator/matcher.py` are stubs
  that raise `RemovedError` (ADR 0027).
- **Discovery** picks a receiver's files by the canonical name, or through
  the receiver's naming recipe (`recipe:` setting, canvod-filemap). It
  never guesses with globs. Files it skips are reported, never dropped
  silently.
- **Reference geometry**: in broadcast mode the reference receiver takes
  θ/φ from its own canopy's file, matched by canonical start time.
- **Preprocessing** (`processing.preprocessing`) runs per receiver-day
  through `canvod.ops.preprocess_files` before the store write, only if
  set.
- **The CLI never stops a long run for one bad file**: it warns and goes
  on. Library code raises. A store refusal of the run's settings
  (`STORE_REFUSALS`) is no bad file: every later day would be refused
  too, so it stops the run in every entry point, after a distributed
  run released its claim. Its error types are never `ValueError`,
  `RuntimeError` or `OSError`, which count a day as failed; a handler
  that catches `Exception` around a write raises them again.
- **Plugins** (installed readers and VOD calculators) are registered when
  canvodpy is imported; a broken plugin raises `PluginError` then. A
  run uses them only when the settings or `--vod-calculator` name them;
  `reader_format: auto` never picks one.
- **Derived-store updaters** (ADR 0028) run after each unit's commit, in
  the main process: GNSS in `PipelineOrchestrator._update_derived_stores`,
  VOD in `VodComputer.compute_days`, both through
  `orchestrator/derived_updates.py`. A failing updater never stops the
  run; it is reported (`failed_updates`) and makes the exit code 3.
- **Distributed runs** (`--distributed`, `distributed=True`) go through
  `store_distributed`, which stores each claimed unit with the same
  `_process_multi_day_batches` as every run. The machine name reaches
  worker processes through their initializer
  (`_worker_init_with_run_id`), as the run id does.
  Before each unit commit, `_write_forked_unit` checks the held claim
  (`HeldClaim.check`); a lost claim (`ClaimLostError`, deliberately not a
  `RuntimeError`, which would count as a failed day) drops the unit, and
  any other way out of the unit releases the claim, unless the heartbeat
  found it lost.
- The CLI lives here only; canvod-utils has no CLI code.
- **Imports run one way** (#657): `api.py` → `vod_computer.py` →
  `orchestrator/vod_phase.py` → `vod_calculation.py`, and
  `orchestrator/processor.py` → `orchestrator/forked_writes.py` →
  `orchestrator/file_worker.py`. A lower module never imports a higher one,
  not even inside a function or for annotations only (`if TYPE_CHECKING:`;
  CodeQL counts those too); move the shared code down instead, or declare
  a protocol of the members used (`_VodSite` in `vod_computer.py`).
  `tests/test_import_cycles.py` checks this.

## Before changing public API

canvod-airflow calls `canvodpy.workflows.tasks`, canvod-filemap is called
from `orchestrator/discovery.py`, canvod-adapters imports the contracts.
Search canvodpy-extensions (`extensions:packages/canvod-airflow/src/canvod/airflow`)
before renaming anything here.

## Tests

```bash
just test-package canvodpy
```

The recipe runs the tests on every core, as CI does; don't run the whole
package with a bare `uv run pytest`.

`tests/test_package_boundaries.py` keeps lower packages from importing
`canvodpy`.
