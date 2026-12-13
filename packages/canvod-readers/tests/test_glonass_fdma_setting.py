"""The ``aggregate_glonass_fdma`` setting in the readers (A20 #20)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from canvod.readers.nmea.v4_00 import NmeaObs
from canvod.readers.rinex.v3_04 import Rnxv3Obs
from canvod.readers.sbf.reader import SbfReader

_VALID = Path(__file__).parent / "test_data" / "valid"
RINEX3 = (
    _VALID
    / "rinex_v3_04/01_Rosalia/02_canopy/01_GNSS/01_raw/25001"
    / "ROSA01TUW_R_20250011945_15M_05S_AA.rnx"
)
SBF = _VALID / "sbf/01_Rosalia/02_canopy/25001/ROSA01TUW_R_20250012300_15M_05S_AA.sbf"
NMEA = _VALID / "nmea/02_Hainich/02_canopy/HAIA02MPI_R_20260010000_01H_01S_AA.nmea"

# The test-data submodule; CI runs without it for now.
pytestmark = pytest.mark.skipif(
    not all(f.exists() for f in (RINEX3, SBF, NMEA)),
    reason="test data not available",
)


def _glonass_with_data(aggregate: bool, pad: bool) -> list[str]:
    reader = Rnxv3Obs(fpath=RINEX3, aggregate_glonass_fdma=aggregate)
    ds, _ = reader.to_ds_and_auxiliary(keep_data_vars=["SNR"], pad_global_sid=pad)
    glonass = [s for s in ds.sid.values if s.startswith("R")]
    has_data = (~np.isnan(ds.SNR.sel(sid=glonass))).any("epoch")
    return [s for s, ok in zip(glonass, has_data.values, strict=True) if ok]


@pytest.mark.parametrize("aggregate", [True, False])
def test_padding_keeps_glonass_data(aggregate: bool) -> None:
    """Padding to all signal IDs used to drop every non-aggregated GLONASS ID."""
    unpadded = _glonass_with_data(aggregate, pad=False)
    assert unpadded
    assert _glonass_with_data(aggregate, pad=True) == unpadded


def test_without_aggregation_glonass_ids_name_fdma_bands() -> None:
    sids = _glonass_with_data(aggregate=False, pad=True)
    assert all("_FDMA|" in s for s in sids if "|G1" in s or "|G2" in s)
    assert any("|G1_FDMA|" in s for s in sids)


def test_nmea_refuses_it_off() -> None:
    """NMEA does not declare per_channel_glonass, so it refuses False."""
    assert not NmeaObs.per_channel_glonass
    assert NmeaObs(fpath=NMEA).aggregate_glonass_fdma is True
    assert NmeaObs(fpath=NMEA, aggregate_glonass_fdma=True)
    with pytest.raises(ValidationError, match="The reader NmeaObs gives GLONASS"):
        NmeaObs(fpath=NMEA, aggregate_glonass_fdma=False)


def _sbf(aggregate: bool) -> tuple:
    reader = SbfReader(fpath=SBF, aggregate_glonass_fdma=aggregate)
    return reader.to_ds_and_auxiliary(keep_data_vars=["SNR"])


def _fdma_name(sid: str) -> str:
    sv, band, code = sid.split("|")
    if sv.startswith("R") and band in ("G1", "G2"):
        band += "_FDMA"
    return f"{sv}|{band}|{code}"


def test_sbf_without_aggregation_glonass_ids_name_fdma_bands() -> None:
    """The SBF signals of G1 and G2 are named as in RINEX, with the same data."""
    aggregated, _ = _sbf(aggregate=True)
    per_channel, _ = _sbf(aggregate=False)

    with_data = aggregated.sid[aggregated.SNR.notnull().any("epoch")].values
    glonass_fdma = [
        s for s in with_data if s[0] == "R" and s.split("|")[1] in ("G1", "G2")
    ]
    assert glonass_fdma
    renamed = [_fdma_name(s) for s in with_data]
    assert set(renamed) <= set(per_channel.sid.values)

    np.testing.assert_array_equal(
        per_channel.SNR.sel(sid=renamed).values,
        aggregated.SNR.sel(sid=list(with_data)).values,
    )


def test_sbf_and_rinex_give_the_same_fdma_signals() -> None:
    """Same names and frequencies as the RINEX reader of the same receiver."""
    sbf, _ = _sbf(aggregate=False)
    rinex, _ = Rnxv3Obs(fpath=RINEX3, aggregate_glonass_fdma=False).to_ds_and_auxiliary(
        keep_data_vars=["SNR"]
    )
    fdma = sorted(s for s in rinex.sid.values if "_FDMA|" in s)
    assert fdma
    assert set(fdma) <= set(sbf.sid.values)
    for coord in ("freq_center", "freq_min", "freq_max"):
        np.testing.assert_array_equal(
            sbf[coord].sel(sid=fdma).values, rinex[coord].sel(sid=fdma).values
        )


def test_sbf_metadata_follows_the_fdma_names() -> None:
    """The SatVisibility angles are on the same signal IDs as the observations."""
    obs, aux = _sbf(aggregate=False)
    meta = aux["sbf_obs"]
    assert list(meta.sid.values) == list(obs.sid.values)
    g1 = [s for s in obs.sid.values if s.startswith("R") and "|G1_FDMA|" in s]
    assert meta.broadcast_theta.sel(sid=g1).notnull().any()
