"""Check a site's receiver data before processing it.

Used by ``canvodpy config validate``. It applies the same file discovery as
``canvodpy run`` (:mod:`canvodpy.orchestrator.discovery`), so a site that
passes the check is processed with exactly the files reported here, and
every error reported here would also stop a run. In addition it lists the
files a run does not process (a run only warns with their number per file
type), and it checks whether the named sampling interval of a file matches
that of its data.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from canvod.config.models import broadcast_ephemeris_error, mixed_format_error
from canvodpy.orchestrator.discovery import (
    COMPRESSION_SUFFIXES,
    DiscoveredFile,
    DiscoveryError,
    check_receivers,
    clear_discovery_cache,
    detect_reader_format,
    discover_files,
    is_compressed,
    receiver_days,
    recipe_fields_note,
    recipe_file,
    scan_directory,
    unprocessed_files,
)


@dataclass
class ReceiverReport:
    """What a run would process for one receiver, and what is wrong.

    Attributes
    ----------
    name : str
        Receiver name in the site configuration.
    directory : Path
        The receiver's data directory.
    reader_format : str
        Configured reader format (``"auto"`` resolved from the files).
    recipe : str | None
        Naming recipe, if configured.
    identity : str | None
        Receiver identity of the files (e.g. ``ROSA01TUW``), from the
        recipe or the canonical file names.
    days : list[str]
        Days (``YYYYDOY``) with files to process, sorted.
    files : int
        Number of files a run would process.
    missing_days : list[str]
        Days (``YYYYDOY``) without files to process, from ``start`` (or the
        first day with files) to ``end`` (or the last day with files); for
        a site, the first and last day of any of its receivers
        (:func:`extend_to_site_days`).
    unrecognized : list[Path]
        Files that are never processed: neither the recipe nor the naming
        convention recognizes them, or they are of another reader format.
        Compressed files are listed in ``compressed`` instead.
    compressed : list[Path]
        Compressed files, which the readers cannot read
        (:func:`~canvodpy.orchestrator.discovery.is_compressed`).
    sampling_checked : list[float]
        Sampling intervals (seconds) of the data files whose sampling was
        checked and agrees with their canonical name.
    errors : list[str]
        Problems that stop a run or make its results wrong.
    warnings : list[str]
        Problems worth a look that do not stop a run.
    """

    name: str
    directory: Path
    reader_format: str
    recipe: str | None
    identity: str | None = None
    days: list[str] = field(default_factory=list)
    files: int = 0
    missing_days: list[str] = field(default_factory=list)
    unrecognized: list[Path] = field(default_factory=list)
    compressed: list[Path] = field(default_factory=list)
    sampling_checked: list[float] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class SiteReport:
    """Result of :func:`check_site_data` for one site.

    Attributes
    ----------
    site : str
        Site name.
    receivers : dict[str, ReceiverReport]
        One report per configured receiver.
    errors : list[str]
        Problems concerning several receivers (e.g. two receivers with the
        same identity).
    """

    site: str
    receivers: dict[str, ReceiverReport] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """``True`` if nothing would stop a run or make its results wrong."""
        return not self.errors and not any(r.errors for r in self.receivers.values())


def file_type(path: Path) -> str:
    """Extension of a file with its digits replaced by ``#``.

    Groups names that differ only in date digits, e.g. ``.24o`` and ``.25o``
    both give ``.##o``. A compression suffix is kept with the extension
    before it (``.rnx.gz``).
    """
    suffixes = path.suffixes
    if len(suffixes) >= 2 and suffixes[-1].lower() in COMPRESSION_SUFFIXES:
        suffix = "".join(suffixes[-2:])
    else:
        suffix = path.suffix
    return re.sub(r"\d", "#", suffix) if suffix else "(no extension)"


def group_by_file_type(paths: list[Path]) -> list[tuple[str, int, Path]]:
    """``(file type, count, example)`` per :func:`file_type`, largest first."""
    counts = Counter(file_type(p) for p in paths)
    examples: dict[str, Path] = {}
    for p in paths:
        examples.setdefault(file_type(p), p)
    return [(t, n, examples[t]) for t, n in counts.most_common()]


def days_without_files(days: list[str], first: str, last: str) -> list[str]:
    """The days (``YYYYDOY``) from *first* to *last* that are not in *days*."""
    with_files = set(days)
    day = datetime.strptime(first, "%Y%j").date()
    end = datetime.strptime(last, "%Y%j").date()
    missing = []
    while day <= end:
        if (key := day.strftime("%Y%j")) not in with_files:
            missing.append(key)
        day += timedelta(days=1)
    return missing


def day_ranges(days: list[str], limit: int = 10) -> str:
    """Sorted ``YYYYDOY`` days as ranges: ``2025003 to 2025004, 2025006``.

    Consecutive days are joined; after *limit* ranges the rest is counted.
    """
    ranges: list[list[str]] = []
    previous = None
    for key in days:
        day = datetime.strptime(key, "%Y%j").date()
        if previous is not None and day - previous == timedelta(days=1):
            ranges[-1][1] = key
        else:
            ranges.append([key, key])
        previous = day
    text = [a if a == b else f"{a} to {b}" for a, b in ranges[:limit]]
    if len(ranges) > limit:
        text.append(f"and {len(ranges) - limit} more")
    return ", ".join(text)


def _missing_days_warning(report: ReceiverReport) -> str:
    return (
        f"{report.directory} has no files on {len(report.missing_days)} days: "
        f"{day_ranges(report.missing_days)}."
    )


def extend_to_site_days(
    receivers: dict[str, ReceiverReport],
    start: str | None = None,
    end: str | None = None,
) -> None:
    """Count each receiver's missing days over the days of the whole site.

    Without ``start`` (``end``), a receiver's range starts (ends) at the
    first (last) day with files of any receiver of the site, so a receiver
    that stopped while the others went on misses the days after it.
    """
    with_days = [r for r in receivers.values() if r.days]
    if not with_days:
        return
    first = start or min(r.days[0] for r in with_days)
    last = end or max(r.days[-1] for r in with_days)
    for report in with_days:
        missing = days_without_files(report.days, first, last)
        if missing == report.missing_days:
            continue
        old = _missing_days_warning(report) if report.missing_days else None
        report.missing_days = missing
        new = _missing_days_warning(report)
        if old in report.warnings:
            report.warnings[report.warnings.index(old)] = new
        else:
            report.warnings.insert(0, new)


def data_sampling_seconds(
    path: Path, reader_format: str, **reader_options: Any
) -> float:
    """Median interval between the epochs of a GNSS data file, in seconds.

    ``reader_options`` are passed to the reader, as a run passes them.
    """
    from canvodpy.factories import ReaderFactory
    from canvodpy.orchestrator.file_worker import run_reader_options

    reader = ReaderFactory.create(
        reader_format,
        fpath=path,
        **reader_options,
        **run_reader_options(reader_format),
    )
    epochs = reader.to_ds(keep_data_vars=[]).epoch.values
    if len(epochs) < 2:
        msg = f"{path.name} has fewer than two epochs"
        raise ValueError(msg)
    return float(np.median(np.diff(epochs)) / np.timedelta64(1, "s"))


def _check_sampling(
    report: ReceiverReport,
    file: DiscoveredFile,
    reader_options: dict[str, Any],
) -> None:
    from canvod.preflight.convention import CanVODFilename

    named = CanVODFilename.from_filename(file.canonical_name)
    named_s = named.sampling_interval.total_seconds()
    try:
        data_s = data_sampling_seconds(
            file.path, report.reader_format, **reader_options
        )
    except Exception as exc:
        report.warnings.append(
            f"Could not read {file.path} to check its sampling: {exc}"
        )
        return
    if not np.isclose(data_s, named_s):
        source = f"recipe '{report.recipe}'" if report.recipe else "file name"
        report.errors.append(
            f"{file.path} is named with sampling {named.sampling} by its "
            f"{source}, but its data are sampled every {data_s:g} s."
        )
    else:
        report.sampling_checked.append(data_s)


def check_receiver_data(
    name: str,
    cfg: dict[str, Any],
    base_path: Path,
    site: str,
    check_sampling: bool = True,
    reader_options: dict[str, Any] | None = None,
    start: str | None = None,
    end: str | None = None,
) -> ReceiverReport:
    """Check one receiver's directory as a run would read it.

    Parameters
    ----------
    name : str
        Receiver name in the site configuration.
    cfg : dict
        Receiver configuration (``directory``, ``reader_format``, ``recipe``).
    base_path : Path
        The site's data root, which receiver directories are relative to.
    site : str
        Site name in the settings file, which selects the recipe folder.
    check_sampling : bool
        Read the first file of the first and of the last day and compare
        the sampling interval of the data with the one in the file's
        canonical name.
    reader_options : dict | None
        Options passed to the reader for the sampling check.
    start, end : str | None
        First and last day (``YYYYDOY``) to check; ``None`` for no limit.
        The files that are never processed are listed for the whole
        directory.
    """
    directory = base_path / cfg["directory"]
    configured_format = cfg.get("reader_format") or "auto"
    recipe = cfg.get("recipe")
    report = ReceiverReport(name, directory, configured_format, recipe)

    if not directory.is_dir():
        report.errors.append(f"Directory not found: {directory}")
        return report
    try:
        recipe_path = recipe_file(site, recipe)
        if recipe and recipe_path is not None:
            note = recipe_fields_note(recipe, recipe_path)
            if note:
                report.warnings.append(note)
        scan = scan_directory(directory, recipe_path)
        reader_format = None if configured_format == "auto" else configured_format
        all_days = receiver_days(name, directory, reader_format, recipe_path)
    except DiscoveryError as exc:
        report.errors.append(str(exc))
        return report

    report.identity = scan.identity
    days = [
        day
        for day in all_days
        if (start is None or day.yyyydoy >= start)
        and (end is None or day.yyyydoy <= end)
    ]
    files_of_day = {day.yyyydoy: discover_files(day, reader_format) for day in days}
    report.days = sorted(files_of_day)
    report.files = sum(len(files) for files in files_of_day.values())
    skipped = unprocessed_files(directory, reader_format, recipe_path)
    report.compressed = [p for p in skipped if is_compressed(p)]
    report.unrecognized = [p for p in skipped if not is_compressed(p)]

    if configured_format == "auto" and files_of_day:
        # One file per day: a run detects the format per day, from all of
        # that day's files; reading every header here would be slow.
        try:
            report.reader_format = detect_reader_format(
                [files[0] for files in files_of_day.values() if files]
            )
        except DiscoveryError as exc:
            report.errors.append(str(exc))
            return report

    compressed_note = (
        f"{len(report.compressed)} compressed file(s) in {directory} are not "
        f"processed: canVODpy does not decompress yet. Decompress them first "
        f"(gzip/zip, and crx2rnx for Hatanaka-compressed RINEX)."
    )
    if not report.files and all_days:
        # The folder has files on other days: the files never processed
        # are still listed below, as warnings.
        report.warnings.append(
            f"{directory} has no files to process from {start or 'the first day'} "
            f"to {end or 'the last day'}."
        )
    elif not report.files:
        if report.compressed:
            report.errors.append(compressed_note + " Nothing would be processed.")
        if report.unrecognized:
            what = (
                f"its recipe '{recipe}'"
                if recipe
                else f"the canVOD naming convention for reader format "
                f"'{configured_format}'"
            )
            report.errors.append(
                f"{directory} holds {len(report.unrecognized)} file(s), but none "
                f"of them is recognized by {what}, so nothing would be processed."
            )
        elif not report.compressed:
            report.warnings.append(f"{directory} holds no files.")
        return report

    # Without any file in the range, the warning above says so already
    if report.days:
        report.missing_days = days_without_files(
            report.days, start or report.days[0], end or report.days[-1]
        )
    if report.missing_days:
        report.warnings.append(_missing_days_warning(report))
    if report.compressed:
        report.warnings.append(compressed_note)

    if report.unrecognized:
        report.warnings.append(
            f"{len(report.unrecognized)} file(s) in {directory} are not processed."
        )
    if check_sampling and report.days:
        for day in dict.fromkeys((report.days[0], report.days[-1])):
            _check_sampling(report, files_of_day[day][0], reader_options or {})
    return report


_SID_FORM = re.compile(r"[A-Z]\d{2}\|[^|\s]+\|[^|\s]+")


def custom_sid_warnings(config: Any) -> list[str]:
    """Warnings for SIDs of ``sids.custom_sids`` that no store will hold.

    A SID canvodpy doesn't know, or one not of the form ``sv|band|code``,
    matches no signal, so a run stores nothing for it (#855). The run goes
    on with the SIDs it knows; if it knows none of them, it stores nothing.

    Parameters
    ----------
    config : CanvodConfig
        Loaded configuration.

    Returns
    -------
    list[str]
        One warning per such SID, then one if no listed SID is known;
        empty unless ``sids.mode`` is ``custom`` (settings refuse an empty
        custom list).
    """
    from canvod.readers.preprocessing import global_sids

    sids = config.sids
    if sids.mode != "custom" or not sids.custom_sids:
        return []
    known = set(global_sids(config.processing.params.aggregate_glonass_fdma))
    warnings = []
    for sid in dict.fromkeys(sids.custom_sids):
        if sid in known:
            continue
        if not _SID_FORM.fullmatch(sid):
            why = "is not of the form sv|band|code, for example G01|L1|C"
        else:
            why = "is not a SID canvodpy knows"
        warnings.append(f"sids.custom_sids: '{sid}' {why}; nothing is stored for it.")
    if len(warnings) == len(dict.fromkeys(sids.custom_sids)):
        warnings.append(
            "sids.custom_sids: none of the listed SIDs is known, so a run "
            "stores no SIDs at all."
        )
    return warnings


def missing_store_settings_errors(
    site: str, site_config: Any, config: Any
) -> list[str]:
    """Errors for the stores of *site* that do not exist yet.

    A store records its site description, publisher, license and naming
    authority when it is created. ``config validate`` reports these as the
    errors of a site whose GNSS or VOD store does not exist yet, so a first
    run is not started with a store that would be refused at its write. The
    settings are listed once; when both stores are new, one error names
    them both. An existing store is never reported (its metadata is already
    written).
    """
    from canvod.store_metadata import (
        missing_store_settings,
        missing_store_settings_message,
        store_exists,
    )

    stores = []
    for label, path in (
        ("GNSS store", config.processing.storage.get_gnss_store_path(site)),
        ("VOD store", config.processing.storage.get_vod_store_path(site)),
    ):
        if not store_exists(path):
            stores.append((label, path))

    if not stores:
        return []

    missing = missing_store_settings(site, site_config, config)
    if not missing:
        return []

    if len(stores) > 1:
        return [missing_store_settings_message(missing, stores=stores)]
    label, path = stores[0]
    return [missing_store_settings_message(missing, store_label=label, store_path=path)]


def check_site_data(
    site: str,
    config: Any = None,
    check_sampling: bool = True,
    start: str | None = None,
    end: str | None = None,
) -> SiteReport:
    """Check the data of every receiver of a site as a run would read them.

    Parameters
    ----------
    site : str
        Site name in the configuration.
    config : CanvodConfig | None
        Loaded configuration; ``None`` loads the active one.
    check_sampling : bool
        See :func:`check_receiver_data`.
    start, end : str | None
        First and last day (``YYYYDOY``) to check, as ``canvodpy run
        --start/--end``; ``None`` for no limit.

    Returns
    -------
    SiteReport
        ``report.ok`` is ``False`` if a run would stop or produce wrong
        results.
    """
    if config is None:
        from canvod.config import load_config

        config = load_config()
    site_config = config.sites.sites[site]
    reader_options = {
        "aggregate_glonass_fdma": config.processing.params.aggregate_glonass_fdma
    }
    base_path = site_config.get_base_path()
    receivers = {name: cfg.model_dump() for name, cfg in site_config.receivers.items()}
    clear_discovery_cache()
    report = SiteReport(site)
    report.errors.extend(missing_store_settings_errors(site, site_config, config))
    if config.processing.params.ephemeris_source == "broadcast":
        broadcast_error = broadcast_ephemeris_error(
            site, site_config, config.processing.params.receiver_position_mode
        )
        if broadcast_error:
            report.errors.append(broadcast_error)
    try:
        check_receivers(receivers, base_path, site)
    except DiscoveryError as exc:
        report.errors.append(str(exc))
    for name, cfg in receivers.items():
        report.receivers[name] = check_receiver_data(
            name, cfg, base_path, site, check_sampling, reader_options, start, end
        )
    extend_to_site_days(report.receivers, start, end)
    for ref, canopy in site_config.get_reference_canopy_pairs():
        mixed = mixed_format_error(
            canopy,
            report.receivers[canopy].reader_format,
            ref,
            report.receivers[ref].reader_format,
        )
        if mixed:
            report.errors.append(mixed)
    return report
