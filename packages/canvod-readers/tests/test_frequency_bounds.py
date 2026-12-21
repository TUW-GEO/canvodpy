"""freq_min and freq_max are computed in one place, the same on every route.

The readers computed the bounds in float64 and cast to float32; the dataset
builder cast center and bandwidth to float32 first. About a third of the
bands then came out one float32 step apart (G01|L1|C: 1560.075 against
1560.0751), so the same signal had two sets of coordinates.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
import xarray as xr

from canvod.readers.base import SignalID
from canvod.readers.builder import sid_coords
from canvod.readers.gnss_specs.signals import SignalIDMapper, frequency_bounds
from canvod.readers.preprocessing import pad_to_global_sid
from canvod.readers.rinex.v3_04 import Rnxv3Obs
from canvod.readers.sbf.reader import SbfReader

_VALID = Path(__file__).parent / "test_data" / "valid"
_RINEX_FILE = (
    _VALID / "rinex_v3_04/01_Rosalia/02_canopy/01_GNSS/01_raw/25001"
    "/ROSA01TUW_R_20250010645_15M_05S_AA.rnx"
)
_SBF_FILE = (
    _VALID / "sbf/01_Rosalia/02_canopy/25001/ROSA01TUW_R_20250010600_15M_05S_AA.sbf"
)

_MAPPER = SignalIDMapper()

# Every band of every system, as (system, band); the first satellite number
# is enough, the bounds depend on system and band only.
_BANDS = sorted(
    {
        (system, band)
        for system, bands in _MAPPER.SYSTEM_BANDS.items()
        for band in bands.values()
        if _MAPPER.get_band_frequency(band, system) is not None
    }
)


def _signal(system: str, band: str) -> SignalID:
    return SignalID(sv=f"{system}01", band=band, code="X")


def test_bounds_are_the_float32_nearest_to_the_true_value() -> None:
    freq_min, freq_max = frequency_bounds(1575.42, 30.69)
    assert np.float32(freq_min) == np.float32(1560.075)
    assert np.float32(freq_max) == np.float32(1590.765)


# Bands the old builder got one float32 step off, with the true bounds
# (center -/+ bandwidth / 2) written out, independent of the code under test.
@pytest.mark.parametrize(
    ("system", "band", "freq_min", "freq_max"),
    [
        ("G", "L1", 1560.075, 1590.765),
        ("C", "B1C", 1559.052, 1591.788),
        ("C", "B2", 1166.22, 1217.37),
        ("E", "E5a", 1166.22, 1186.68),
        ("R", "G2a", 1246.014, 1250.106),
    ],
)
def test_builder_bounds_are_the_true_values(
    system: str, band: str, freq_min: float, freq_max: float
) -> None:
    coords = sid_coords([_signal(system, band)], mapper=_MAPPER)
    assert coords["freq_min"][1][0] == np.float32(freq_min)
    assert coords["freq_max"][1][0] == np.float32(freq_max)


@pytest.mark.parametrize(
    ("center", "bandwidth"), [(math.nan, 2.0), (1575.42, math.nan)]
)
def test_unknown_center_or_bandwidth_gives_nan_bounds(
    center: float, bandwidth: float
) -> None:
    assert all(math.isnan(v) for v in frequency_bounds(center, bandwidth))


def test_unknown_band_gives_nan() -> None:
    assert all(math.isnan(v) for v in _MAPPER.get_band_frequencies("NoSuchBand"))


@pytest.mark.parametrize(("system", "band"), _BANDS)
def test_builder_bounds_match_the_shared_computation(system: str, band: str) -> None:
    coords = sid_coords([_signal(system, band)], mapper=_MAPPER)
    _, freq_min, freq_max, _ = _MAPPER.get_band_frequencies(band, system)
    assert coords["freq_min"][1][0] == np.float32(freq_min)
    assert coords["freq_max"][1][0] == np.float32(freq_max)


def test_padding_gives_the_builder_bounds() -> None:
    """Signals added by padding get the same bounds as built ones."""
    ds = xr.Dataset(
        {"SNR": (("epoch", "sid"), np.full((1, 1), 40.0))},
        coords={
            "epoch": [np.datetime64("2026-12-01", "ns")],
            **sid_coords([SignalID(sv="G01", band="L1", code="C")], mapper=_MAPPER),
        },
    )
    padded = pad_to_global_sid(ds)
    signals = [
        SignalID(sv=s.split("|")[0], band=s.split("|")[1], code=s.split("|")[2])
        for s in padded.sid.values
    ]
    built = sid_coords(signals, mapper=_MAPPER)
    for name in ("freq_center", "freq_min", "freq_max"):
        np.testing.assert_array_equal(padded[name].values, built[name][1])


def _read_rinex(path: Path) -> xr.Dataset:
    return Rnxv3Obs(fpath=path, completeness_mode="off").to_ds(keep_data_vars=["SNR"])


def _read_sbf(path: Path) -> xr.Dataset:
    return SbfReader(fpath=path).to_ds(keep_data_vars=["SNR"])


@pytest.mark.parametrize(
    ("path", "read"),
    [(_RINEX_FILE, _read_rinex), (_SBF_FILE, _read_sbf)],
    ids=["rinex_v3_04", "sbf"],
)
def test_reader_and_builder_give_the_same_bounds(path: Path, read) -> None:
    """The case that was found: a RINEX v3.04 store against the builder."""
    if not path.exists():
        pytest.skip("test data not available")
    ds = read(path)
    signals = [
        SignalID(sv=str(sv), band=str(band), code=str(code))
        for sv, band, code in zip(
            ds.sv.values, ds.band.values, ds.code.values, strict=True
        )
    ]
    built = sid_coords(signals, mapper=_MAPPER)
    for name in ("freq_center", "freq_min", "freq_max"):
        np.testing.assert_array_equal(ds[name].values, built[name][1], err_msg=name)
