"""Downloads of the same file at the same time leave one whole file (#462).

A run prepares several days in parallel, and adjacent days load each
other's orbit and clock files, so two threads can download one file at
once.
"""

import gzip
import io
import os
import stat
import sys
import threading
from pathlib import Path
from typing import ClassVar

from canvod.auxiliary.core import downloader as downloader_module
from canvod.auxiliary.core.downloader import FtpDownloader

CONTENT = b"".join(
    b"AS G%02d 2026 06 21 00 00  0.000000  1  0.1e-03\n" % (i % 32)
    for i in range(20000)
)
THREADS = 8


def _assert_readable_like_a_new_file(path: Path) -> None:
    """The file has the mode ``open()`` gives a new file, not mkstemp's 0600.

    Other users of a shared aux folder must be able to read it.
    """
    if sys.platform == "win32":
        return  # Windows has no group or other permission bits
    umask = os.umask(0)
    os.umask(umask)
    assert stat.S_IMODE(path.stat().st_mode) == 0o666 & ~umask


def _slow_server(monkeypatch, payload: bytes) -> None:
    """Serve ``payload`` in small pieces, all threads writing at the same time."""
    start = threading.Barrier(THREADS)

    class Response(io.BytesIO):
        headers: ClassVar[dict[str, str]] = {}

        def read(self, size: int = -1) -> bytes:
            return super().read(min(size, 4096))

    def urlopen(url, timeout=None):
        start.wait()
        return Response(payload)

    monkeypatch.setattr(downloader_module.request, "urlopen", urlopen)


def _download_at_once(destination: Path, url: str) -> list[Exception]:
    errors: list[Exception] = []

    def fetch() -> None:
        try:
            FtpDownloader().download(url, destination)
        except Exception as e:  # collected for the assertion
            errors.append(e)

    threads = [threading.Thread(target=fetch) for _ in range(THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return errors


def test_compressed_file_downloaded_by_several_threads_is_whole(monkeypatch, tmp_path):
    _slow_server(monkeypatch, gzip.compress(CONTENT))
    destination = tmp_path / "02_CLK" / "COD0MGXFIN_20261720000_01D_30S_CLK.CLK"

    errors = _download_at_once(
        destination, "ftp://gssc.esa.int/gnss/products/2424/" + destination.name + ".gz"
    )

    assert errors == []
    assert destination.read_bytes() == CONTENT
    assert list(destination.parent.iterdir()) == [destination]
    _assert_readable_like_a_new_file(destination)


def test_plain_file_downloaded_by_several_threads_is_whole(monkeypatch, tmp_path):
    _slow_server(monkeypatch, CONTENT)
    destination = tmp_path / "01_SP3" / "COD0MGXFIN_20261720000_01D_05M_ORB.SP3"

    errors = _download_at_once(
        destination, "ftp://gssc.esa.int/gnss/products/2424/" + destination.name
    )

    assert errors == []
    assert destination.read_bytes() == CONTENT
    assert list(destination.parent.iterdir()) == [destination]
    _assert_readable_like_a_new_file(destination)
