"""A damaged RINEX 3 header ends in CorruptedFileError naming the file.

A header of another RINEX version ends in a ValidationError naming the file.
"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from canvod.readers.gnss_specs.exceptions import CorruptedFileError
from canvod.readers.rinex.v3_04 import Rnxv3Header

NAME = "FANA01INK_R_20250010000_15M_05S_AA.rnx"


def _line(body: str, label: str) -> str:
    return f"{body:<60}{label}\n"


@pytest.mark.parametrize(
    "position",
    [
        "",
        "  4027881.8",
        "  4027881.8  306998.2",
        "  4027881.8  306998.2  4919499.0",
        "  4027881.8  306998.2  4919499.0  1.0",
        "  4027881.8  306998.2  4919499.0  1.0  1.0",
        "  4027881.8  306998.2  4919499.0  1.0  1.0  1.0",
    ],
    ids=["blank", "one", "two", "three", "four", "five", "six"],
)
def test_a_version_2_header_is_refused_for_its_version(
    tmp_path: Path, position: str
) -> None:
    # The version is read from the first line before georinex reads the
    # rest with its version 2 parser, which passes every number of APPROX
    # POSITION XYZ to the coordinate conversion and fails on any count but
    # three (canvodpy #716, #733).
    path = tmp_path / NAME
    path.write_text(
        _line("     2.11           OBSERVATION DATA    G (GPS)", "RINEX VERSION / TYPE")
        + _line(position, "APPROX POSITION XYZ")
        + _line("     1    C1", "# / TYPES OF OBSERV")
        + _line("", "END OF HEADER")
    )
    with pytest.raises(
        ValidationError, match=r"_AA\.rnx: RINEX version 2\.11 is not 3\.0x"
    ):
        Rnxv3Header.from_file(path)


@pytest.mark.parametrize(
    ("label", "body", "match"),
    [
        ("TIME OF FIRST OBS", None, "TIME OF FIRST OBS is missing"),
        ("TIME OF FIRST OBS", "  2025    xx     1", "malformed TIME OF FIRST OBS"),
        (
            "TIME OF FIRST OBS",
            "  2025    13     1     0     0    0.0000000     GPS",
            "month must be in 1..12",
        ),
        (
            "TIME OF FIRST OBS",
            "  2025     1     1     0     0    0.0000000",
            "compulsory in mixed files",
        ),
    ],
    ids=["missing", "garbage", "month-13", "no-time-system"],
)
def test_a_damaged_record_names_the_file(
    tmp_path: Path, label: str, body: str | None, match: str
) -> None:
    records = {
        "RINEX VERSION / TYPE": "     3.04           OBSERVATION DATA    M",
        "PGM / RUN BY / DATE": f"{'canvodpy':<20}{'JRRT':<20}20250101 000000 UTC",
        "MARKER NAME": "FANA",
        "APPROX POSITION XYZ": "  5004115.3010  2463414.9340 -3086206.1040",
        "SYS / # / OBS TYPES": "G    1 S1C",
        "TIME OF FIRST OBS": "  2025     1     1     0     0    0.0000000     GPS",
    }
    if body is None:
        del records[label]
    else:
        records[label] = body
    path = tmp_path / NAME
    path.write_text(
        "".join(_line(b, lab) for lab, b in records.items())
        + _line("", "END OF HEADER")
    )
    with pytest.raises(CorruptedFileError, match=rf"_AA\.rnx: .*{match}"):
        Rnxv3Header.from_file(path)
