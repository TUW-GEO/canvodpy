"""File downloaders for auxiliary GNSS data."""

import functools
import gzip
import os
import shutil
import tempfile
import time
from abc import ABC, abstractmethod
from ftplib import FTP_TLS, error_perm
from pathlib import Path
from typing import Any
from urllib import error as urlerror
from urllib import request
from urllib.parse import urlparse

import structlog
from rich.progress import (
    BarColumn,
    DownloadColumn,
    Progress,
    TextColumn,
    TimeRemainingColumn,
    TransferSpeedColumn,
)

log = structlog.get_logger(__name__)


@functools.cache
def _log_server_choice(with_account: bool) -> None:
    """Log once per process whether NASA CDDIS is among the servers.

    The servers of each product and their order are in products.toml.
    """
    if with_account:
        log.info("aux_servers", nasa_cddis=True)
    else:
        log.info(
            "aux_servers",
            nasa_cddis=False,
            hint=(
                "To also download from NASA CDDIS, set "
                "CANVOD__PROCESSING__CREDENTIALS__NASA_EARTHDATA_ACC_MAIL "
                "in config/.env or as an environment variable"
            ),
        )


def _download_progress() -> Progress:
    """Create a Rich progress bar configured for file downloads."""
    return Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        DownloadColumn(),
        TransferSpeedColumn(),
        TimeRemainingColumn(),
    )


def _current_umask() -> int:
    umask = os.umask(0)
    os.umask(umask)
    return umask


# Bytes read from the server at a time.
_BLOCK_SIZE = 1 << 16

# Read once at import: os.umask sets the mask to read it, so calling it while
# download threads create files could give one of them the wrong mode.
_NEW_FILE_MODE = 0o666 & ~_current_umask()


def _temp_path(destination: Path) -> Path:
    """A new, empty temporary file next to *destination*, for one writer only.

    mkstemp creates it with mode 0600 and os.replace keeps that mode, so it
    gets the mode ``open()`` gives a new file: other users of a shared aux
    folder must be able to read the downloaded files.
    """
    fd, name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
    )
    try:
        os.chmod(name, _NEW_FILE_MODE)
    finally:
        os.close(fd)
    return Path(name)


def _move_into_place(downloaded: Path, destination: Path, compressed: bool) -> None:
    """Unpack *downloaded* if needed and move it to *destination* in one step.

    Several threads of a run can download the same file at once (adjacent
    days load each other's files, #462). Each writes its own temporary file,
    and the rename makes *destination* appear only once it is complete, so
    no reader sees a partly written file. If another writer's copy is
    already in place and can't be replaced (Windows, while it is open), it
    is the same product, and this copy is dropped.
    """
    finished = downloaded
    try:
        if compressed:
            finished = _temp_path(destination)
            with gzip.open(downloaded, "rb") as f_in, finished.open("wb") as f_out:
                shutil.copyfileobj(f_in, f_out)
        try:
            os.replace(finished, destination)
        except PermissionError:
            if not destination.exists():
                raise
    finally:
        downloaded.unlink(missing_ok=True)
        finished.unlink(missing_ok=True)


class ServerUnreachableError(RuntimeError):
    """A server could not be reached (no address, refused, no route)."""


def _unreachable(url: str) -> ServerUnreachableError:
    host = urlparse(url).hostname or url
    return ServerUnreachableError(
        f"{host} could not be reached. Check your network connection."
    )


class FileDownloader(ABC):
    """Protocol defining the interface for file downloading implementations."""

    @abstractmethod
    def download(
        self,
        url: str,
        destination: Path,
        file_info: dict[str, Any] | None = None,
    ) -> Path:
        """Download a file from a URL to a destination.

        Parameters
        ----------
        url : str
            Source URL.
        destination : Path
            Local path to save the file.
        file_info : dict[str, Any], optional
            Optional context for downloaders (e.g., agency, GPS week).

        Returns
        -------
        Path
            Path to the downloaded file.
        """
        pass

    def _is_network_error(self, exception: Exception) -> bool:
        """Whether an exception is network-connectivity related."""
        return False


class FtpDownloader(FileDownloader):
    """FTP downloader with progress bar and fallback servers.

    Parameters
    ----------
    alt_servers : list[str], optional
        Servers to try when the URL fails, with the URL's path. Default:
        none; the product's servers are tried by
        :meth:`AuxFile.download_with_fallback`, each with its own path.
    user_email : str, optional
        Email for authenticated FTP servers (NASA CDDIS).
    timeout_s : int
        Seconds to wait for a server, when connecting and for each read
        (``processing.aux_data.ftp_timeout_s``).
    """

    NASA_FTP = "ftp://gdc.cddis.eosdis.nasa.gov"
    ESA_FTP = "ftp://gssc.esa.int"

    def __init__(
        self,
        alt_servers: list[str] | None = None,
        user_email: str | None = None,
        timeout_s: int = 30,
    ):
        """Initialize downloader with optional alternate servers."""
        self.timeout_s = timeout_s
        if alt_servers is None:
            self.alt_servers = []
            _log_server_choice(with_account=user_email is not None)
        else:
            if user_email is None:
                self.alt_servers = [s for s in alt_servers if "cddis" not in s.lower()]
                if len(self.alt_servers) < len(alt_servers):
                    log.info("cddis_servers_skipped", reason="no credentials")
            else:
                self.alt_servers = alt_servers

        self.user_email = user_email

    def download(
        self,
        url: str,
        destination: Path,
        file_info: dict[str, Any] | None = None,
    ) -> Path:
        """Download a file with progress tracking and fallback servers.

        Parameters
        ----------
        url : str
            Primary URL to download from.
        destination : Path
            Local path to save the file.
        file_info : dict[str, Any], optional
            Additional information (agency, GPS week, etc.).

        Returns
        -------
        Path
            Path to the downloaded file.
        """
        start_time = time.time()
        destination.parent.mkdir(parents=True, exist_ok=True)

        log.info(
            "file_download_started",
            url=url,
            destination=str(destination),
            file_info=file_info,
        )

        try:
            result = self._try_download_url(url, destination)
            duration = time.time() - start_time

            log.info(
                "file_download_complete",
                url=url,
                destination=str(destination),
                duration_seconds=round(duration, 2),
                server="primary",
            )
            return result
        except Exception as e:
            # Check if this is a network connectivity issue
            if self._is_network_error(e):
                log.error(
                    "network_error",
                    error=str(e),
                    exception=type(e).__name__,
                )
                raise _unreachable(url) from e

            if not self.alt_servers:
                # The caller tries the next server and logs the failure.
                raise RuntimeError(
                    f"Failed to download file from primary server.\n"
                    f"\nPrimary URL: {url}\n"
                    f"Error: {e!s}\n"
                    f"\nPossible causes:\n"
                    f"  - File not yet available (product may not be published yet)\n"
                    f"  - Incorrect FTP path for server\n"
                    f"  - Temporary server issue"
                ) from e

            log.warning(
                "primary_download_failed",
                url=url,
                error=str(e),
                exception=type(e).__name__,
            )
            all_errors = [f"Primary server error: {e!s}"]

            for alt_server in self.alt_servers:
                try:
                    if file_info and "cddis" in alt_server.lower():
                        alt_url = self._construct_nasa_cddis_url(file_info)
                    else:
                        alt_url = self._construct_alternate_url(url, alt_server)

                    log.info(
                        "fallback_download_started",
                        alt_url=alt_url,
                        alt_server=alt_server,
                    )
                    result = self._try_download_url(alt_url, destination)
                    duration = time.time() - start_time

                    log.info(
                        "file_download_complete",
                        url=alt_url,
                        destination=str(destination),
                        duration_seconds=round(duration, 2),
                        server="fallback",
                        fallback_server=alt_server,
                    )
                    return result
                except Exception as alt_e:
                    # Check for network error on alternate server too
                    if self._is_network_error(alt_e):
                        raise _unreachable(alt_url) from alt_e

                    error_msg = f"Alternate server {alt_server} error: {alt_e!s}"
                    log.warning(
                        "fallback_download_failed",
                        alt_server=alt_server,
                        error=str(alt_e),
                        exception=type(alt_e).__name__,
                    )
                    all_errors.append(error_msg)

            raise RuntimeError(
                "Failed to download from all servers. Errors:\n" + "\n".join(all_errors)
            ) from e

    def _try_download_url(self, url: str, destination: Path) -> Path:
        """Attempt to download from a specific URL."""
        if urlparse(url).hostname == urlparse(self.NASA_FTP).hostname:
            return self._download_from_nasa_cddis(url, destination)

        temp_path = _temp_path(destination)
        try:
            with _download_progress() as progress:
                task = progress.add_task(destination.name, total=None)

                # urlopen, not urlretrieve: urlretrieve takes no timeout, so a
                # server that stops answering would block the run (#755). The
                # timeout holds for connecting and for each read.
                with (
                    request.urlopen(url, timeout=self.timeout_s) as response,
                    temp_path.open("wb") as out,
                ):
                    size = response.headers.get("Content-Length")
                    if size:
                        progress.update(task, total=int(size))
                    while block := response.read(_BLOCK_SIZE):
                        out.write(block)
                        progress.advance(task, len(block))
        except BaseException:
            temp_path.unlink(missing_ok=True)
            raise
        _move_into_place(temp_path, destination, compressed=url.endswith(".gz"))
        return destination

    def _download_from_nasa_cddis(self, url: str, destination: Path) -> Path:
        """Download file from NASA CDDIS server using FTPS."""
        if self.user_email is None:
            raise RuntimeError(
                "NASA CDDIS requires authentication. "
                "Set CANVOD__PROCESSING__CREDENTIALS__NASA_EARTHDATA_ACC_MAIL "
                "in config/.env.\n"
                "Register at: https://urs.earthdata.nasa.gov/users/new"
            )

        parts = url.replace("ftp://", "").replace("ftps://", "").split("/")
        host = parts[0]
        directory = "/".join(parts[1:-1])
        filename = parts[-1]

        log.debug("ftps_connecting", host=host)
        ftps = FTP_TLS(host=host, timeout=self.timeout_s)
        ftps.login(user="anonymous", passwd=self.user_email)
        ftps.prot_p()

        for subdir in directory.split("/"):
            if subdir:
                try:
                    ftps.cwd(subdir)
                except error_perm as e:
                    raise RuntimeError(
                        f"Failed to change to directory {subdir}: {e!s}"
                    ) from e

        if filename not in ftps.nlst():
            raise RuntimeError(f"File {filename} not found in directory {directory}")

        temp_path = _temp_path(destination)
        try:
            with temp_path.open("wb") as f, _download_progress() as progress:
                total = None
                try:
                    size = ftps.size(filename)
                    if size:
                        total = size
                except OSError, error_perm:
                    pass  # the size only sets the progress bar's total

                task = progress.add_task(filename, total=total)

                def write_callback(data):
                    f.write(data)
                    progress.advance(task, len(data))

                ftps.retrbinary(f"RETR {filename}", write_callback)
        except BaseException:
            temp_path.unlink(missing_ok=True)
            raise

        ftps.quit()
        _move_into_place(temp_path, destination, compressed=filename.endswith(".gz"))
        return destination

    def _is_network_error(self, exception: Exception) -> bool:
        """Check if exception indicates a network connectivity issue.

        Parameters
        ----------
        exception : Exception
            The exception to check.

        Returns
        -------
        bool
            True if the error is network-related.
        """
        # Refused on every platform: Windows says so in other words
        # (WinError 10061), which the messages and errno values below miss.
        if isinstance(exception, (ServerUnreachableError, ConnectionRefusedError)):
            return True

        # Check for common network error patterns
        error_str = str(exception).lower()
        network_indicators = [
            "nodename nor servname provided",  # DNS failure (errno 8)
            "no route to host",  # Network unreachable
            "network is unreachable",
            "temporary failure in name resolution",
            "connection refused",
            "no address associated with hostname",
            "name or service not known",  # DNS failure on Linux (EAI_NONAME)
        ]

        # Check error message
        if any(indicator in error_str for indicator in network_indicators):
            return True

        # Check errno codes for network issues
        if isinstance(exception, OSError):
            # Common network-related errno values
            network_errnos = {
                8,  # EAI_NONAME: nodename nor servname provided
                101,  # ENETUNREACH: Network unreachable
                113,  # EHOSTUNREACH: No route to host
                111,  # ECONNREFUSED: Connection refused
            }
            if exception.errno in network_errnos:
                return True

        # Check urllib errors
        if isinstance(exception, urlerror.URLError):
            if isinstance(exception.reason, OSError):
                return self._is_network_error(exception.reason)
            # urllib's FTP handler keeps the socket error only as the cause
            # and its text as the reason (urllib/request.py, ftp_open).
            if isinstance(exception.__cause__, Exception):
                return self._is_network_error(exception.__cause__)

        return False

    def _construct_alternate_url(self, original_url: str, alt_server: str) -> str:
        """Construct an alternate URL based on server's directory structure."""
        _, _, server_path = original_url.partition("://")
        server, _, path = server_path.partition("/")
        return f"{alt_server.rstrip('/')}/{path}"

    def _construct_nasa_cddis_url(self, file_info: dict) -> str:
        """Construct URL specifically for NASA CDDIS server."""
        gps_week = file_info.get("gps_week")
        filename = file_info.get("filename")
        return f"{self.NASA_FTP}/gnss/products/{gps_week}/{filename}.gz"
