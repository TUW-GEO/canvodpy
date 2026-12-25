---
title: Upgrading to v2.0.0
description: What to do before your first run with canVODpy v2.0.0 - move your stores, update your settings file, and replace removed and deprecated code.
---

# Upgrading to v2.0.0

This page is for everyone who used canVODpy 0.x or 1.x. Do the
[four steps](#before-your-first-run) before your first run with v2.0.0;
the rest of the page lists what changed, what was
[removed in v2.0.0](#removed-in-v200), what is deprecated and what is new.

!!! warning "Stores written with 0.x must be migrated"

    A v1.0.0 run refuses a store written by canVODpy 0.x and names the
    command that migrates it. A nightly run stops there until you migrate.
    Migrating takes one command per site and keeps every earlier snapshot
    readable.

!!! warning "Stores written with 1.x must be moved too"

    Since v2.0.0 each data group of a store keeps the summary of its own
    data, so that runs on several machines can commit to one store
    ([ADR 0026](../adr/0026-concurrent-runs.md)). A v2.0.0 run refuses a
    store written by canVODpy 1.x and names the same command,
    `canvodpy store migrate SITE`. For a 1.x store it takes one or two
    steps, one commit each, and leaves the data as they are. Stores on S3
    are moved the same way.

    Upgrade every machine that writes to a store before you move it.
    canVODpy 1.x can't commit to a moved store: its commit stops with
    `KeyError: 'temporal'` and leaves the store unchanged.

!!! warning "Stores with `sids.mode: all` keep the signals they hold"

    `sids.mode: all`, the default, keeps every signal of the global list,
    and v2.0.0 adds signals to it: 5013 SIDs instead of 4429
    ([Supported signals](../packages/readers/signals.md)). A store keeps
    the SID labels of a group once for all its data, so a run with the
    longer list would be refused at its first write. `canvodpy store
    migrate SITE` therefore records the SIDs such a store holds as
    `sids.mode: custom` (step 4 below). After it, copy the `sids` section
    of the store's settings into your settings file:

    ```bash
    canvodpy config init --from-store <store>
    ```

    Until you do, a run stops and names this command. The new signals stay
    out of the store, and a run says which of them a file held
    (`DroppedSignalsWarning`). To keep them, write to a new store and
    build it again from the raw files. That also brings back what v1.x
    dropped without saying so: the satellites R25 to R30, and BeiDou B2I
    from SBF files. Stores with `sids.mode: preset` or `custom` aren't
    affected.

---

## Before your first run

### 1. Check the settings file

```bash
canvodpy config validate
```

It names every setting that is missing or no longer allowed, with its
dotted key. A settings file from 0.x typically needs:

| Setting | Why |
|---|---|
| `processing.logging.log_dir` | Required for a run: the folder of the log files. |
| `processing.metadata.publisher`, `processing.metadata.license`, `processing.metadata.naming_authority` | Required to create a store; the metadata standards (DataCite, STAC) ask for them. |
| `sites.<site>.store_description` | Required to create a store: one sentence about the site's data. |
| `processing.metadata.initials` | Required to migrate or amend a store: who changed its metadata. |
| `processing.storage.gnss_store_name`, `processing.storage.vod_store_name` | A store's folder is named by its kind (`gnss`, `vod`), optionally with a suffix (`vod-recompute`); other names are refused. Remove `gnss_store_name: rinex`: the GNSS store's folder is now `gnss`, and the migration moves it. Remove any other old name too, such as `vod_store_name: Site_VOD_store`, and move that store with `canvodpy store migrate SITE --rename Site_VOD_store=vod`; the settings check names the command. |
| `processing.preprocessing.temporal_aggregation.integer_method` | Required when temporal aggregation is set: `first`, `last` or `middle`. |

!!! warning "Preprocessing in your settings is now applied"

    In 0.x, `canvodpy run` didn't apply `processing.preprocessing`, and the
    settings template set `temporal_aggregation` and `grid_assignment` to
    `enabled: true`. Since v1.0.0 a run applies every preprocessing
    section that is set. A store you migrate records the preprocessing its
    data show, none for a store written by `canvodpy run` in 0.x, and runs
    with other preprocessing are refused. So if you copied the template,
    delete the `preprocessing` section. See
    [Preprocessing](../packages/ops/overview.md).

Settings removed in v2.0.0 make the settings file fail to load, with a
message that says what to do; they are listed
[below](#settings-removed-in-v200).

### 2. Back up your stores

The migration commits to the stores; earlier snapshots stay readable, but
keep a copy until you've checked the result. A store is a folder: copy it
(`cp -a`, `rsync -a`).

### 3. Migrate each site's stores

One command per site:

```bash
canvodpy store migrate SITE
```

It shows what it will do, asks once (`--yes` skips the question), and
then takes the steps the stores need, skipping each one that is done
already. `--dry-run` shows the steps and changes nothing. A store written
by canVODpy 1.x takes only the move to group summaries (step 2), the
paths in its log books (step 5) and, with `sids.mode: all`, the SID list
(step 4). A store written by canVODpy 0.x takes all of them:

1. **The folders.** A store's folder is named by its kind, `gnss` or
   `vod`, optionally with a suffix (`vod-recompute`,
   [Store folders](../packages/store/overview.md#store-folders)). The
   GNSS store's old folder `rinex` moves to `gnss`. Any other folder whose
   name isn't its kind needs its new name: `--rename vod_2024=vod-2024`.
   The store id is taken from the new name. A site that has both `rinex`
   and `gnss` is refused: decide which store to keep. The next steps
   migrate the stores your settings name (`gnss_store_name`,
   `vod_store_name`). Another store, such as `vod-2024`, is only moved,
   and the command says so: to migrate it, set
   `vod_store_name: vod-2024` and run the command again.
2. **The GNSS store, then the VOD store**, each with the steps
   described below: group summaries, repository metadata, day blocks.
3. **The clock.** A GNSS store written with CLK files holds a `clock`
   variable. v1.0.0 reads no CLK files by default, and VOD doesn't use
   the clock: the variable is removed and the store records
   `fetch_clock: false`. The VOD store records the GNSS store's new
   content-settings hash, so VOD runs go on.
4. **The SID list.** A GNSS store with `sids.mode: all` records the SIDs
   its groups hold as `sids.mode: custom` (see the warning at the top of
   this page). The data stay as they are; the VOD store records the GNSS
   store's new content-settings hash.
5. **The paths in the log books.** Stores written before v2.0.0 hold the
   absolute path of each file in the GNSS log book (`fname`, `rel_path`,
   `physical_path`), and the path of the GNSS store in the VOD log book
   (`source_gnss_stores`): a store you share carries the user name and
   folders of the computer that wrote it. The GNSS rows get each file's
   path below the site's data root (`gnss_site_data_root`); a path not
   under it, written on another computer, keeps the file name only. The
   VOD rows name the GNSS store by its id and UUID, if its
   content-settings hash is the one the VOD store records; otherwise the
   command says why and leaves them as they are. Nothing in canVODpy reads
   these columns to decide anything, so runs go on as before.

If a step stops, fix the cause and run the command again. The steps of
each store:

- **Group summaries** (stores of canVODpy 1.x): each data group gets
  the summary of its data, and the root group keeps only the copy of
  the repository metadata. The figures the store shows, such as its time
  coverage and epoch counts, stay the same.
- **Repository metadata** (stores of canVODpy 0.x) moves the store to repository metadata: its
  description, a store id and UUID, the time scale of its epochs, and
  its *content settings*, the settings that shape its data and that
  every later run must match
  ([Content settings](configuration.md#content-settings-fixed-for-each-store)).
  Metadata the store lacks, such as the publisher and license, comes from
  the settings file, marked `(from the settings)`. A store that is
  already migrated is left as it is.
- **Day blocks** (stores of canVODpy 0.x) writes the groups again as day blocks, the layout
  v1.0.0 runs write ([Moving a store to day blocks](../packages/store/overview.md#moving-a-store-to-day-blocks)).
  An epoch stored twice keeps the entry written last.

Each step is a single commit. The commits of step 5 name who ran it, from
`processing.metadata.initials` in the settings.

**Older snapshots keep the absolute paths.** The migration doesn't expire
them. Before you publish a migrated store, remove them: seven or more
days after the migration, `canvodpy store maintain SITE --store gnss
--expire-days 7 --execute` expires the snapshots older than seven days
and collects garbage (the same with `--store vod`). Or rebuild the store
from the raw files.

The commands `canvodpy store
migrate-metadata` and `migrate-layout`, which ran single steps of one
store, are deprecated since v2.0.0: use `canvodpy store migrate SITE`.
The details are in
[Move an older store to the current form](../packages/store-metadata/overview.md#move-an-older-store-to-the-current-form).

**Settings the store doesn't record.** The migration takes the
content settings from the settings recorded in the store's first commit.
A value that commit doesn't record isn't guessed: the command stops,
lists it, and you give it with `--gnss-set` (or `--vod-set` for the VOD
store), as your settings file had it when the store was written. For a
GNSS store from canVODpy 0.4.0 these are typically:

```bash
canvodpy store migrate SITE \
  --gnss-set processing.params.store_sbf_metadata=true \
  --gnss-set processing.params.rinex_v3_parser=validated \
  --gnss-set "sites.SITE.receivers.reference_01.paired_canopies=[canopy_01]"
```

Some settings are read from the data instead, because canVODpy 0.x
recorded settings its runs didn't follow: the preprocessing (none, unless
the data show a step) and whether the stores hold `r`, `delta_snr` and
`radial_diff`. canVODpy 0.x always wrote `delta_snr` to the VOD store, so
a migrated store records `store_delta_snr: true`: set it in your settings
file too.

**Stores from SBF or NMEA files.** canVODpy 0.x stored their epochs in
UTC, 18 s behind the GPS time v1.0.0 uses for every epoch. The
migration refuses these stores before it writes anything, and so does
the VOD store computed from them: rebuild them from the raw files with
`canvodpy run`. Stores from RINEX files hold GPS time and migrate as
they are.

**Receivers with a naming recipe.** A GNSS store records each
receiver's naming recipe and the sha256 of the recipe file, and every
run compares them with the settings. Stores of canVODpy 0.x record the
recipe, if the receiver had one, without its sha256; a receiver that
used the `naming` block and now has a recipe records none. The
migration doesn't add them: it can't tell whether today's recipe file
is the one the store was built with. For each receiver with a naming
recipe, check that its recipe file is the one the store was built with,
then record it:

```bash
canvodpy store amend SITE --store gnss --update-recipe RECEIVER \
    --reason "recipe of the stored days, recorded after the migration"
```

Without this, the first run stops and prints the command. Sites whose
files have canonical canVOD names have no recipes and skip this.

### 4. Check the result

```bash
canvodpy store info SITE            # content settings: set, with their hash
canvodpy run --site SITE --start 2025001 --end 2025001
```

A run compares your settings with the store's content settings before it
reads a file, and stops if they differ, listing each setting with both
values. Change your settings to the store's values, or write a settings
file from the store with `canvodpy config init --from-store <store>`.
A dry run (`--dry-run`) lists the files a run would process, but doesn't
compare the settings.

---

## What changed

| Before (0.x) | Since v1.0.0 | What to do |
|---|---|---|
| Runs append each file to the store. | Runs write day blocks: every receiver-day has its slots, and a day processed again replaces its slots ([ADR 0016](../adr/0016-day-blocks-and-forked-writes.md)). | Migrate the stores (step 3). |
| A store had no fixed settings. | A store records its content settings when it is created; a run with other settings is refused ([ADR 0019](../adr/0019-content-settings-and-several-writers.md)). | To process with other settings, write a new store (`gnss_store_name: gnss-<suffix>`). |
| Opening a store created it. | Only a run creates a store; `open_gnss_store()` and `open_vod_store()` only open. | Create stores with `canvodpy run`. |
| A store's site came from its folder name. | It comes from the store's metadata. | Nothing; migrated stores have it. |
| The GNSS store's folder was `rinex`, and store folders could have any name. | A store's folder is named by its kind: `gnss`, `vod`, or the kind with a suffix ([Store folders](../packages/store/overview.md#store-folders)); the store id ends in it. | Migrate the stores (step 3); the migration moves `rinex` to `gnss`. |
| `canvodpy run` without dates resumed from the last stored day. | A run without dates stops. `--update-to-latest` processes the days from the earliest last stored day of the receivers with new files up to the latest day with files ([Which days a run processes](api-levels.md#which-days-a-run-processes)). | Add `--update-to-latest` to scheduled runs. |
| `processing.preprocessing` had no effect. | A run applies each section that is set. | See the warning in step 1. |
| Files were found in day folders with fixed names. | Each file's day comes from its name, in any folder layout. | Nothing; files with other names need a naming recipe ([File names](../packages/naming/overview.md)). |
| `max_memory_gb` was a memory limit a run checked while it worked. | It is the run's memory budget, applied before the work starts: it sizes the workers and the units of days a run commits at once ([Parallel processing](parallel-processing.md)). | Check its value. |
| A run computed the VOD of each day in the main process, from the day read back from the GNSS store, and committed the VOD store every day. | A run stores a unit of days, then computes their VOD in the worker processes from the GNSS store and commits the VOD store once per unit ([ADR 0021](../adr/0021-runs-work-in-units-of-days.md)). Nothing is read back for VOD. In Python, `pipeline.run()` does what `canvodpy run` does. The Airflow task `process_day` returns the groups that stored the day, no longer their number of epochs. | Use `pipeline.run()` instead of `process_range()` with `site.vod.compute_day_all()` to process and compute VOD. |
| A run processed `days_per_batch` days at a time and committed every day. | A run works in units of days and commits each unit once; it sizes the units from the memory budget, at most 31 days ([ADR 0021](../adr/0021-runs-work-in-units-of-days.md)). A day that fails still fails alone. | Remove `days_per_batch` (deprecated). |
| A store recorded the name of each receiver's naming recipe. | A GNSS store records each receiver's naming recipe and the sha256 of its file; a run stops if the settings give another recipe, or the recipe file changed ([File names](../packages/naming/overview.md)). | Record the recipes after migrating (step 3). After changing a recipe on purpose, `canvodpy store amend SITE --store gnss --update-recipe RECEIVER --reason "..."`. |
| `canvodpy[filemap]` installed canvod-filemap. | The extra is gone. | Install canvod-filemap from its tag ([Optional extensions](extensions.md)), or `uv sync --group filemap` in the repository. |
| canvod-grids installed canvod-store and canvod-store-metadata. | It doesn't. | Code that imports `canvod.store` declares canvod-store itself. |

---

## Removed in v2.0.0

Removed functions and classes can still be imported; calling them raises
`RemovedError`. Importing a removed module or passing a removed argument
raises it too. The message names the replacement ([ADR 0027](../adr/0027-removed-code-leaves-a-stub.md)).

| Removed | Use instead |
|---|---|
| `GLONASS.get_channel_used_by_SV()`, `GLONASS.glonass_slots_channels`, argument `glonass_channel_pth` of `GLONASS` | `canvod.readers.gnss_specs.glonass_fdma.glonass_channel(sv, on_date)`: the static channel table had no dates, and a slot's channel changes when another satellite takes the slot |
| `canvodpy.process_date()` | `Site(<site>).pipeline().process_date(<date>)` |
| `canvodpy.calculate_vod()`, `Pipeline.calculate_vod()` | `canvodpy run`, or `Site(<site>).vod.compute_bulk(<analysis>, start=..., end=...)` |
| `canvodpy.preview_processing()` | `Site(<site>).pipeline(dry_run=True).preview()` |
| `FluentWorkflow`, `VODWorkflow`, the function `canvodpy.workflow()`; the modules `canvodpy.fluent` and `canvodpy.workflow` | `Site(<site>).pipeline()` and `Site(<site>).vod` |
| `canvodpy.functional` (all functions, also under `canvodpy.`) | `canvodpy run`; for grids `canvod.grids.create_hemigrid()` and `add_cell_ids_to_ds_fast()` |
| `AugmentationFactory` | a `canvod.ops.Op` in a `canvod.ops.Pipeline` |
| Airflow tasks `check_rinex`, `check_sbf` | `check_day` |
| Airflow tasks `process_rinex`, `process_sbf`, `fetch_aux_data`, `cleanup` | `process_day` |
| Airflow task `canvodpy.workflows.tasks.check_sp3_availability` | `canvod.airflow.sensors.check_sp3_availability` (canvod-airflow) |
| `canvodpy run --days-per-batch` | nothing; the run sizes its units of days from `max_memory_gb` |
| `canvodpy.logging.get_logger`, `get_file_logger`, the module `canvodpy.logging.context` | `structlog.get_logger(__name__)`, `.bind(file=...)`, `structlog.contextvars.bound_contextvars` |
| the modules `canvodpy.logging.run_context` and `canvodpy.logging.stage_timer` | `canvod.utils.logging.run_context` and `canvod.utils.logging.stage_timer` |
| argument `logfile` of `configure_logging()` | `log_dir` |
| Writing VOD with `VodComputer.compute_day()` or `compute_day_all()` (`write=True`, the default, now raises), `VodComputer.write_day()` | `pipeline.run()` or `Site(<site>).vod.compute_days(<days>)`; pass `write=False` to compute without writing |
| Arguments `cpu_affinity`, `nice_priority` and `days_per_batch` of `Site.pipeline()`, `Pipeline` and `PipelineOrchestrator` | `processing.params.cpu_affinity` and `nice_priority` in the settings; the run sizes its units of days from `max_memory_gb` |
| `PipelineOrchestrator` and `RinexDataProcessor` without `config=` | `config=canvod.config.load_config()` |
| `history_entry()` | the history is the commit log (`show_metadata`) |
| `canvodpy.orchestrator.matcher.DatasetMatcher`, `canvodpy.orchestrator.interpolator.*` | `canvod.auxiliary.matching.DatasetMatcher`, `canvod.auxiliary.interpolation.*` |
| `worker_task()`, `worker_task_append_only()` | `preprocess_with_hermite_aux()` |
| `DistributedRinexDataProcessor`, `SingleReceiverProcessor`, `parsed_rinex_data_gen_2_receivers()` | `Site(<site>).pipeline()` |
| `VodComputer.check_preprocessing` | `check_gnss_hash` |
| `SiteNamingConfig`, `ReceiverNamingConfig`, `DirectoryLayout`, `FilenameMapper`, `VirtualFile`, `SourcePattern`, `match_pattern`, `BUILTIN_PATTERNS`; the modules `canvod.preflight.config_models`, `mapping` and `patterns` | a naming recipe (`recipe` on the receiver, canvod-filemap) |
| `DataDirectoryValidator`, `ValidationReport`, the module `canvod.preflight.validator`, the command `canvod-preflight` | `canvodpy config validate` |
| `StorageConfig.get_rinex_store_path()` | `get_gnss_store_path()` |
| `SiteConfig.resolve_scs_from()` | `resolve_paired_canopies()` |
| `ProcessingConfig.processing`, `ProcessingConfig.compression` | `params`, `netcdf_compression` |
| `LoggingConfig.get_log_file()` | `get_log_dir()` |
| `Pipeline.days_per_batch` | nothing; the run sizes its units of days from `max_memory_gb` |
| `DataDirMatcher`, `PairDataDirMatcher` | `canvodpy run` finds the files; `canvodpy config validate` checks them |
| `MyIcechunkStore.write_initial_group()`, `append_to_group()`, `write_or_append_group()`, `overwrite_file_in_group()`, `GnssResearchSite.ingest_receiver_data()` | `canvodpy run` or `Site(<site>).pipeline()`, which write files into day blocks ([ADR 0016](../adr/0016-day-blocks-and-forked-writes.md)) |
| `MyIcechunkStore.write_or_append_vod_group()` | `write_or_append_vod_groups_batch()` with the day's `cadences` |
| `MyIcechunkStore.read_group_deduplicated()` | `read_group()`: day blocks hold every epoch once |
| `create_gnss_store()`, `create_vod_store()` | `open_gnss_store()`, `open_vod_store()` |
| `canvod.grids.store_grid()`, `load_grid()`, `canvod.grids.analysis.AnalysisStorage` | `canvod.store.store_grid()`, `load_grid()`, `AnalysisStorage` |
| `add_cell_ids_to_vod()`, `add_cell_ids_to_vod_fast()`, argument `data_var` of `add_cell_ids_to_ds_fast()` | `add_cell_ids_to_ds_fast(ds, grid, grid_name)` |
| `store_dataset_with_cell_ids()` | `canvod.ops.assign_grid_cells_in_store()` |
| `GnssResearchSite.calculate_vod()`, `store_vod()`, `store_vod_analysis()`, `store_vod_analyses_batch()` | `Site(<site>).vod.compute_days(<days>)` (writes), `Site(<site>).vod.compute_bulk(<analysis>, write=False)` (computes only) |
| `VODCalculator.from_icechunkstore()`; argument `align` of `from_datasets()` | `Site(<site>).vod.compute_bulk(<analysis>, write=False)`; leave out `align` |
| `IcechunkDataReader`, `canvod.store.reader.preprocess_rnx()` | `canvodpy run` or `Site(<site>).pipeline().process_date(<date>)` |
| `VodDataValidator` | `canvod.readers.validate_vod_dataset` |
| `scan_stores_as_stac`, `to_stac_collection`, `to_stac_collection_json`, `write_stac_collection`, `write_stac_catalog` | `canvod.store_metadata.build_catalog`, `store_item`, `write_catalog` (or `canvodpy run --write-catalog`) |
| `apply_updates()`, `update_metadata()` | `amend_metadata()` (`canvodpy store amend`); every commit writes the group summaries of the groups it changes |
| `StoreMetadata.from_root_attrs()` | `read_metadata()` |
| `summaries.history` of the store metadata | the commit log (`show_metadata`); the history stored in snapshots from before v1.0.0 is no longer shown |
| Receiver names without their types in `summarize_root()` and the other summary functions | a mapping of receiver name to type (`canopy` or `reference`) |
| `canvod.readers.gnss_specs.utils.file_hash`, `isfloat` | `canvod.utils.tools.file_hash`, `isfloat` |
| `ProductSpec.sampling_rate`, `ProductSpec.duration`, the product fields `sampling_rate`, `duration` and `available_formats`, `AuxFile.generate_filename_based_on_type()` | `ProductSpec.sp3_samplings` and `clk_samplings` (every product file covers one day), `AuxFile.candidate_filenames()` |
| Arguments `use_velocities` and `fallback_method` of `Sp3Config` | `Sp3Config(method=...)`, which picks `lagrange` or `hermite`; the arguments had no effect |
| `AugmentationContext`, `AugmentationStep` | a `canvod.ops.Op` in a `canvod.ops.Pipeline` |
| `SphericalCoordinateAugmentation`, `AuxDataAugmenter`, the `example_*` functions of `canvod.auxiliary.augmentation` | `canvod.auxiliary.position.add_spherical_coords_to_dataset` |
| `ClockCorrectionAugmentation` | nothing: it left the data unchanged |
| `Rnxv3Obs.parse_observation_slice` | `Rnxv3Obs.iter_epochs()`, `to_ds()` |
| `canvod.readers.rinex.v2_11._register_factory()` | nothing: it never registered anything |
| `canvod.readers.gnss_specs.metadata.DATAVARS_TO_BE_FILLED` | nothing: no code used it, and its units and fill value (degrees, -9999) differ from the stores (radians, NaN) |
| argument `branch` of `MyIcechunkStore.expire_old_snapshots()` | nothing: Icechunk expires across every branch and tag; the argument had no effect |

### Settings removed in v2.0.0

A settings file that still has one of these fails to load, in every run
and in `canvodpy config validate`, with a message that names the
replacement. Nothing rewrites the file: remove or rename the setting.

| Removed setting | Use instead |
|---|---|
| `sites.<site>.naming`, `sites.<site>.receivers.<name>.naming` | `recipe` on each receiver with non-canonical file names |
| `sites.<site>.receivers.<name>.scs_from` | `paired_canopies` |
| `processing.metadata.store_description` | `sites.<site>.store_description` |
| `processing.storage.vod_store_strategy` | nothing (it had no effect); to compute VOD again, set `vod_store_name` to another name, such as `vod-recompute` |
| `processing.logging.log_file_name` | nothing (it had no effect); log files have fixed names under `log_dir` |
| `processing.icechunk.zarr_async_concurrency` | nothing (it had no effect); `processing.aux_data.zarr_async_concurrency` limits Zarr in the orbit and clock cache |
| `processing.params.ephemeris_source: final`, `canvodpy run --ephemeris-source final` | `precise`, the same source under its new name ([ADR 0023](../adr/0023-broadcast-ephemeris-through-the-precise-path.md)). A store created with `final` accepts runs with `precise` |
| `processing.params.days_per_batch` | nothing; the run sizes its units of days from `max_memory_gb` |

---

## Deprecated

Deprecated code still works and is removed with the next major version
after the release that deprecated it ([ADR 0005](../adr/0005-deprecate-until-next-major.md)).
The rest of the documentation leaves it out.

### Python API

| Deprecated | Use instead |
|---|---|
| `canvod.utils.tools.get_version_from_pyproject()`, `canvod.readers.gnss_specs.utils.get_version_from_pyproject()` (since v2.0.0): they give the version of canvod-utils or canvod-readers, not of canvodpy | `canvod.utils.tools.canvodpy_version()` |

### Command line

| Deprecated | Use instead |
|---|---|
| `canvodpy store migrate-metadata`, `canvodpy store migrate-layout` (since v2.0.0): each takes one step of the migration only | `canvodpy store migrate SITE`, which takes every step a store needs |

---

## New in v2.0.0

- **Concurrent runs**: several runs may write one store at the same
  time, on S3 from any computer and on a local folder from this one. A
  store on a network mount is still written from one computer only
  ([How a run writes](../packages/store/overview.md#how-a-run-writes),
  [ADR 0026](../adr/0026-concurrent-runs.md)). Each data group keeps the
  summary of its own data; move 1.x stores with `canvodpy store migrate
  SITE` (see the warning at the top of this page).
- **A gridded store holds its grid**: a run with grid assignment writes
  the grid into the GNSS store and the VOD store, at
  `grids/<grid_name>` next to the `cell_id_<grid_name>` it assigned, and
  `canvod.store.load_grid` reads it back whole, for every grid type
  ([Grids and analysis results](../packages/store/overview.md#grids-and-analysis-results)).
  A gridded store written before gets its grid with the next gridded run,
  or with `canvod.store.add_grid`. Nothing changes for stores without grid
  assignment.
- **`grids` and `canvod` are reserved names**: the stores keep their own
  groups under them, so the site settings refuse a receiver or VOD
  analysis named `grids` or `canvod`. Rename it in your settings.
- **New signals**: the satellites R25 to R30, QZSS L1C/B, the RINEX 4.02
  codes of GPS and BeiDou, and NavIC L1; SBF files keep BeiDou B2I
  ([Supported signals](../packages/readers/signals.md)). Stores with
  `sids.mode: all` keep the signals they hold (see the warning at the top
  of this page).
- **GLONASS G1 and G2 cover the P code**: their bandwidths grow from
  8.3345 to 17.5325 MHz (G1) and from 6.7095 to 15.9075 MHz (G2), so
  `freq_min` and `freq_max` of every `Rxx|G1|…` and `Rxx|G2|…` SID
  change. New groups record the new values. Groups written before keep
  the values they hold, because a run writes only the epochs of its days.
- **SBAS satellites from NMEA files get their RINEX names**: NMEA
  numbers 33 to 64 are SBAS PRN 120 to 151, so NMEA 33 is `S20`, as in
  RINEX and SBF files; 1.x named it `S01`. Numbers 120 to 158 are the
  SBAS PRN itself, so 120 is also `S20`; 1.x dropped them. A store
  that 1.x filled from NMEA files keeps the old names, so new days of the same SBAS
  satellite go under a different SID (for example `S01` before the
  upgrade and `S20` after). To join them, rebuild the store from the
  raw files.
- **Reader errors**: the RINEX and NMEA readers no longer raise a plain
  `ValueError` for a file they can't read. They raise their own errors
  (`RinexError`, `NmeaError` and their subclasses) or Pydantic's
  `ValidationError`, and name the file. Code that catches `ValueError`
  around a reader catches these instead
  ([Error handling](../packages/readers/rinex-format.md#error-handling)).
  `canvodpy run` already does.
- **A store refusal stops the run**: when the store refuses the run's
  settings (other content settings, preprocessing, variables or labels
  than the group's, epochs not in GPS time, times the group's time unit
  can't hold, a day block's cadence or the group's layout), every later day would be refused
  the same way, so the run stops with the store's message, instead of
  counting the day as failed and going on. `canvodpy run` exits with
  code 1; `Site.pipeline()` and the Airflow tasks raise the error. Two
  of these errors are no longer a `ValueError`: `ContentSettingsError`
  and the refusal of times that don't fit the group's time unit, now
  `TimeEncodingError`. Code that catches `ValueError` around a store
  write catches them instead
  ([What the run does when something fails](diagnostics.md#what-the-run-does-when-something-fails)).
- **Maintenance of a store on S3 takes a claim**: expiry and garbage
  collection there need `processing.storage.machine_name`, take the
  store's maintenance claim so that two machines never maintain it at
  once, and wait until no run holds a claim on the store
  (`maintain-due` skips it until its next run). No run commits a write
  session older than one day: the day is recorded as failed and the next
  run writes it again ([ADR 0030](../adr/0030-maintenance-claims-a-store-on-s3.md)).

---

## New in v1.1.0

- **Broadcast ephemeris from RINEX navigation files**: with
  `ephemeris_source: broadcast`, receivers with RINEX files take the
  satellite positions from their own navigation files. Set the new
  receiver setting `nav_directory` to the folder of those files on each
  receiver with RINEX files (in shared-position mode, only the canopy
  receivers). The navigation files need canonical names
  ([Ephemeris sources](../packages/readers/ephemeris-sources.md#broadcast-ephemeris-from-rinex-navigation-files)).
  Nothing changes for SBF files or for the precise ephemeris.
- **Orbit interpolation**: the new setting
  `processing.aux_data.sp3_interpolation` picks the method. The default,
  `lagrange`, is new: a polynomial of degree 10 through the 11 nearest
  orbit epochs, as RTKLIB does. `hermite` keeps the cubic Hermite spline
  of v1.0.0 and gives its angles exactly
  ([Interpolation methods](../packages/auxiliary/interpolation.md#orbits)).
  The two differ in `theta`, `phi` and `r` between the orbit epochs, so a
  store takes one of them only.
  **A store created with v1.0.0 counts as `hermite`, and refuses runs
  with the new default.** To continue writing to it, set
  `sp3_interpolation: hermite`; to use `lagrange`, write to a new store.
  The log book records the method of every file (column
  `orbit_interpolation`). A shared aux cache from v1.0.0 is computed
  again once.

## New in v1.0.0

- **Stores on S3, experimental**: runs write GNSS and VOD stores to
  S3-compatible object storage, tested against S3 emulators only ([Stores on S3](s3.md)).
- **Store metadata** after DataCite and ACDD, checked against the
  standards, and a **STAC catalog** of all stores
  (`canvodpy run --write-catalog`; [Store metadata](../packages/store-metadata/overview.md)).
- **Settings from a link**: `--config-dir` and `CANVOD_CONFIG_DIR` take
  the raw GitHub link of a settings file; naming recipes are read from
  the same repository
  ([Settings from a GitHub repository](configuration.md#settings-from-a-github-repository)).
- **Join or reproduce a store**: `canvodpy config init --from-store`
  writes the settings file of a store ([Settings file](configuration.md#join-or-reproduce-a-store)).
- **Run history and dashboard**: every run records itself, its stage
  timings and resource use ([Diagnostics and monitoring](diagnostics.md)).
- **Data check**: `canvodpy config validate` checks the receiver data the
  way a run finds it, and runs warn about files they don't process and
  about incomplete receiver-days.
- **Memory budget and units of days**: `max_memory_gb` sizes the workers
  and the units of days a run commits at once, and a run reads the next
  unit while it computes VOD
  ([Parallel processing](parallel-processing.md)).
- **A complete command line**: `canvodpy run`, `vod`, `vod-reconcile`,
  `config`, `store`, `stac`, `doctor` and `dashboard`
  ([Command line](../api/cli.md)).
- **Plugins**: your own readers and VOD calculators from installed
  packages ([Your own readers and VOD calculators](plugins.md)).
- **Comparing stores** within fixed tolerances, and `canvodpy config explain`.
- **Stores that don't record the computer**:
  `processing.metadata.record_machine: false` leaves the operating
  system, architecture, CPU count, memory and free disk out of every
  commit, for stores that are published
  ([Settings](settings.md#processing-metadata-record_machine)). It is
  true by default, so nothing changes for you.
- **Demo data**: `canvodpy.demo_data(kind)` downloads one kind of demo
  data, for example `demo_data("rinex")` the RINEX files of the demo day;
  the [notebooks](https://canvodpy.eu/notebooks/) use it.

The full list is in the [changelog](https://github.com/TUW-GEO/canvodpy/blob/main/CHANGELOG.md).
