# Concurrent runs commit without touching the root group

*Proposed 2026-12-08 (#444), for v2.0.0. Amends ADRs 0014, 0019, and 0021.
Amended by ADR 0029: distributed runs share a site's work by themselves,
and by ADR 0030: maintenance of a store on S3 takes a claim.*

Several runs may write one store at the same time (ADR 0019), but their
commits could not land side by side: every commit rewrote the snapshot
summary, `date_modified` and the time coverage in the root group's
attributes, so two commits always overlapped, also when they wrote
different groups. On S3 the second run planned its unit again and wrote
it again in full. From v2.0.0 a commit of data leaves the root group alone,
so **concurrent runs** that write different groups commit in parallel,
and writers of the same group stay correct and wait for each other.

## What Icechunk 2.4.1 does

The decision rests on Icechunk's behavior, checked in its source at
v2.4.1 rather than taken from earlier ADRs:

- Two commits conflict when both change the metadata (attributes
  included) of the same group or array, when one changes an array's
  metadata (a resize included) while the other writes chunks into it,
  when both write the same chunk, when both create a node at the same
  path, or when the earlier one moves a node (`ConflictDetector`,
  [detector.rs](https://github.com/earth-mover/icechunk/blob/v2.4.1/icechunk/src/conflicts/detector.rs)).
- A metadata write whose bytes equal the stored ones is not recorded as a
  change, so it cannot conflict (`set_group_meta` and `set_array_meta`,
  [store.rs](https://github.com/earth-mover/icechunk/blob/v2.4.1/icechunk/src/store.rs)).
- No conflict solver resolves a metadata conflict: `BasicConflictSolver`
  resolves chunk conflicts only, and solvers cannot be written in Python
  ([basic_solver.rs](https://github.com/earth-mover/icechunk/blob/v2.4.1/icechunk/src/conflicts/basic_solver.rs)).
- Commits are atomic on object stores with conditional writes. On a file
  system, one of two concurrent commits can be lost without an error
  (Icechunk's [storage guide](https://icechunk.io/en/stable/storage/)).
- Merging forks checks metadata, new nodes, and deletions, but not chunks:
  the fork merged last replaces a shared chunk (`EditChanges::merge`,
  [change_set.rs](https://github.com/earth-mover/icechunk/blob/v2.4.1/icechunk/src/change_set.rs)). ADR 0016's rule that files sharing a
  chunk go to one task still holds.

## The decision

**What a commit writes where.** Each group's attributes hold its snapshot
summary (time coverage, counts, cadences, position, constellations,
variables), its ACDD `time_coverage_*` and its block index, written in
the same commit as the group's data. The root group holds only the copy
of the repository metadata. It is written only when that copy differs
from the repository metadata, that is when the store is created and by
an amendment, and its JSON is deterministic, so any other commit leaves
it unchanged. The store-wide figures (time coverage, `date_modified`,
totals, size) are computed when read, from the attributes of the groups,
by `canvodpy store info`, the metadata reader and the STAC catalog.

**What concurrent runs can do.**

| Two runs write | Result |
|---|---|
| different groups | both commit; the second rebases and plans nothing again |
| one group, different days | correct, both runs' days are kept; the second plans its unit again when both changed the same arrays (a new day block, or the log book while both commit) |
| one group, the same days, the same file | the second finds the file stored and skips it |
| one group, the same days, another file hash | the second stops, as before (ADR 0019) |

Day blocks and log books keep growing by resize, so writers of one group
wait for each other: running two runs on one receiver at once is rare,
and a layout that avoids it would cost every reader.

**How a commit lands.** A commit rebases with `ConflictDetector` first.
Only when the rebase fails does the run plan its unit again on the new
tip, as before (up to `CONFLICT_TRIES` tries). canVODpy's checks at the
tip stay before the commit; each one still holds after a rebase without a
conflict (content settings are fixed fields, the file hashes concern the
run's own groups, and the root copy follows the repository metadata). The
text of `uv.lock` keeps its own commit before the data, since two runs
creating the same node conflict. The summary state of a run is kept per
group (ADR 0021): a rebase onto other groups keeps it, and a new plan of the unit reads
only the log-book rows the other run added. The VOD store and a
provisional branch follow the same rules.

**Where concurrent commits are allowed.** On S3 and stores that speak its
API. A local store keeps its commit lock, so commits on one machine take
turns; a store on a network mount stays unsupported. One run stays on one
machine: several machines share a site's work as concurrent runs, each
with its share of receivers or days.

**Maintenance** takes no lock across machines (replaced by ADR 0030 for
stores on S3): garbage collection keeps at least 7 days of objects,
longer than any run's session. Expiry,
garbage collection and a rewrite of the manifests are tried again after
a conflict.

**Existing stores** move with one `canvodpy store migrate`, which brings a
store of any older format to this one, step by step (the metadata and
layout moves become its steps). A run refuses a store not yet moved and
names the command. Snapshots from before the move keep their summary in
the root group and are read as they are.

## Considered options

- **A conflict solver in Icechunk** that hands metadata conflicts to
  Python, so canVODpy could merge two summaries while rebasing and keep
  the summary in the root group. canVODpy v2.0.0 would then wait for an
  Icechunk release. It can still come later.
- **A second commit for the root group** after each data commit. Only
  these small commits would conflict, but a snapshot's root group would
  describe less than the snapshot holds until the next one.
- **The summary in the commit metadata.** No conflicts, but tools that
  read only the Zarr metadata would see no time coverage at all.
- **Planning again after every conflict**, as before. Correct, but runs
  writing different groups would redo whole units for nothing.
- **Groups split by month, or one array per day block**, so that writers
  of one group could commit in parallel. Every reader would pay for a
  case that is rare.
- **One run spread over several machines** (Dask distributed): too much
  for a case most users never have; loky stays the only worker pool.
- **Marking the store read-only during maintenance.** It would stop runs
  on other machines, and a crashed maintenance would leave the store
  read-only.

## Consequences

- Tools that read only the root group's Zarr metadata no longer see the
  store's time coverage; each group shows its own.
- The store format changes, so this comes with v2.0.0 and its migration.
- Tests: the preceding table on an in-memory repository, and two processes
  writing one store on an S3-compatible server.
