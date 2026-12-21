---
title: What's new
description: The changes canVODpy v2.0.0, v1.1.0 and v1.0.0 bring, by area
---

# What's new

## v2.0.0

The release notebook shows each change.

[Open the release notebook](https://molab.marimo.io/github/TUW-GEO/canvodpy/blob/main/release-notes/v2.0.0.py){ .md-button .md-button--primary }
[View it on GitHub](https://github.com/TUW-GEO/canvodpy/blob/main/release-notes/v2.0.0.py){ .md-button }

!!! warning "Upgrading from 0.x or 1.x?"

    A v2.0.0 run refuses a store written with canVODpy 0.x or 1.x until
    `canvodpy store migrate SITE` has moved it, and code left over from
    development is removed. [Upgrading](guides/upgrading.md) has the
    commands, the removed code and settings, and what replaces each. A
    store with `sids.mode: all` keeps the signals it holds: the migration
    records them as `sids.mode: custom`.

<div class="grid cards" markdown>

-   :fontawesome-solid-database: &nbsp; **Stores**

    ---

    - Several runs may write one store at the same time; each data group
      keeps the summary of its own data
    - Several machines can share a site's work on one store on S3
      (`canvodpy run --distributed`): each claims a receiver, then a VOD
      analysis, and days in the store, and takes over the work of a
      machine that stopped
      ([Distributed runs](guides/s3.md#distributed-runs))
    - Log-book rows of a distributed run carry the machine's name
    - The store keeps the stale time of claims, so every machine judges
      claims alike; `canvodpy store amend` changes it
    - Every log-book row records the canvodpy release that wrote it
      (`canvodpy_version`)
    - Maintenance of a store on S3 takes a claim, so two machines never
      expire or collect garbage at once, and waits until no run writes
      the store; no run commits a write session older than one day
      ([ADR 0030](adr/0030-maintenance-claims-a-store-on-s3.md))
    - canVODpy requires Icechunk 2.4.2 or later and stays below
      Icechunk 3, whose new store format Icechunk 2 can't read
    - A gridded store holds its grid, next to the cell IDs it assigned
    - `grids` and `canvod` are reserved names for receivers and VOD
      analyses
    - The log books hold no absolute local path: a file by its path
      below the site's data root, the GNSS store by its id and UUID;
      `canvodpy store migrate` rewrites older rows
    - The root group holds the ACDD attributes the settings can give:
      the site as `geospatial_bounds`, `project` and `acknowledgement`
      from the funding, `publisher_email`, `source`; the
      recommendations left are ones you can follow
    - Icechunk's warnings and errors are in the run's log files, with
      the run's ID, no longer only in the terminal
    - A store can be marked read-only, with a reason
      (`canvodpy store read-only`); every write is then refused, and
      `store info` shows the status. The reference stores are read-only
    - Requests to a bucket name canVODpy and what opened the store, for
      the bucket's access logs ([Stores on S3](guides/s3.md))

    [:octicons-arrow-right-24: Storage](packages/store/overview.md)

-   :fontawesome-solid-satellite-dish: &nbsp; **Signals**

    ---

    - GLONASS R25 to R30, QZSS L1C/B, NavIC L1, and the RINEX 4.02 codes
      of GPS and BeiDou: 5013 SIDs instead of 4429
    - SBF files keep BeiDou B2I
    - SBAS satellites from NMEA files get their RINEX names (NMEA 33 is
      `S20`)
    - GLONASS G1 and G2 cover the P code
    - SBF files can give the GLONASS FDMA signals per band `G1_FDMA` and
      `G2_FDMA` (`aggregate_glonass_fdma: false`), as RINEX files
    - A page written from the code lists every band and code

    [:octicons-arrow-right-24: Supported signals](packages/readers/signals.md)

-   :fontawesome-solid-cloud-arrow-down: &nbsp; **Orbits and clocks**

    ---

    - When ESA lacks a COD final file or can't be reached, canVODpy
      downloads it from CODE's own server, which needs no account, before
      it tries NASA CDDIS
    - A server that can't be reached is passed over like one that lacks
      the file
    - A server in the product registry may be HTTPS, with its own path

    [:octicons-arrow-right-24: Product registry](packages/auxiliary/products.md#registry-format)

-   :fontawesome-solid-broom: &nbsp; **Removed code**

    ---

    - What was deprecated in v1.x is removed. Calling it, importing a
      removed module or passing a removed argument raises an error that
      names the replacement
    - Removed settings make the settings file fail to load, with the
      same kind of message
    - The RINEX and NMEA readers raise their own errors for a file they
      can't read, no longer a plain `ValueError`
    - A store refusal stops the run instead of failing only the day;
      `ContentSettingsError` and `TimeEncodingError` are no longer a
      `ValueError`

    [:octicons-arrow-right-24: Removed in v2.0.0](guides/upgrading.md#removed-in-v200)

</div>

The full list is in the
[changelog](https://github.com/TUW-GEO/canvodpy/blob/main/CHANGELOG.md).

## v1.1.0

The release notebook shows each change, on the demo data where it can.

[Open the release notebook](https://molab.marimo.io/github/TUW-GEO/canvodpy/blob/main/release-notes/v1.1.0.py){ .md-button .md-button--primary }
[View it on GitHub](https://github.com/TUW-GEO/canvodpy/blob/main/release-notes/v1.1.0.py){ .md-button }

!!! warning "A store created with v1.0.0"

    The orbits are now interpolated with a polynomial of degree 10 by
    default. A store created with v1.0.0 records the cubic Hermite spline
    and refuses runs with the new method: set
    `processing.aux_data.sp3_interpolation: hermite` to keep writing to it,
    or write to a new store
    ([Interpolation methods](packages/auxiliary/interpolation.md)).

<div class="grid cards" markdown>

-   :fontawesome-solid-satellite: &nbsp; **Broadcast ephemeris for RINEX**

    ---

    - `ephemeris_source: broadcast` takes the satellite positions from the
      receiver's RINEX 3.04/3.05 navigation files (`nav_directory`)
    - The ephemeris source `final` is now called `precise`; `final` warns
      until v2.0.0
    - Every run names the satellites it observed without a position

    [:octicons-arrow-right-24: Ephemeris sources](packages/readers/ephemeris-sources.md)

-   :fontawesome-solid-terminal: &nbsp; **Command line**

    ---

    - `canvodpy store log --path` shows the history of any store; `--svg` and
      `--plain` draw it as an image or as plain text
    - `canvodpy logs collect` copies the logs and the run history to send on
    - `canvodpy config validate` checks chosen days and names the days
      without files
    - Colors that follow the terminal, `--help-all`, a dashboard button
      that shuts the dashboard down

    [:octicons-arrow-right-24: Command line](api/cli.md)

-   :fontawesome-solid-play: &nbsp; **Runs**

    ---

    - The days of a unit are prepared in the worker processes, several at
      a time
    - The memory budget counts preparing a day and computing its VOD per
      worker
    - SBAS satellites of SBF files keep their signals; RINEX 2.11 epochs
      that end early are left out
    - Broadcast runs take the leap seconds of GLONASS records from the
      navigation file's header, so they don't wait for a canVODpy update
      after each IERS Bulletin C

    [:octicons-arrow-right-24: Parallel processing](guides/parallel-processing.md)

</div>

The full list is in the
[changelog](https://github.com/TUW-GEO/canvodpy/blob/main/CHANGELOG.md).

## v1.0.0

!!! warning "Upgrading from 0.x?"

    Stores written with canVODpy 0.x must be migrated before a v1.0.0 run
    writes to them. [Upgrading](guides/upgrading.md) has the
    commands, the changed settings and what is deprecated.

<div class="grid cards" markdown>

-   :fontawesome-solid-terminal: &nbsp; **A complete command line**

    ---

    - `canvodpy run`, `vod` and `vod-reconcile` process data and compute VOD
    - `canvodpy config` creates, checks, shows and explains the settings
    - `canvodpy store` lists, inspects, maintains, migrates and amends stores
    - `canvodpy stac`, `doctor` and `dashboard`

    [:octicons-arrow-right-24: Command line](api/cli.md)

-   :fontawesome-solid-play: &nbsp; **Runs**

    ---

    - One site per run; `--update-to-latest` for scheduled runs
    - A memory budget sizes the workers and the units of days a run
      commits at once; the next unit is read while VOD is computed
    - Each file's day comes from its name, in any folder layout
    - Warnings about files a run doesn't process and incomplete
      receiver-days
    - Airflow tasks run the same code as `canvodpy run`

    [:octicons-arrow-right-24: Command line and Python](guides/api-levels.md)

-   :fontawesome-solid-database: &nbsp; **Stores**

    ---

    - Day blocks: processing a day again writes only into that day's
      slots; no other day is touched
    - Content settings fixed when a store is created; runs with other
      settings are refused
    - Compare two stores within fixed tolerances
    - Migrate the stores of a 0.x site with one command
    - Stores on S3 (experimental)

    [:octicons-arrow-right-24: Storage](packages/store/overview.md)

-   :fontawesome-solid-fingerprint: &nbsp; **Metadata and catalogs**

    ---

    - Store metadata after DataCite and ACDD, checked against the
      standards
    - A STAC catalog of all stores; releases tag every store
    - Amend a store's description, with a reason
    - `record_machine: false` keeps the computer out of published stores

    [:octicons-arrow-right-24: Store metadata](packages/store-metadata/overview.md)

-   :fontawesome-solid-sliders: &nbsp; **Settings**

    ---

    - Settings and naming recipes from a GitHub link
    - `canvodpy config init --from-store` writes the settings of a store
    - `canvodpy config validate` also checks the receiver data
    - `canvodpy config explain` says what a setting means
    - Preprocessing is applied when set, and recorded in the store

    [:octicons-arrow-right-24: Configuration](guides/configuration.md)

-   :fontawesome-solid-chart-line: &nbsp; **Run history and dashboard**

    ---

    - Every run records itself, its stage timings and its resource use
    - A dashboard shows each run, the sites, and compares runs

    [:octicons-arrow-right-24: Diagnostics](guides/diagnostics.md#the-run-history)

-   :fontawesome-solid-plug: &nbsp; **Extending canVODpy**

    ---

    - Your own readers and VOD calculators, from installed packages
    - Interactive hemisphere selectors for notebooks
    - A public mapping between RINEX observation codes and signal IDs

    [:octicons-arrow-right-24: Plugins](guides/plugins.md)

-   :fontawesome-solid-download: &nbsp; **Demo data**

    ---

    - `canvodpy.demo_data()` downloads the demo day, or its stores, checked
      by sha256
    - Notebooks that run in the browser

    [:octicons-arrow-right-24: Notebooks](https://canvodpy.eu/notebooks/)

</div>

The full list is in [Upgrading](guides/upgrading.md#new-in-v100)
and the [changelog](https://github.com/TUW-GEO/canvodpy/blob/main/CHANGELOG.md).
