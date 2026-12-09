# Derived stores are updated by plugins that runs call after each commit

*2026-12-09 (#688). Extends ADR 0009.*

A derived store (a rollup or statistics store, see the glossary) is
computed from the GNSS store or the VOD store. A package that maintains
one keeps it up to date during runs by declaring an entry point in the
group `canvodpy.derived_store_updaters`. Its class inherits
`canvod.store.derived.DerivedStoreUpdater` and implements
`update(commit)`. Like readers and VOD calculators (ADR 0009), updaters
are imported and checked when canvodpy is imported, so a broken package
fails at once with its name. Unlike them, an updater is not chosen in the
settings: every installed updater runs.

**When it is called.** Once per commit that wrote data: after each unit
of days (ADR 0021) the GNSS phase wrote at least one receiver-day for,
and after each unit the VOD phase committed. A unit that only skipped
stored files calls nothing. The call comes after the commit, in the main
process, so the source store holds the data whatever the updater does.

**What it gets.** A frozen `StoreCommit`: the site, which store (`gnss`
or `vod`), the store's location, the snapshot ID after the commit, and
the days and groups the commit wrote. The updater opens that snapshot
read-only and writes only its own store. It is not handed canvodpy's
store object, which would let it write to the source store. With
concurrent runs (ADR 0026) the snapshot of a GNSS unit is the branch tip
after the unit, which can hold another run's commits too; an updater
must not assume the snapshot holds only the days it is given.

**When it fails.** The exception is logged with the updater's entry
point name and package (`derived_store_update_failed`); the other
updaters still run and the run goes on with the next unit. At the end,
`canvodpy run` names the failed updates and exits with code 3, as for
failed receiver-days; `process_day` and `calculate_vod` raise so that
Airflow retries the task; `Pipeline.failed_updates` and
`VodComputer.failed_updates` list them. A later run calls updaters only
for the days it writes: an updater that must cover every day catches up
by itself, for example by comparing its store with the source store.

With no updater installed, a run does exactly what it did before, and the
run history is unchanged: failed updates are logged and reported, not
recorded in the run history.

## Considered options

- **One call per day.** A unit commits several days at once; calling per
  day repeats the same snapshot and splits work an updater would rather
  do once.
- **Passing the store object.** Easier for plugin authors, but nothing
  would stop an updater from writing to the GNSS or VOD store.
- **Stopping the run on a failing updater.** One broken plugin would halt
  the processing of the source stores, which are the primary data.
- **Only logging a failure.** Derived stores would lag behind without a
  signal to the user or to Airflow.
