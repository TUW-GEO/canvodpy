"""RINEX 3.04/3.05 navigation files: the broadcast ephemeris records.

A navigation file holds one record per satellite and reference time: the
orbit parameters the satellite broadcasts. :func:`read_rinex_nav` reads the
records of one or more files into one dataset per system, each with a
``record`` dimension.

Read so far: GPS (RINEX 3.05, Table A6), Galileo (Table A8), GLONASS
(Table A10), QZSS (Table A12), BeiDou (Table A14) and SBAS (Table A16).
Records of the other systems are skipped. Times of clock are converted to
GPS time, like the observation epochs; times of ephemeris and weeks stay
as written, in the system's time. GLONASS times of clock are UTC: they take
the leap seconds the file's header states (``LEAP SECONDS``, as the
satellites broadcast them), else canVODpy's table
(:mod:`canvod.readers.gnss_specs.leap_seconds`).

The record layout is fixed-width: a record starts with the satellite
(``A1,I2.2``) and its epoch on the first line, followed by lines of four
``D19.12`` fields after four blanks (RINEX 3.05, Section 6 and Table A6).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import xarray as xr

from canvod.readers.gnss_specs.exceptions import RinexNavError
from canvod.readers.gnss_specs.leap_seconds import (
    GPS_EPOCH_UTC,
    LEAP_SECONDS_KNOWN_UNTIL,
    gps_minus_utc,
)

#: RINEX versions this reader knows.
SUPPORTED_VERSIONS = ("3.04", "3.05")

#: The fields of a GPS record in file order (RINEX 3.05, Table A6). Angles
#: are radians, times seconds of the GPS week.
GPS_FIELDS: tuple[str | None, ...] = (
    "af0",  # SV clock bias (s)
    "af1",  # SV clock drift (s/s)
    "af2",  # SV clock drift rate (s/s2)
    "iode",
    "crs",  # (m)
    "delta_n",  # (rad/s)
    "m0",  # (rad)
    "cuc",  # (rad)
    "e",
    "cus",  # (rad)
    "sqrt_a",  # (sqrt(m))
    "toe",  # time of ephemeris (s of GPS week)
    "cic",  # (rad)
    "omega0",  # (rad)
    "cis",  # (rad)
    "i0",  # (rad)
    "crc",  # (m)
    "omega",  # (rad)
    "omega_dot",  # (rad/s)
    "idot",  # (rad/s)
    "l2_codes",
    "week",  # GPS week of toe, continuous (not mod 1024)
    "l2p_flag",
    "sv_accuracy",  # (m)
    "health",
    "tgd",  # (s)
    "iodc",
    "transmission_time",  # (s of GPS week)
    "fit_interval",  # (hours)
)

#: The fields of a Galileo record in file order (RINEX 3.05, Table A8),
#: ``None`` for spares. Times are seconds of the GAL week, which is the
#: continuous GPS week (Table A8, note *****).
GALILEO_FIELDS: tuple[str | None, ...] = (
    "af0",
    "af1",
    "af2",
    "iodnav",
    "crs",
    "delta_n",
    "m0",
    "cuc",
    "e",
    "cus",
    "sqrt_a",
    "toe",
    "cic",
    "omega0",
    "cis",
    "i0",
    "crc",
    "omega",
    "omega_dot",
    "idot",
    "data_sources",  # bit 0 I/NAV E1-B, bit 1 F/NAV E5a-I, bit 2 I/NAV E5b-I
    "week",  # GAL week of toe, continuous, aligned to the GPS week
    None,
    "sisa",  # (m)
    "health",
    "bgd_e5a_e1",  # (s)
    "bgd_e5b_e1",  # (s)
    "transmission_time",  # (s of GAL week)
)

#: The fields of a QZSS record in file order (RINEX 3.05, Table A12): those
#: of GPS, with the fit interval flag (0: 2 hours) in place of the hours.
QZSS_FIELDS: tuple[str | None, ...] = (*GPS_FIELDS[:-1], "fit_interval_flag")

#: The fields of a BeiDou record in file order (RINEX 3.05, Table A14),
#: ``None`` for spares. Times are seconds of the BDT week.
BEIDOU_FIELDS: tuple[str | None, ...] = (
    "af0",
    "af1",
    "af2",
    "aode",
    "crs",
    "delta_n",
    "m0",
    "cuc",
    "e",
    "cus",
    "sqrt_a",
    "toe",  # (s of BDT week)
    "cic",
    "omega0",
    "cis",
    "i0",
    "crc",
    "omega",
    "omega_dot",
    "idot",
    None,
    "week",  # BDT week of toe, continuous; BDT week 0 is GPS week 1356
    None,
    "sv_accuracy",  # (m)
    "sat_h1",
    "tgd1",  # B1/B3 (s)
    "tgd2",  # B2/B3 (s)
    "transmission_time",  # (s of BDT week)
    "aodc",
)

#: The fields of a GLONASS record in file order (RINEX 3.05, Table A10):
#: position, velocity and luni-solar acceleration in the PZ-90 frame, in
#: km, km/s and km/s2. The last four fields are the fifth line RINEX 3.05
#: added; NaN in RINEX 3.04 files.
GLONASS_FIELDS: tuple[str | None, ...] = (
    "minus_tau_n",  # SV clock bias (s), -TauN
    "gamma_n",  # SV relative frequency bias, +GammaN
    "frame_time",  # message frame time tk + nd*86400 (s of the UTC week)
    "x",
    "vx",
    "ax",
    "health",  # 0 healthy, 1 unhealthy (MSB of Bn)
    "y",
    "vy",
    "ay",
    "frequency_number",  # -7...+13
    "z",
    "vz",
    "az",
    "age",  # age of operational information E (days)
    "status_flags",
    "delta_tau_l1_l2",  # L1/L2 group delay difference (s)
    "urai",
    "health_flags",
)

#: The fields of an SBAS record in file order (RINEX 3.05, Table A16):
#: position, velocity and acceleration in ECEF at the time of clock, in km,
#: km/s and km/s2, from the GEO navigation message (MT9).
SBAS_FIELDS: tuple[str | None, ...] = (
    "af0",  # SV clock bias (s), aGf0
    "af1",  # SV relative frequency bias, aGf1
    "transmission_time",  # (s of GPS week)
    "x",
    "vx",
    "ax",
    "health",  # bits 0-3 MT17 health, bit 4 no MT17, bit 5 URA index 15
    "y",
    "vy",
    "ay",
    "ura",  # (m), 32767 for URA index 15 (Section 5.4.4)
    "z",
    "vz",
    "az",
    "iodn",  # issue of data navigation
)

#: Fields of each system read, by system letter.
FIELDS: dict[str, tuple[str | None, ...]] = {
    "G": GPS_FIELDS,
    "E": GALILEO_FIELDS,
    "R": GLONASS_FIELDS,
    "J": QZSS_FIELDS,
    "C": BEIDOU_FIELDS,
    "S": SBAS_FIELDS,
}

#: Fields that, with satellite and time of clock, identify a record: a
#: record repeats in every file written while it was current. Galileo sends
#: the same issue of data in I/NAV and F/NAV records.
_RECORD_KEYS: dict[str, tuple[str, ...]] = {
    "G": ("iode",),
    "E": ("iodnav", "data_sources"),
    "R": (),
    "J": ("iode",),
    "C": ("aode",),
    "S": ("iodn",),
}

#: Time of clock minus GPS time, by system (RINEX 3.05, Table 1 and 2:
#: BDT = GPS - 14 s; GAL and QZS equal GPS; SBAS is GPS time, Section
#: 5.4.4). GLONASS times of clock are UTC (Table A10), which differs from
#: GPS time by the leap seconds of the date: :func:`_glonass_gps_minus_utc`.
_TOC_MINUS_GPS = {"C": -14}

#: Start of BDT, from which BDS weeks count; BDT is GPS time - 14 s (RINEX
#: 3.04, Section 8.1).
_BDT_EPOCH_UTC = datetime(2006, 1, 1, tzinfo=UTC)
_GPS_MINUS_BDT = 14

#: Source of each system's records.
_SOURCES = {
    "G": "RINEX 3.05, Table A6",
    "E": "RINEX 3.05, Table A8",
    "R": "RINEX 3.05, Table A10",
    "J": "RINEX 3.05, Table A12",
    "C": "RINEX 3.05, Table A14",
    "S": "RINEX 3.05, Table A16",
}

_FIELD_WIDTH = 19


@dataclass(frozen=True)
class _HeaderLeapSeconds:
    """The ``LEAP SECONDS`` line of a header (RINEX 3.04, Table A5), as GPS - UTC.

    ``future`` applies from ``change`` (00:00 UTC of the day after the leap
    second) on; both are ``None`` if the line doesn't give them.
    """

    current: int
    future: int | None = None
    change: datetime | None = None

    def at(self, utc: datetime) -> int:
        """GPS - UTC in seconds at the UTC time ``utc``."""
        if self.future is not None and self.change is not None and utc >= self.change:
            return self.future
        return self.current


def _header_leap_seconds(line: str, path: Path) -> _HeaderLeapSeconds:
    """Read a header's ``LEAP SECONDS`` line (RINEX 3.04, Table A5).

    Four ``I6`` fields: the current leap seconds, the future (or past) ones
    ΔtLSF, their week WN_LSF (continuous) and day DN, the day before the
    leap second (1-7 for GPS, 0-6 for BDS); then the time system, ``GPS``
    (blank) or ``BDS``. BDS counts its leap seconds and weeks from 2006
    (Table A5, Note 2).
    """
    system = line[24:27].strip() or "GPS"
    try:
        current, future, week, day = (
            int(text) if (text := line[i : i + 6].strip()) else None
            for i in range(0, 24, 6)
        )
        if current is None or system not in ("GPS", "BDS"):
            raise ValueError(line[:27].rstrip())
        offset = _GPS_MINUS_BDT if system == "BDS" else 0
        if future is None or week is None or day is None:
            return _HeaderLeapSeconds(current + offset)
        # the change is at the end of day DN of week WN_LSF, GPS: day 1 is
        # Sunday, the first day of the week; BDS: day 0 is
        if system == "GPS":
            start, days = GPS_EPOCH_UTC, day
            valid = 1 <= day <= 7
        else:
            start, days = _BDT_EPOCH_UTC, day + 1
            valid = 0 <= day <= 6
        if not valid or week < 0:
            raise ValueError(f"week {week}, day {day}")
        change = start + timedelta(weeks=week, days=days)
    except (ValueError, OverflowError) as error:
        msg = f"{path}: the header's LEAP SECONDS line can't be read ({error})"
        raise RinexNavError(msg) from error
    return _HeaderLeapSeconds(current + offset, future + offset, change)


def _glonass_gps_minus_utc(utc: datetime, header: _HeaderLeapSeconds | None) -> int:
    """GPS - UTC in seconds at a GLONASS time of clock.

    The header's leap seconds where it states them, checked against the
    table where that holds the date; else the table's.

    Raises ``ValueError`` if they disagree, or if neither holds the date.
    """
    table = None if utc >= LEAP_SECONDS_KNOWN_UNTIL else gps_minus_utc(utc)
    if header is None:
        if table is None:
            msg = (
                f"the GLONASS time of clock {utc.isoformat()} is UTC; it is after "
                f"{LEAP_SECONDS_KNOWN_UNTIL.date()}, up to which canVODpy knows "
                "the leap seconds (GPS - UTC), and the header has no LEAP SECONDS "
                "line to give them. Update canVODpy; the table is "
                "canvod.readers.gnss_specs.leap_seconds, from IERS Bulletin C."
            )
            raise ValueError(msg)
        return table
    stated = header.at(utc)
    if table is not None and stated != table:
        msg = (
            f"the header's LEAP SECONDS line says {stated} s of GPS - UTC at "
            f"{utc.isoformat()}, IERS Bulletin C {table} s"
        )
        raise ValueError(msg)
    return stated


def _header(lines: list[str], path: Path) -> tuple[int, _HeaderLeapSeconds | None]:
    """Check the header of a navigation file.

    Returns the index of its first record line and its leap seconds, if it
    states them.
    """
    first = lines[0] if lines else ""
    version = first[:9].strip()
    if "RINEX VERSION / TYPE" not in first or first[20:21] != "N":
        raise RinexNavError(f"{path} is not a RINEX navigation file")
    if version not in SUPPORTED_VERSIONS:
        raise RinexNavError(
            f"{path} is RINEX {version}; navigation files are read in RINEX "
            f"{' and '.join(SUPPORTED_VERSIONS)}"
        )
    leap_seconds = None
    for i, line in enumerate(lines):
        if "LEAP SECONDS" in line[60:]:
            leap_seconds = _header_leap_seconds(line, path)
        if "END OF HEADER" in line[60:]:
            return i + 1, leap_seconds
    raise RinexNavError(f"{path} has no END OF HEADER line")


def _records(lines: list[str], start: int) -> Iterable[tuple[int, list[str]]]:
    """Line number (from 1) and lines of each record.

    A record line starts with its satellite.
    """
    record: list[str] = []
    first = start + 1
    for number, line in enumerate(lines[start:], start=start + 1):
        if not line.strip():
            continue
        if line[0] != " " and record:
            yield first, record
            record = []
        if not record:
            first = number
        record.append(line)
    if record:
        yield first, record


def _record_epoch(line: str) -> tuple[int, str]:
    """Satellite number and time of clock (ISO text) of a record's first line.

    Raises ``ValueError`` if either can't be read.
    """
    # QZSS writes the number as I2, the others as I2.2 (Table A12)
    number = int(line[1:3])
    year, month, day, hour, minute, second = map(int, line[4:23].split())
    epoch = f"{year:04d}-{month:02d}-{day:02d}T{hour:02d}:{minute:02d}:{second:02d}"
    np.datetime64(epoch)  # raises for a date that doesn't exist
    return number, epoch


def _check_fields(texts: list[str]) -> None:
    """Raise ``ValueError`` for a field that isn't blank or a number.

    Converts as :func:`_system_records` does, so what passes here converts
    there.
    """
    values = np.char.replace(np.array(texts, dtype=str), "D", "E")
    np.where(np.char.strip(values) == "", "nan", values).astype(np.float64)


def _fields(record: list[str]) -> list[str]:
    """The numeric fields of a record, as text: 3 on the first line, 4 after."""
    first = record[0]
    fields = [
        first[23 + _FIELD_WIDTH * k : 23 + _FIELD_WIDTH * (k + 1)] for k in range(3)
    ]
    for line in record[1:]:
        fields += [
            line[4 + _FIELD_WIDTH * k : 4 + _FIELD_WIDTH * (k + 1)] for k in range(4)
        ]
    return fields


def _system_records(
    system: str,
    svs: list[str],
    epochs: list[str],
    texts: list[list[str]],
    toc_minus_gps: list[int],
) -> xr.Dataset:
    """The records of one system as a dataset along ``record``.

    ``toc_minus_gps`` is each record's time of clock minus GPS time, in
    seconds.
    """
    fields = FIELDS[system]
    values = np.char.replace(np.array(texts, dtype=str), "D", "E")
    values = np.where(np.char.strip(values) == "", "nan", values).astype(np.float64)
    toc = np.array(epochs, dtype="datetime64[ns]") - np.array(
        toc_minus_gps, dtype="timedelta64[s]"
    )
    sv = np.array(svs, dtype=str)

    keys = [sv, toc] + [
        np.nan_to_num(values[:, fields.index(name)], nan=-1.0)
        for name in _RECORD_KEYS[system]
    ]
    _, first = np.unique(np.rec.fromarrays(keys), return_index=True)
    order = first[np.lexsort((toc[first], sv[first]))]

    ds = xr.Dataset(
        {
            name: ("record", values[order, i])
            for i, name in enumerate(fields)
            if name is not None
        },
        coords={"sv": ("record", sv[order]), "toc": ("record", toc[order])},
    )
    ds["toc"].attrs["time_system"] = "GPS"
    ds.attrs["source"] = f"RINEX navigation files ({_SOURCES[system]})"
    return ds


def read_rinex_nav(paths: Iterable[Path]) -> dict[str, xr.Dataset]:
    """Read the broadcast ephemeris records of RINEX navigation files.

    Parameters
    ----------
    paths : Iterable[Path]
        RINEX 3.04/3.05 navigation files, for example the files of one
        receiver-day. A record in several files is kept once.

    Returns
    -------
    dict[str, xr.Dataset]
        One dataset per system letter found (``"G"``, ``"E"``, ``"R"``,
        ``"J"``, ``"C"``, ``"S"``), with one entry per record along
        ``record``, sorted by satellite and time of clock: coordinates
        ``sv`` (e.g. ``"G01"``) and ``toc`` (time of clock, GPS time), and
        one variable per field of the system's table in :data:`FIELDS`.

    Raises
    ------
    ValueError
        If no files are given.
    RinexNavError
        If a file is not a RINEX 3.04/3.05 navigation file, a record can't
        be read (the message names the file and line), or the files hold no
        record of a system read. Also if a GLONASS time of clock is after
        the leap seconds canVODpy knows and the file's header doesn't state
        them, or if the header's leap seconds disagree with canVODpy's. It
        is a ``ValueError`` too.
    """
    paths = [Path(path) for path in paths]
    if not paths:
        raise ValueError("no navigation files given")
    found: dict[str, tuple[list[str], list[str], list[list[str]], list[int]]] = {}
    for path in paths:
        # RINEX is ASCII; a byte that isn't becomes U+FFFD, one character per
        # byte, so the fixed columns stay in place
        lines = path.read_text(encoding="ascii", errors="replace").splitlines()
        start, leap_seconds = _header(lines, path)
        for number, record in _records(lines, start):
            system = record[0][0]
            fields = FIELDS.get(system)
            if fields is None:
                continue
            values = (_fields(record) + [""] * len(fields))[: len(fields)]
            try:
                sv_number, epoch = _record_epoch(record[0])
                _check_fields(values)
                if system == "R":
                    utc = datetime.fromisoformat(epoch).replace(tzinfo=UTC)
                    offset = -_glonass_gps_minus_utc(utc, leap_seconds)
                else:
                    offset = _TOC_MINUS_GPS.get(system, 0)
            except ValueError as error:
                msg = f"{path}, line {number}: the record can't be read ({error})"
                raise RinexNavError(msg) from error
            svs, epochs, texts, offsets = found.setdefault(system, ([], [], [], []))
            svs.append(f"{system}{sv_number:02d}")
            epochs.append(epoch)
            texts.append(values)
            offsets.append(offset)
    if not found:
        raise RinexNavError(
            f"{', '.join(str(path) for path in paths)} hold no record of "
            f"{', '.join(sorted(FIELDS))}; navigation records of the other "
            "systems are not read yet"
        )
    return {
        system: _system_records(system, *columns)
        for system, columns in sorted(found.items())
    }
