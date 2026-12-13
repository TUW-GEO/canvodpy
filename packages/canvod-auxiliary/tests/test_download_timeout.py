"""A download from a server that stops answering gives up (#755)."""

import socket
import threading
from pathlib import Path

import pytest

from canvod.auxiliary.core.downloader import FtpDownloader


@pytest.fixture
def silent_server():
    """A server that takes the connection and never says anything."""
    server = socket.create_server(("127.0.0.1", 0))
    accepted = []

    def accept():
        conn, _ = server.accept()
        accepted.append(conn)

    threading.Thread(target=accept, daemon=True).start()
    yield f"ftp://127.0.0.1:{server.getsockname()[1]}"
    for conn in accepted:
        conn.close()
    server.close()


def test_a_download_from_a_silent_server_fails_after_the_timeout(
    silent_server, tmp_path: Path
):
    ftp = FtpDownloader(alt_servers=[], timeout_s=1)
    raised = []

    def download():
        try:
            ftp.download(f"{silent_server}/x.sp3.gz", tmp_path / "x.sp3")
        except RuntimeError as e:
            raised.append(e)

    worker = threading.Thread(target=download, daemon=True)
    worker.start()
    worker.join(timeout=20)

    assert not worker.is_alive(), "the download still waits for the server"
    assert raised
    assert not (tmp_path / "x.sp3").exists()
