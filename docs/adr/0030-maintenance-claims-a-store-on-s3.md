# Maintenance of a store on S3 takes a lease and waits for a quiet store

*Proposed 2026-12-21 (#838), for v2.0.0. Amends ADR 0026.*

ADR 0026 lets maintenance run with no lock across machines and relies on
a margin: expiry and garbage collection keep at least 7 days of history,
longer than any run's write session. Icechunk's own rules ask for more
([Running expiration and garbage collection safely](https://icechunk.io/en/stable/understanding/expiration/#running-expiration-and-garbage-collection-safely)):

- "Only one expiration or garbage collection operation may run at a
  time." Two machines running `canvodpy store maintain-due` on one store
  on S3 could overlap.
- Garbage collection's cutoff must be earlier than the start of every
  write session that could still commit. Nothing stopped a run that hung
  for longer than 7 days from committing afterwards.

Icechunk also starts an expiry or a garbage collection over when any
commit, on any branch, lands while it works
([Icechunk issue 2700](https://github.com/earth-mover/icechunk/issues/2700)).
On a store that runs keep writing, maintenance may never finish.

## The decision

- **A maintenance claim on S3.** Expiry and garbage collection of a store
  on S3 first take the claim branch claims/canvod/maintenance, under the
  reserved group name `canvod`, so it can't clash with the claim branch
  of a receiver or VOD analysis. Expiry and branch clean-up keep it, as
  every claim branch. It needs `processing.storage.machine_name`.
  `maintenance()` and `maintain-due` hold one claim for all their steps.
  A dry run takes none.
- **A lease, not heartbeats.** A heartbeat is a commit, and any commit
  makes the running expiry or garbage collection start over. The claim
  commit records when its lease ends
  (`processing.storage.maintenance.lease_hours`, 6 by default). Until
  then every other machine is refused. Maintenance then releases the
  claim with a commit made only on its own claim commit, as every claim
  commit is (ADR 0029). A machine that ran past its lease finds the claim
  taken over and logs it.
- **A quiet store.** On S3, maintenance is refused while runs hold live
  claims on the store. `maintain --execute` exits with the reason,
  `maintain-due` skips the store with exit code 0, and its next scheduled
  run catches up. Runs without `--distributed` leave no claim and aren't
  seen.
- **No commit of an old session.** A write session notes when it opened.
  `commit_with_rebase` refuses a session older than one day
  (`MAX_SESSION_AGE`) with `SessionTooOldError`, a `RuntimeError` like
  other failed commits: the run records the day as failed, and the next
  run writes it again. One day leaves six days of margin below the
  7-day minimum.
- **A local store** keeps the commit lock for maintenance. Only the one
  machine it is on can reach it.
- Expiry has no `branch` argument any more: Icechunk expires across every
  branch and tag. The dry runs count the snapshots of every branch and
  tag that an expiry would expire, not only those of `main`.

## Considered options

- **Heartbeats between steps**, with a stale time of its own for the
  maintenance claim. One step may still run longer than that stale time.
- **Runs pause for maintenance**: runs check the maintenance claim and
  wait before they commit. That is a larger change to every run. It can
  come later.
- **Only a rule in the docs** that one machine maintains a store. Nothing
  would enforce it.

## Consequences

- Maintenance of a store on S3 needs a machine name, as distributed runs
  do.
- A store that distributed runs write is maintained between runs.
- A garbage collection longer than its lease can overlap a second one.
  Icechunk 2.5.0 gives garbage collection a `timeout`, which can keep it
  below the lease once canVODpy requires that release.
