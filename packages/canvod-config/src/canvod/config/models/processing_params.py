"""Processing-run parameters (resource limits, batching, ephemeris source, etc.)."""

from __future__ import annotations

import os
from typing import ClassVar, Literal

import psutil
from pydantic import Field, field_validator, model_validator

from .base import _StrictModel

#: Old names of ephemeris sources, to their current names. ``final`` became
#: ``precise`` in v1.1.0 (ADR 0023) and was removed from the settings in
#: v2.0.0. A store that recorded the old name still matches a run with the
#: new one (``canvod.store_metadata.content``).
RENAMED_EPHEMERIS_SOURCES = {"final": "precise"}


def current_ephemeris_source[T](value: T) -> T:
    """The ephemeris source ``value``; the removed old name ``final`` raises.

    Any other value is returned unchanged for the settings model to check.

    Raises
    ------
    ValueError
        If ``value`` is ``final``, the name of ``precise`` before v1.1.0.
    """
    if value not in RENAMED_EPHEMERIS_SOURCES:
        return value
    msg = (
        "The ephemeris source 'final' was deprecated in v1.1.0 and removed in "
        "v2.0.0. It is called 'precise' now: orbits and clocks of an analysis "
        "center, as final or rapid products (processing.aux_data.product_type). "
        "Write ephemeris_source: precise in your settings."
    )
    raise ValueError(msg)


class ProcessingParams(_StrictModel):
    """Processing parameters.

    Notes
    -----
    This is a Pydantic model for configuration validation.
    """

    removed_keys: ClassVar[dict[str, str]] = {
        "days_per_batch": (
            "The setting 'processing.params.days_per_batch' was "
            "deprecated in v1.0.0 and removed in v2.0.0. A run derives "
            "its days per unit from the memory budget: set "
            "'processing.params.max_memory_gb' to change it, and remove "
            "'days_per_batch' from your settings."
        ),
    }

    resource_mode: Literal["auto", "manual"] = Field(
        "auto",
        description=(
            "'auto': OS auto-detects workers and memory (local machines). "
            "'manual': hard caps via n_max_threads, cpu_affinity and nice_priority "
            "(shared servers)."
        ),
    )
    n_max_threads: int | None = Field(
        None,
        ge=1,
        le=100,
        description=(
            "Max worker processes. Required when resource_mode='manual'. "
            "Ignored in 'auto'."
        ),
    )
    auto_uncapped: bool = Field(
        False,
        description=(
            "Remove the automatic CPU core cap of resource_mode 'auto'. On a "
            "shared machine, this can starve other users' processes: set it to "
            "true only when the machine is yours alone."
        ),
    )
    keep_gnss_observables: list[str] = Field(
        default_factory=lambda: ["SNR"],
        description="GNSS observables to keep (SNR, Pseudorange, Phase, Doppler)",
    )
    rinex_v3_parser: Literal["validated", "unvalidated_fast"] = Field(
        "validated",
        description=(
            "How RINEX v3 observation files are parsed. 'validated': every "
            "epoch is checked (epoch line, satellite IDs, satellite count, "
            "observation fields); epochs that fail are dropped and logged. "
            "'unvalidated_fast': DANGEROUS. Parses by fixed columns without "
            "any check, so corrupted records can enter the store as partial "
            "or wrong values. On valid files both give the same dataset. "
            "canVODpy takes no responsibility for results of the unvalidated "
            "parser; checking the input files is entirely the user's "
            "responsibility. Every use emits an UnvalidatedParserWarning."
        ),
    )
    aggregate_glonass_fdma: bool = Field(
        True,
        description=(
            "Aggregate GLONASS FDMA sub-bands into effective G1/G2 bands. When "
            "false, the GLONASS signal IDs name the FDMA bands (G1_FDMA, "
            "G2_FDMA), for the observations and the orbit data alike. RINEX "
            "and SBF only: the NMEA reader refuses false, since NMEA files "
            "don't record the frequency channels. It changes the "
            "GLONASS signal IDs, so an existing store refuses data written with "
            "the other value."
        ),
    )
    store_radial_distance: bool = Field(
        False,
        description="Store radial distance (r) in the output store",
    )
    store_delta_snr: bool = Field(
        False,
        description=(
            "Store delta SNR (SNR_canopy − SNR_reference, dB) in the VOD store. "
            "Useful for diagnosing canopy attenuation without the angular correction."
        ),
    )
    store_radial_diff: bool = Field(
        False,
        description=(
            "Store the radial distance difference (r_canopy − r_reference, m) "
            "in the VOD store. Requires store_radial_distance: true when the "
            "receivers' files are read, so that r is available in both receiver "
            "datasets."
        ),
    )
    receiver_position_mode: Literal["shared", "per_receiver"] = Field(
        "shared",
        description=(
            "'shared': all receivers use the canopy receiver position for "
            "spherical coordinate computation (default, enables 1:1 SNR "
            "comparison). 'per_receiver': each receiver uses its own RINEX "
            "header position (physically correct geometry but breaks direct "
            "SNR comparability between receivers)."
        ),
    )
    file_pairing: Literal["complete", "paired"] = Field(
        "complete",
        description=(
            "'complete': discover files per-receiver independently (all data ingested). "
            "'paired': only process dates where both receivers in an analysis pair have data."
        ),
    )
    max_memory_gb: float | None = Field(
        None,
        gt=0,
        description=(
            "Memory budget of a run in GB (null = the memory available when "
            "the run starts). The run sizes the workers and its days per unit "
            "to fit it, and stops before reading a file if not even one worker "
            "fits with one day."
        ),
    )
    cpu_affinity: list[int] | None = Field(
        None,
        description="Pin workers to these CPU core IDs (null = no restriction)",
    )
    nice_priority: int = Field(
        -5,
        ge=-20,
        le=19,
        description=(
            "Priority of the worker processes (-20 = highest, 0 = normal, 19 = "
            "lowest). A negative value needs root or CAP_SYS_NICE on Linux; "
            "without it, the value has no effect."
        ),
    )
    # TODO: investigate whether threads_per_worker is still needed after the loky /
    # ProcessPoolExecutor parallelisation refactor replaced Dask. If neither loky nor
    # the custom process-pool uses it, remove this field and its callsites in api.py.
    threads_per_worker: int | None = Field(
        None,
        ge=1,
        le=8,
        description=(
            "Threads per worker process; null lets the scheduler decide. More "
            "than 1 helps array computations and reading and writing, but not "
            "the parsing of RINEX text."
        ),
    )
    ephemeris_source: Literal["precise", "broadcast"] = Field(
        "precise",
        description=(
            "'precise': compute satellite coordinates from the precise "
            "ephemeris of an analysis center (SP3/CLK products; agency and "
            "product type under aux_data). 'broadcast': use the broadcast "
            "ephemeris the receiver recorded: the SatVisibility angles of SBF "
            "files, or for RINEX files the receiver's navigation files "
            "(nav_directory); no SP3/CLK download."
        ),
    )
    store_sbf_raw_observables: bool = Field(
        True,
        description=(
            "When reading SBF files, also store the observables before the "
            "receiver's corrections: SNR_raw (before CN0HighRes), "
            "Pseudorange_unsmoothed (before the Hatch filter), Pseudorange_raw "
            "(before the Hatch and multipath filters), and Phase_raw (before "
            "the carrier multipath correction). Set to false to make the stores "
            "smaller when you don't need them."
        ),
    )
    store_sbf_metadata: bool = Field(
        True,
        description=(
            "When reading SBF files, store each file's SBF metadata "
            "(SatVisibility geometry and its almanac or ephemeris source, "
            "MeasExtra, PVT, DOP, receiver status and quality indicators) under "
            "{group}/metadata/sbf_obs, in the same commit as the observations. "
            "Set to false to save space; broadcast geometry (ephemeris_source "
            "'broadcast') still works, since it uses these data in memory."
        ),
    )

    @field_validator("ephemeris_source", mode="before")
    @classmethod
    def _refuse_final_ephemeris(cls, value: object) -> object:
        return current_ephemeris_source(value)

    @model_validator(mode="after")
    def validate_resource_mode(self) -> ProcessingParams:
        """Validate resource_mode constraints.

        In 'manual' mode, ``n_max_threads`` must be set.
        In 'auto' mode, ``n_max_threads`` is ignored with a warning if set.
        """
        if self.resource_mode == "manual" and self.n_max_threads is None:
            msg = (
                "n_max_threads is required when resource_mode='manual'. "
                "Set n_max_threads to the number of worker processes you want."
            )
            raise ValueError(msg)
        if self.resource_mode == "auto" and self.n_max_threads is not None:
            import warnings

            warnings.warn(
                f"resource_mode='auto' ignores n_max_threads={self.n_max_threads}. "
                "Set resource_mode='manual' to enforce hard caps, "
                "or remove n_max_threads for auto mode.",
                UserWarning,
                stacklevel=2,
            )
        return self

    def resolve_resources(self) -> dict:
        """Resolve effective resource settings based on resource_mode.

        Returns
        -------
        dict
            Resolved resource values with keys: ``n_workers``,
            ``max_memory_gb``, ``cpu_affinity``, ``nice_priority``.
            In auto mode with ``auto_uncapped=False``, ``n_workers`` is one
            per physical CPU core, but at most ``cpu_count - 2`` to leave
            headroom for the OS, and at least 1. A second hardware thread
            per core (SMT) adds memory, one worker process each, but not
            speed. With ``auto_uncapped=True``, ``n_workers`` is ``None``
            (no cap).
        """
        if self.resource_mode == "auto":
            if self.auto_uncapped:
                n_workers = None
            else:
                logical = os.cpu_count() or 2
                physical = psutil.cpu_count(logical=False) or logical
                n_workers = max(1, min(physical, logical - 2))
            return {
                "n_workers": n_workers,
                "max_memory_gb": self.max_memory_gb,
                "cpu_affinity": None,
                "nice_priority": -5,
                "threads_per_worker": self.threads_per_worker,
            }
        # manual mode
        return {
            "n_workers": self.n_max_threads,
            "max_memory_gb": self.max_memory_gb,
            "cpu_affinity": self.cpu_affinity,
            "nice_priority": self.nice_priority,
            "threads_per_worker": self.threads_per_worker,
        }
