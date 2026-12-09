"""Write the page of supported signals from the constellation models.

The page lists, per GNSS, every band canvodpy knows with its RINEX band
number, center frequency, bandwidth and codes, the satellites, and the
number of signal IDs (SIDs) in the global list that ``sids.mode: all``
stores hold. It is written from ``canvod.readers.gnss_specs``, so it
can't drift from the code.

Usage: ``python scripts/signals_docs.py`` writes
``docs/packages/readers/signals.md``; ``python scripts/signals_docs.py
--check`` exits non-zero if that page differs from what the code would
write.
"""

from __future__ import annotations

import sys
from pathlib import Path

from canvod.readers.gnss_specs.constellations import (
    BEIDOU,
    GALILEO,
    GLONASS,
    GPS,
    IRNSS,
    QZSS,
    SBAS,
    V2_UNRESOLVED_CODES,
    ConstellationBase,
)
from canvod.readers.gnss_specs.signals import SignalIDMapper

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "docs" / "packages" / "readers" / "signals.md"

RINEX_402 = "https://files.igs.org/pub/data/format/rinex_4.02.pdf"

#: Per system: its name, the RINEX 4.02 table of its observation codes,
#: and the documents its frequencies and bandwidths come from. The
#: docstrings in ``constellations.py`` give the sections and links.
SYSTEMS: dict[str, tuple[str, str, str]] = {
    "G": ("GPS", "Table 10", "IS-GPS-200N and IS-GPS-705J"),
    "R": (
        "GLONASS",
        "Table 11",
        "the GLONASS FDMA ICD 5.1, the CDMA ICD L1, L2, and L3 1.0, and ITU-R M.1787-1",
    ),
    "E": ("Galileo", "Table 12", "the Galileo OS SIS ICD 2.1"),
    "S": ("SBAS", "Table 13", "IS-GPS-200N and IS-GPS-705J"),
    "J": ("QZSS", "Table 14", "IS-QZSS-PNT-006 and IS-QZSS-L6-008"),
    "C": (
        "BeiDou",
        "Table 15",
        "the BeiDou ICD of B1I, B1C, B2a, B2b, and B3I, and the BDS OS ICD 2.1",
    ),
    "I": ("NavIC", "Table 16", "the IRNSS SPS ICD 1.1 and the NavIC SPS ICD L1 1.0"),
}

HEADER = f"""\
---
title: Supported signals
description: Every GNSS band and code canvodpy reads, with its RINEX band number, frequency and bandwidth.
---

<!-- Written by scripts/signals_docs.py from the constellation models in
     packages/canvod-readers/src/canvod/readers/gnss_specs. Don't edit
     this page: change the models and run `just signals-docs`. -->

# Supported signals

A signal ID (SID) names one signal of one satellite: `SV|band|code`, for
example `G01|L1|C`. This page lists every band and code canvodpy keeps.
A file's signals outside this list are dropped, and the run names them
(`DroppedSignalsWarning`).

Band numbers and codes follow [RINEX 4.02]({RINEX_402}){{:target="_blank"}},
the tables named per system below. Frequencies and bandwidths come from
the documents named there; `constellations.py` cites their sections.

A store with `sids.mode: all` holds every SID of this list. When a
release adds signals, such a store refuses writes until you choose
what to do: see [Upgrading](../../guides/upgrading.md).
"""

BEIDOU_NOTE = """\
canvodpy names BeiDou bands by signal, not by the RINEX band label:

| RINEX band | RINEX 4.02 label | canvodpy band |
|---|---|---|
| 2 | B1 (B1I) | `B1I` |
| 1 | B1C, B1A | `B1C` |
| 5 | B2a | `B2a` |
| 7 | B2 (B2I, BDS-2), B2b (BDS-3) | `B2b` |
| 8 | B2 (B2a+B2b) | `B2` |
| 6 | B3, B3A | `B3I` |

B1A and B3A (codes `S`, `L`, `Z` and `D`, `P`, `Z`) are stored under
`B1C` and `B3I`; the RINEX 3.04 codes `A` and `N` are still read.
"""

GLONASS_NOTE = """\
G1 and G2 are FDMA bands: each satellite sends on its own channel. They
are kept as one band each, wide enough for every channel of the plan in
force and for the P code.
"""

NOTES = {"C": BEIDOU_NOTE, "R": GLONASS_NOTE}


def _constellations() -> dict[str, ConstellationBase]:
    return {
        "G": GPS(),
        "R": GLONASS(aggregate_fdma=True),
        "E": GALILEO(),
        "S": SBAS(),
        "J": QZSS(),
        "C": BEIDOU(),
        "I": IRNSS(),
    }


def _svs(svs: list[str]) -> str:
    return f"`{svs[0]}`–`{svs[-1]}` ({len(svs)})"


def _number(value: float | list[float] | None) -> str:
    if value is None:
        return "–"
    if isinstance(value, list):
        return ", ".join(_number(v) for v in value)
    return f"{value:.6f}".rstrip("0").rstrip(".")


def page() -> str:
    """The page as the code would write it."""
    mapper = SignalIDMapper(aggregate_glonass_fdma=True)
    constellations = _constellations()
    missing = set(mapper.SYSTEM_BANDS) - set(SYSTEMS)
    if missing:
        msg = f"systems without a row in SYSTEMS: {sorted(missing)}"
        raise SystemExit(msg)

    total = 0
    sections = []
    for letter, (name, table, documents) in SYSTEMS.items():
        constellation = constellations[letter]
        svs = constellation.svs
        rows = []
        count = 0
        for number, band in mapper.SYSTEM_BANDS[letter].items():
            codes = constellation.BAND_CODES.get(band, ["X"])
            rinex_codes = [c for c in codes if c not in V2_UNRESOLVED_CODES]
            count += len(svs) * len(codes)
            rows.append(
                f"| {number} | `{band}` "
                f"| {_number(mapper.get_band_frequency(band, letter))} "
                f"| {_number(mapper.get_band_bandwidth(band, letter))} "
                f"| {', '.join(f'`{c}`' for c in rinex_codes)} |"
            )
        total += count
        note = NOTES.get(letter)
        sections.append(
            "\n".join(
                [
                    f"## {name}",
                    "",
                    f"- System letter `{letter}`, satellites {_svs(svs)}",
                    f"- Codes from [RINEX 4.02]({RINEX_402}), {table}",
                    f"- Frequencies and bandwidths from {documents}",
                    f"- {count} SIDs",
                    "",
                    "| RINEX band | Band | Center (MHz) | Bandwidth (MHz) | Codes |",
                    "|---|---|---|---|---|",
                    *rows,
                    *(["", note.rstrip()] if note else []),
                ]
            )
        )

    summary = (
        f"The global list holds **{total} SIDs**. RINEX 2 files add codes "
        "the format can't resolve, in lowercase (`p`, `l`, `u`); they are "
        "counted here but not listed in the tables "
        "([RINEX v2.11](rinex-v2-format.md))."
    )
    return HEADER + "\n" + summary + "\n\n" + "\n\n".join(sections) + "\n"


def main() -> int:
    """Write the page, or with ``--check`` compare it with the file."""
    text = page()
    if "--check" in sys.argv[1:]:
        if PAGE.read_text(encoding="utf-8") != text:
            print(
                f"{PAGE.relative_to(ROOT)} differs from the constellation "
                "models: run `just signals-docs`.",
                file=sys.stderr,
            )
            return 1
        return 0
    PAGE.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
