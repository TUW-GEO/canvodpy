"""GNSS constellation definitions and frequency lookup tables."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

import structlog

from canvod.readers.gnss_specs.constants import UREG
from canvod.readers.gnss_specs.glonass_fdma import (
    fdma_base_and_spacing_hz,
    glonass_fdma_frequency_hz,
)
from canvod.utils.tools import deprecated, deprecated_argument

_log = structlog.get_logger(__name__)

if TYPE_CHECKING:
    from datetime import date


# ================================================================
# ------------ Pre-Compiled Regex for Data Validation ------------
# ================================================================

# Pre-compiled regex patterns used for better perfromance in data validation
SV_PATTERN = re.compile(r"^[GRECJSI]\d{2}$")  # e.g., G01, R12, E25
OBS_TYPE_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9]?[A-Z0-9]?$")  # e.g., *1C, *5X


# ================================================================
# ------------- RINEX 2 unresolved tracking-code markers -----------
# ================================================================

# RINEX 2.11 two-character observation codes (``rinex/rinex211.txt``, Table
# A1) name the carrier band but, by the spec's own admission (section 10.1),
# cannot express the underlying ranging code or channel. RINEX 3 attributes
# are therefore only assignable where the v2 code defines them (e.g. GPS C1 =
# C/A). Everywhere else the ``code`` field of a sid carries one of these
# markers instead of a guessed RINEX 3 attribute. They are lowercase on
# purpose: RINEX observation codes are uppercase-only, so a marker can never
# collide with a real RINEX 3/4 attribute (a guessed "X" would -- it is the
# real L1C D+P / L2C M+L signal).
V2_CODE_P_FAMILY = "p"
"""GPS P1/P2: P-code family; under antispoofing the tracking technique
(RINEX 3 P/W/Y, and D on L2 only; RINEX 3.04 Table 4) is not recorded in
RINEX 2 (rinex211.txt Table A1: antispoofing observations are stored as
P2/L2)."""
V2_CODE_L2C_FAMILY = "l"
"""GPS C2: civil-code pseudorange on L2, either C/A or L2C (rinex211.txt
Table A1: "C: Pseudorange GPS: C/A, L2C"; IS-GPS-200N Sect. 3.2.3: C/A on L2
selectable by ground command); the RINEX 3 attribute (C, or L2C channel
S/L/X) is not recorded. The constant name is historical."""
V2_CODE_UNRESOLVED = "u"
"""No tracking information beyond the carrier band (v2 phase, Doppler,
signal strength, and Galileo/L5 pseudoranges)."""
V2_UNRESOLVED_CODES = (V2_CODE_P_FAMILY, V2_CODE_L2C_FAMILY, V2_CODE_UNRESOLVED)


# ================================================================
# -------------------- Base Class --------------------
# ================================================================
class ConstellationBase:
    """Base class for GNSS constellations.

    Parameters
    ----------
    constellation : str
        Name of the constellation (e.g., "GPS", "GALILEO").
    static_svs : list of str
        Static list of PRN codes for this constellation.
    aggregate_fdma : bool, optional
        If True, aggregate FDMA bands when supported (default True).

    """

    BANDS: ClassVar[dict[str, str]] = {}
    BAND_CODES: ClassVar[dict[str, list[str]]] = {}
    BAND_PROPERTIES: ClassVar[dict[str, dict[str, Any]]] = {}

    #: Single-letter system prefix used by SatelliteCatalog (e.g. "G", "E").
    SYSTEM_PREFIX: ClassVar[str] = ""

    def __init__(
        self,
        constellation: str,
        static_svs: list[str] | None = None,
        aggregate_fdma: bool = True,
    ) -> None:
        """Initialize the constellation base."""
        self.constellation: str = constellation
        self.svs: list[str] = static_svs or []
        self.aggregate_fdma = aggregate_fdma

    def update_svs_from_catalog(self, on_date: date) -> list[str]:
        """Update the SV list from IGS SatelliteCatalog for a given date.

        Parameters
        ----------
        on_date : date
            Query date for active PRNs.

        Returns
        -------
        list[str]
            Updated list of active PRNs.
        """
        from canvod.readers.gnss_specs.satellite_catalog import SatelliteCatalog

        if not self.SYSTEM_PREFIX:
            _log.warning(
                "no_system_prefix",
                constellation=self.constellation,
                hint="Cannot query SatelliteCatalog without SYSTEM_PREFIX",
            )
            return self.svs

        catalog = SatelliteCatalog.fetch()
        self.svs = catalog.active_prns(self.SYSTEM_PREFIX, on_date)
        _log.info(
            "svs_updated_from_catalog",
            constellation=self.constellation,
            count=len(self.svs),
            date=str(on_date),
        )
        return self.svs


# ================================================================
# ------------ 1. Global Navigation Satellite Systems ------------
# ================================================================
class GALILEO(ConstellationBase):
    """Galileo constellation model.

    - Band numbers and codes from RINEX v3.04 Guide:
      http://acc.igs.org/misc/rinex304.pdf (Table 6).
    - Band frequencies and bandwidths from Galileo ICD:
      https://www.gsc-europa.eu/sites/default/files/sites/all/files/Galileo_OS_SIS_ICD_v2.1.pdf
      (Tables 2 & 3).

    Might need adaptation for future Galileo signals and RINEX versions.

    Note 1:
    -------
    The E5a and E5b signals are part of the E5 signal in its full bandwidth.

    Note 2:
    -------
    Bandwidths specified here refer to the Receiver Reference Bandwidths.

    """

    SYSTEM_PREFIX: ClassVar[str] = "E"

    BANDS: ClassVar[dict[str, str]] = {
        "1": "E1",
        "5": "E5a",
        "7": "E5b",
        "6": "E6",
        "8": "E5",
    }
    BAND_CODES: ClassVar[dict[str, list[str]]] = {
        # Trailing lowercase entries: RINEX 2 markers (see V2_CODE_*).
        "E1": ["A", "B", "C", "X", "Z", "u"],
        "E5a": ["I", "Q", "X", "u"],
        "E5b": ["I", "Q", "X", "u"],
        "E5": ["I", "Q", "X", "u"],
        "E6": ["A", "B", "C", "X", "Z", "u"],
    }
    BAND_PROPERTIES: ClassVar[dict[str, dict[str, Any]]] = {
        "E1": {
            "freq": 1575.42 * UREG.MHz,
            "bandwidth": 24.552 * UREG.MHz,
            "system": "E",
        },
        "E5a": {
            "freq": 1176.45 * UREG.MHz,
            "bandwidth": 20.46 * UREG.MHz,
            "system": "E",
        },
        "E5b": {
            "freq": 1207.14 * UREG.MHz,
            "bandwidth": 20.46 * UREG.MHz,
            "system": "E",
        },
        "E6": {
            "freq": 1278.75 * UREG.MHz,
            "bandwidth": 40.92 * UREG.MHz,
            "system": "E",
        },
        "E5": {
            "freq": 1191.795 * UREG.MHz,
            "bandwidth": 51.15 * UREG.MHz,
            "system": "E",
        },
    }

    def __init__(self) -> None:
        """Initialize Galileo constellation."""
        super().__init__(
            constellation="GALILEO",
            static_svs=[f"E{x:02d}" for x in range(1, 37)],  # E01-E36
        )


class GPS(ConstellationBase):
    """GPS constellation model.

    - Band numbers and codes from RINEX v3.04 Guide:
      http://acc.igs.org/misc/rinex304.pdf (Table 4).
    - Code ``R`` on L1 and L2 (M code, RMP antenna) from RINEX 4.02,
      Table 10.
    - L1/L2 frequencies and bandwidths from GPS L1/L2 ICD:
      https://www.gps.gov/sites/default/files/2025-07/IS-GPS-200N.pdf
      (3.3.1.1 Frequency Plan).
    - L5 frequency and bandwidth from GPS L5 ICD:
      https://www.gps.gov/sites/default/files/2025-07/IS-GPS-705J.pdf
      (3.3.1.1 Frequency Plan).

    Note:
    ----
    L1/L2 bandwidth technically depends on the GPS Block. Blocks IIR, IIR-M and
    IIF have a bandwidth of 20.46 MHz, while Block III and IIIF has a bandwidth
    of 30.69 MHz. We assume the larger bandwidth here.

    """

    SYSTEM_PREFIX: ClassVar[str] = "G"

    BANDS: ClassVar[dict[str, str]] = {"1": "L1", "2": "L2", "5": "L5"}
    BAND_CODES: ClassVar[dict[str, list[str]]] = {
        # Trailing lowercase entries: RINEX 2 markers (see V2_CODE_*).
        "L1": ["C", "S", "L", "X", "P", "W", "Y", "M", "N", "R", "p", "u"],
        "L2": ["C", "D", "S", "L", "X", "P", "W", "Y", "M", "N", "R", "l", "p", "u"],
        "L5": ["I", "Q", "X", "u"],
    }
    BAND_PROPERTIES: ClassVar[dict[str, dict[str, Any]]] = {
        "L1": {
            "freq": 1575.42 * UREG.MHz,
            "bandwidth": 30.69 * UREG.MHz,
            "system": "G",
        },
        "L2": {
            "freq": 1227.60 * UREG.MHz,
            "bandwidth": 30.69 * UREG.MHz,
            "system": "G",
        },
        "L5": {"freq": 1176.45 * UREG.MHz, "bandwidth": 24 * UREG.MHz, "system": "G"},
    }

    def __init__(self) -> None:
        """Initialize GPS constellation."""
        super().__init__(
            constellation="GPS",
            static_svs=[f"G{x:02d}" for x in range(1, 33)],
        )


class BEIDOU(ConstellationBase):
    """BeiDou constellation model.

    - Band numbers and codes from RINEX v3.04 Guide:
      http://acc.igs.org/misc/rinex304.pdf (Table 9).
    - B1I (Rinex: B1-2) frequency and bandwidth from B1I ICD:
      http://en.beidou.gov.cn/SYSTEMS/ICD/201902/P020190227702348791891.pdf
      (4.2.1 Carrier Frequency, 4.2.7 Signal Bandwidth).
    - B1C (Rinex: B1) frequency and bandwidth from B1C ICD:
      http://en.beidou.gov.cn/SYSTEMS/ICD/201806/P020180608519640359959.pdf
      (4 Signal Characteristics).
    - B2b frequency and bandwidth from B2b ICD:
      http://en.beidou.gov.cn/SYSTEMS/ICD/202008/P020231201537880833625.pdf
      (4 Signal Characteristics).
    - B2I (BDS-2 only) has no standalone ICD; it is specified in BDS-SIS-ICD
      Open Service Signal, Version 2.1 (CSNO, November 2016):
      http://www.beidou.gov.cn/xt/gfxz/201805/P020180507527106075323.pdf
      (4.2.1 Carrier Frequency, 1207.140 MHz; 4.2.7 Satellite Signal
      Bandwidth, 20.46 MHz at 1 dB). Both match B2b, and RINEX 3.04
      codes B2I as ``7I``, so B2I is stored under band ``B2b``.
    - B2a frequency and bandwidth from B2a ICD:
      http://en.beidou.gov.cn/SYSTEMS/ICD/201806/P020180608518432765621.pdf
      (4 Signal Characteristics).
    - B3I (Rinex B3) frequency and bandwidth from B3I ICD:
      http://en.beidou.gov.cn/SYSTEMS/ICD/201806/P020180608516798097666.pdf
      (4.2.1 Carrier Frequency, 4.2.7 Signal Bandwidth).

    Note 1:
    -------
    Band names used here do not refer to the Rinex band names, but to the
    BeiDou signal names.

    Note 2:
    -------
    B1A (band 1) and B3A (band 6) are BDS-3 authorised signals without a
    public ICD. RINEX 4.02, Table 15 codes them ``1S``/``1L``/``1Z`` and
    ``6D``/``6P``/``6Z``; RINEX 3.04, Table 9 coded them ``1A`` and ``6A``
    (and the codeless ``1N``). Both sets are kept so that files of either
    version are read. They are stored under the bands ``B1C`` and ``B3I``,
    whose bandwidths stay those of the open signals.

    Note 3:
    -------
    No ICD for the combined B2 band was found. The center frequency is taken
    from the Rinex v3.04 Guide, perfectly centered between B2a and B2b. The
    bandwidth is speculative, assumed to cover both B2a and B2b signals and
    their bandwidths.

    Notes
    -----
    This class fetches the current satellite list from Wikipedia.

    """

    BANDS: ClassVar[dict[str, str]] = {
        "2": "B1I",
        "1": "B1C",
        "5": "B2a",
        "7": "B2b",
        "6": "B3I",
        "8": "B2",
    }
    BAND_CODES: ClassVar[dict[str, list[str]]] = {
        "B1I": ["I", "Q", "X"],
        "B1C": ["D", "P", "X", "S", "L", "Z", "A", "N"],
        "B2a": ["D", "P", "X"],
        "B2b": ["I", "Q", "X", "D", "P", "Z"],
        "B3I": ["I", "Q", "X", "D", "P", "Z", "A"],
        "B2": ["D", "P", "X"],
    }
    BAND_PROPERTIES: ClassVar[dict[str, dict[str, Any]]] = {
        "B1I": {
            "freq": 1561.098 * UREG.MHz,
            "bandwidth": 4.092 * UREG.MHz,
            "system": "C",
        },
        "B1C": {
            "freq": 1575.42 * UREG.MHz,
            "bandwidth": 32.736 * UREG.MHz,
            "system": "C",
        },
        "B2a": {
            "freq": 1176.45 * UREG.MHz,
            "bandwidth": 20.46 * UREG.MHz,
            "system": "C",
        },
        "B2b": {
            "freq": 1207.14 * UREG.MHz,
            "bandwidth": 20.46 * UREG.MHz,
            "system": "C",
        },
        "B3I": {
            "freq": 1268.52 * UREG.MHz,
            "bandwidth": 20.46 * UREG.MHz,
            "system": "C",
        },
        "B2": {
            "freq": 1191.795 * UREG.MHz,
            "bandwidth": 51.15 * UREG.MHz,  # speculative
            "system": "C",
        },
    }

    SYSTEM_PREFIX: ClassVar[str] = "C"

    def __init__(self) -> None:
        """Initialize BeiDou constellation."""
        super().__init__(
            constellation="BEIDOU",
            static_svs=[f"C{x:02d}" for x in range(1, 64)],  # C01-C63
        )


_GLONASS_CHANNELS_TXT = Path(__file__).parent / "GLONASS_channels.txt"

_STATIC_CHANNELS_DEPRECATED = (
    "The static GLONASS channel table (GLONASS_channels.txt) has no dates "
    "and will be removed with the next major version. Use "
    "`canvod.readers.gnss_specs.glonass_fdma.glonass_channel(sv, on_date)`, "
    "which reads the IGS satellite metadata."
)

#: Subband bandwidth of a GLONASS FDMA channel: twice the P code (HA signal)
#: chip rate of 5.11 MHz, so that G1 and G2 hold the P code as well as C/A.
_FDMA_SUBBAND_BANDWIDTH_HZ = 10.22e6
#: Channel range of the in-force FDMA plan (ICD 5.1, SVs after 2005).
_FDMA_CHANNELS_IN_FORCE = (-7, 6)


def _fdma_aggregate_band_properties(band: str) -> dict[str, Any]:
    """Center and bandwidth of the aggregated G1 or G2 band."""
    low, high = (
        float(glonass_fdma_frequency_hz(band, k)) for k in _FDMA_CHANNELS_IN_FORCE
    )
    return {
        "freq": (low + high) / 2 / 1e6 * UREG.MHz,
        "bandwidth": (high - low + _FDMA_SUBBAND_BANDWIDTH_HZ) / 1e6 * UREG.MHz,
        "system": "R",
    }


class GLONASS(ConstellationBase):
    """GLONASS constellation model (uses FDMA for L1/L2).

    SYSTEM_PREFIX is ``"R"`` for SatelliteCatalog queries.

    Notes
    -----

    References
    ----------
      - Band numbers and codes from RINEX v3.04:
        http://acc.igs.org/misc/rinex304.pdf (Table 5). Note that Table 5
        lists k = -7...+12; the channel range used here is the FDMA ICD's.
      - CDMA band (G1a, G2a, G3) center frequencies 1600.995, 1248.06 and
        1202.025 MHz from the CDMA ICDs L1, L2 and L3, Edition 1.0 (2016),
        2.1 (signal generation; carrier frequency, nominal value).
      - FDMA equations, channel range K = -7...+6 ("All GLONASS SVs
        launched after 2005") and per-channel bandwidth (+/-0.511 MHz, i.e.
        1.022 MHz) from the GLONASS FDMA ICD, Edition 5.1 (2008):
        https://www.unavco.org/help/glossary/docs/
        ICD_GLONASS_5.1_(2008)_en.pdf (3.3.1.1 Frequency plan, Table 3.1;
        3.3.1.4 Spurious emissions).
      - The 1.022 MHz per-channel bandwidth again, from ITU-R M.1787-1
        (2012), Annex 1: Table 1-2 gives the GLONASS standard-accuracy
        signal's transmit bandwidth as 1.02 MHz (emission class 1M02G7X),
        and sections 4 and 5 give its chip rate f_t = 0.511 MHz and its
        main lobe as 2 f_t:
        https://www.itu.int/dms_pubrec/itu-r/rec/m/
        R-REC-M.1787-1-201201-S!!PDF-E.pdf
      - P code (high-accuracy signal, RINEX code ``P``) per-channel bandwidth
        10.22 MHz, from the same ITU-R M.1787-1: section 4 gives the chip
        rate 5.11 MHz in L1 and L2, Table 1-2 the transmit bandwidth
        10.2 MHz (emission class 10M2G7X). The FDMA ICD does not describe
        the P code; geodetic receivers track it (SBF signals 9 and 10).
      - CDMA band bandwidths. The CDMA ICDs, Edition 1.0 (2016), state chip
        rates, not bandwidths; the bandwidth here is the main lobe of the
        modulation, as for Galileo and BeiDou:
          - G1a (L1OC): L1OCd and L1OCp time-division multiplexed chip by
            chip, each clocked at f_T1/2 = 0.5115 MHz; L1OCp with a meander
            at 2 f_T1 = 2.046 MHz forms a BOC(1,1) spectrum (ICD L1,
            2.1 L1OC generation). Main lobe 4 x 1.023 = 4.092 MHz.
          - G2a (L2OC): L2OCp, BOC(1,1) as in L1, time-division multiplexed
            with L2 CSI (ICD L2, 2.2 L2OCp signal generation, 2.3 L2 CSI
            and L2OCp multiplexing). Main lobe 4.092 MHz.
          - G3 (L3OC): two BPSK(10) components, L3OCd and L3OCp, clocked
            at f_T1 = 10.23 MHz (ICD L3, 2.1 General scheme of L3OC signal
            generation). Main lobe 2 x 10.23 = 20.46 MHz.
        ICD-GLONASS-CDMA-L1/L2/L3, Edition 1.0, 2016, published at
        http://russianspacesystems.ru/wp-content/uploads/2016/08/ (archived
        copies at web.archive.org).
      - Frequency channel of each satellite on a date: IGS satellite
        metadata, see :func:`~canvod.readers.gnss_specs.glonass_fdma.glonass_channel`.
      - Slots: R01-R24 are the 24 orbital slots; the IGS satellite metadata
        (SATELLITE/PRN) also assigns R25-R29 to satellites outside them, and
        Septentrio SBF decodes R25-R30 (RefGuide-4.14.0, Table 4.1.9). The
        static list therefore holds R01-R30.

    G1/G2 is treated as a single band here, although it consists of sub-bands
    according to FDMA. The aggregate center frequency and bandwidth are
    derived from the current in-force GLONASS FDMA channel plan, channel
    numbers ``n`` in ``[-7, 6]``:

        freq(n)   = base_freq + n * spacing  (glonass_fdma_frequency_hz)
        center    = (freq(n_min) + freq(n_max)) / 2
        bandwidth = freq(n_max) - freq(n_min) + subband_bandwidth

    where ``subband_bandwidth`` is 10.22 MHz (twice the P code chip rate)
    for both G1 and G2. As for GPS L1/L2 and Galileo E1, the band covers
    its widest signal, here the P code; the C/A code (1.022 MHz per
    channel) lies inside it. So the aggregate center frequency differs
    slightly from the FDMA base value.

    Attributes
    ----------
    aggregate_fdma : bool, default True
        If True, aggregate FDMA sub-bands into single G1/G2 bands.
        If False, maintain individual FDMA channel frequencies.

    Raises
    ------
    FileNotFoundError
        If GLONASS channel file does not exist.

    """

    SYSTEM_PREFIX: ClassVar[str] = "R"

    BANDS: ClassVar[dict[str, str]] = {"3": "G3", "4": "G1a", "6": "G2a"}
    BAND_CODES: ClassVar[dict[str, list[str]]] = {
        "G1": ["C", "P"],
        "G2": ["C", "P"],
        "G3": ["I", "Q", "X"],
        "G1a": ["A", "B", "X"],
        "G2a": ["A", "B", "X"],
    }
    BAND_PROPERTIES: ClassVar[dict[str, dict[str, Any]]] = {
        "G1a": {
            "freq": 1600.995 * UREG.MHz,
            "bandwidth": 4.092 * UREG.MHz,
            "system": "R",
        },
        "G2a": {
            "freq": 1248.06 * UREG.MHz,
            "bandwidth": 4.092 * UREG.MHz,
            "system": "R",
        },
        "G3": {
            "freq": 1202.025 * UREG.MHz,
            "bandwidth": 20.46 * UREG.MHz,
            "system": "R",
        },
    }

    AGGR_BANDS: ClassVar[dict[str, str]] = {
        "1": "G1",
        "2": "G2",
    }
    # Trailing lowercase entries: RINEX 2 markers (see V2_CODE_*).
    AGGR_BAND_CODES: ClassVar[dict[str, list[str]]] = {
        "G1": ["C", "P", "u"],
        "G2": ["C", "P", "u"],
    }
    FDMA_BAND_CODES: ClassVar[dict[str, list[str]]] = {
        "G1_FDMA": ["C", "P", "u"],
        "G2_FDMA": ["C", "P", "u"],
    }

    # n_min=-7, n_max=6 (see Note on G1 & G2 above):
    #   G1: center=1601.71875 MHz, bandwidth=17.5325 MHz
    #   G2: center=1245.78125 MHz, bandwidth=15.9075 MHz
    AGGR_G1_G2_BAND_PROPERTIES: ClassVar[dict[str, dict[str, Any]]] = {
        band: _fdma_aggregate_band_properties(band) for band in ("G1", "G2")
    }

    @deprecated_argument("glonass_channel_pth", _STATIC_CHANNELS_DEPRECATED)
    def __init__(
        self,
        glonass_channel_pth: Path | None = _GLONASS_CHANNELS_TXT,
        aggregate_fdma: bool = True,
    ) -> None:
        """Initialize GLONASS constellation with FDMA channel assignments."""
        super().__init__(
            constellation="GLONASS",
            static_svs=[f"R{i:02d}" for i in range(1, 31)],
            aggregate_fdma=aggregate_fdma,
        )
        if glonass_channel_pth is None or not glonass_channel_pth.exists():
            msg = f"{glonass_channel_pth} does not exist"
            raise FileNotFoundError(msg)
        self.pth = glonass_channel_pth

        if self.aggregate_fdma:
            # Aggregate mode: G1 and G2 are single bands.
            # Instance attributes intentionally shadow the ClassVars for per-instance config.
            self.__dict__["BANDS"] = {**self.BANDS, **self.AGGR_BANDS}
            self.__dict__["BAND_CODES"] = {
                **self.BAND_CODES,
                **self.AGGR_BAND_CODES,
            }
            self.__dict__["BAND_PROPERTIES"] = {
                **self.BAND_PROPERTIES,
                **self.AGGR_G1_G2_BAND_PROPERTIES,
            }
        else:
            # Non-aggregate mode: Map 1/2 to FDMA bands
            # Note: Frequencies will be computed per-SV in freqs_lut
            self.__dict__["BANDS"] = {**self.BANDS, "1": "G1_FDMA", "2": "G2_FDMA"}
            self.__dict__["BAND_CODES"] = {
                **self.BAND_CODES,
                **self.FDMA_BAND_CODES,
            }
            # Add placeholder properties (actual freqs are SV-dependent)
            self.__dict__["BAND_PROPERTIES"] = {
                **self.BAND_PROPERTIES,
                "G1_FDMA": {
                    "freq": fdma_base_and_spacing_hz("G1")[0] / 1e6 * UREG.MHz,
                    # FDMA range, the same as the aggregate G1
                    "bandwidth": self.AGGR_G1_G2_BAND_PROPERTIES["G1"]["bandwidth"],
                    "system": "R",
                    "fdma": True,  # Flag for SV-dependent frequency
                },
                "G2_FDMA": {
                    "freq": fdma_base_and_spacing_hz("G2")[0] / 1e6 * UREG.MHz,
                    "bandwidth": self.AGGR_G1_G2_BAND_PROPERTIES["G2"]["bandwidth"],
                    "system": "R",
                    "fdma": True,  # Flag for SV-dependent frequency
                },
            }

    @deprecated(_STATIC_CHANNELS_DEPRECATED)
    def get_channel_used_by_SV(self, sv: str) -> int:
        """Return the GLONASS channel number for a slot from a static table.

        Deprecated: the table has no dates and slots change satellites.
        Use :func:`~canvod.readers.gnss_specs.glonass_fdma.glonass_channel`.

        Parameters
        ----------
        sv : str
            GLONASS satellite identifier (e.g., "R01").

        Returns
        -------
        int
            Channel number for this satellite.

        """
        slot = int(sv[1:3])
        return self._read_static_channels()[slot]

    @property
    @deprecated(_STATIC_CHANNELS_DEPRECATED)
    def glonass_slots_channels(self) -> dict[int, int]:
        """Parse the static GLONASS channel file.

        Deprecated, see :meth:`get_channel_used_by_SV`.

        Returns
        -------
        dict
            Mapping slot → channel.

        """
        return self._read_static_channels()

    def _read_static_channels(self) -> dict[int, int]:
        """Parse the static GLONASS channel file without warning."""
        slot_channel_dict: dict[int, int] = {}
        with self.pth.open() as file:
            lines = file.readlines()
            for i in range(len(lines)):
                if "slot" in lines[i] and "Channel" in lines[i + 1]:
                    slots_line = lines[i].strip().split("|")[1:-1]
                    channels_line = lines[i + 1].strip().split("|")[1:-1]
                    for slot, channel in zip(slots_line, channels_line, strict=False):
                        if (
                            slot.strip().isdigit()
                            and channel.strip().lstrip("-").isdigit()
                        ):
                            slot_channel_dict[int(slot.strip())] = int(channel.strip())
        return slot_channel_dict


# ================================================================
# ----------- 2. Satellite-based Augmentation Systems  -----------
# ================================================================


class SBAS(ConstellationBase):
    """SBAS constellation model (WAAS, EGNOS, GAGAN, MSAS, SDCM).

    - Band numbers and codes from RINEX v3.04 Guide:
      http://acc.igs.org/misc/rinex304.pdf (Table 7).
    - L5 frequency and bandwidth from GPS L5 ICD:
      https://www.gps.gov/sites/default/files/2025-07/IS-GPS-705J.pdf
      (3.3.1.1 Frequency Plan).
    - L1 frequency and bandwidth from GPS L1/L2 ICD:
      https://www.gps.gov/sites/default/files/2025-07/IS-GPS-200N.pdf
      (3.3.1.1 Frequency Plan).

    Notes
    -----
    RINEX numbers SBAS satellites ``Snn`` with nn = broadcast PRN - 100
    (``rinex/rinex211.txt`` section 9.1, RINEX 3.04 section 8.4: PRN 120 ->
    S20; QZSS SBAS-signal PRNs 183+ -> S83+). The static list therefore
    spans the full two-digit range S01-S99 the format allows, rather than an
    assignment table that goes stale: a sid outside it is silently dropped
    by ``pad_to_global_sid()`` (e.g. EGNOS PRN 148 -> S48).

    """

    BANDS: ClassVar[dict[str, str]] = {"1": "L1", "5": "L5"}
    # Trailing lowercase entry: RINEX 2 marker (see V2_CODE_*). L1 needs none:
    # C/A is its only signal, so every v2 L1 observable resolves to "C".
    BAND_CODES: ClassVar[dict[str, list[str]]] = {
        "L1": ["C"],
        "L5": ["I", "Q", "X", "u"],
    }
    BAND_PROPERTIES: ClassVar[dict[str, dict[str, Any]]] = {
        "L1": {
            "freq": 1575.42 * UREG.MHz,
            "bandwidth": 30.69 * UREG.MHz,
            "system": "S",
        },
        "L5": {"freq": 1176.45 * UREG.MHz, "bandwidth": 24.0 * UREG.MHz, "system": "S"},
    }

    SYSTEM_PREFIX: ClassVar[str] = "S"

    def __init__(self) -> None:
        """Initialize SBAS constellation."""
        super().__init__(
            constellation="SBAS",
            static_svs=[f"S{x:02d}" for x in range(1, 100)],
        )


# ================================================================
# ----------- 3. Regional Navigation Satellite Systems  ----------
# ================================================================


class IRNSS(ConstellationBase):
    """IRNSS (NavIC) constellation model.

    - Band numbers and codes from RINEX v3.04 Guide:
      http://acc.igs.org/misc/rinex304.pdf (Table 10).
    - L5 and S frequencies and bandwidths (24 MHz, 16.5 MHz) from the
      IRNSS Signal-in-Space ICD for SPS, Version 1.1 (ISRO, 2017):
      https://www.isro.gov.in/media_isro/pdf/SateliteNavigation/irnss_sps_icd_version1.1-2017.pdf
      (Table 1: Carrier Frequencies and bandwidths).
    - L1 band number and codes D, P, X from RINEX 4.02:
      https://files.igs.org/pub/data/format/rinex_4.02.pdf (Table 16).
      Frequency 1575.42 MHz and bandwidth 24 MHz (1563.42-1587.42 MHz) from
      the NavIC SPS ICD for the L1 band, Version 1.0 (ISRO, August 2023),
      ISRO-NAVIC-ICD-SPS-L1-1.0, Table 1.

    Note
    ----
    RINEX names the band ``L1``, as for GPS, QZSS and SBAS, so the SID is
    ``I01|L1|D``. Its bandwidth differs from GPS L1 (24 vs 30.69 MHz), so
    band properties are looked up per system
    (``SignalIDMapper.get_band_bandwidth(band, system)``).

    """

    SYSTEM_PREFIX: ClassVar[str] = "I"

    BANDS: ClassVar[dict[str, str]] = {"1": "L1", "5": "L5", "9": "S"}
    BAND_CODES: ClassVar[dict[str, list[str]]] = {
        "L1": ["D", "P", "X"],
        "L5": ["A", "B", "C", "X"],
        "S": ["A", "B", "C", "X"],
    }
    BAND_PROPERTIES: ClassVar[dict[str, dict[str, Any]]] = {
        "L1": {"freq": 1575.42 * UREG.MHz, "bandwidth": 24.0 * UREG.MHz, "system": "I"},
        "L5": {"freq": 1176.45 * UREG.MHz, "bandwidth": 24.0 * UREG.MHz, "system": "I"},
        "S": {"freq": 2492.028 * UREG.MHz, "bandwidth": 16.5 * UREG.MHz, "system": "I"},
    }

    def __init__(self) -> None:
        """Initialize IRNSS (NavIC) constellation."""
        super().__init__(
            constellation="IRNSS",
            static_svs=[f"I{x:02d}" for x in range(1, 15)],  # I01-I14
        )


class QZSS(ConstellationBase):
    """QZSS constellation model (GPS-compatible + unique L6).

    - Band numbers and codes from RINEX v3.04 Guide:
      http://acc.igs.org/misc/rinex304.pdf (Table 8).
    - L1, L2, L5 frequencies and bandwidths from IS-QZSS-PNT-006 (2024):
      https://qzss.go.jp/en/technical/download/pdf/ps-is-qzss/is-qzss-pnt-006.pdf
      (3.1.2, Table 3.1.2-1).
    - L6 frequency and bandwidth (42.0 MHz, +/-21.0 MHz) from IS-QZSS-L6-008:
      https://qzss.go.jp/en/technical/download/pdf/ps-is-qzss/is-qzss-l6-008.pdf
      (3.1.2, Table 3.1.2-1).
    - L1 code ``E`` (L1C/B, IS-QZSS-PNT-006 3.1.3) from RINEX 4.02:
      https://files.igs.org/pub/data/format/rinex_4.02.pdf (Table 14); RINEX
      3.04 has no code for it. Septentrio SBF signal 38 is L1C/B.

    Note:
    ----
    Bandwidth technically depends on the GPS Block. Like with `GPS`, we assume
    the larger bandwidth here.

    """

    SYSTEM_PREFIX: ClassVar[str] = "J"

    BANDS: ClassVar[dict[str, str]] = {
        "1": "L1",
        "2": "L2",
        "5": "L5",
        "6": "L6",
    }
    BAND_CODES: ClassVar[dict[str, list[str]]] = {
        "L1": ["C", "E", "S", "L", "X", "Z"],
        "L2": ["S", "L", "X"],
        "L5": ["I", "Q", "X", "D", "P", "Z"],
        "L6": ["S", "L", "X", "E", "Z"],
    }
    BAND_PROPERTIES: ClassVar[dict[str, dict[str, Any]]] = {
        "L1": {
            "freq": 1575.42 * UREG.MHz,
            "bandwidth": 30.69 * UREG.MHz,
            "system": "J",
        },
        "L2": {
            "freq": 1227.60 * UREG.MHz,
            "bandwidth": 30.69 * UREG.MHz,
            "system": "J",
        },
        "L5": {"freq": 1176.45 * UREG.MHz, "bandwidth": 24.0 * UREG.MHz, "system": "J"},
        "L6": {"freq": 1278.75 * UREG.MHz, "bandwidth": 42.0 * UREG.MHz, "system": "J"},
    }

    def __init__(self) -> None:
        """Initialize QZSS constellation."""
        super().__init__(
            constellation="QZSS",
            static_svs=[f"J{x:02d}" for x in range(1, 11)],
        )


if __name__ == "__main__":
    gal = GALILEO()
    print("Galileo SVs:", gal.svs)
    print("Galileo Bands:", gal.BANDS)
