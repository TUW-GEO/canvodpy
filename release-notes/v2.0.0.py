# /// script
# requires-python = ">=3.14"
# dependencies = [
#   "canvodpy==2.0.0",
#   "marimo>=0.23.9",
# ]
#
# [tool.marimo.opengraph]
# title = "canVODpy v2.0.0"
# description = "What canVODpy v2.0.0 brings, and how to use it."
# ///

import marimo

__generated_with = "0.25.2"
app = marimo.App(
    width="medium",
    app_title="canVODpy v2.0.0",
)


@app.cell
def _():
    import marimo as mo

    return (mo,)


@app.cell
def _(mo):
    mo.md(r"""
    <p align="center">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/TUW-GEO/canvodpy/main/docs/assets/logo/canvodpy_logo_dark_mode.svg">
        <img src="https://raw.githubusercontent.com/TUW-GEO/canvodpy/main/docs/assets/logo/canvodpy_logo_bright_mode.svg" alt="canVODpy logo" width="280">
      </picture>
    </p>

    # canVODpy v2.0.0

    [![Open in molab](https://marimo.io/molab-shield.svg)](https://molab.marimo.io/github/TUW-GEO/canvodpy/blob/main/release-notes/v2.0.0.py)

    Several runs may now write one store at the same time, and canvodpy
    reads more signals: GLONASS R25 to R30, QZSS L1C/B, the RINEX 4.02
    codes of GPS and BeiDou, and NavIC L1. What was deprecated in v1.x is
    removed.

    ```bash
    uv add canvodpy==2.0.0
    ```

    Stores written with canVODpy 1.x must be moved once before a v2.0.0
    run writes to them: [Upgrading](https://canvodpy.eu/guides/upgrading/)
    has the steps. The full list of changes is in the
    [changelog](https://github.com/TUW-GEO/canvodpy/blob/v2.0.0/CHANGELOG.md).

    ---
    """)
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## Move your stores once

    One command per site moves the stores of canVODpy 0.x and 1.x to the
    form of v2.0.0. It shows the steps first and asks once:

    ```bash
    canvodpy store migrate SITE --dry-run   # the steps, nothing changed
    canvodpy store migrate SITE
    ```

    For a 1.x store it takes two or three steps and leaves the data as
    they are:

    - Each data group gets the summary of its own data; the root group
      keeps only the copy of the repository metadata.
    - The log books no longer hold absolute local paths, which name the
      user and folders of the computer that wrote the store: each file
      gets its path below the site's data root, and the VOD log book names
      the GNSS store by its id and UUID. Older snapshots keep the paths:
      expire them (`canvodpy store maintain`) before you publish a store.
    - A store with `sids.mode: all` records the signals it holds as
      `sids.mode: custom` (next section).

    Upgrade every machine that writes to a store before you move it:
    canVODpy 1.x can't commit to a moved store.

    More: [Upgrading](https://canvodpy.eu/guides/upgrading/).
    """)
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## New signals

    | System | SIDs | Note |
    |---|---|---|
    | GLONASS | `R25` to `R30` on every band and code | v1.1 dropped these satellites without a message |
    | GLONASS | `Rxx\|G1_FDMA\|…`, `Rxx\|G2_FDMA\|…` from SBF files | with `aggregate_glonass_fdma: false`, as RINEX; v1.x refused it for SBF |
    | QZSS | `Jxx\|L1\|E` (L1C/B) | SBF signal 38; v1.1 dropped it |
    | GPS | `Gxx\|L1\|R`, `Gxx\|L2\|R` (M code) | RINEX 4.02 |
    | BeiDou | `Cxx\|B1C\|S`, `L`, `Z` (B1A); `Cxx\|B3I\|D`, `P`, `Z` (B3A) | RINEX 4.02 |
    | BeiDou | `Cxx\|B2b\|I` from SBF files (B2I) | v1.1 dropped SBF B2I |
    | NavIC | `Ixx\|L1\|D`, `P`, `X` | RINEX 4.02 |
    | SBAS | RINEX names from NMEA files (NMEA 33 is `S20`) | v1.x named NMEA 33 `S01` |

    The GLONASS G1 and G2 bands now cover the P code as well as C/A, so
    `freq_min` and `freq_max` of their SIDs change in new groups. A file's
    signals that canvodpy doesn't know are dropped, and the run names them
    (`DroppedSignalsWarning`).

    More: [Supported signals](https://canvodpy.eu/packages/readers/signals/),
    a page written from the code that lists every band and code.
    """)
    return


@app.cell
def _():
    from collections import Counter

    import numpy as np
    import xarray as xr

    from canvod.readers.preprocessing import pad_to_global_sid

    # One SID padded to the global list: every SID sids.mode: all keeps
    _one = xr.Dataset(
        {"SNR": (("epoch", "sid"), np.zeros((1, 1)))},
        coords={"epoch": [0], "sid": ["G01|L1|C"]},
    )
    _sids = [str(s) for s in pad_to_global_sid(_one).sid.values]
    _per_system = Counter(s[0] for s in _sids)

    print("SIDs in the global list:", len(_sids))
    for _system, _count in sorted(_per_system.items()):
        print(f"  {_system}: {_count}")
    return


@app.cell
def _(mo):
    mo.md(r"""
    ### Stores with `sids.mode: all`

    `sids.mode: all`, the default, keeps every signal of the global list:
    5013 SIDs in v2.0.0, 4429 in v1.1.0. A store keeps the SID labels of a
    group once for all its data, so `canvodpy store migrate` records the
    SIDs such a store holds as `sids.mode: custom`. After it, take the
    `sids` section of the store's settings into your settings file:

    ```bash
    canvodpy config init --from-store <store>
    ```

    The new signals stay out of that store. To keep them, write to a new
    store and build it again from the raw files; that also brings back
    R25 to R30 and the BeiDou B2I of SBF files.
    """)
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## Several runs write one store at the same time

    Runs that write different receivers, or different days, may now
    commit to one store at the same time: on S3 from any computer, and on
    a local folder from this one. A store on a network mount is still
    written from one computer only. Each data group keeps the summary of
    its own data, so a commit of data no longer touches the root group,
    and a commit that loses a race is rebased onto the other run's commit.

    More: [How a run writes](https://canvodpy.eu/packages/store/overview/#how-a-run-writes).
    """)
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## A gridded store holds its grid

    A run with grid assignment writes the grid into the GNSS store and the
    VOD store, at `grids/<grid_name>`, next to the `cell_id_<grid_name>` it
    assigned. `canvod.store.load_grid` reads it back whole. A gridded store
    written before gets its grid with the next gridded run, or with
    `canvod.store.add_grid`.

    `grids` and `canvod` are now reserved: the settings refuse a receiver
    or VOD analysis with one of these names.

    More: [Grids and analysis results](https://canvodpy.eu/packages/store/overview/#grids-and-analysis-results).
    """)
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## Removed code

    What was deprecated in v1.x is removed. A removed function, module or
    argument raises `RemovedError`, which names its replacement:
    """)
    return


@app.cell
def _():
    from canvod.utils.tools import RemovedError

    try:
        import canvodpy.functional
    except RemovedError as _error:
        print(f"RemovedError: {_error}")
    return


@app.cell
def _(mo):
    mo.md(r"""
    Removed settings make the settings file fail to load, with the same
    kind of message. The full list:
    [Removed in v2.0.0](https://canvodpy.eu/guides/upgrading/#removed-in-v200).
    """)
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## Reader errors

    The RINEX and NMEA readers no longer raise a plain `ValueError` for a
    file they can't read. They raise their own errors (`RinexError`,
    `NmeaError` and their subclasses) or pydantic's `ValidationError`, and
    name the file. A RINEX 3 file whose epoch falls in month 13:
    """)
    return


@app.cell
def _():
    import tempfile
    from pathlib import Path

    from canvod.readers.gnss_specs.exceptions import RinexError
    from canvod.readers.rinex.v3_04 import Rnxv3Obs

    def _line(body, label):
        return f"{body:<60}{label}\n"

    _folder = Path(tempfile.mkdtemp())
    _path = _folder / "FANA01INK_R_20250010000_15M_05S_AA.rnx"
    _path.write_text(
        _line("     3.04           OBSERVATION DATA    G", "RINEX VERSION / TYPE")
        + _line(
            f"{'canvodpy':<20}{'JRRT':<20}20250101 000000 UTC", "PGM / RUN BY / DATE"
        )
        + _line("FANA", "MARKER NAME")
        + _line("G    1 S1C", "SYS / # / OBS TYPES")
        + _line(
            "  2025     1     1     0     0    0.0000000     GPS", "TIME OF FIRST OBS"
        )
        + _line("", "END OF HEADER")
        + "> 2025 13 01 00 00  0.0000000  0  1\n"
        + "G01        45.000\n"
    )
    try:
        Rnxv3Obs(fpath=_path, completeness_mode="off").to_ds()
    except RinexError as _error:
        print(f"{type(_error).__name__}: {_error}".replace(str(_folder) + "/", ""))
    return


if __name__ == "__main__":
    app.run()
