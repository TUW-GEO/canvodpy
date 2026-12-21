---
title: canvod-store
description: The GNSS store and the VOD store of a site, how runs write to them, and how to read them.
---

# canvod-store

`canvod-store` keeps the data of a site in two
[Icechunk](https://icechunk.io/) stores: the **GNSS store** holds the
observations of every receiver, and the **VOD store** holds the VOD
results. Icechunk stores Zarr arrays and records every write as a commit,
so earlier states of a store stay readable.

This page describes what the stores hold, how a run writes to them, and how
to read them in your own code.

## The two stores of a site

Each site has its own GNSS store and VOD store, both under
`processing.storage.stores_root_dir`:

```text
<stores_root_dir>/
└── ExampleSite/
    ├── gnss/    # GNSS store (processing.storage.gnss_store_name)
    └── vod/     # VOD store (processing.storage.vod_store_name)
```

The GNSS store holds data from every reader format (RINEX, SBF, and NMEA).

### Store folders

A store's folder is named by its kind: `gnss`, `vod`, or `geodesy`. For a
second store of the same kind at a site, for example to compute VOD again
with other settings, the name is the kind, `-` and a suffix of lowercase
letters and digits, with single `_` or `-` between them: `vod-recompute`,
`gnss-test`. Any other name is refused when the settings load. The store
id is the site name and the folder, `examplesite-vod-recompute`; it is
fixed when the store is created, so a store's folder can't be renamed
later (a run refuses it, naming the cause).

Before v1.0.0 the GNSS store's folder was `rinex`. `canvodpy store migrate
SITE` moves it to `gnss` ([Upgrading](../../guides/upgrading.md)).

A store knows its site from its own metadata, not from the folder it
sits in: `store.site_name` stays the same when the folder is moved or
renamed. A store written before stores kept repository metadata has no
site name; reading it raises an error that names
`canvodpy store migrate`.

```mermaid
graph TD
    A["GNSS files of a receiver"] --> B["Reader"]
    B --> C["GNSS store<br/>canopy_01, reference_01_canopy_01, ..."]
    C --> D["VOD calculator"]
    D --> E["VOD store<br/>tau_omega/canopy_01_vs_reference_01, ..."]
```

## Groups

A store holds one group per receiver, or per VOD analysis.

In the GNSS store:

- A canopy receiver has one group, named after the receiver, for example
  `canopy_01`.
- A reference receiver has one group per canopy receiver it is paired with,
  named `{reference}_{canopy}`, for example `reference_01_canopy_01`.

In the VOD store, a group is named `{calculator}/{analysis}`, for example
`tau_omega/canopy_01_vs_reference_01`.

The data variables of a GNSS store group (for example `SNR`, `Phase`,
`Pseudorange`, and `Doppler`, depending on the reader) have the dimensions
`epoch` and `sid` and sit directly in the group:

```text
canopy_01/
├── SNR
├── Phase
├── ...
└── metadata/
    ├── table     # log book: one row per stored file
    └── sbf_obs   # SBF receivers only: receiver metadata per file
```

`sbf_obs` keeps the missing value each variable declares, as both the CF
`_FillValue` and the Zarr `fill_value`: -1 for the integer flags (for
example `rise_set` and `pvt_mode`), NaN for floating-point values.

The log book (`metadata/table`) records each stored file: its hash, start,
end, its canonical name, its path below the site's data root (`fname`,
`rel_path`, and `physical_path`, the file as it was found, before a naming
recipe renamed it), the dataset attributes, the preprocessing record (see
[Preprocessing during a run](../ops/overview.md#the-preprocessing-record)),
and the satellites observed without a position, with their epochs
(`satellites_without_position`, see
[Satellites without a position](../../guides/diagnostics.md#satellites-without-a-position)),
and how the orbits were interpolated onto the file's epochs
(`orbit_interpolation`, JSON, for example
`{"method": "lagrange", "points": 11}` or `{"method": "hermite"}`; empty
in rows written before v1.1.0, which used the Hermite spline, and for
angles the receiver computed, from SBF files; see
[Interpolation methods](../auxiliary/interpolation.md#orbits)).
In a group made of day blocks, it also records how many epochs of the file
were stored (`epochs`). From v2.0.0, a row written by a distributed run
carries the run's machine name (`machine_name`, see
[ADR 0029](../../adr/0029-distributed-runs-claim-groups-in-the-store.md));
it is empty in rows of other runs and in rows written before v2.0.0.
From v2.0.0, every row records the canvodpy release that wrote it
(`canvodpy_version`, for example `2.0.0`), so that after a fix the files
an affected release wrote can be found and processed again; it is empty
in rows written before v2.0.0. It is the version of the canvodpy package
installed from PyPI, and `unknown` when canvod-store is used without
canvodpy. Runs from a development checkout aren't supported for this:
their version may name no release.
Every other value in it is text, JSON, or a time.

A store holds no absolute local path, so a store you share doesn't carry
the user name and folders of the computer that wrote it. The log book of
a VOD analysis names the GNSS store each receiver's data came from by its
id and UUID (`source_gnss_stores`, JSON, for example
`{"canopy_01": {"id": "fangorn-gnss", "uuid": "…"}}`): a rebuilt store
keeps its id but gets a new UUID. Rows written before v2.0.0 hold
absolute paths until `canvodpy store migrate` rewrites them
([Upgrading](../../guides/upgrading.md)).

The log book only grows: a run appends rows and never changes them. A run reads
each group's log book whole the first time it needs it and afterwards only
the rows committed since, by itself or by another run, so checking a day
against it takes the same time however many days the store holds.

## Day blocks

A new GNSS store is written as day blocks
([ADR 0016](../../adr/0016-day-blocks-and-forked-writes.md)). The `epoch`
axis of a group holds one block per day, with one slot for every epoch of
the day at the day's cadence: 17280 slots for a day at 5 s, 86400 at 1 s.
Blocks are stored in the order the days were first processed; reading a
group returns its epochs in time order.

A run adds the blocks of a unit of days in one small
commit, after it has prepared the days and before it reads any file. Only
days whose orbit and clock products are ready get a block; the cadence
comes from the filenames, so the run reads no file for this. If the files of a
day then fail, its block stays empty and the next run of that day uses
it. A group's first write creates the group and its first blocks. If
another run added blocks to the store in the meantime, the run reads the
store again, uses the blocks already there, and adds the rest.

- Each epoch of a file goes into its nearest slot: 00:00 of the day plus a
  multiple of the cadence. The `epoch` coordinate keeps the epoch's real
  time.
- A slot without data holds its grid time in `epoch`, NaN in
  floating-point variables, and -1 in integer variables such as `LLI` and
  `SSI` (their `_FillValue`).
- A write fills the slots from the file's first to its last epoch. When
  the log book already holds a file of the same canonical name, the
  write also empties the slots of that earlier write that the file now
  has no epochs for, but never slots inside another stored file's span.
  Writing a file again therefore never adds epochs, a file that now has
  fewer epochs leaves nothing of its earlier write, and a file written
  for the first time leaves the rest of its named period alone (after a
  receiver restart, the next file can start inside it). A file without a
  canonical name (possible with `temporal_aggregation`) replaces only the
  slots from its first to its last epoch.
- The cadence of a day is the finest sampling interval in the names of the
  files of the day, or the bin length of
  `processing.preprocessing.temporal_aggregation` when it is set. Every
  cadence is stored, and days in one group can have different cadences.
  A day has ceil(86400 s / cadence) slots; its block holds whole chunks of
  180 epochs (`processing.icechunk.chunk_strategies.gnss_store.epoch`),
  padded with empty epochs where the slots don't fill the last chunk (84
  per day at 15 min, none at 1 s to 1 min). Padding epochs lie between the
  day's last slot and the next day, and loading leaves them out. A group
  keeps the chunk size it was created with: a changed setting applies to
  new groups only (see [Chunks](chunks.md)).
- A group records its layout in its attributes (`epoch_layout:
  day_blocks`) and the block of each day in `day_block_index` (start and
  stop on the `epoch` axis, slots, cadence). A store whose groups were
  written by appending files to the `epoch` axis, by canVODpy versions
  before day blocks, is refused by runs until it is moved to day blocks
  (see [Moving a store to day blocks](#moving-a-store-to-day-blocks)).

`GnssResearchSite.read_receiver_data()` returns only the slots with data.
`MyIcechunkStore.read_group()` returns every slot; with `drop_empty=True`
it leaves out the empty ones (slots where every floating-point variable is
missing).

### The VOD store

A VOD store group is made of day blocks when the canopy or the reference
group of its analysis is. A day of VOD gets the cadence of its GNSS data:
the coarser of the two groups' cadences for that day, so every VOD epoch
has its own slot. Slots without VOD hold NaN.

- A run writes the VOD of each day with its own commit. The VOD of all
  analyses of a day shares that commit.
- A write covers exactly one day; a result of more than one day is
  refused (`LayoutError`). The log-book row of a write records how many
  epochs of the day hold VOD (`epochs`).
- A result computed from the same GNSS files as a stored one isn't
  written; the run logs it. A result from other GNSS files, for example
  after more files of the day were stored, is written into the day's
  slots and replaces the VOD that was there. Its log-book row records the
  action `overwrite`.
- VOD is computed only from GNSS groups made of day blocks, and written
  only into VOD store groups made of day blocks. Either store written by
  appending is refused (`LayoutError`, naming the command that moves it).

`GnssResearchSite.read_vod_analysis()` leaves out the empty slots, as
`read_receiver_data()` does; with `drop_empty=False` it returns every
slot.

### Moving a store to day blocks

A store written by canVODpy versions before day blocks holds groups
written by appending files to the `epoch` axis. Runs write day blocks
only, so they refuse such a store. `canvodpy store migrate SITE` moves
it once, with the other steps such a store needs (see
[Move an older store to the current form](../store-metadata/overview.md#move-an-older-store-to-the-current-form)):

```bash
canvodpy store migrate SITE
```

For the day blocks, the command shows each group, its days, their cadences, its epochs
and the duplicate entries it drops, and asks before it changes anything
(`--yes` skips the question).

- Each group written by appending is written again, day by day. Each day
  gets a block at its cadence: the finest step between its epochs,
  rounded to 1 ms. A day with a single epoch takes the finest cadence of
  the group. Days may have different cadences.
- An epoch stored more than once, for example by `unsafe_append`, keeps
  the entry written last.
- A group keeps its attributes, its log book and its other metadata
  (`sbf_obs`). It gets the chunks of the settings
  (`processing.icechunk.chunk_strategies`).
- The log book gets the `epochs` column, so the group summary counts
  each epoch once, for the latest write of its file.
- Everything goes into one commit. Snapshots from before keep the old
  layout and stay readable.

A store written before repository metadata gets it in the same run of
the command, before its groups are moved.

## How a run writes

`canvodpy run` writes to both stores; in your own code, read from them.

Since v2.0.0 several runs may write one store at the same time
(*concurrent runs*, [ADR 0026](../../adr/0026-concurrent-runs.md)). Each
run commits on its own. A run whose commit lands after another's rebases
onto it; when both changed the same arrays, it plans its unit again and
writes it on top. Where the store lives decides who may write it at the
same time:

| Store on | Concurrent runs |
|---|---|
| S3, or a service that speaks its API | Yes, from any number of computers. Icechunk's conditional writes keep two commits from overwriting each other; the service must support them ([Conditional writes](../../guides/s3.md#conditional-writes)). |
| A local folder | Yes, on this computer. Every commit first takes the store's commit lock, the file `.canvodpy-commit.lock` in the store directory, so commits take turns. |
| A network mount (NFS, SMB) | No. Write the store from one computer only. |

On a file system, Icechunk can't detect two commits at the same time: both
can report success while Icechunk loses one of them
([Icechunk: storage](https://icechunk.io/en/stable/guides/storage/)). The
commit lock covers this between the threads and processes of one
computer, for example a second run or a scheduler task: a commit waits
until the lock is free. It doesn't cover two computers that write one
folder on a network mount.

Two Icechunk warnings don't apply to these stores, so canVODpy hides them:
that the file system is not safe for concurrent commits (the commit lock
covers this), and that a lost reply to a write may show up as a conflict
(Icechunk's file system storage makes one try per write and keeps no
write metadata). Every other Icechunk warning is shown, in the terminal
and in the run's log files
([Diagnostics](../../guides/diagnostics.md#the-log-files)). To set your
own filter, set the environment variable `ICECHUNK_LOG`, for example
`ICECHUNK_LOG=icechunk=debug`.

For each receiver and day, a run does the following:

1. Reads the files and computes the satellite angles.
1. Applies the preprocessing in `processing.preprocessing`, if set.
1. Checks each file against the group's log book (see
   [Duplicate checks](#duplicate-checks)).
1. Writes the new data with one commit: the worker processes write the
   files into their slots, and one commit writes the day of all
   receivers. The same commit writes each written group's summary and
   records the commit metadata (see
   [canvod-store-metadata](../store-metadata/overview.md)).

A write must match the group. A run stops with an error if:

- the data has other variables than the group
  (`GroupVariablesMismatchError`);
- the data has other `sid` labels than the group
  (`GroupCoordinatesMismatchError`). The labels are stored once per group,
  so an append with other labels, for example after you change
  `processing.params.aggregate_glonass_fdma`, would relabel the stored
  data;
- the epochs aren't in GPS time, or the group doesn't record its time
  scale (`EpochTimeSystemError`). Every stored epoch is GPS time
  (`epoch.attrs["time_system"] == "GPS"`). Groups written by canVODpy
  before it stored every epoch in GPS time have no record (their SBF and
  NMEA epochs were UTC, 18 s earlier); write to a new store;
- a day stored at a coarser cadence gets a file sampled more often
  (`CadenceError`);
- a file would be appended to a group made of day blocks, or the store
  holds groups written by appending (`LayoutError`).

A file with two epochs in one slot, for example because its name gives a
coarser sampling than its data, isn't stored: the run logs a
`SlotCollisionError` and writes no log-book row for the file, so the next
run tries it again.

If another commit lands while a write is in progress, canVODpy rebases the
write onto it when the two changed different groups. If both changed the
same data, the later commit fails with `icechunk.RebaseFailedError` and
writes nothing. The run then plans and writes the whole unit again on
top of the other commit, up to five tries in all, with a
growing wait in between. When the last try fails too,
the run records the receivers and days as failed in its run history,
with the error, and goes on with the next days. It does the same when
it can't add the blocks of a unit.

## Duplicate checks

Before a run writes a file, it checks the file against the group's log
book, in three ways:

| Check | What it finds | Where |
|---|---|---|
| Hash | The same file, already stored (SHA-256 of the file) | The orchestrator, and again just before the commit |
| Time span | A file whose time span overlaps stored data, also when it has another name or other start and end times | The orchestrator, and again just before the commit |
| Batch | Two files of one batch that cover the same time | The orchestrator |

A file with the same hash counts as already stored: the default write
strategy, `skip`, doesn't write it; `overwrite` replaces its time range.
A file with another hash over stored data stops a run with `skip`, and
replaces the stored data with `overwrite`; the run checks it again just
before each commit. A file that overlaps another file of its batch is
skipped. For details, see [Write strategies](storage-strategies.md).

## Read a store

Open the stores of a configured site with `Site`:

```python
from canvodpy import Site

site = Site("ExampleSite")
site.gnss_store.list_groups()  # ["canopy_01", "reference_01_canopy_01"]
site.gnss_store.get_group_info("canopy_01")

ds = site.gnss_store.read_group("canopy_01")
ds_day = site.gnss_store.read_group("canopy_01", date="2025001")
ds_range = site.gnss_store.read_group(
    "canopy_01", time_slice=slice("2025-01-01", "2025-01-15")
)
```

`read_group()` returns an `xarray.Dataset` that reads its data only when a
value is needed, its epochs in time order. `date="2025001"` selects that
day only: from 00:00 up to, not including, 00:00 of the next day. A
`time_slice` includes both of its ends, and an end written as a date
(`"2025-01-15"`) means the whole of that day. For how reads load chunks,
see [Chunks](chunks.md); for earlier states of a store, see
[Versioning with Icechunk](icechunk.md).

To open a store by its path, use `open_gnss_store()` or
`open_vod_store()`:

```python
from canvod.store import open_gnss_store

store = open_gnss_store("/data/stores/ExampleSite/gnss")
```

Opening a store never creates one: a path without a store raises a
`FileNotFoundError` that names the path. A run creates a site's stores
when it first writes data, together with their metadata (see
[canvod-store-metadata](../store-metadata/overview.md)). `Site` opens its
stores only when you first use them, so a new site has no stores until a
run writes to it.

Reading a store needs no settings file, so a store you downloaded or got
from a colleague opens as it is. Without a settings file the store opens
with the configuration Icechunk keeps with it. Reads work, and so do
branches and tags. Commits need the settings, because a commit records
them, and so do expiring snapshots and garbage collection, a dry run
included. On a store opened without settings they raise a
`FileNotFoundError` that names `canvodpy config init`. Create the settings
with it, then open the store again. A settings file that is there but
can't be loaded fails the opening, as before.

## Compare two stores

`compare_stores()` compares two stores and returns a report of every
difference, per group and variable. It works on any two stores, for
example the reference stores of the test data and the stores a change
produces (spec #318), or a production store before and after an
upgrade. It only reads, through `MyIcechunkStore` (`list_data_groups` and
`read_group`), and never changes how a store is written or read.

Open each store by its path, then compare:

```python
from canvod.store import compare_stores, open_gnss_store

reference = open_gnss_store("/data/stores/ExampleSite/gnss")
new = open_gnss_store("/data/stores/ExampleSite-new/gnss")
report = compare_stores(reference, new)

report.matches  # True when the stores are the same
print(report.to_text())  # a report for a person
report.model_dump_json()  # a report for CI
```

The comparison uses `xarray.testing`: `assert_allclose` within the
tolerance below for the float variables of the table, and
`assert_identical` for everything else (integer and flag variables,
coordinates, other floats). The report lists a group present in one
store and not the other, a lost epoch or a renamed SID, a changed value
(also a value present in one store and missing in the other), with the
count of differing values, the largest difference and xarray's message.

Attributes are compared too, those of the store, the groups and every
variable, also nested ones (the report names the inner key, for example
`canvod:repository_metadata.identity.title`). Left out are only the
attributes that change with every run or release: the creation and
modification times, the store ids, the canvodpy version and the
`Software` attribute, and the content hash of the GNSS store a VOD
store was computed from (its values are compared themselves). The list
is `VOLATILE_ATTRIBUTES` in the same module.
A new or changed setting shows under
`canvod:repository_metadata.content_settings`, by name and in its hash:
it changes what the store records about how it was built, so it counts
as a difference.

Attributes are compared exactly, except the receiver positions
(`APPROX POSITION X/Y/Z` and `position_ecef_m`). They match within
5e-5 m, half the resolution of the RINEX header field APPROX POSITION
XYZ, format 3F14.4 = 0.0001 m (RINEX 3.04, Table A2; RINEX 2.11,
Table A1). A position computed from NMEA latitude, longitude and height
differs in the last bits between platforms. The table is
`ATTRIBUTE_TOLERANCES` in the same module.

Of the log books (`metadata/table`), only the file hashes of each GNSS
group (`rinex_hash`) are compared, for the files whose data were
written (files skipped as already ingested do not count, and a file
written twice counts once): a changed input file shows as a `files`
difference naming the hashes found in one store only. A log book that
cannot be read, or that only one store has, is a `files` difference
too. Stores written before v2.0.0 also carry the first file's
`File Hash`, `canonical_name` and `physical_path` on each group; these
attributes are left out of the comparison (`FORMER_GROUP_ATTRIBUTES`),
so such a store and a newer one still match. The rest
of a log book records how a run wrote each file (write times, snapshot
ids, run ids, paths), and what the files hold is compared through the
groups.

Float variables are compared within one absolute tolerance per
variable, derived from the finest resolution any format records. A
float variable not in the table is compared exactly and is reported as
`no_tolerance`, so a new variable is noticed.

| Variable | Tolerance | Derivation |
|---|---|---|
| `SNR` (also 1-minute means), `Pseudorange`, `Phase`, `Doppler` | 5e-4 | half the RINEX observation resolution, format F14.3 = 0.001 (RINEX 3.04, observation record, p. 67; RINEX 2.11, observation record). SBF (0.25 dB-Hz) and NMEA GSV (1 dB-Hz) are coarser. |
| `delta_snr` | 1e-3 | a difference of two SNR values, 2 × 5e-4 |
| `VOD` | 2e-4 | `VOD = -(ln 10 / 10) · delta_snr · cos(theta)`; `(ln 10 / 10) × 1e-3 = 2.3e-4`, rounded down |
| `theta`, `phi` | 1e-6 rad | above the float32 spacing at pi/2 (1.2e-7 rad), the precision the angles are stored with; a larger difference is a changed satellite geometry |

The tolerances, with their derivation and sources, are one constant in
the code: `FLOAT_TOLERANCES` in
`packages/canvod-store/src/canvod/store/comparison.py` (spec #318).

The JSON form carries `matches`, so a CI check can read the result.

## History

Each store keeps its commits and the operations on it:

```python
store = site.gnss_store

store.print_history(limit=20)  # commits on main, newest first
store.plot_commit_graph()  # commit graph: SVG in a notebook, text in a terminal
store.print_ops_log(limit=30)  # commits, branch operations, expiry, garbage collection

store.create_release_tag("v1.0")  # tag the latest commit on main
store.list_tags()
store.compare_snapshots(snapshot_id_1, snapshot_id_2)
```

## Read-only stores

A store that others use as it is, such as a reference store or a store
whose snapshot was released, can be marked read-only. Every write is then
refused, on every branch: runs, commits, tags, branches, amendments,
migration, expiry, and garbage collection. Reading is not affected. The
status needs a reason, to set it and to clear it:

```bash
canvodpy store read-only ExampleSite --reason "released as v1.0"
canvodpy store read-only --path /data/published/gnss --reason "reference store"
canvodpy store read-only ExampleSite --clear --reason "a correction is due"
```

`canvodpy store info` shows the status, its reason and when it was set.
A run on a read-only store stops before it reads any file; a run that
computes VOD stops just as early when the VOD store is read-only. The
message names the reason and the command that clears the status. `store
maintain-due` skips a read-only store.

The status is Icechunk's repository status: it is kept with the store,
not with a snapshot, so it is not part of the history, and a copy of the
store's folder is read-only too. In Python, `set_read_only`,
`clear_read_only` and `store_status` of `canvod.store_metadata` do the
same; a refused write raises `StoreReadOnlyError`.

## Command line

`canvodpy store` shows the stores of a configured site; with `--path`, `store info`, `store log`, `store claims` and `store interact` also open a store outside the settings, without a settings file:

```bash
canvodpy store list                                 # GNSS and VOD store paths of every site
canvodpy store info ExampleSite                     # time coverage, totals, branches, groups
canvodpy store info ExampleSite --group canopy_01   # the dataset and log book of one group
canvodpy store log ExampleSite                      # commit graph
canvodpy store log ExampleSite --ops                # operations on the store
canvodpy store log --path /data/copy/gnss           # commit graph of a store outside the settings
canvodpy store info --path /data/copy/gnss          # the same for a store outside the settings
canvodpy store interact --path /data/copy/gnss      # the store, without settings, in a marimo notebook of its own
canvodpy store log ExampleSite --svg history.svg    # commit graph as an SVG file
canvodpy store log ExampleSite --plain              # commit graph without colors, for files and CI logs
canvodpy store maintain ExampleSite                 # what expiry and garbage collection would delete
canvodpy store claims ExampleSite                   # live claims of distributed runs: group, days, machine, run
canvodpy store read-only ExampleSite --reason "..."  # refuse every write to the store (--clear allows them again)
canvodpy store migrate ExampleSite                  # move the site's stores from an older canVODpy to the current form
```

`--store vod` opens the VOD store instead of the GNSS store, and `--branch`
selects a branch other than `main`. `store interact` writes a notebook that opens
the store and starts it with marimo's `--sandbox`: uv installs canvodpy
from PyPI, at the version of the command, into an environment of the
notebook's own. Unreleased changes in a checkout aren't in it: from an
editable checkout the command warns, and if PyPI doesn't have that
version yet, uv stops.
The store is opened without settings, so canvodpy refuses commits, expiry,
and garbage collection on it, and the notebook is deleted when marimo
stops. Ctrl-C goes to marimo, which asks before it quits; a third Ctrl-C
stops a marimo that doesn't respond. It needs
[uv](https://docs.astral.sh/uv/) on the PATH. For every option, see the
[command-line reference](../../api/cli.md).

Expiry and garbage collection keep at least 7 days of history, and no
run commits a write session older than one day, so they never delete
what a run still writes. Icechunk lets one expiry or garbage collection
run at a time ([ADR 0030](../../adr/0030-maintenance-claims-a-store-on-s3.md)):

- On a local store, maintenance takes the store's commit lock, as every
  commit does, and may run while runs write the store.
- On a store on S3, maintenance from any machine takes the store's
  maintenance claim, the branch `claims/canvod/maintenance`, for
  `processing.storage.maintenance.lease_hours`. It needs
  `processing.storage.machine_name`. It waits for a quiet store: while
  runs hold claims on it (`canvodpy store claims`), `maintain --execute`
  is refused and `maintain-due` skips the store until its next run.

canVODpy tries a rewrite of the manifests again when a run's commit came
first. See [ADR 0026](../../adr/0026-concurrent-runs.md).

A store that distributed runs write has one claim branch per group,
`claims/<group>` ([ADR 0029](../../adr/0029-distributed-runs-claim-groups-in-the-store.md)).
Its commits hold no data: each says which machine claimed the group for
which days, and when its last heartbeat was. Maintenance never deletes a
claim branch. Expiry removes its older commits like any other history
and keeps its last commit, and canVODpy refuses to delete expired
branches on a store with claim branches, since a claim released before
the cutoff would go with them.

## Grids and analysis results

A store whose data were assigned to grid cells holds the grid itself. A
run with grid assignment (`processing.preprocessing.grid_assignment`)
writes the grid of its settings into the GNSS store and the VOD store,
before their data, in a commit of its own and only if the store doesn't
have it yet: the parallel writes of the data never touch it. The grid's
group is named after the variable it belongs to: the cell IDs in
`cell_id_equal_area_2.0deg` belong to the grid in
`grids/equal_area_2.0deg`. `assign_grid_cells_in_store()` (canvod-ops)
writes the grid too.

`load_grid()` reads a grid back. It gives the whole grid, whatever its
type: the grid read back finds the same cell for every direction as the
grid the run built, so a store can be analysed per cell without building
the grid again.

```python
from canvod.store import load_grid, open_gnss_store

store = open_gnss_store("/path/to/gnss_store")
grid = load_grid(store, "equal_area_2.0deg")
```

A grid written before canVODpy 2.0.0 holds only the cell centers and
vertices: read back, it finds cells for the equal-area, equal-angle and
equirectangular grids only. A store whose data were assigned to cells
before 2.0.0 holds no grid at all. `add_grid()` writes the missing grids,
built again from the settings in each group's preprocessing record; it
first assigns the group's first epochs again and writes a grid only if
they get the cells the store holds. A run with grid assignment on such a
store writes its grid as well.

```python
from canvod.store import add_grid, open_gnss_store

add_grid(open_gnss_store("/path/to/gnss_store"))  # ['equal_area_2.0deg']
```

`store_grid()` writes any grid under a name of your choice, replacing a
grid of that name; `write_grid_once()` writes it only if the store
doesn't have it. Name a grid with `canvod.grids.grid_name()`
(`grid_name("equal_area", 2.0)` is `equal_area_2.0deg`), so that it
matches the cell IDs assigned with it.

`AnalysisStorage` stores the results of an analysis on a grid in a VOD
store: weights, masks, statistics, and time series per cell. The time
series per cell go to the `per_cell` branch, one dataset per system, band,
and code:

```python
from canvod.store import AnalysisStorage

storage = AnalysisStorage("/path/to/vod_store")
storage.store_percell_timeseries(percell_ds, system="G", band="L1", code="C")
storage.list_percell_datasets()  # ['C_B2b_I', 'E_E1_C', 'G_L1_C', ...]
ds = storage.load_percell_timeseries(system="G", band="L1", code="C")
```

## Next steps

- [Chunks](chunks.md): how the stores are chunked, and how to choose the
  chunk sizes.
- [Versioning with Icechunk](icechunk.md): the store format, the
  Icechunk settings, and reading earlier states.
- [Write strategies](storage-strategies.md): what a run does with a file
  that's already stored.
- [canvod-store-metadata](../store-metadata/overview.md): the metadata that
  describes a whole store.
