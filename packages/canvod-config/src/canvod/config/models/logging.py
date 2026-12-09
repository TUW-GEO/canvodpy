"""Logging configuration."""

from __future__ import annotations

from pathlib import Path
from typing import Any, ClassVar

from pydantic import Field, field_validator

from canvod.utils.tools import removed

from .base import _StrictModel


class LogDirNotSetError(ValueError):
    """File logging needs ``processing.logging.log_dir``, which is not set."""


class LoggingConfig(_StrictModel):
    """Logging configuration.

    Notes
    -----
    This is a Pydantic model for configuration validation.
    """

    removed_keys: ClassVar[dict[str, str]] = {
        "log_file_name": (
            "The setting 'processing.logging.log_file_name' was "
            "deprecated in v1.0.0 and removed in v2.0.0. It had no "
            "effect: the log files have fixed names under 'log_dir'. "
            "Remove it from your settings."
        ),
    }

    log_dir: Path | None = Field(
        None,
        description=(
            "Folder of the log files. Required for a processing run: a run "
            "stops if it is not set."
        ),
    )
    worker_log_retention_days: int = Field(
        30,
        ge=1,
        description=(
            "Days after which the log files of worker processes are deleted, "
            "counted from their last change. Each worker process writes its "
            "own files, with its process ID in the name."
        ),
    )
    log_path_depth: int = Field(
        6,
        ge=1,
        le=20,
        description="Number of path components to include in log file references",
    )

    @field_validator("log_dir", mode="before")
    @classmethod
    def _validate_log_dir(cls, v: object) -> object:
        """Expand ~ and reject the placeholder of the settings template."""
        if isinstance(v, str):
            if v.strip() in {"/path/to/logs", "/path/to/your/logs"}:
                raise ValueError(
                    f"log_dir is set to placeholder {v!r}: "
                    "set a real directory path in canvod-settings.yaml"
                )
            return Path(v).expanduser()
        return v

    def get_log_dir(self) -> Path:
        """Return the log folder, creating it if needed.

        Returns
        -------
        Path
            Log folder.

        Raises
        ------
        LogDirNotSetError
            If ``log_dir`` is not set.
        """
        if self.log_dir is None:
            raise LogDirNotSetError(
                "No log folder set. Set processing.logging.log_dir in "
                "canvod-settings.yaml, for example:\n\n"
                "processing:\n"
                "  logging:\n"
                "    log_dir: /path/to/your/logs"
            )
        self.log_dir.mkdir(parents=True, exist_ok=True)
        return self.log_dir

    @removed(
        "`LoggingConfig.get_log_file` was deprecated in v1.0.0 and removed in "
        "v2.0.0. Use `get_log_dir` instead: the log files have fixed names in it."
    )
    def get_log_file(self, *args: Any, **kwargs: Any) -> Any:
        """Removed in v2.0.0: use :meth:`get_log_dir`."""
