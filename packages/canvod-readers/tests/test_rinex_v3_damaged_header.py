"""A damaged RINEX header ends in CorruptedFileError naming the file."""

from pathlib import Path

import pytest

from canvod.readers.gnss_specs.exceptions import CorruptedFileError
from canvod.readers.rinex.v3_04 import Rnxv3Header

NAME = "FANA01INK_R_20250010000_15M_05S_AA.rnx"


def _line(body: str, label: str) -> str:
    return f"{body:<60}{label}\n"


@pytest.mark.parametrize(
    "position",
    [
        "  4027881.8  306998.2  4919499.0  1.0",
        "  4027881.8  306998.2  4919499.0  1.0  1.0",
    ],
    ids=["four-numbers", "five-numbers"],
)
def test_a_version_2_header_with_extra_position_numbers(
    tmp_path: Path, position: str
) -> None:
    # georinex passes the fourth number on as the ellipsoid (canvodpy #716)
    path = tmp_path / NAME
    path.write_text(
        _line("     2.11           OBSERVATION DATA    G (GPS)", "RINEX VERSION / TYPE")
        + _line(position, "APPROX POSITION XYZ")
        + _line("     1    C1", "# / TYPES OF OBSERV")
        + _line("", "END OF HEADER")
    )
    with pytest.raises(CorruptedFileError, match=r"_AA\.rnx: the RINEX header"):
        Rnxv3Header.from_file(path)
