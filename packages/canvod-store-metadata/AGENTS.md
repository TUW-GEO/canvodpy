# canvod-store-metadata

Store-level provenance of an Icechunk store: identity, creators, software,
environment, standards (DataCite, ACDD, STAC). Not the per-file log of
canvod-store (`{group}/metadata/table`).

## Where things live

| Path (under `src/canvod/store_metadata/`) | What |
|---|---|
| `schema.py` | The metadata models: `RepositoryMetadata` in Icechunk's repository metadata, `StoreMetadata` as read from one snapshot (repository metadata, snapshot summary and commit metadata); the old root attribute `canvod_metadata` only in snapshots from before ADR 0014 |
| `amend.py`, `migration.py` | `amend_metadata` (amendable fields, with a reason), `migrate_metadata` (stores from before ADR 0014), `migrate_content_settings` (stores from before ADR 0019), `move_to_group_summaries` (stores in the form before ADR 0026), `drop_clock` and `pin_sid_list` (the two changes of content settings a migration makes, recorded under `changes`); `canvodpy store migrate` runs every step a store needs |
| `content.py` | Content settings (ADR 0019): which settings count (`CONTENT_KEYS`, `VOD_CONTENT_KEYS`, `RECEIVER_KEYS`), their stored form (`stored_form`, with `gnss_content_hash` for a VOD store), the key-by-key comparison (`differences`, `check_content_settings`) and the GNSS-hash check (`check_gnss_hash`) |
| `identity.py` | Store id, UUID, naming authority and catalog link of a new store |
| `collectors.py` | `collect_metadata`: fills the model from settings, dataset and environment |
| `io.py` | Write a new store's metadata, read a snapshot's; `commit_with_rebase`, the one commit function |
| `snapshot.py` | What every commit writes: group summaries of the groups it changed, root copy, commit metadata, lockfile text in the reserved group `canvod`; the snapshot summary as read (`store_summary`); the store-form check (`check_store_format`) |
| `figures.py` | The group summary of one data group (`summarize_group`, ADR 0026), the attributes a commit writes into it (`group_attributes`), and the store-wide figures combined from group summaries (`store_updates`); `snapshot.store_summary` uses them when every data group keeps one, otherwise the summary in the root group (snapshots before v2.0.0) |
| `summary_state.py` | The group summaries kept per process, store, and branch, updated from the log-book rows each commit adds (ADR 0021); the state follows only committed rows, so a failed commit leaves it as it was (ADR 0026) |
| `status.py` | The read-only status of a store (#701, Icechunk's repository status): `set_read_only`, `clear_read_only` (both need a reason), `store_status`, `refuse_read_only` (runs and commands call it before they start), `writable_session` and `refusing_read_only` (for branch, tag and maintenance changes) turn Icechunk's refusal into `StoreReadOnlyError`, with the reason and the clearing command |
| `validate.py` | Checks against the schema and the standards |
| `catalog.py` | The STAC catalog of all stores under a data root (ADR 0015), on pystac: `write_catalog`, `build_catalog`, `store_item`. The STAC functions in `inventory.py` are the older per-store form, deprecated and removed in v2.0.0 (#243); `validate_all(store_path=)` warns about a catalog link without its item |
| `inventory.py`, `show.py`, `summary.py` | Several stores at once; reports |
| `testing.py` | Stores with the made-up site's metadata, for tests |

Background: `docs/packages/store-metadata/overview.md`. The `metadata-*`
recipes run these from the command line (`just metadata-show <store>`,
`just metadata-validate <store>`).

## Invariants

- The import is `canvod.store_metadata`, not `canvod.store.metadata`.
- Repository metadata is written once, when the store gets its metadata;
  every commit through `commit_with_rebase` then writes the group summary
  of each data group it changed (`changed_groups`) and the root copy, and
  checks the root copy (ADR 0014, ADR 0026). No commit writes a
  store-wide figure (time coverage, `date_modified`, totals) into the
  root group: they are computed when read. Attributes go through
  `write_attributes` (`snapshot.py`): sorted keys at every level, and no
  write when they are unchanged, since Icechunk compares them as written
  and two sessions that both change a group can't be rebased onto each
  other. So a commit of data leaves the root group alone, and a commit
  may change nothing (`allow_empty`). Only the day-block growth passes
  `keep_summary=True` (it writes no data, so no group summary); the
  commit then refuses any change but new epoch-axis blocks and new
  block-index entries in day-block groups.
- The store's form is `FORM_VERSION` (`schema.py`), kept as
  `metadata_version` in the repository metadata. `ensure_store_metadata`
  and `commit_with_rebase` refuse a store in another form and name
  `canvodpy store migrate`. A change to what a commit writes where needs
  a new `FORM_VERSION` and a migration step in `migration.py` that the
  command takes (`move_to_group_summaries` moves 2.0.0 to 3.0.0; its
  commit is the only one that changes `metadata_version` in the root
  copy: it passes `form_before`, and `check_root_copy` accepts the old
  form only then, so a root copy put back to an older form is refused
  after the move; canvodpy 1.x can't commit to a moved store at all). Tests make a store in the old
  form with `testing.write_form_2`. The root attributes the form 3.0.0
  added (`ROOT_COPY_KEYS_SINCE_3`, #536) may be missing only before that
  commit; a new root attribute in a later form needs its own such list.
- The ACDD recommended attributes no store holds are `ACDD_LEFT_OUT`
  (`validate.py`), each with its reason; `validate_acdd` never lists
  them. Every other recommendation must be one a setting or the data can
  fill.
- A GNSS store's content settings (ADR 0019) are a fixed field of its
  repository metadata, written when the store is created; only a receiver
  added by amendment adds its own entry. `ensure_store_metadata` (when a
  run starts) and `commit_with_rebase` (at the tip, for commits of data)
  refuse a run whose settings differ; `ensure_store_metadata` also refuses
  a GNSS store without them. A VOD store keeps its own content settings
  (`VOD_CONTENT_KEYS` plus `gnss_content_hash`, the content-settings hash
  of the GNSS store it was computed from); the calculator and its
  parameters are recorded per VOD group in the group's attributes (ADR
  0019 D2, see `packages/canvod-store/src/canvod/store/store.py`). A new
  content setting goes into `CONTENT_KEYS` or `VOD_CONTENT_KEYS` and the
  table in `docs/guides/configuration.md`; it then needs a new
  `CONTENT_SETTINGS_FORMAT` and a migration for stores that lack it,
  unless stores without it are compared with an implied value
  (`IMPLIED_VALUES` in `content.py`, like `RENAMED_VALUES`), which keeps
  the format. `processing.aux_data.sp3_interpolation` is such a setting:
  a store without it counts as `hermite`.
- A writable session on a store is opened through `status.writable_session`
  (canvod-store: `MyIcechunkStore._writable`), never `repo.writable_session`
  directly, so a read-only store is refused with its reason and the
  command that clears it. `ensure_store_metadata` refuses a read-only
  store before a run reads any file.
- Every repository is opened or created by `location.open_repository`,
  which passes Icechunk's `Attribution`: client `canvodpy/<version>`
  and the workload of the process (`set_workload`, one of `WORKLOADS`;
  set by the entry points and passed to worker processes). Never a
  `principal`: canVODpy adds no user or machine name (Icechunk itself
  adds the array path and the chunk to each request; #701).
- `commit_with_rebase` refuses a store without repository metadata. Tests
  that write to a store directly give it made-up metadata first with
  `canvod.store_metadata.testing.give_test_metadata`.
- Rules from the standards (the license is SPDX or `other` with
  `license_uri`, vendored list in `standards/`; ORCID, ROR, DOI,
  coordinates, durations, URLs, the creator and publisher types, the
  store types; the list is in the store-metadata docs) live in the
  pydantic models, as annotated types in `schema.py` (the license rule,
  which reads two fields, as a model validator of `Publisher`), not in their
  users. `ACDD_TYPES` (`schema.py`) and `STORE_TYPES` (`identity.py`)
  are the one list of their values. New metadata breaking one fails. Metadata
  read from a store goes through `validate_existing` in `schema.py`: the
  value is kept with a `MetadataRuleWarning`, and `amend_metadata` is
  strict only on the fields it changes; a migration is strict on all of
  them except `COMPUTED_FIELDS`, which its commit computes again. A new read path of stored metadata uses `validate_existing`,
  never a plain `model_validate`. `context=READ_CONTEXT` directly only
  where the metadata was read, and warned about, already (amendment
  replay) or where the breaks are reported otherwise (`validate_all`,
  under `rules`).
  Tests make such stores with `testing.write_unchecked`.
- The catalog reads every store before it writes: if one can't be
  described, one `ValueError` lists them all and nothing is written.
- A store created by canVODpy has no validation failures:
  `validate_all(meta, recommended=False)` is empty. CF 1.11 and ACDD 1.3
  are checked on a netCDF export by IOOS compliance-checker in
  `canvodpy/tests/test_store_compliance.py`; its known exceptions are listed
  there.

## Tests

```bash
just test-package canvod-store-metadata
```

`tests/test_s3_store.py` tests stores on S3 against a real S3 service and
is skipped unless `CANVOD_TEST_S3_URL` (an S3 URL in an existing
bucket) and the `AWS_*` variables are set; its docstring lists them. CI
runs it in `.github/workflows/test_s3.yml` against RustFS, the S3
emulator Icechunk's own CI uses, at the tag of Icechunk's compose file
for the version in `uv.lock` (icechunk v2.4.1: RustFS 1.0.5).
When `uv.lock` moves to a new Icechunk, update the tag and its digest
there. MinIO is not used: its community edition is no longer maintained.
Any emulator must support conditional writes, or the conflict tests
mean nothing.
