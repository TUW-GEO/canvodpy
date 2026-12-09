"""Made-up receiver, orbit and clock files, written on the fly.

For tests that run the pipeline where the test data are not checked out
(CI). The files follow the formats the readers take, not real data:

- RINEX 3.04 observation files (RINEX 3.04, section 5 and Tables A2-A3):
  a few GPS satellites with a pseudorange and an SNR (``C1C``, ``S1C``),
  named as :class:`~canvod.preflight.convention.CanVODFilename`;
- SP3-d orbits (SP3-d, sections 2-3) and RINEX 3.04 clock files (RINEX
  clock 3.04, section 5) named as the CODE final product
  (``products/products.toml`` of canvod-auxiliary), so a run finds them in
  its auxiliary folder and downloads nothing.

The satellites fly made-up circular orbits, so their positions move
smoothly; their clocks are constant. Nothing here is a real orbit.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path

SATELLITES = ("G01", "G02", "G03", "G04", "G05", "G06")
#: The sampling of the observation files, in seconds.
INTERVAL_S = 30
#: Files of 15 minutes.
EPOCHS_PER_FILE = 15 * 60 // INTERVAL_S

_ORBIT_RADIUS_KM = 26_560.0
_ORBIT_PERIOD_S = 43_082.0
_EARTH_RATE = 7.292115e-5  # rad/s, WGS 84 (NIMA TR8350.2, Table 3.1)
_INCLINATION = math.radians(55.0)
_CLOCK_S = 1.0e-5
_GPS_EPOCH = datetime(1980, 1, 6, tzinfo=UTC)


def day_start(day: str) -> datetime:
    """00:00 of ``day`` (``YYYYDDD``)."""
    return datetime.strptime(day, "%Y%j").replace(tzinfo=UTC)


def _position_km(sat: int, t: datetime) -> tuple[float, float, float]:
    """Earth-fixed position of satellite ``sat`` (index) at ``t``."""
    seconds = (t - _GPS_EPOCH).total_seconds()
    node = math.radians(60.0 * (sat % 6))
    along = 2 * math.pi * (seconds / _ORBIT_PERIOD_S) + math.radians(40.0 * sat)
    x, y = math.cos(along), math.sin(along)
    # The orbit plane: inclined, its node at ``node``.
    xi = x * math.cos(node) - y * math.cos(_INCLINATION) * math.sin(node)
    yi = x * math.sin(node) + y * math.cos(_INCLINATION) * math.cos(node)
    zi = y * math.sin(_INCLINATION)
    # Inertial to Earth-fixed: turn by the Earth's rotation.
    turn = -_EARTH_RATE * (seconds % 86_400)
    xe = xi * math.cos(turn) - yi * math.sin(turn)
    ye = xi * math.sin(turn) + yi * math.cos(turn)
    return (_ORBIT_RADIUS_KM * xe, _ORBIT_RADIUS_KM * ye, _ORBIT_RADIUS_KM * zi)


def _receiver_xyz(latitude: float, longitude: float) -> tuple[float, float, float]:
    """WGS 84 position on the ellipsoid (NIMA TR8350.2, equation 4-14)."""
    a, f = 6_378_137.0, 1 / 298.257223563
    e2 = f * (2 - f)
    lat, lon = math.radians(latitude), math.radians(longitude)
    n = a / math.sqrt(1 - e2 * math.sin(lat) ** 2)
    return (
        n * math.cos(lat) * math.cos(lon),
        n * math.cos(lat) * math.sin(lon),
        n * (1 - e2) * math.sin(lat),
    )


def _header_line(text: str, label: str) -> str:
    return f"{text:<60}{label}\n"


def _obs_time(t: datetime) -> str:
    """A TIME OF FIRST/LAST OBS time (RINEX 3.04, Table A2: 5I6, F13.7)."""
    return f"{t.year:6d}{t.month:6d}{t.day:6d}{t.hour:6d}{t.minute:6d}{t.second:13.7f}"


def observation_file(
    folder: Path,
    start: datetime,
    *,
    latitude: float,
    longitude: float,
    receiver: str = "ROSA01TUW",
    snr_offset: float = 0.0,
) -> Path:
    """A 15-minute RINEX 3.04 observation file starting at ``start``.

    ``receiver`` is the start of the canonical name: site, receiver type
    letter (``A`` canopy, ``R`` reference), number and agency.
    """
    x, y, z = _receiver_xyz(latitude, longitude)
    end = start + timedelta(seconds=(EPOCHS_PER_FILE - 1) * INTERVAL_S)
    stamp = start.strftime("%Y%j%H%M")
    name = f"{receiver}_R_{stamp}_15M_{INTERVAL_S:02d}S_AA.rnx"
    lines = [
        _header_line(
            "     3.04           OBSERVATION DATA    G", "RINEX VERSION / TYPE"
        ),
        _header_line(
            f"{'canvodpy tests':<20}{'made up':<20}{start:%Y%m%d %H%M%S} UTC",
            "PGM / RUN BY / DATE",
        ),
        _header_line(receiver[:4], "MARKER NAME"),
        _header_line("GEODETIC", "MARKER TYPE"),
        _header_line(f"{'made up':<20}{'made up':<40}", "OBSERVER / AGENCY"),
        _header_line(f"{'0':<20}{'MADE UP':<20}{'0':<20}", "REC # / TYPE / VERS"),
        _header_line(f"{'0':<20}{'MADE UP':<20}", "ANT # / TYPE"),
        _header_line(f"{x:14.4f}{y:14.4f}{z:14.4f}", "APPROX POSITION XYZ"),
        _header_line(f"{0:14.4f}{0:14.4f}{0:14.4f}", "ANTENNA: DELTA H/E/N"),
        _header_line("G    2 C1C S1C", "SYS / # / OBS TYPES"),
        _header_line(f"{INTERVAL_S:10.3f}", "INTERVAL"),
        _header_line(_obs_time(start) + "     GPS", "TIME OF FIRST OBS"),
        _header_line(_obs_time(end) + "     GPS", "TIME OF LAST OBS"),
        _header_line("", "END OF HEADER"),
    ]
    for k in range(EPOCHS_PER_FILE):
        t = start + timedelta(seconds=k * INTERVAL_S)
        lines.append(f"> {t:%Y %m %d %H %M} {t.second:10.7f}  0{len(SATELLITES):3d}\n")
        for i, sat in enumerate(SATELLITES):
            pseudorange = 2.2e7 + 1.0e5 * i + 10.0 * k
            snr = 40.0 + i + snr_offset + 0.25 * (k % 4)
            lines.append(f"{sat}{pseudorange:14.3f}  {snr:14.3f}  \n")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text("".join(lines))
    return path


def _sp3_time(t: datetime) -> str:
    """Year, month, day, hour, minute and seconds as SP3-d writes them."""
    return (
        f"{t.year:4d} {t.month:2d} {t.day:2d} {t.hour:2d} {t.minute:2d} "
        f"{t.second:11.8f}"
    )


def _sp3(day: str) -> str:
    start = day_start(day)
    epochs = 288
    gps = start - _GPS_EPOCH
    week, seconds = divmod(gps.total_seconds(), 7 * 86_400)
    mjd = (start - datetime(1858, 11, 17, tzinfo=UTC)).days
    sats = [f"{s:<3}" for s in SATELLITES] + ["  0"] * (85 - len(SATELLITES))
    lines = [
        f"#dP{_sp3_time(start)} {epochs:7d} ORBIT IGS20 FIT  COD\n",
        f"## {int(week):4d} {seconds:15.8f} {300:14.8f} {mjd:5d} {0:15.13f}\n",
    ]
    for row in range(5):
        lead = f"+  {len(SATELLITES):3d}   " if row == 0 else "+        "
        lines.append(lead + "".join(sats[17 * row : 17 * row + 17]) + "\n")
    for row in range(5):
        lines.append("++       " + "  0" * 17 + "\n")
    lines += [
        "%c G  cc GPS ccc cccc cccc cccc cccc ccccc ccccc ccccc ccccc\n",
        "%c cc cc ccc ccc cccc cccc cccc cccc ccccc ccccc ccccc ccccc\n",
        "%f  1.2500000  1.025000000  0.00000000000  0.000000000000000\n",
        "%f  0.0000000  0.000000000  0.00000000000  0.000000000000000\n",
        "%i    0    0    0    0      0      0      0      0         0\n",
        "%i    0    0    0    0      0      0      0      0         0\n",
        "/* Made-up orbits for tests\n",
    ]
    for k in range(epochs):
        t = start + timedelta(minutes=5 * k)
        lines.append(f"*  {_sp3_time(t)}\n")
        for i, sat in enumerate(SATELLITES):
            x, y, z = _position_km(i, t)
            lines.append(f"P{sat}{x:14.6f}{y:14.6f}{z:14.6f}{_CLOCK_S * 1e6:14.6f}\n")
    lines.append("EOF\n")
    return "".join(lines)


def _clk(day: str) -> str:
    start = day_start(day)
    lines = [
        f"{'3.04':<21}{'C':<20}{'G':<19}RINEX VERSION / TYPE\n",
        f"{'canvodpy tests':<20}{'made up':<20}{start:%Y%m%d %H%M%S} UTC PGM / RUN BY / DATE\n",
        f"{'   GPS':<60}TIME SYSTEM ID\n",
        f"{'     1    AS':<60}# / TYPES OF DATA\n",
        f"{'COD  made up':<60}ANALYSIS CENTER\n",
        f"{len(SATELLITES):6d}{'':<54}# OF SOLN SATS\n",
        f"{' '.join(SATELLITES):<60}PRN LIST\n",
        f"{'':<60}END OF HEADER\n",
    ]
    for k in range(86_400 // 30):
        t = start + timedelta(seconds=30 * k)
        for sat in SATELLITES:
            lines.append(
                f"AS {sat}       {t:%Y %m %d %H %M} {t.second:9.6f}  1"
                f"    {_CLOCK_S:19.12E}\n"
            )
    return "".join(lines)


def aux_files(folder: Path, days: Iterable[str]) -> None:
    """Orbit and clock files of ``days`` and the day before and after each."""
    wanted: set[str] = set()
    for day in days:
        start = day_start(day)
        wanted |= {f"{start + timedelta(days=d):%Y%j}" for d in (-1, 0, 1)}
    for day in sorted(wanted):
        (folder / "01_SP3").mkdir(parents=True, exist_ok=True)
        (folder / "02_CLK").mkdir(parents=True, exist_ok=True)
        stem = f"COD0MGXFIN_{day}0000_01D"
        sp3 = folder / "01_SP3" / f"{stem}_05M_ORB.SP3"
        if not sp3.exists():
            sp3.write_text(_sp3(day))
        clk = folder / "02_CLK" / f"{stem}_30S_CLK.CLK"
        if not clk.exists():
            clk.write_text(_clk(day))
