"""Header records with fixed columns whose names may contain blanks (#786).

RINEX 3.04, Table A2: ``OBSERVER / AGENCY`` is A20, A40, ``REC # / TYPE /
VERS`` 3A20 and ``ANT # / TYPE`` 2A20. The header dictionary keeps the 60
columns of each record unstripped (georinex).
"""

from canvod.readers.rinex.v3_04 import Rnxv3Header

OBSERVER = "J R R Tolkien"
AGENCY = "Fangorn Forest Watch"
ANTENNA_TYPE = "TRM59800.00     NONE"  # IGS name: model, then the radome


def test_an_observer_with_blanks_keeps_its_agency() -> None:
    record = {"OBSERVER / AGENCY": f"{OBSERVER:<20}{AGENCY:<40}"}
    assert Rnxv3Header._get_observer_agency(record) == (OBSERVER, AGENCY)


def test_a_receiver_type_with_blanks_keeps_number_and_version() -> None:
    record = {
        "REC # / TYPE / VERS": f"{'3047561':<20}{'SEPT POLARX5':<20}{'5.5.0':<20}"
    }
    assert Rnxv3Header._get_receiver_num_type_version(record) == (
        "3047561",
        "SEPT POLARX5",
        "5.5.0",
    )


def test_an_antenna_type_keeps_its_radome() -> None:
    record = {"ANT # / TYPE": f"{'1441112501':<20}{ANTENNA_TYPE:<20}{'':<20}"}
    assert Rnxv3Header._get_antenna_num_type(record) == ("1441112501", ANTENNA_TYPE)


def test_blank_fields_stay_blank_in_their_column() -> None:
    record = {"REC # / TYPE / VERS": f"{'':<20}{'SEPT POLARX5':<20}{'':<20}"}
    assert Rnxv3Header._get_receiver_num_type_version(record) == (
        "",
        "SEPT POLARX5",
        "",
    )
    assert Rnxv3Header._get_observer_agency({"OBSERVER / AGENCY": " " * 60}) == (
        "",
        "",
    )
