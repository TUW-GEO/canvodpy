"""GLONASS FDMA carrier frequencies and frequency channels.

The one place in canvod-readers that holds the GLONASS FDMA frequency plan,
turns a frequency channel into a carrier frequency, and a satellite into its
frequency channel:

- :data:`GLONASS_FDMA_PLAN_MHZ`: base frequency and channel spacing of G1
  and G2. The band tables (``constellations``, ``validation_constants``) and
  the SBF decoder read them from here.
- :func:`glonass_fdma_frequency_hz`: the FDMA frequency plan,
  ``f = frequency_base + k * channel_spacing`` for channel ``k``.
- :func:`glonass_channel`: the frequency channel a GLONASS satellite (slot,
  e.g. ``"R25"``) used on a date, from the IGS satellite metadata
  (:class:`~canvod.readers.gnss_specs.satellite_catalog.SatelliteCatalog`).
  Channels change when satellites are replaced or slots reassigned, so the
  date matters.
- :func:`glonass_carrier_frequency_hz`: both together.

References
----------
- GLONASS FDMA ICD, Edition 5.1 (2008), 3.3.1.1 Frequency plan, Table 3.1:
  ``f_K1 = 1602 MHz + K * 562.5 kHz`` and ``f_K2 = 1246 MHz + K * 437.5 kHz``;
  channels ``K = -7...+6`` for all satellites launched after 2005.
- RINEX 3.04, Table 5: ``k = -7...+12``.
- IGS Satellite Metadata File Description 1.10 (Steigenberger and
  Montenbruck, 2024, doi:10.57677/metadata-sinex), 3.3 GLONASS Frequency
  Channel Number: the same equations; channels ``k = 0...24`` in the
  initial design, ``0...12`` from 1998 and ``-7...+6`` from 2005. The
  metadata file holds channels up to 24 for satellites of the 1990s.

Examples
--------
>>> from datetime import date
>>> float(glonass_fdma_frequency_hz("G1", -7))
1598062500.0
>>> glonass_carrier_frequency_hz("R25", "G2", date(2023, 1, 15))  # doctest: +SKIP
1243812500.0
"""

from __future__ import annotations

from functools import cache
from typing import TYPE_CHECKING, Final

import numpy as np

if TYPE_CHECKING:
    from datetime import date

    from numpy.typing import ArrayLike, NDArray

    from canvod.readers.gnss_specs.satellite_catalog import SatelliteCatalog


#: GLONASS FDMA band -> (frequency_base, channel_spacing) in MHz.
#: GLONASS FDMA ICD 5.1, 3.3.1.1, Table 3.1.
GLONASS_FDMA_PLAN_MHZ: Final[dict[str, tuple[float, float]]] = {
    "G1": (1602.0, 0.5625),
    "G2": (1246.0, 0.4375),
}

#: Frequency channels RINEX 3.04 allows in its header (Table 5).
GLONASS_FREQ_NUMBERS: Final[list[int]] = list(range(-7, 13))

#: Every frequency channel GLONASS has used: 0...24 (initial design),
#: 0...12 (1998), -7...+6 (2005). Metadata SINEX 1.10, 3.3.
GLONASS_CHANNELS_EVER_USED: Final[range] = range(-7, 25)

#: FDMA band name -> (frequency_base, channel_spacing) in Hz.
_FDMA_BANDS_HZ: dict[str, tuple[float, float]] = {
    band: (base * 1e6, spacing * 1e6)
    for band, (base, spacing) in GLONASS_FDMA_PLAN_MHZ.items()
}

#: GLONASS FDMA band names (``"G1"``, ``"G2"``).
GLONASS_FDMA_BANDS: tuple[str, ...] = tuple(_FDMA_BANDS_HZ)


def fdma_base_and_spacing_hz(band: str) -> tuple[float, float]:
    """Return the base frequency and channel spacing of a GLONASS FDMA band.

    Parameters
    ----------
    band : str
        ``"G1"`` or ``"G2"``.

    Returns
    -------
    tuple of float
        ``(frequency_base, channel_spacing)`` in Hz.

    Raises
    ------
    ValueError
        If ``band`` is not a GLONASS FDMA band.
    """
    try:
        return _FDMA_BANDS_HZ[band]
    except KeyError:
        msg = (
            f"{band!r} is not a GLONASS FDMA band; expected one of {GLONASS_FDMA_BANDS}"
        )
        raise ValueError(msg) from None


def glonass_fdma_frequency_hz(band: str, channel: ArrayLike) -> NDArray[np.float64]:
    """Return the carrier frequency of a GLONASS FDMA channel.

    Parameters
    ----------
    band : str
        ``"G1"`` or ``"G2"``.
    channel : int or array of int
        Frequency channel ``k``, in ``-7...+24``: every channel GLONASS has
        used (:data:`GLONASS_CHANNELS_EVER_USED`).

    Returns
    -------
    numpy.ndarray of float
        Carrier frequency in Hz, shaped like ``channel`` (0-d for a scalar).

    Raises
    ------
    ValueError
        If ``band`` is not a GLONASS FDMA band or a channel is outside
        ``-7...+24``.
    """
    base_hz, spacing_hz = fdma_base_and_spacing_hz(band)
    k = np.asarray(channel)
    if not np.issubdtype(k.dtype, np.integer):
        msg = f"GLONASS frequency channels are integers, got {k.dtype}"
        raise ValueError(msg)
    used = GLONASS_CHANNELS_EVER_USED
    if not ((k >= used.start) & (k < used.stop)).all():
        msg = (
            f"GLONASS frequency channel {channel} is outside "
            f"{used.start}...{used.stop - 1}"
        )
        raise ValueError(msg)
    return base_hz + k.astype(np.float64) * spacing_hz


@cache
def _default_catalog() -> SatelliteCatalog:
    from canvod.readers.gnss_specs.satellite_catalog import SatelliteCatalog

    return SatelliteCatalog.load()


def glonass_channel(
    sv: str,
    on_date: date,
    catalog: SatelliteCatalog | None = None,
) -> int | None:
    """Return the frequency channel a GLONASS satellite used on a date.

    Parameters
    ----------
    sv : str
        GLONASS slot as in RINEX, e.g. ``"R25"``.
    on_date : datetime.date
        Date of the observation.
    catalog : SatelliteCatalog, optional
        Satellite metadata to use. Default: ``SatelliteCatalog.load()``,
        loaded once per process. That call may download the IGS satellite
        metadata file when no fresh local copy exists. For offline use,
        pass a catalog, e.g. ``SatelliteCatalog.load(allow_download=False)``.

    Returns
    -------
    int or None
        Frequency channel ``k``, or None when the catalog has no satellite
        in this slot, or no channel for it, on that date.

    Raises
    ------
    ValueError
        If ``sv`` is not a GLONASS satellite.

    See Also
    --------
    SatelliteCatalog.glonass_channel : the same lookup by satellite (SVN,
        e.g. ``"R807"``) instead of by slot.
    """
    if not sv.startswith("R"):
        msg = f"{sv!r} is not a GLONASS satellite"
        raise ValueError(msg)
    catalog = catalog if catalog is not None else _default_catalog()
    svn = catalog.prn_to_svn(sv, on_date)
    return None if svn is None else catalog.glonass_channel(svn, on_date)


def glonass_carrier_frequency_hz(
    sv: str,
    band: str,
    on_date: date,
    catalog: SatelliteCatalog | None = None,
) -> float | None:
    """Return a GLONASS satellite's FDMA carrier frequency on a date.

    Parameters
    ----------
    sv : str
        GLONASS slot as in RINEX, e.g. ``"R25"``.
    band : str
        ``"G1"`` or ``"G2"``.
    on_date : datetime.date
        Date of the observation.
    catalog : SatelliteCatalog, optional
        Satellite metadata to use; see :func:`glonass_channel`.

    Returns
    -------
    float or None
        Carrier frequency in Hz, or None when the satellite's channel on
        that date is unknown.

    Raises
    ------
    ValueError
        If ``sv`` is not a GLONASS satellite or ``band`` not an FDMA band.
    """
    fdma_base_and_spacing_hz(band)  # refuse a wrong band even without a channel
    channel = glonass_channel(sv, on_date, catalog)
    if channel is None:
        return None
    return float(glonass_fdma_frequency_hz(band, channel))
