"""Task functions for running canvodpy from an orchestrator (e.g. Airflow)."""

from canvodpy.orchestrator.discovery import parse_sampling_interval_from_filename
from canvodpy.workflows.tasks import (
    calculate_vod,
    check_day,
    process_day,
    validate_data_dirs,
    validate_ingest,
)

# Removed in v2.0.0 (ADR 0027): stubs that raise RemovedError, importable
# here as before but no longer exported.
from canvodpy.workflows.tasks import check_rinex as check_rinex
from canvodpy.workflows.tasks import check_sbf as check_sbf
from canvodpy.workflows.tasks import cleanup as cleanup
from canvodpy.workflows.tasks import fetch_aux_data as fetch_aux_data
from canvodpy.workflows.tasks import process_rinex as process_rinex
from canvodpy.workflows.tasks import process_sbf as process_sbf

__all__ = [
    "calculate_vod",
    "check_day",
    "parse_sampling_interval_from_filename",
    "process_day",
    "validate_data_dirs",
    "validate_ingest",
]
