"""Paths in the log books: relative to the site's data root, never absolute (#692).

A store that is shared or published must not carry the user name and
folder layout of the computer that wrote it. The GNSS log book therefore
records a file by its path below the site's data root
(``gnss_site_data_root``), and the VOD log book records a GNSS store by
its id and UUID.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

#: Log-book columns of a GNSS store that hold a file's path.
GNSS_PATH_COLUMNS = ("fname", "rel_path", "physical_path")


def path_below_root(path: Path | str, root: Path | str) -> str:
    """``path`` relative to ``root``, with ``/`` between its parts.

    A path not under ``root`` (a file written on another computer, or
    outside the site's data root) keeps its file name only. A path that
    is relative already is kept as it is.
    """
    text = str(path)
    if not is_absolute(text):
        return PurePosixPath(*_parts(text)).as_posix()
    if not Path(text).is_absolute():
        # Absolute on another system only (C:\... read on POSIX, or
        # /home/... on Windows): it can't lie below this computer's data
        # root, and joining it to the current folder would keep its parts.
        return _parts(text)[-1]
    path, root = Path(text), Path(root)
    for candidate, base in (
        (path, root),
        (Path(os.path.abspath(path)), Path(os.path.abspath(root))),
        (path.resolve(), root.resolve()),
    ):
        try:
            return candidate.relative_to(base).as_posix()
        except ValueError:
            continue
    return _parts(text)[-1] if _parts(text) else ""


def is_absolute(text: str) -> bool:
    """Whether ``text`` is an absolute path on POSIX or Windows."""
    return bool(text) and (
        PurePosixPath(text).is_absolute()
        or PureWindowsPath(text).is_absolute()
        or text.startswith("\\\\")
    )


def _parts(text: str) -> tuple[str, ...]:
    """The parts of a POSIX or Windows path written as text."""
    return tuple(p for p in PureWindowsPath(text).parts if p not in ("\\", "/"))


def gnss_store_reference(repository: Mapping[str, Any]) -> dict[str, str]:
    """How a VOD log book names a GNSS store: its id and UUID.

    ``repository`` is the GNSS store's repository metadata. The id
    (``{site}-gnss``) is readable; the UUID tells apart a store rebuilt
    under the same id.
    """
    identity = repository.get("identity") or {}
    return {
        "id": str(identity.get("id") or ""),
        "uuid": str(identity.get("uuid") or ""),
    }
