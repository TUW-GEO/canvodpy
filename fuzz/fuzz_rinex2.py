"""Fuzz the RINEX 2 observation reader (``Rnxv2Obs``).

Allowed for bad input: ``RinexError`` and pydantic's ``ValidationError``
(docs/packages/readers/rinex-format.md, "Error handling"), but never
``UnicodeError``. A plain ``ValueError`` is a bug (canvodpy #680), and so
is a dataset without epochs from a file whose RINEX VERSION / TYPE gives another
RINEX version: it would lose the file's data without a word (canvodpy #785).
"""

from __future__ import annotations

import io

from fuzzing import as_file, main
from pydantic import ValidationError

from canvod.readers.gnss_specs.exceptions import RinexError
from canvod.readers.rinex.v2_11 import Rnxv2Obs

NAME = "FANA01INK_R_20250010000_01H_15S_AA.rnx"


def fuzz_one_input(data: bytes) -> None:
    """Read one input as a RINEX 2 file; raise only for a bug."""
    try:
        ds = Rnxv2Obs(fpath=as_file(data, NAME)).to_ds()
    except UnicodeError:
        raise
    except RinexError, ValidationError:
        # a documented error for bad input: not a bug
        return
    version = _version(data)
    if ds.sizes["epoch"] == 0 and version is not None and not 2 <= version < 3:
        msg = f"RINEX {version} read as RINEX 2 gave no epochs and no error"
        raise AssertionError(msg)


def _version(data: bytes) -> float | None:
    """The version of the ``RINEX VERSION / TYPE`` record, if it has one.

    The lines are split as the reader splits them (text mode, universal
    newlines).
    """
    lines = io.TextIOWrapper(io.BytesIO(data), encoding="ascii", errors="replace")
    for line in lines:
        if "END OF HEADER" in line:
            break
        if line.rstrip("\n").ljust(80)[60:80].strip() == "RINEX VERSION / TYPE":
            try:
                return float(line[:9])
            except ValueError:
                return None
    return None


if __name__ == "__main__":
    main(fuzz_one_input)
