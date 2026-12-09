"""Logging utilities for canvodpy.

Uses structlog for LLM-friendly log output. Scientists can feed logs to
LLMs for debugging assistance.

Examples
--------
Get a logger:

    >>> import structlog
    >>> log = structlog.get_logger(__name__)
    >>> log.info("processing_started", site="ExampleSite", date="2025001")

Importing canvodpy logs warnings and errors to the console only and reads
no settings. File logging (the log tree under
``processing.logging.log_dir``) starts when a pipeline is created.
To start it yourself:

    >>> from canvodpy.logging import setup_logging
    >>> setup_logging()
"""

from canvod.utils.logging import (
    emit_run_summary,
    get_run_id,
    new_run_id,
    record_stage_timing,
    reset_run_id,
    set_run_id,
    stage_timer,
    timed_stage,
)
from canvod.utils.tools import removed
from canvodpy.logging.logging_config import configure_logging, ensure_file_logging

# Alias for API compatibility
setup_logging = configure_logging


@removed(
    "`canvodpy.logging.get_logger` was deprecated in v1.0.0 and removed in "
    "v2.0.0. Use `structlog.get_logger` instead."
)
def get_logger(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``."""


__all__ = [
    "configure_logging",
    "emit_run_summary",
    "ensure_file_logging",
    "get_run_id",
    "new_run_id",
    "record_stage_timing",
    "reset_run_id",
    "set_run_id",
    "setup_logging",
    "stage_timer",
    "timed_stage",
]
