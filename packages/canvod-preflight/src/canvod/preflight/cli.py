"""Removed in v2.0.0: the ``canvod-preflight`` command (ADR 0027).

The command stays installed and fails with a message that names its
replacement, ``canvodpy config validate``.
"""

from __future__ import annotations

import sys

from canvod.utils.tools import RemovedError

MESSAGE = (
    "The canvod-preflight command was deprecated in v1.0.0 and removed in "
    "v2.0.0. Use canvodpy config validate instead."
)


def app() -> None:
    """Fail with the message that names the command's replacement."""
    print(f"Error: {RemovedError(MESSAGE)}", file=sys.stderr)
    raise SystemExit(1)


if __name__ == "__main__":
    app()
