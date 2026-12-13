"""Task functions for running the daily processing from an orchestrator.

Each function accepts only primitives (str, dict, list, None) and returns
a JSON-serializable dict, so a scheduler can pass the results between
tasks. They run without Airflow; canvod-airflow (canvodpy-extensions)
is one user and wraps them as DAG tasks. They delegate to existing
canvodpy machinery — no pipeline rewrite.

A daily run calls them in this order::

    validate_data_dirs → check_day (→ wait for SP3/CLK with the precise
      ephemeris) → process_day → validate_ingest → calculate_vod

``process_day`` and ``calculate_vod`` run the same code as ``canvodpy run``.
"""

from __future__ import annotations

import datetime
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

import numpy as np
import structlog

from canvod.config import load_config
from canvod.store_metadata import set_workload
from canvod.utils.remote_file import new_run, recorded_name
from canvod.utils.tools import YYYYDOY, removed
from canvodpy.orchestrator.discovery import (
    DiscoveredFile,
)

if TYPE_CHECKING:
    from canvodpy.orchestrator.derived_updates import UpdateFailure

logger = structlog.get_logger(__name__)


def _resolve_date(yyyydoy: str) -> YYYYDOY:
    """Accept ``YYYYDDD`` *or* Airflow ``ds`` (``YYYY-MM-DD``)."""
    if "-" in yyyydoy:
        return YYYYDOY.from_date(datetime.date.fromisoformat(yyyydoy))
    return YYYYDOY.from_str(yyyydoy)


def _task_settings() -> Any:
    """The settings of a task, which is a run of its own.

    Settings and recipes given as links are fetched again, also in an
    Airflow worker process that runs many tasks.
    """
    new_run()
    return load_config()


def _day_files(
    site: str,
    site_cfg: Any,
    date_obj: YYYYDOY,
    reader_format: str | None,
) -> dict[str, list[DiscoveredFile]]:
    """The files of each receiver of *site* that a run processes for one day.

    Same discovery and the same receiver checks as ``canvodpy run`` (see
    :mod:`canvodpy.orchestrator.discovery`): the receiver's naming recipe if
    it has one, otherwise canonical canVOD names only, found anywhere below
    the receiver's directory by the date in their names. Like a run of
    this one day, it lists the folders holding the day and takes the others
    from the file index in the run history (ADR 0020), without saving it.

    Parameters
    ----------
    site : str
        Site name in the configuration.
    site_cfg : SiteConfig
        The site's configuration.
    date_obj : YYYYDOY
        The day.
    reader_format : str | None
        ``"rinex3"`` or ``"sbf"`` to select one file type for all receivers,
        ``None`` for the ``reader_format`` configured for each receiver (as
        ``canvodpy run`` reads them; ``"auto"`` selects all types).

    Returns
    -------
    dict[str, list[DiscoveredFile]]
        Receiver name to its files of the day (empty if there are none).

    Raises
    ------
    DiscoveryError
        If the receivers' files cannot be assigned unambiguously.
    """
    from canvodpy.orchestrator.discovery import (
        ReceiverDay,
        check_receivers,
        clear_discovery_cache,
        discover_files,
        recipe_file,
        saved_file_index,
        scan_directory,
    )

    base = site_cfg.get_base_path()
    # Files may have arrived since the previous task in this process.
    clear_discovery_cache()
    day = date_obj.to_str()
    config = load_config()
    for rcfg in site_cfg.receivers.values():
        directory, recipe = base / rcfg.directory, recipe_file(site, rcfg.recipe)
        scan_directory(
            directory,
            recipe,
            file_index=saved_file_index(config, directory, recipe),
            days=(day, day),
        )
    check_receivers(
        {name: rcfg.model_dump() for name, rcfg in site_cfg.receivers.items()},
        base,
        site,
    )
    return {
        name: discover_files(
            ReceiverDay(
                name,
                base / rcfg.directory,
                date_obj.to_str(),
                recipe_file(site, rcfg.recipe),
            ),
            reader_format if reader_format is not None else rcfg.reader_format,
        )
        for name, rcfg in site_cfg.receivers.items()
    }


# ---------------------------------------------------------------------------
# Task 1 — check_day
# ---------------------------------------------------------------------------


def check_day(site: str, yyyydoy: str) -> dict:
    """Check whether every receiver has files for the given date.

    The files are those ``canvodpy run`` processes for the day (see
    :mod:`canvodpy.orchestrator.discovery`), in the ``reader_format``
    configured for each receiver: selected by the receiver's naming recipe
    or by canonical canVOD names, anywhere below the receiver's directory.

    Parameters
    ----------
    site : str
        Research site name (must exist in config).
    yyyydoy : str
        Date in ``YYYYDDD`` format **or** Airflow ``ds`` (``YYYY-MM-DD``).

    Returns
    -------
    dict
        ``{"site", "yyyydoy", "ready": True, "receivers": {name:
        {"directory", "has_files", "files", "count"}}}``

    Raises
    ------
    RuntimeError
        If files are missing for any receiver (stops the run so an
        orchestrator such as Airflow can retry later). With
        ``ephemeris_source: broadcast`` this includes the navigation files
        of a receiver with RINEX files, which a run needs for the
        satellite positions.
    DiscoveryError
        If the receivers' files cannot be assigned unambiguously, e.g. two
        files cover the same time. Retrying does not help; the data
        directory has to be fixed.

    Notes
    -----
    The check is not recorded in the run history (ADR 0018): an
    orchestrator retries it until the files arrive, and each retry would
    add a failed run.
    """
    set_workload("airflow")
    return _check_files(site, yyyydoy, None, "GNSS")


def _check_files(site: str, yyyydoy: str, reader_format: str | None, kind: str) -> dict:
    """Shared body of :func:`check_day`, :func:`check_rinex` and :func:`check_sbf`."""
    config = _task_settings()
    site_cfg = config.sites.sites[site]
    date_obj = _resolve_date(yyyydoy)
    base = site_cfg.get_base_path()
    day_files = _day_files(site, site_cfg, date_obj, reader_format)

    receivers = {
        name: {
            "directory": str(base / rcfg.directory),
            "has_files": bool(day_files[name]),
            "files": [str(f.path) for f in day_files[name]],
            "count": len(day_files[name]),
        }
        for name, rcfg in site_cfg.receivers.items()
    }
    missing = [n for n, r in receivers.items() if not r["has_files"]]
    if missing:
        msg = (
            f"{kind} files not yet available for {site} {date_obj.to_str()}: "
            f"missing receivers {missing}"
        )
        logger.warning(msg)
        raise RuntimeError(msg)
    nav_missing = _missing_navigation(config, site, site_cfg, date_obj, day_files)
    if nav_missing:
        msg = (
            f"Navigation files not yet available for {site} {date_obj.to_str()}: "
            f"missing receivers {nav_missing}"
        )
        logger.warning(msg)
        raise RuntimeError(msg)

    logger.info(
        "check_%s: %s %s, all receivers ready",
        kind.lower(),
        site,
        date_obj.to_str(),
    )
    return {
        "site": site,
        "yyyydoy": date_obj.to_str(),
        "ready": True,
        "receivers": receivers,
    }


def _missing_navigation(
    config: Any,
    site: str,
    site_cfg: Any,
    date_obj: YYYYDOY,
    day_files: dict[str, list[DiscoveredFile]],
) -> list[str]:
    """Receivers whose RINEX day has no navigation files, as a run needs them.

    Only with ``ephemeris_source: broadcast``: a receiver with RINEX files
    takes the satellite positions from its navigation files (ADR 0023). In
    shared-position mode a reference receiver uses its canopy's files, so
    only the canopy is checked. Receivers without files of the day are left
    to the caller.

    Raises
    ------
    ValueError
        If a receiver with RINEX files has no ``nav_directory``; retrying
        does not help.
    """
    from canvod.config.models.sites import RINEX_READER_FORMATS
    from canvodpy.orchestrator.discovery import (
        detect_reader_format,
        navigation_files,
    )

    params = config.processing.params
    if params.ephemeris_source != "broadcast":
        return []
    shared = params.receiver_position_mode == "shared"
    missing = []
    for name, rcfg in site_cfg.receivers.items():
        files = day_files[name]
        if not files or (shared and rcfg.type == "reference"):
            continue
        reader_format = rcfg.reader_format
        if reader_format == "auto":
            reader_format = detect_reader_format(files)
        if reader_format not in RINEX_READER_FORMATS:
            continue
        if rcfg.nav_directory is None:
            msg = (
                f"Receiver {name} has RINEX files and ephemeris_source "
                "'broadcast', but no nav_directory: set the folder of its "
                "RINEX navigation files."
            )
            raise ValueError(msg)
        if not navigation_files(
            site,
            name,
            site_cfg.get_base_path() / rcfg.nav_directory,
            rcfg.nav_recipe,
            date_obj.to_str(),
        ):
            missing.append(name)
    return missing


@removed(
    "`check_rinex` was deprecated in v1.0.0 and removed in v2.0.0. Use "
    "`check_day` instead."
)
def check_rinex(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``."""


@removed(
    "`check_sbf` was deprecated in v1.0.0 and removed in v2.0.0. Use "
    "`check_day` instead."
)
def check_sbf(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``."""


# ---------------------------------------------------------------------------
# Task 1b — validate_data_dirs
# ---------------------------------------------------------------------------


def validate_data_dirs(site: str) -> dict:
    """Pre-flight validation of all receiver data directories for a site.

    The same check as ``canvodpy config validate`` (see
    :func:`canvodpy.orchestrator.data_check.check_site_data`), which applies
    the file discovery of ``canvodpy run``. It reports, per receiver, the
    days and files a run would process, and fails on everything that would
    stop a run or make its results wrong: a missing directory or recipe,
    files that cannot be told apart or cover the same time, two receivers
    with the same identity, and a sampling interval in a file name that
    differs from that of the data.

    Parameters
    ----------
    site : str
        Research site name (must exist in config).

    Returns
    -------
    dict
        ``{"site": str, "valid": True, "receivers": {name: {"directory",
        "recipe", "identity", "days", "files", "unrecognized",
        "warnings"}}}``. ``days`` is the number of days with files;
        ``unrecognized`` counts files that are never processed. A recipe
        URL is given by its file name, since an orchestrator such as
        Airflow keeps the result.

    Raises
    ------
    KeyError
        If *site* is not in the configuration.
    ValueError
        Listing every problem found, if a run would stop or produce wrong
        results.
    """
    set_workload("airflow")
    from canvodpy.orchestrator.data_check import check_site_data

    config = _task_settings()
    if site not in config.sites.sites:
        available = ", ".join(config.sites.sites) or "(none)"
        msg = f"Unknown site '{site}'. Available sites: {available}"
        raise KeyError(msg)

    report = check_site_data(site, config)
    receivers_result = {
        name: {
            "directory": str(r.directory),
            "recipe": recorded_name(r.recipe) if r.recipe else r.recipe,
            "identity": r.identity,
            "days": len(r.days),
            "files": r.files,
            "unrecognized": len(r.unrecognized),
            "compressed": len(r.compressed),
            "warnings": r.warnings,
        }
        for name, r in report.receivers.items()
    }
    for name, r in report.receivers.items():
        for warning in r.warnings:
            logger.warning("validate_data_dirs: %s/%s: %s", site, name, warning)

    if not report.ok:
        problems = report.errors + [
            f"[{name}] {error}"
            for name, r in report.receivers.items()
            for error in r.errors
        ]
        msg = f"Data directory validation failed for site '{site}':\n\n" + (
            "\n\n".join(problems)
        )
        logger.error(msg)
        raise ValueError(msg)

    logger.info("validate_data_dirs: %s, all receivers valid", site)
    return {"site": site, "valid": True, "receivers": receivers_result}


# ---------------------------------------------------------------------------
# SP3/CLK sensor helper — moved to canvod-airflow
# ---------------------------------------------------------------------------


@removed(
    "`canvodpy.workflows.tasks.check_sp3_availability` was deprecated in "
    "v1.1.0 and removed in v2.0.0. Use "
    "`canvod.airflow.sensors.check_sp3_availability` (canvod-airflow) "
    "instead."
)
def check_sp3_availability(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``."""


# ---------------------------------------------------------------------------
# Task 2 — fetch_aux_data
# ---------------------------------------------------------------------------


@removed(
    "`fetch_aux_data` was deprecated in v1.0.0 and removed in v2.0.0. Use "
    "`process_day` instead."
)
def fetch_aux_data(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``."""


# ---------------------------------------------------------------------------
# Task 3 — process_rinex
# ---------------------------------------------------------------------------


@removed(
    "`process_rinex` was deprecated in v1.0.0 and removed in v2.0.0. Use "
    "`process_day` instead."
)
def process_rinex(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``."""


# ---------------------------------------------------------------------------
# Task 3b — process_sbf (broadcast or agency ephemeris)
# ---------------------------------------------------------------------------


@removed(
    "`process_sbf` was deprecated in v1.0.0 and removed in v2.0.0. Use "
    "`process_day` instead."
)
def process_sbf(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``."""


# ---------------------------------------------------------------------------
# Task 3 — process_day (the code of ``canvodpy run``)
# ---------------------------------------------------------------------------


def _raise_on_failed_updates(site: str, failures: Sequence[UpdateFailure]) -> None:
    """Raise if a derived-store updater failed, so the task is retried.

    The source store holds the day; a retry finds it stored and calls the
    updaters again only for what it writes (ADR 0028).
    """
    if failures:
        lines = "; ".join(failure.describe() for failure in failures)
        msg = f"Derived-store updates of {site} failed: {lines}; see the log"
        raise RuntimeError(msg)


def process_day(site: str, yyyydoy: str) -> dict:
    """Process one day of all receivers of a site and write the GNSS store.

    Runs ``Site(site).pipeline().run()`` without VOD, the same code as
    ``canvodpy run``: file discovery, auxiliary data, reader, receiver
    position, satellite geometry, ``processing.preprocessing`` and the
    store write with its log book. Nothing is read back; VOD is computed
    in its own task (:func:`calculate_vod`). Each receiver is read with
    the ``reader_format`` of its site configuration. The run is recorded in
    the run history like one of ``canvodpy run``.

    Parameters
    ----------
    site : str
        Research site name.
    yyyydoy : str
        Date in ``YYYYDDD`` format **or** Airflow ``ds`` (``YYYY-MM-DD``).

    Returns
    -------
    dict
        ``{"site", "yyyydoy", "groups": [group, ...]}``, the groups that
        stored the day.

    Raises
    ------
    RuntimeError
        If nothing was processed for the day (e.g. no files, or the
        auxiliary data could not be downloaded), a receiver-day failed
        (#334), or a derived-store updater failed (ADR 0028), so an
        orchestrator retries the task; the log of the run gives the reason.
    """
    set_workload("airflow")
    from canvodpy.api import Site

    date_obj = _resolve_date(yyyydoy)
    day = date_obj.to_str()
    # Inside the block, so the run history records the run as failed.
    with Site(site).pipeline() as pipeline:
        groups = [
            group
            for unit in pipeline.run(day, day, vod_analyses=())
            for group in unit.days.get(day, ())
        ]
        if not groups:
            msg = f"Nothing processed for {site} {day}; see the log"
            raise RuntimeError(msg)
    if pipeline.failed_receiver_days:
        failed = ", ".join(f"{r} {d}" for r, d in pipeline.failed_receiver_days)
        msg = f"Failed receiver-days of {site}: {failed}; see the log"
        raise RuntimeError(msg)
    _raise_on_failed_updates(site, pipeline.failed_updates)

    return {"site": site, "yyyydoy": day, "groups": groups}


# ---------------------------------------------------------------------------
# Task 3c — validate_ingest (quality gate between ingest and VOD)
# ---------------------------------------------------------------------------


def validate_ingest(site: str, yyyydoy: str) -> dict:
    """Spot-check stored data before VOD computation.

    Reads back ingested data from the Icechunk store and verifies basic
    physical plausibility. Catches corrupt writes, coordinate transform
    bugs, or SID mismatches before they propagate into VOD.

    Parameters
    ----------
    site : str
        Research site name.
    yyyydoy : str
        Date in ``YYYYDDD`` format **or** Airflow ``ds`` (``YYYY-MM-DD``).

    Returns
    -------
    dict
        ``{"site", "yyyydoy", "valid": bool, "checks": {...}}``

    Raises
    ------
    RuntimeError
        If any check fails (blocks VOD computation).
    """
    set_workload("airflow")
    from canvod.store import GnssResearchSite

    config = _task_settings()
    site_cfg = config.sites.sites[site]
    date_obj = _resolve_date(yyyydoy)

    research_site = GnssResearchSite(site)
    checks: dict[str, dict] = {}
    all_valid = True

    import datetime as _dt

    assert date_obj.date is not None
    day_start = _dt.datetime.combine(date_obj.date, _dt.time.min)
    day_end = day_start + _dt.timedelta(days=1)
    time_range = (day_start, day_end)

    for recv_name, rcfg in site_cfg.receivers.items():
        recv_checks: dict[str, str] = {}

        try:
            ds = research_site.read_receiver_data(
                receiver_name=recv_name,
                time_range=time_range,
            )
        except Exception:
            recv_checks["data_loaded"] = "SKIP: no data for this date"
            checks[recv_name] = recv_checks
            continue

        n_epochs = ds.sizes.get("epoch", 0)
        n_sids = ds.sizes.get("sid", 0)

        # Check 1: non-empty
        if n_epochs == 0 or n_sids == 0:
            recv_checks["non_empty"] = f"FAIL: {n_epochs} epochs, {n_sids} sids"
            all_valid = False
        else:
            recv_checks["non_empty"] = f"OK: {n_epochs} epochs, {n_sids} sids"

        # Check 2: SNR in plausible range (0-70 dB-Hz)
        for snr_var in ["cn0", "SNR", "S1C", "S1W", "S2C", "S2W"]:
            if snr_var in ds.data_vars:
                snr_vals = ds[snr_var].values[np.isfinite(ds[snr_var].values)]
                if len(snr_vals) > 0:
                    snr_min, snr_max = float(snr_vals.min()), float(snr_vals.max())
                    if snr_min < 0 or snr_max > 70:
                        recv_checks["snr_range"] = (
                            f"FAIL: {snr_var} range [{snr_min:.1f}, {snr_max:.1f}]"
                        )
                        all_valid = False
                    else:
                        recv_checks["snr_range"] = (
                            f"OK: {snr_var} [{snr_min:.1f}, {snr_max:.1f}]"
                        )
                break

        # Check 3: theta (polar angle) in valid range [0, π/2]
        if "theta" in ds.coords:
            theta = ds.coords["theta"].values[np.isfinite(ds.coords["theta"].values)]
            if len(theta) > 0:
                t_min, t_max = float(theta.min()), float(theta.max())
                if t_min < -0.01 or t_max > np.pi / 2 + 0.01:
                    recv_checks["theta_range"] = (
                        f"FAIL: theta [{t_min:.4f}, {t_max:.4f}] rad"
                    )
                    all_valid = False
                else:
                    recv_checks["theta_range"] = (
                        f"OK: theta [{t_min:.4f}, {t_max:.4f}] rad"
                    )

        # Check 4: phi (azimuth) in valid range [0, 2π]
        if "phi" in ds.coords:
            phi = ds.coords["phi"].values[np.isfinite(ds.coords["phi"].values)]
            if len(phi) > 0:
                p_min, p_max = float(phi.min()), float(phi.max())
                if p_min < -0.01 or p_max > 2 * np.pi + 0.01:
                    recv_checks["phi_range"] = (
                        f"FAIL: phi [{p_min:.4f}, {p_max:.4f}] rad"
                    )
                    all_valid = False
                else:
                    recv_checks["phi_range"] = f"OK: phi [{p_min:.4f}, {p_max:.4f}] rad"

        checks[recv_name] = recv_checks

    result = {
        "site": site,
        "yyyydoy": date_obj.to_str(),
        "valid": all_valid,
        "checks": checks,
    }

    if not all_valid:
        failed = {
            r: {k: v for k, v in c.items() if v.startswith("FAIL")}
            for r, c in checks.items()
            if any(v.startswith("FAIL") for v in c.values())
        }
        msg = f"Ingest validation failed for {site} {date_obj.to_str()}: {failed}"
        logger.error(msg)
        raise RuntimeError(msg)

    logger.info("validate_ingest: %s %s, all checks passed", site, date_obj.to_str())
    return result


# ---------------------------------------------------------------------------
# Task 4 — calculate_vod
# ---------------------------------------------------------------------------


def calculate_vod(site: str, yyyydoy: str) -> dict:
    """Compute VOD for all active analysis pairs and write to the VOD store.

    Reads the day from the GNSS store and goes through
    ``VodComputer.compute_bulk_all`` -- the same VOD code as ``canvodpy run``
    and ``site.vod`` -- writing all analyses of the day in one commit.

    Parameters
    ----------
    site : str
        Research site name.
    yyyydoy : str
        Date in ``YYYYDDD`` format **or** Airflow ``ds`` (``YYYY-MM-DD``).

    Returns
    -------
    dict
        ``{"site", "yyyydoy", "analyses": {name: {"mean_vod", "std_vod",
        "n_epochs"}}}``

    Raises
    ------
    RuntimeError
        If a derived-store updater failed on the day's VOD commit (ADR
        0028), so an orchestrator retries the task; the VOD store holds
        the day.
    """
    set_workload("airflow")
    from canvodpy.api import Site

    date_obj = _resolve_date(yyyydoy)

    day_date = date_obj.date
    if day_date is None:
        msg = f"Missing calendar date for {date_obj.to_str()}"
        raise ValueError(msg)
    start_time = datetime.datetime.combine(day_date, datetime.time.min)
    end_time = datetime.datetime.combine(day_date, datetime.time.max)

    logger.info("calculate_vod: %s %s", site, date_obj.to_str())
    vod = Site(site).vod
    results = vod.compute_bulk_all(start=start_time, end=end_time)
    _raise_on_failed_updates(site, vod.failed_updates)

    analyses_result: dict[str, dict] = {}
    for analysis_name, vod_ds in results.items():
        vod_values = vod_ds["VOD"].values
        analyses_result[analysis_name] = {
            "mean_vod": float(np.nanmean(vod_values)),
            "std_vod": float(np.nanstd(vod_values)),
            "n_epochs": int(vod_ds.sizes.get("epoch", 0)),
        }

    return {
        "site": site,
        "yyyydoy": date_obj.to_str(),
        "analyses": analyses_result,
    }


# ---------------------------------------------------------------------------
# Task 5 — cleanup (runs regardless of upstream outcome)
# ---------------------------------------------------------------------------


@removed(
    "`cleanup` was deprecated in v1.0.0 and removed in v2.0.0. Use "
    "`process_day` instead; it keeps its auxiliary data where `canvodpy "
    "run` keeps it."
)
def cleanup(*args: object, **kwargs: object) -> None:
    """Removed in v2.0.0; raises ``RemovedError``."""
