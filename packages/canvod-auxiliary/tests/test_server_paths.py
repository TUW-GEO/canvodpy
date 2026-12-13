"""Servers with their own directory layout, and HTTPS downloads (#699).

CODE serves its final multi-GNSS products from an HTTPS server laid out by
year, not by GPS week, and answers with a redirect. No network: downloads
are faked or come from a local HTTP server.
"""

from __future__ import annotations

import gzip
import http.server
import threading
from pathlib import Path

import pytest
from pydantic import ValidationError

from canvod.auxiliary.core.downloader import (
    FileDownloader,
    FtpDownloader,
    ServerUnreachableError,
)
from canvod.auxiliary.ephemeris import Sp3File
from canvod.auxiliary.products import get_product_spec
from canvod.auxiliary.products.check import check_registry
from canvod.auxiliary.products.registry_config import FtpServerConfig

_ESA = "ftp://gssc.esa.int"
_CODE = "https://download.aiub.unibe.ch"
_NASA = "ftps://gdc.cddis.eosdis.nasa.gov"
_ORB_2025003 = "COD0MGXFIN_20250030000_01D_05M_ORB.SP3"


class TestServerConfig:
    def test_https_server_with_own_path(self):
        server = FtpServerConfig(
            url=_CODE, path="/CODE_MGEX/CODE/{year}/{file}", priority=2
        )

        assert server.path == "/CODE_MGEX/CODE/{year}/{file}"

    def test_unknown_path_field_refused(self):
        with pytest.raises(ValidationError, match="doy"):
            FtpServerConfig(url=_CODE, path="/{year}/{doy}/{file}", priority=2)

    def test_plain_http_refused(self):
        with pytest.raises(ValidationError):
            FtpServerConfig(url="http://download.aiub.unibe.ch", priority=2)


class TestServerUrl:
    def test_week_layout_by_default(self):
        spec = get_product_spec("COD", "final")
        esa = next(s for s in spec.ftp_servers if s.url == _ESA)

        assert spec.server_url(esa, _ORB_2025003) == (
            f"{_ESA}/gnss/products/2347/{_ORB_2025003}.gz"
        )

    def test_code_server_by_year(self):
        spec = get_product_spec("COD", "final")
        code = next(s for s in spec.ftp_servers if s.url == _CODE)

        assert spec.server_url(code, _ORB_2025003) == (
            f"{_CODE}/CODE_MGEX/CODE/2025/{_ORB_2025003}.gz"
        )

    def test_code_server_between_esa_and_nasa(self):
        spec = get_product_spec("COD", "final")
        order = [s.url for s in sorted(spec.ftp_servers, key=lambda s: s.priority)]

        assert order == [_ESA, _CODE, _NASA]


class _Downloader(FileDownloader):
    """Has the files of ``available``; the hosts of ``unreachable`` don't answer."""

    def __init__(self, available: set[str], unreachable: set[str] = frozenset()):
        self.available = available
        self.unreachable = unreachable
        self.urls: list[str] = []

    def download(self, url: str, destination: Path, file_info=None) -> Path:
        self.urls.append(url)
        if any(url.startswith(host) for host in self.unreachable):
            raise OSError(8, "nodename nor servname provided, or not known")
        if url not in self.available:
            raise RuntimeError("not found")
        destination.write_text("data")
        return destination

    def _is_network_error(self, e: Exception) -> bool:
        return isinstance(e, OSError) and e.errno == 8


def _cod_final(tmp_path: Path, downloader: _Downloader) -> Sp3File:
    return Sp3File(
        date="2025003",
        agency="COD",
        product_type="final",
        ftp_server=_ESA,
        local_dir=tmp_path,
        downloader=downloader,
    )


class TestFallback:
    _ON_CODE = f"{_CODE}/CODE_MGEX/CODE/2025/{_ORB_2025003}.gz"

    def test_code_server_when_esa_lacks_the_file(self, tmp_path):
        downloader = _Downloader({self._ON_CODE})

        sp3 = _cod_final(tmp_path, downloader)

        assert sp3.fpath == tmp_path / _ORB_2025003
        assert downloader.urls == [
            f"{_ESA}/gnss/products/2347/{_ORB_2025003}.gz",
            self._ON_CODE,
        ]

    def test_code_server_when_esa_is_unreachable(self, tmp_path):
        downloader = _Downloader({self._ON_CODE}, unreachable={_ESA})

        sp3 = _cod_final(tmp_path, downloader)

        assert sp3.fpath == tmp_path / _ORB_2025003

    def test_no_server_reachable(self, tmp_path):
        downloader = _Downloader(set(), unreachable={_ESA, _CODE})

        with pytest.raises(RuntimeError, match="No internet connection"):
            _cod_final(tmp_path, downloader)


def test_closed_port_is_an_unreachable_server(tmp_path):
    import socket

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]  # closed again when the block ends
    downloader = FtpDownloader(alt_servers=[], timeout_s=5)

    with pytest.raises(ServerUnreachableError, match=r"127\.0\.0\.1") as exc:
        downloader.download(f"ftp://127.0.0.1:{port}/x.gz", tmp_path / "x")
    assert downloader._is_network_error(exc.value)


def test_refused_in_windows_words_is_an_unreachable_server():
    from urllib.error import URLError

    refused = ConnectionRefusedError(
        10061,
        "No connection could be made because the target machine actively refused it",
    )

    assert FtpDownloader(alt_servers=[])._is_network_error(URLError(refused))


def test_refused_ftp_connection_as_urllib_reports_it():
    """urllib's FTP handler gives the refusal as text, with the error as cause."""
    from urllib.error import URLError

    refused = ConnectionRefusedError(
        10061,
        "No connection could be made because the target machine actively refused it",
    )
    error = URLError(f"ftp error: {refused}")
    error.__cause__ = refused

    assert FtpDownloader(alt_servers=[])._is_network_error(error)


class _RedirectingHandler(http.server.BaseHTTPRequestHandler):
    """Redirects ``/file.gz`` to ``/store/file.gz``, as CODE's server does."""

    payload = gzip.compress(b"orbit\n")

    def do_GET(self):
        self._answer(body=True)

    def do_HEAD(self):
        self._answer(body=False)

    def _answer(self, body: bool) -> None:
        if self.path == "/file.gz":
            self.send_response(301)
            self.send_header("Location", "/store/file.gz")
            self.end_headers()
        elif self.path == "/store/file.gz":
            self.send_response(200)
            self.send_header("Content-Length", str(len(self.payload)))
            self.end_headers()
            if body:
                self.wfile.write(self.payload)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def redirecting_server():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _RedirectingHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_download_follows_the_redirect(redirecting_server, tmp_path):
    downloaded = FtpDownloader(alt_servers=[]).download(
        f"{redirecting_server}/file.gz", tmp_path / "file"
    )

    assert downloaded.read_bytes() == b"orbit\n"


def test_http_lister_finds_files_behind_a_redirect(redirecting_server):
    from canvod.auxiliary.products.check import server_lister

    found = server_lister(None)(redirecting_server, "/", ["file.gz", "other.gz"])

    assert found == {"file.gz"}


class TestCheck:
    def test_cod_final_found_on_code_server(self):
        spec = get_product_spec("COD", "final")
        calls = []

        def list_dir(server, path, wanted):
            calls.append((server, path))
            if server != _CODE:
                return set()
            return set(wanted)

        [result] = check_registry(["2025003"], list_dir, False, [spec])

        assert result.ok
        assert result.servers == [_CODE]
        assert (_CODE, "/CODE_MGEX/CODE/2025/") in calls


def test_each_server_tried_once_with_an_account(monkeypatch, tmp_path):
    """With a NASA CDDIS account, ESA unreachable and the file on no server."""
    tried = []

    def try_url(self, url, destination):
        tried.append(url)
        if url.startswith(_ESA):
            raise OSError(8, "nodename nor servname provided, or not known")
        raise FileNotFoundError(f"550 {url} not found")

    monkeypatch.setattr(FtpDownloader, "_try_download_url", try_url)

    with pytest.raises(RuntimeError) as exc:
        Sp3File(
            date="2025003",
            agency="COD",
            product_type="final",
            ftp_server=_ESA,
            local_dir=tmp_path,
            user_email="someone@example.org",
        )

    assert "No internet connection" not in str(exc.value)
    assert _ORB_2025003 in str(exc.value)
    assert [url.split("/")[2] for url in tried] == [
        "gssc.esa.int",
        "download.aiub.unibe.ch",
        "gdc.cddis.eosdis.nasa.gov",
    ] * (len(tried) // 3)
    assert len(tried) == 3 * len(
        get_product_spec("COD", "final").sp3_filenames("2025003")
    )
