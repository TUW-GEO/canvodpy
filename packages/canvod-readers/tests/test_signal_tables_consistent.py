"""Every signal table agrees with the one band table in constellations.py.

The SBF and NMEA readers name signals by hand, ``validation_constants``
checks RINEX header codes, and ``bands.py`` groups overlapping bands. A name
that is not in the constellation classes is dropped when a dataset is padded
to the global signal list (#719). These tests keep the tables in step, and
check the constellation classes against the IGS satellite metadata (SINEX).
"""

from __future__ import annotations

import numpy as np
import pytest
import xarray as xr

from canvod.readers.gnss_specs.bands import Bands
from canvod.readers.gnss_specs.constellations import (
    BEIDOU,
    GALILEO,
    GLONASS,
    GPS,
    IRNSS,
    QZSS,
    SBAS,
)
from canvod.readers.gnss_specs.glonass_fdma import glonass_fdma_frequency_hz
from canvod.readers.gnss_specs.satellite_catalog import (
    _FALLBACK_SNX,
    SatelliteCatalog,
)
from canvod.readers.gnss_specs.signals import SignalIDMapper
from canvod.readers.gnss_specs.validation_constants import VALID_OBS_CODES
from canvod.readers.nmea.v4_00 import DEFAULT_NMEA_BAND_MAP, UBLOX_SIGNAL_ID_MAP
from canvod.readers.preprocessing import DroppedSignalsWarning, pad_to_global_sid
from canvod.readers.sbf._registry import SIGNAL_TABLE

_SYSTEMS = {
    "G": GPS(),
    "R": GLONASS(),
    "E": GALILEO(),
    "C": BEIDOU(),
    "J": QZSS(),
    "S": SBAS(),
    "I": IRNSS(),
}


def _in_global_list(system: str, band: str, code: str) -> bool:
    constellation = _SYSTEMS[system]
    return band in constellation.BANDS.values() and code in (
        constellation.BAND_CODES.get(band, [])
    )


# ---------------------------------------------------------------------------
# Reader tables
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "signal",
    [s for s in SIGNAL_TABLE.values() if s.system != "L"],  # L-Band MSS: no GNSS
    ids=lambda s: f"{s.number}-{s.system}-{s.signal_type}",
)
def test_sbf_signal_is_in_the_global_list(signal) -> None:
    assert _in_global_list(signal.system, signal.band, signal.code), (
        f"SBF signal {signal.number} ({signal.system} {signal.signal_type}) "
        f"is named {signal.band}|{signal.code}, which the constellation "
        "classes do not have"
    )


@pytest.mark.parametrize(
    "signal",
    [s for s in SIGNAL_TABLE.values() if s.system != "L"],
    ids=lambda s: f"{s.number}-{s.system}-{s.signal_type}",
)
def test_sbf_rinex_code_matches_band_and_code(signal) -> None:
    number = signal.rinex_obs[0]
    attribute = signal.rinex_obs[1]
    assert attribute == signal.code
    assert _SYSTEMS[signal.system].BANDS.get(number) == signal.band


_NMEA_ROWS = [
    (system, band, code) for system, (band, code) in DEFAULT_NMEA_BAND_MAP.items()
] + [
    (system, band, code)
    for system, ids in UBLOX_SIGNAL_ID_MAP.items()
    for band, code in ids.values()
]


@pytest.mark.parametrize(("system", "band", "code"), _NMEA_ROWS)
def test_nmea_signal_is_in_the_global_list(system, band, code) -> None:
    assert _in_global_list(system, band, code)


# ---------------------------------------------------------------------------
# Band tables derived from constellations.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("aggregate", [True, False])
def test_overlap_groups_name_existing_bands(aggregate: bool) -> None:
    bands = Bands(aggregate_glonass_fdma=aggregate)
    for group, names in bands.OVERLAPPING_GROUPS.items():
        missing = [n for n in names if n not in bands.BAND_PROPERTIES]
        assert not missing, f"{group} names unknown bands {missing}"


@pytest.mark.parametrize("system", sorted(_SYSTEMS))
def test_validation_constants_are_the_constellation_bands(system: str) -> None:
    constellation = _SYSTEMS[system]
    table = VALID_OBS_CODES[system]
    assert set(table) == set(constellation.BANDS)
    for number, spec in table.items():
        name = constellation.BANDS[number]
        props = constellation.BAND_PROPERTIES[name]
        assert spec["name"] == name
        assert spec["frequency"] == props["freq"].to("MHz").magnitude
        assert spec["bandwidth"] == props["bandwidth"].to("MHz").magnitude
        assert spec["codes"] == {
            c for c in constellation.BAND_CODES[name] if c.isupper()
        }


# ---------------------------------------------------------------------------
# IGS satellite metadata (SINEX)
# ---------------------------------------------------------------------------

#: GIOVE-A/B (E51, E52), test satellites retired in 2012.
_GIOVE = {"E51", "E52"}


@pytest.fixture(scope="module")
def catalog() -> SatelliteCatalog:
    return SatelliteCatalog.from_file(_FALLBACK_SNX)


def test_every_sinex_prn_is_in_the_static_lists(catalog: SatelliteCatalog) -> None:
    missing = sorted(
        {
            a.prn
            for a in catalog.prn_assignments
            if a.prn[0] in _SYSTEMS
            and a.prn not in _GIOVE
            and a.prn not in _SYSTEMS[a.prn[0]].svs
        }
    )
    assert not missing, f"PRNs of the IGS satellite metadata not modelled: {missing}"


def test_every_sinex_glonass_channel_has_a_frequency(
    catalog: SatelliteCatalog,
) -> None:
    channels = sorted({c.channel for c in catalog.frequency_channels})
    assert min(channels) < 0 < max(channels)  # both plans present
    glonass_fdma_frequency_hz("G1", channels)
    glonass_fdma_frequency_hz("G2", channels)


def test_glonass_slot_beyond_24_survives_padding() -> None:
    ds = xr.Dataset(
        {"SNR": (("epoch", "sid"), np.full((1, 2), 40.0))},
        coords={
            "epoch": np.array(["2026-12-01"], dtype="datetime64[ns]"),
            "sid": ["R24|G1|C", "R25|G1|C"],
        },
    )
    padded = pad_to_global_sid(ds)
    assert padded["SNR"].sel(sid="R25|G1|C").item() == 40.0


# ---------------------------------------------------------------------------
# Padding says what it drops
# ---------------------------------------------------------------------------


def _dataset(snr: np.ndarray, sids: list[str]) -> xr.Dataset:
    epochs = np.datetime64("2026-12-01", "ns") + np.arange(
        snr.shape[0]
    ) * np.timedelta64(5, "s")
    return xr.Dataset(
        {"SNR": (("epoch", "sid"), snr)},
        coords={"epoch": epochs, "sid": sids},
    )


def test_padding_warns_with_signal_names_and_cell_counts() -> None:
    snr = np.array([[40.0, 41.0, np.nan], [40.0, np.nan, np.nan], [40.0, 42.0, np.nan]])
    ds = _dataset(snr, ["G01|L1|C", "C30|B2I|I", "C31|B2I|I"])
    with pytest.warns(DroppedSignalsWarning, match=r"C30\|B2I\|I \(2\)") as record:
        pad_to_global_sid(ds)
    message = str(record[0].message)
    assert "1 signals" in message
    assert "C31" not in message  # no data, nothing lost


def test_padding_counts_a_nan_sid_label() -> None:
    # A damaged file found by the fuzzer: a NaN label in the sid coordinate.
    sids = np.array(["G01|L1|C", np.nan], dtype=object)
    ds = _dataset(np.full((2, 2), 40.0), sids)  # ty: ignore[invalid-argument-type]
    with pytest.warns(DroppedSignalsWarning, match=r"nan \(2\)"):
        padded = pad_to_global_sid(ds)
    assert padded["SNR"].sel(sid="G01|L1|C").values.tolist() == [40.0, 40.0]


def test_padding_is_silent_when_nothing_is_dropped(recwarn) -> None:
    pad_to_global_sid(_dataset(np.full((2, 1), 40.0), ["G01|L1|C"]))
    assert not [w for w in recwarn if w.category is DroppedSignalsWarning]


def test_keep_sids_filter_is_not_a_drop(recwarn) -> None:
    ds = _dataset(np.full((2, 2), 40.0), ["G01|L1|C", "G02|L1|C"])
    pad_to_global_sid(ds, keep_sids=["G01|L1|C"])
    assert not [w for w in recwarn if w.category is DroppedSignalsWarning]


def test_historical_glonass_channels_are_accepted() -> None:
    # Channel 24 (1994-1999, R760) and 13 (R764), Metadata SINEX 1.10, 3.3
    assert float(glonass_fdma_frequency_hz("G1", 24)) == 1602.0e6 + 24 * 0.5625e6
    assert float(glonass_fdma_frequency_hz("G2", 13)) == 1246.0e6 + 13 * 0.4375e6


# ---------------------------------------------------------------------------
# RINEX 4.02 observation codes (Tables 10 to 16)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("system", "band", "code"),
    [
        ("G", "L1", "R"),  # M code, RMP antenna (Table 10)
        ("G", "L2", "R"),
        ("J", "L1", "E"),  # C/B (Table 14)
        *[("C", "B1C", c) for c in "SLZ"],  # B1A (Table 15)
        *[("C", "B3I", c) for c in "DPZ"],  # B3A (Table 15)
        *[("C", "B1C", c) for c in "AN"],  # RINEX 3.04 B1A and codeless
        ("C", "B3I", "A"),  # RINEX 3.04 B3A
    ],
)
def test_rinex_4_02_code_is_in_the_global_list(system, band, code) -> None:
    assert _in_global_list(system, band, code)


def test_navic_l1_keeps_its_own_bandwidth() -> None:
    # RINEX 4.02 Table 16 names it L1, like GPS L1; NavIC L1 ICD v1.0 Table 1
    ds = _dataset(np.full((1, 2), 40.0), ["G01|L1|C", "I01|L1|D"])
    ds = ds.assign_coords(
        freq_center=("sid", [np.nan, np.nan]),
        freq_min=("sid", [np.nan, np.nan]),
        freq_max=("sid", [np.nan, np.nan]),
    )
    padded = pad_to_global_sid(ds)
    width = padded.freq_max - padded.freq_min
    assert width.sel(sid="I01|L1|D").item() == pytest.approx(24.0)
    assert width.sel(sid="G01|L1|C").item() == pytest.approx(30.69)
    assert padded.freq_center.sel(sid="I01|L1|D").item() == pytest.approx(1575.42)


def test_glonass_bands_cover_the_p_code() -> None:
    # ITU-R M.1787-1: P code chip rate 5.11 MHz, 10.2 MHz per channel
    mapper = SignalIDMapper()
    for band in ("G1", "G2"):  # channels -7 ... +6 in force
        low = float(glonass_fdma_frequency_hz(band, -7)) / 1e6 - 5.11
        high = float(glonass_fdma_frequency_hz(band, 6)) / 1e6 + 5.11
        center = mapper.get_band_frequency(band, "R")
        half = mapper.get_band_bandwidth(band, "R") / 2
        assert center - half == pytest.approx(low)
        assert center + half == pytest.approx(high)
