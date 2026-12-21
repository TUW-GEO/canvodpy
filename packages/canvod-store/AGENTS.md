# canvod-store

Versioned Icechunk stores for observations and VOD: writing with dedup,
reading, history, maintenance. Built on icechunk 2 (see the `icechunk`
guide).

## Where things live

| Path (under `src/canvod/store/`) | What |
|---|---|
| `store.py` | `MyIcechunkStore`: sessions, group writes and appends, the metadata table, dedup checks, VOD writes, maintenance (`maintenance_due`, `compact_manifests`, expiry, GC), branches and tags |
| `manager.py` | `GnssResearchSite`: a site's observation and VOD stores |
| `viewer.py` | `IcechunkStoreViewer`: inspection and summaries |
| `comparison.py` | `compare_stores`, `StoreComparison`: compare two stores with `xarray.testing` within fixed, science-based tolerances; every attribute except `VOLATILE_ATTRIBUTES` must match (spec #318) |
| `claims.py` | Claims of distributed runs (ADR 0029): `Claims` (claim, heartbeat, release), `live_claims`, the claim branches `claims/<group>` |
| `maintenance_claim.py` | The maintenance claim of a store on S3 (ADR 0030): a lease on the claim branch `MAINTENANCE_BRANCH` (claims/canvod/maintenance), no heartbeats; `MyIcechunkStore.maintaining()` takes it |
| `derived.py` | `DerivedStoreUpdater`, `StoreCommit`: the contract of derived-store updater plugins (ADR 0028); canvodpy calls them, this package never does |
| `zarr_concurrency.py` | Zarr async concurrency cap (shared or network mounts) |

Background: `docs/packages/store/overview.md`,
`docs/packages/store/icechunk.md` (concurrency, settings),
`docs/packages/store/storage-strategies.md`.

## Invariants

- **Dedup before writing**, in three layers: file hash already in the
  metadata table; time range overlapping stored files; overlap among the
  files of the run. A rejected file is reported, never written silently. A file of
  another hash over stored epochs stops the run (`StoredOverlapError`)
  unless the strategy writes over stored data; runs check it again at the
  tip before each commit (#351).
- **Write strategies** (`processing.storage.gnss_store_strategy`):
  `skip`, `overwrite`, `unsafe_append`; VOD writes always skip. Their
  meaning is documented on the settings model in
  `packages/canvod-config/src/canvod/config/models/storage.py`; keep code
  and that description in step.
- **VOD writes** check `validate_vod_dataset` (canvod-readers) first.
- **Reserved top-level groups**: `canvod` (store metadata) and `grids`
  (`grids/<grid_name>`, #717) are no data groups. The site settings refuse
  a receiver or VOD analysis with one of these names
  (`RESERVED_STORE_GROUPS`, canvod-config). `store_grid` never replaces a
  grid that a data group's `cell_id_<grid_name>` refers to.
- **Release tags** (no `/`) belong to the release command
  (`create_release` in canvod-store-metadata, `canvodpy stac release`);
  this package never creates, moves or deletes one. Its own tags hold a
  `/` (`keep/{receiver}/{yyyydoy}`).
- **Preprocessing record**: a dataset carries its record in memory
  (`PREPROCESSING_ATTR`, canvod-config); every write drops it from the data
  (`prepare.prepare_write`, call it before every `to_icechunk`/`to_zarr`;
  pass `append_dim=` for an append, `None` otherwise: an append whose
  variables along it differ from the group's raises
  `GroupVariablesMismatchError`, one whose labels of another dimension, e.g.
  `sid`, differ from the group's raises `GroupCoordinatesMismatchError`)
  and the log-book row stores it in the `preprocessing` column (GNSS: the
  record; VOD: `{receiver: [records]}`). Never store it as a data attribute.
  A group refuses data whose settings differ from any record in its log book
  (`check_preprocessing_matches`, raises `PreprocessingMismatchError`, which
  is not a `ValueError` so runs stop on it). Runs call
  `check_settings_match` with `canvod.ops.planned_settings` before any
  processing; both checks share the comparison. A group-wide row (action
  `add_variables`, from `add_group_variables`) adds its steps to every
  earlier row (`preprocessing_records`).
- **Log-book rows are JSON or text only** (`_json_log_row`).
- **Concurrent runs** (ADR 0026): every commit goes through
  `commit_with_rebase` (canvod-store-metadata), which takes the commit
  lock on a local folder and rebases onto commits of other runs; on S3
  conditional writes take the lock's place. A network mount has one
  writing machine: icechunk on a file system cannot detect two commits at
  once and one is lost without an error. Inside one run, parallel writes
  go through fork/merge into one session and one commit. Claim commits
  (`claims.py`) are the one exception: empty commits on a claim branch,
  never rebased, since the conflict decides who holds the claim.
- **Claim branches** (`claims/<group>`, ADR 0029) are never deleted:
  `cleanup_stale_branches` and `delete_branch` leave them alone, and
  expiry refuses `delete_expired_branches` on a store that has them.
  Their prefix must never match a temporary-branch pattern.
- **Maintenance** (expiry, garbage collection) goes through
  `maintaining()`: the commit lock on a local store, the maintenance
  claim on S3, refused while runs hold claims (ADR 0030). No commit takes
  a session older than `MAX_SESSION_AGE` (1 day): open sessions with
  `canvod.store_metadata.status.writable_session`, which notes their age.
- **Log-book rows** get `machine_name` from the context
  (`canvod.utils.logging.set_machine_name`, "" outside a distributed
  run) and `canvodpy_version` from the installed canvodpy
  (`canvod.utils.tools.canvodpy_version`, read from the package metadata,
  so canvod-store still never imports canvodpy); threads that write rows
  run in a copy of the caller's context (`contextvars.copy_context().run`).
- **Forked day-block writes** (ADR 0016): a fork writes only the epoch
  chunks it owns. Of two forks that wrote one chunk, the one merged last
  replaces the chunk whole and the other's data are lost without an
  error. `day_blocks.write_file_region(chunks=...)` refuses a write
  outside them (`ChunkOwnershipError`); `span_chunks` gives a span's
  chunks. Forked writes check the hash and the time span again at the
  tip, right before the commit (#351): with `skip`, a file over epochs
  another file filled meanwhile stops the run (`StoredOverlapError`).
  A group keeps the epoch chunk
  it was created with (`stored_epoch_chunk`); the settings apply to new
  groups only.
- canvod-store does not import `canvodpy`.
- Grids and the analysis results on them are stored by `grid_storage.py`
  and `analysis_storage.py`; canvod-store depends on canvod-grids, never
  the other way round.

## Store layout

One Icechunk repository per store; one group per receiver (observation
store) or per analysis (VOD store), each with a log of the
ingested files (`{group}/metadata/table`). The store metadata is in
Icechunk's repository metadata, with a copy in the root attributes of
every snapshot; each data group keeps its own summary and time coverage
in its attributes, written by every commit that changes the group (ADR
0026, see canvod-store-metadata).

## Tests

```bash
just test-package canvod-store
```
