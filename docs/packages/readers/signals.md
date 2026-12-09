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

Band numbers and codes follow [RINEX 4.02](https://files.igs.org/pub/data/format/rinex_4.02.pdf){:target="_blank"},
the tables named per system below. Frequencies and bandwidths come from
the documents named there; `constellations.py` cites their sections.

A store with `sids.mode: all` holds every SID of this list. When a
release adds signals, such a store refuses writes until you choose
what to do: see [Upgrading](../../guides/upgrading.md).

The global list holds **5013 SIDs**. RINEX 2 files add codes the format can't resolve, in lowercase (`p`, `l`, `u`); they are counted here but not listed in the tables ([RINEX v2.11](rinex-v2-format.md)).

## GPS

- System letter `G`, satellites `G01`–`G32` (32)
- Codes from [RINEX 4.02](https://files.igs.org/pub/data/format/rinex_4.02.pdf), Table 10
- Frequencies and bandwidths from IS-GPS-200N and IS-GPS-705J
- 960 SIDs

| RINEX band | Band | Center (MHz) | Bandwidth (MHz) | Codes |
|---|---|---|---|---|
| 1 | `L1` | 1575.42 | 30.69 | `C`, `S`, `L`, `X`, `P`, `W`, `Y`, `M`, `N`, `R` |
| 2 | `L2` | 1227.6 | 30.69 | `C`, `D`, `S`, `L`, `X`, `P`, `W`, `Y`, `M`, `N`, `R` |
| 5 | `L5` | 1176.45 | 24 | `I`, `Q`, `X` |

## GLONASS

- System letter `R`, satellites `R01`–`R30` (30)
- Codes from [RINEX 4.02](https://files.igs.org/pub/data/format/rinex_4.02.pdf), Table 11
- Frequencies and bandwidths from the GLONASS FDMA ICD 5.1, the CDMA ICD L1, L2, and L3 1.0, and ITU-R M.1787-1
- 450 SIDs

| RINEX band | Band | Center (MHz) | Bandwidth (MHz) | Codes |
|---|---|---|---|---|
| 3 | `G3` | 1202.025 | 20.46 | `I`, `Q`, `X` |
| 4 | `G1a` | 1600.995 | 4.092 | `A`, `B`, `X` |
| 6 | `G2a` | 1248.06 | 4.092 | `A`, `B`, `X` |
| 1 | `G1` | 1601.71875 | 17.5325 | `C`, `P` |
| 2 | `G2` | 1245.78125 | 15.9075 | `C`, `P` |

G1 and G2 are FDMA bands: each satellite sends on its own channel. They
are kept as one band each, wide enough for every channel of the plan in
force and for the P code.

## Galileo

- System letter `E`, satellites `E01`–`E36` (36)
- Codes from [RINEX 4.02](https://files.igs.org/pub/data/format/rinex_4.02.pdf), Table 12
- Frequencies and bandwidths from the Galileo OS SIS ICD 2.1
- 864 SIDs

| RINEX band | Band | Center (MHz) | Bandwidth (MHz) | Codes |
|---|---|---|---|---|
| 1 | `E1` | 1575.42 | 24.552 | `A`, `B`, `C`, `X`, `Z` |
| 5 | `E5a` | 1176.45 | 20.46 | `I`, `Q`, `X` |
| 7 | `E5b` | 1207.14 | 20.46 | `I`, `Q`, `X` |
| 6 | `E6` | 1278.75 | 40.92 | `A`, `B`, `C`, `X`, `Z` |
| 8 | `E5` | 1191.795 | 51.15 | `I`, `Q`, `X` |

## SBAS

- System letter `S`, satellites `S01`–`S99` (99)
- Codes from [RINEX 4.02](https://files.igs.org/pub/data/format/rinex_4.02.pdf), Table 13
- Frequencies and bandwidths from IS-GPS-200N and IS-GPS-705J
- 495 SIDs

| RINEX band | Band | Center (MHz) | Bandwidth (MHz) | Codes |
|---|---|---|---|---|
| 1 | `L1` | 1575.42 | 30.69 | `C` |
| 5 | `L5` | 1176.45 | 24 | `I`, `Q`, `X` |

## QZSS

- System letter `J`, satellites `J01`–`J10` (10)
- Codes from [RINEX 4.02](https://files.igs.org/pub/data/format/rinex_4.02.pdf), Table 14
- Frequencies and bandwidths from IS-QZSS-PNT-006 and IS-QZSS-L6-008
- 200 SIDs

| RINEX band | Band | Center (MHz) | Bandwidth (MHz) | Codes |
|---|---|---|---|---|
| 1 | `L1` | 1575.42 | 30.69 | `C`, `E`, `S`, `L`, `X`, `Z` |
| 2 | `L2` | 1227.6 | 30.69 | `S`, `L`, `X` |
| 5 | `L5` | 1176.45 | 24 | `I`, `Q`, `X`, `D`, `P`, `Z` |
| 6 | `L6` | 1278.75 | 42 | `S`, `L`, `X`, `E`, `Z` |

## BeiDou

- System letter `C`, satellites `C01`–`C63` (63)
- Codes from [RINEX 4.02](https://files.igs.org/pub/data/format/rinex_4.02.pdf), Table 15
- Frequencies and bandwidths from the BeiDou ICD of B1I, B1C, B2a, B2b, and B3I, and the BDS OS ICD 2.1
- 1890 SIDs

| RINEX band | Band | Center (MHz) | Bandwidth (MHz) | Codes |
|---|---|---|---|---|
| 2 | `B1I` | 1561.098 | 4.092 | `I`, `Q`, `X` |
| 1 | `B1C` | 1575.42 | 32.736 | `D`, `P`, `X`, `S`, `L`, `Z`, `A`, `N` |
| 5 | `B2a` | 1176.45 | 20.46 | `D`, `P`, `X` |
| 7 | `B2b` | 1207.14 | 20.46 | `I`, `Q`, `X`, `D`, `P`, `Z` |
| 6 | `B3I` | 1268.52 | 20.46 | `I`, `Q`, `X`, `D`, `P`, `Z`, `A` |
| 8 | `B2` | 1191.795 | 51.15 | `D`, `P`, `X` |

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

## NavIC

- System letter `I`, satellites `I01`–`I14` (14)
- Codes from [RINEX 4.02](https://files.igs.org/pub/data/format/rinex_4.02.pdf), Table 16
- Frequencies and bandwidths from the IRNSS SPS ICD 1.1 and the NavIC SPS ICD L1 1.0
- 154 SIDs

| RINEX band | Band | Center (MHz) | Bandwidth (MHz) | Codes |
|---|---|---|---|---|
| 1 | `L1` | 1575.42 | 24 | `D`, `P`, `X` |
| 5 | `L5` | 1176.45 | 24 | `A`, `B`, `C`, `X` |
| 9 | `S` | 2492.028 | 16.5 | `A`, `B`, `C`, `X` |
