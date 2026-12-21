# Distributed runs share a site's work through claims kept in the store

*Proposed 2026-12-15 (TUW-GEO/canvodpy-extensions#150), for v2.0.0.
Amends ADR 0026.*

ADR 0026 lets several machines write one S3 store, but leaves it to the
user to give each machine its share of receivers or days. From v2.0.0,
`canvodpy run --distributed` (or `Site(site).pipeline(distributed=True)`)
divides the work by itself: every machine runs the same command, and the
machines share nothing but the store. No machine reaches another, none
controls the others, and machines may join or stop at any time.

## What Icechunk 2.4.1 does

Checked on an in-memory repository with Icechunk 2.4.1:

- A commit is conditional on the branch tip it started from: of two
  commits on the same tip, one lands and the other raises
  `ConflictError`. `allow_empty=True` commits without data, and a commit
  carries metadata and its write time.
- `reset_branch(..., from_snapshot_id=...)` is conditional the same way;
  `delete_branch` is not.
- Creating a branch whose name exists raises `AlreadyExistsError`; a
  deleted tag's name can never be used again.

## The decision

**A claim per group.** Only one machine writes a group at a time, since
two writers of one group take turns at commit (ADR 0026). Each group of
the GNSS store and the VOD store has one claim branch, under a prefix of
its own, that is never deleted. A machine changes it only with an empty
commit on top of the tip it last read, so exactly one of two machines
racing for a claim wins:

| Commit | Allowed when |
|---|---|
| claimed | the tip says released, or its last heartbeat is older than the stale time |
| heartbeat | the tip is the holder's own last commit |
| released | the tip is the holder's own last commit |

A claim holds one unit of days (ADR 0021). The holder sends a heartbeat
every 60 seconds; a claim without one for 15 minutes is dead and may be
claimed again. The heartbeat interval is a setting of each machine; the
stale time is kept in the store's repository metadata, so the machines
never disagree on when a claim is stale (#827). The machines' clocks must
agree within a few minutes (NTP).

**What a machine claims next.** The open days come from the log books:
a GNSS group with open days in the run's range, oldest days first, then
a VOD group whose receivers are stored for its open days. A run waits,
checking at the heartbeat interval, while days of its range are claimed
by others or wait for their inputs, and ends when all are done.

**A lost claim.** When its heartbeat is refused, another machine took the
claim over: the run drops the unit before its data commit and claims
again. A data commit after an unnoticed loss is still correct under ADR
0026 (a stored file is skipped, other days are kept); the worst case is
work done twice.

**Who did what.** Each claim commit and each log-book row a distributed
run writes carries the run's id and a `machine_name` that the user sets
and that `--distributed` requires. canvodpy never fills it in from the
host name, because stores get published; the user picks what it shows.
A run refuses to start when a live claim carries its `machine_name` under
another run's id.

**Where.** `--distributed` refuses a store that is not on S3 or a server
speaking its API, as ADR 0026 allows concurrent commits only there.

**Maintenance.** Branch clean-up never deletes a claim branch, and
snapshot expiry never deletes one either: canvodpy refuses to delete
expired branches on a store that has claim branches, since a claim
released longer ago than the cutoff has an expired tip. Expiry still
removes the older commits of a claim branch; the tip, which holds the
claim's state, always stays. Maintenance runs beside distributed runs:
heartbeats update the repository every minute, so expiry retries when
Icechunk refuses its update for concurrent changes, instead of failing.

## Considered options

- **A fixed split in each machine's settings.** Simple, but a dead
  machine's receivers wait until someone edits the settings, and VOD
  cannot wait for receivers another machine writes.
- **One machine that controls the others** (Dask distributed, or SSH).
  It needs every machine reachable from one, and that one fails for all.
  canvod-airflow covers scheduling for those who have Airflow.
- **Claims as branches that are created and deleted, or as tags.**
  Deleting a branch is not conditional, so a slow holder could delete a
  newer holder's claim; a tag name cannot be used twice.
- **Claims as plain objects beside the store** (conditional S3 writes).
  A second mechanism next to Icechunk: it needs credentials and cleanup
  of its own.
- **No split at all**, every machine running everything: correct through
  the file hashes, but the machines would mostly redo each other's work.

## Consequences

- At most one machine per group does useful work: for one site, the
  number of receivers plus the VOD analyses.
- Stores carry claim branches; expiry removes their older empty commits
  like any other history, but keeps each branch and its tip.
- Tests: the claim rules on an in-memory repository (a race, a takeover
  after a missed heartbeat, a release, a lost claim, VOD waiting for its
  inputs), and two processes sharing one store on the S3 emulator, one of
  which dies holding a claim.
