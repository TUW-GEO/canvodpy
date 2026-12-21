"""Signal ID mapping for GNSS observations.

Maps RINEX observation codes to standardized Signal IDs with frequency
and bandwidth information. Handles all major GNSS constellations.
"""

import math

from canvod.readers.gnss_specs.bands import Bands


def frequency_bounds(center_mhz: float, bandwidth_mhz: float) -> tuple[float, float]:
    """Lower and upper frequency of a signal, in MHz.

    The only place that computes ``freq_min`` and ``freq_max``: every reader
    and the dataset builder call it, so the stored bounds are the same
    whatever the route. The arithmetic is in float64; the stores cast the
    result to float32 afterwards, which gives the float32 value nearest to
    the true bound.

    Parameters
    ----------
    center_mhz : float
        Centre frequency in MHz (NaN if unknown).
    bandwidth_mhz : float
        Bandwidth in MHz (NaN if unknown).

    Returns
    -------
    tuple of float
        ``(freq_min, freq_max)``; both NaN if the centre or the bandwidth is
        unknown.

    Examples
    --------
    >>> frequency_bounds(1575.42, 30.69)
    (1560.075, 1590.765)
    """
    center = float(center_mhz)
    bandwidth = float(bandwidth_mhz)
    if math.isnan(center) or math.isnan(bandwidth):
        return math.nan, math.nan
    return center - bandwidth / 2.0, center + bandwidth / 2.0


class SignalIDMapper:
    """Signal ID mapper with bandwidth-aware properties.

    Provides frequency, bandwidth, and overlap-group lookups for
    GNSS signal bands.  Signal IDs are constructed directly by the
    RINEX v3 reader (``Rnxv3Obs._precompute_sids_from_header``) rather
    than through this class.

    Signal ID Format
    ----------------
    ``"SV|BAND|CODE"``
        Example: ``"G01|L1|C"`` for GPS satellite 1, L1 band, C/A code

    Parameters
    ----------
    aggregate_glonass_fdma : bool, optional
        If True, aggregate GLONASS FDMA channels into G1/G2 bands.
        If False, keep individual FDMA channels separate. Default is True.

    Attributes
    ----------
    SYSTEM_BANDS : dict[str, dict[str, str]]
        Mapping of GNSS system codes to band names.
    BAND_PROPERTIES : dict[str, dict[str, float | str | bool]]
        Band properties including frequency, bandwidth, system.
    OVERLAPPING_GROUPS : dict[str, list[str]]
        Groups of overlapping frequency bands.

    Examples
    --------
    >>> mapper = SignalIDMapper()
    >>> freq = mapper.get_band_frequency("L1")
    >>> freq
    1575.42

    """

    def __init__(
        self,
        aggregate_glonass_fdma: bool = True,
    ) -> None:
        """Initialize SignalIDMapper."""
        self.aggregate_glonass_fdma = aggregate_glonass_fdma
        self._bands = Bands(aggregate_glonass_fdma=self.aggregate_glonass_fdma)
        self.SYSTEM_BANDS: dict[str, dict[str, str]] = self._bands.SYSTEM_BANDS
        self.BAND_PROPERTIES: dict[str, dict[str, float | str | bool]] = (
            self._bands.BAND_PROPERTIES
        )
        self.OVERLAPPING_GROUPS: dict[str, list[str]] = self._bands.OVERLAPPING_GROUPS

    def _band_properties(
        self, band_name: str, system: str | None
    ) -> dict[str, float | str | bool]:
        """Properties of a band, of the given system where it is known.

        Band names are shared between systems (``L1`` is GPS, QZSS, SBAS
        and NavIC L1) and their bandwidths can differ, so the system decides
        when it is given. Without it, the merged table is used.
        """
        if system is not None:
            props = self._bands.SYSTEM_BAND_PROPERTIES.get(system, {}).get(band_name)
            if props is not None:
                return props
        return self.BAND_PROPERTIES.get(band_name, {})

    def get_band_frequency(
        self, band_name: str, system: str | None = None
    ) -> float | None:
        """Get central frequency for a band.

        Parameters
        ----------
        band_name : str
            Band identifier (e.g., "L1", "E5a", "B2b").
        system : str, optional
            System letter (e.g. ``"I"``). Recommended: band names are
            shared between systems.

        Returns
        -------
        float or None
            Central frequency in MHz, or None if band not found.

        Examples
        --------
        >>> mapper = SignalIDMapper()
        >>> mapper.get_band_frequency("L1")
        1575.42

        >>> mapper.get_band_frequency("E5a")
        1176.45

        """
        freq = self._band_properties(band_name, system).get("freq")
        return float(freq) if isinstance(freq, (int, float)) else None

    def get_band_bandwidth(
        self, band_name: str, system: str | None = None
    ) -> float | list[float] | None:
        """Get bandwidth for a band.

        Parameters
        ----------
        band_name : str
            Band identifier (e.g., "L1", "E5a", "B2b").
        system : str, optional
            System letter (e.g. ``"I"``). Recommended: NavIC L1 is 24 MHz
            wide, GPS L1 30.69 MHz.

        Returns
        -------
        float or list of float or None
            Bandwidth in MHz. Returns list for bands with multiple
            components. Returns None if band not found.

        Examples
        --------
        >>> mapper = SignalIDMapper()
        >>> mapper.get_band_bandwidth("L1")
        30.69
        >>> mapper.get_band_bandwidth("L1", system="I")
        24.0

        >>> mapper.get_band_bandwidth("UnknownBand") is None
        True

        """
        bandwidth = self._band_properties(band_name, system).get("bandwidth")
        if isinstance(bandwidth, (int, float)):
            return float(bandwidth)
        if isinstance(bandwidth, list):
            return [float(v) for v in bandwidth if isinstance(v, (int, float))]
        return None

    def get_band_frequencies(
        self, band_name: str, system: str | None = None
    ) -> tuple[float, float, float, float]:
        """Centre, lower and upper frequency and bandwidth of a band, in MHz.

        The bounds come from :func:`frequency_bounds`. A band with more
        than one bandwidth uses the first.

        Parameters
        ----------
        band_name : str
            Band identifier (e.g., "L1", "E5a", "B2b").
        system : str, optional
            System letter (e.g. ``"I"``). Recommended: band names are
            shared between systems.

        Returns
        -------
        tuple of float
            ``(freq_center, freq_min, freq_max, bandwidth)``. An unknown
            centre gives NaN for all four; an unknown bandwidth gives NaN
            for the bounds and the bandwidth.

        Examples
        --------
        >>> mapper = SignalIDMapper()
        >>> mapper.get_band_frequencies("L1", system="G")
        (1575.42, 1560.075, 1590.765, 30.69)
        """
        center = self.get_band_frequency(band_name, system)
        if center is None:
            return math.nan, math.nan, math.nan, math.nan
        bandwidth = self.get_band_bandwidth(band_name, system)
        if isinstance(bandwidth, list):
            bandwidth = bandwidth[0] if bandwidth else None
        bw = math.nan if bandwidth is None else float(bandwidth)
        freq_min, freq_max = frequency_bounds(center, bw)
        return float(center), freq_min, freq_max, bw

    def get_overlapping_group(self, band_name: str) -> str | None:
        """Get overlapping group for a band.

        Bands in the same overlapping group have frequency overlap
        and may cause interference.

        Parameters
        ----------
        band_name : str
            Band identifier (e.g., "L1", "E1", "B1I").

        Returns
        -------
        str or None
            Group identifier (e.g., "group_1"), or None if not in any group.

        Examples
        --------
        >>> mapper = SignalIDMapper()
        >>> mapper.get_overlapping_group("L1")
        'group_1'

        >>> mapper.get_overlapping_group("E1")
        'group_1'

        """
        for group, bands in self.OVERLAPPING_GROUPS.items():
            if band_name in bands:
                return group
        return None
