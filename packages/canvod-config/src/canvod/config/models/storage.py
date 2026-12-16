"""Icechunk/Zarr store path and strategy configuration."""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path
from typing import Any, ClassVar, Literal

from pydantic import Field, field_validator, model_validator

from canvod.utils.tools import removed

from ..store_names import SLUG, check_settings_store_name
from .base import _StrictModel

#: ``scheme://rest`` of a URL in ``stores_root_dir``.
_URL = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*)://(.*)$")


class MaintenanceConfig(_StrictModel):
    """Scheduled Icechunk maintenance (expiration + garbage collection).

    Settings for `canvodpy store maintain-due`, which expires old
    snapshots, collects garbage and compacts manifests when they are due.
    It asks nothing, so a scheduled job (for example cron) can run it.
    `canvodpy store maintain` does the same work but asks for confirmation
    before it deletes anything, so it can't run unattended.

    Notes
    -----
    This is a Pydantic model for configuration validation.
    """

    enabled: bool = Field(
        False,
        description=(
            "Turn on canvodpy store maintain-due. Off by default. Before you "
            "turn it on, run garbage_collect(dry_run=True) against your store "
            "and check what it would delete."
        ),
    )
    dry_run_until_confirmed: bool = Field(
        True,
        description=(
            "Make every run of canvodpy store maintain-due a dry run until you "
            "set this to false. An unattended job can't answer the question "
            "that maintain --execute asks; this setting is that answer."
        ),
    )
    retention_days: int = Field(
        90,
        ge=7,
        description=(
            "Days of snapshots the scheduled clean-up keeps; older snapshots "
            "are expired and their data collected as garbage. canvodpy store "
            "maintain --expire-days, run by hand, doesn't use it."
        ),
    )
    expire_interval_days: int = Field(
        45,
        ge=1,
        description=(
            "Days from one expiration by the scheduled clean-up to the next, "
            "counted from the last expiration in the store's operations log."
        ),
    )
    gc_delay_days: int = Field(
        20,
        ge=1,
        description=(
            "Days the scheduled clean-up waits after the last expiration before "
            "it collects garbage, so it deletes data only some time after their "
            "snapshots expired."
        ),
    )
    manifests_enabled: bool = Field(
        False,
        description=(
            "Let canvodpy store maintain-due rewrite the manifests, whatever "
            "'enabled' says. A rewrite is an ordinary commit: it changes no "
            "history and deletes nothing."
        ),
    )
    manifest_count_threshold: int = Field(
        3000,
        ge=1,
        description=(
            "Number of manifest files in the store at which canvodpy store "
            "maintain-due rewrites the manifests."
        ),
    )


class StorageConfig(_StrictModel):
    """Storage strategy configuration.

    Notes
    -----
    This is a Pydantic model for configuration validation.
    """

    removed_keys: ClassVar[dict[str, str]] = {
        "vod_store_strategy": (
            "The setting 'processing.storage.vod_store_strategy' was "
            "deprecated in v1.0.0 and removed in v2.0.0. It had no "
            "effect: VOD writes skip results from GNSS files already in "
            "the store. Remove it from your settings; to compute VOD "
            "again, write to a new VOD store (set 'vod_store_name', for "
            "example to 'vod-recompute')."
        ),
    }

    stores_root_dir: Path | str = Field(
        ...,
        description=(
            "Folder of the stores: each site's GNSS store and VOD store are "
            "under it. A local folder (must exist and be writable) or "
            "s3://bucket/prefix (experimental); credentials, region and "
            "endpoint of S3 come "
            "from the environment."
        ),
    )
    gnss_store_name: str = Field(
        "gnss",
        description=(
            "Folder of the site's GNSS store: 'gnss', or 'gnss-' and a suffix "
            "for a second GNSS store, for example 'gnss-test'. Lowercase letters "
            "and digits, with single '_' or '-' between them."
        ),
    )
    vod_store_name: str = Field(
        "vod",
        description=(
            "Folder of the site's VOD store: 'vod', or 'vod-' and a suffix "
            "for a second VOD store, for example 'vod-recompute'. Lowercase letters "
            "and digits, with single '_' or '-' between them."
        ),
    )
    statistics_store_name: str = Field(
        "statistics",
        description="Name of the statistics Zarr store directory",
    )
    rollup_store_name: str = Field(
        "rollup",
        description="Name of the hemigrid rollup Icechunk store directory",
    )
    aux_data_dir: Path | None = Field(
        None,
        description=(
            "Directory for downloaded auxiliary files (SP3, CLK) and "
            "transient Zarr caches. Raw files persist; caches are rebuilt "
            "each run, one per day, site and sampling interval, so runs of "
            "different sites can share the directory. Defaults to system "
            "temp directory if not set."
        ),
    )
    shared_aux_cache_dir: Path | None = Field(
        None,
        description=(
            "Folder of an orbit and clock cache that several sites share (SP3 "
            "and CLK, interpolated). null (default): no shared cache; each "
            "site's cache is in aux_data_dir and rebuilt every run. Orbit and "
            "clock products are the same for every site, so sites that point at "
            "the same folder share one cache entry per agency, product and date "
            "instead of each building its own. With ephemeris_source broadcast "
            "the orbits of the navigation files are cached there too, one entry "
            "per date and content of the navigation files: receivers with the "
            "same files share it, and a changed or added file gives a new one. "
            "Sites can run at the same time: when two build the same entry, "
            "the one that finishes second uses the other's. This was tested on "
            "a local folder; on a network mount it hasn't been tested yet."
        ),
    )
    gnss_store_strategy: Literal["skip", "overwrite", "unsafe_append"] = Field(
        "skip",
        description=(
            "What a run does with a file that is already in the GNSS store; new "
            "files are always written. 'skip' (default): nothing is written. "
            "'overwrite': the run replaces the file's slots. "
            "'unsafe_append': kept from versions before day blocks, where it "
            "stored the file's epochs twice; it now does what 'overwrite' does."
        ),
    )
    keeper_tags: bool = Field(
        False,
        description=(
            "Tag every commit of a receiver and day as "
            "keep/{receiver}/{yyyydoy}, so a later clean-up can expire "
            "everything else. Off by default: the cost of tagging a large store "
            "hasn't been measured yet."
        ),
    )
    maintenance: MaintenanceConfig = Field(
        default_factory=MaintenanceConfig,
        description="Scheduled clean-up of old snapshots (canvodpy store maintain-due)",
    )
    machine_name: str | None = Field(
        None,
        description=(
            "Name of this machine in a distributed run (canvodpy run "
            "--distributed), which needs it: each machine of the run gets a "
            "name of its own. It shows in the store's log book and claims, "
            "so in published stores: canvodpy never fills it in from the "
            "computer's name. Letters, digits, and single '_' or '-' between "
            "them, as a site name."
        ),
    )
    heartbeat_interval_seconds: int = Field(
        60,
        gt=0,
        description=(
            "Distributed runs: how often a machine tells the store it is "
            "still working on the receiver and days it claimed, in seconds. "
            "A machine with nothing to claim checks again at this interval."
        ),
    )
    stale_after_minutes: int = Field(
        15,
        gt=0,
        description=(
            "Distributed runs: a claim without word from its machine for "
            "longer than this, in minutes, counts as left behind, and another "
            "machine takes the work over. Must be longer than the heartbeat "
            "interval; several times longer, so that one missed heartbeat "
            "doesn't lose a claim. Use the same value on every machine of a "
            "run. The machines' clocks must agree within a few minutes (NTP)."
        ),
    )

    @field_validator("gnss_store_name")
    @classmethod
    def _check_gnss_store_name(cls, v: str) -> str:
        return check_settings_store_name(v, "gnss")

    @field_validator("vod_store_name")
    @classmethod
    def _check_vod_store_name(cls, v: str) -> str:
        return check_settings_store_name(v, "vod")

    @field_validator("machine_name")
    @classmethod
    def _check_machine_name(cls, v: str | None) -> str | None:
        if v is not None and not SLUG.fullmatch(v.lower()):
            msg = (
                f"The machine_name {v!r} is not allowed: use letters, digits, "
                "and single '_' or '-' between them (e.g. 'rivendell' or "
                "'lothlorien-02'), as for a site name."
            )
            raise ValueError(msg)
        return v

    @model_validator(mode="after")
    def _stale_after_longer_than_heartbeat(self) -> StorageConfig:
        if self.stale_after <= self.heartbeat_interval:
            msg = (
                f"stale_after_minutes ({self.stale_after_minutes}) must be "
                "longer than heartbeat_interval_seconds "
                f"({self.heartbeat_interval_seconds} s): otherwise a machine "
                "that is still working loses its claim between two heartbeats."
            )
            raise ValueError(msg)
        return self

    @property
    def heartbeat_interval(self) -> timedelta:
        """How often a distributed run sends a heartbeat."""
        return timedelta(seconds=self.heartbeat_interval_seconds)

    @property
    def stale_after(self) -> timedelta:
        """How long a claim lives without a heartbeat."""
        return timedelta(minutes=self.stale_after_minutes)

    @field_validator("stores_root_dir", mode="before")
    @classmethod
    def validate_stores_dir(cls, v: object) -> object:
        """Expand ~, keep an S3 URL, reject placeholders and other URLs.

        Checked before the value becomes a ``Path``, which would turn
        ``s3://bucket/prefix`` into the local path ``s3:/bucket/prefix``.
        An S3 URL stays a string, as ``s3://bucket/prefix`` without a
        trailing slash (#350).
        """
        if isinstance(v, str):
            match = _URL.match(v.strip())
            if match is not None:
                scheme, rest = match.groups()
                bucket = rest.partition("/")[0]
                if scheme.lower() != "s3" or not bucket:
                    raise ValueError(
                        f"stores_root_dir is set to {v!r}: give a local "
                        "directory or s3://bucket/prefix in canvod-settings.yaml."
                    )
                return f"s3://{rest.strip('/')}"
            if v.strip() in {"/path/to/stores", "/path/to/your/stores"}:
                raise ValueError(
                    f"stores_root_dir is set to placeholder {v!r}: "
                    "set a real directory path in canvod-settings.yaml"
                )
            return Path(v).expanduser()
        return v

    def _site_store(self, site_name: str, store_name: str) -> Path | str:
        """The store ``store_name`` of ``site_name`` below ``stores_root_dir``."""
        if isinstance(self.stores_root_dir, str):
            return f"{self.stores_root_dir}/{site_name}/{store_name}"
        return self.stores_root_dir / site_name / store_name

    def get_gnss_store_path(self, site_name: str) -> Path | str:
        """Get the GNSS store path for a site.

        Parameters
        ----------
        site_name : str
            Site name.

        Returns
        -------
        Path | str
            Path to the site's GNSS store, or its ``s3://`` URL when
            ``stores_root_dir`` is one.
        """
        return self._site_store(site_name, self.gnss_store_name)

    @removed(
        "StorageConfig.get_rinex_store_path() was deprecated in v1.0.0 and "
        "removed in v2.0.0. Use StorageConfig.get_gnss_store_path() instead."
    )
    def get_rinex_store_path(self, *args: Any, **kwargs: Any) -> Any:
        """Removed in v2.0.0: use :meth:`get_gnss_store_path`."""

    def get_vod_store_path(self, site_name: str) -> Path | str:
        """Get the VOD store path for a site.

        Parameters
        ----------
        site_name : str
            Site name.

        Returns
        -------
        Path | str
            Path to the site's VOD store, or its ``s3://`` URL when
            ``stores_root_dir`` is one.
        """
        return self._site_store(site_name, self.vod_store_name)

    def get_statistics_store_path(self, site_name: str) -> Path | str:
        """Get the statistics store path for a site.

        Parameters
        ----------
        site_name : str
            Site name.

        Returns
        -------
        Path | str
            Path to the site's statistics store, or its ``s3://`` URL when
            ``stores_root_dir`` is one.
        """
        return self._site_store(site_name, self.statistics_store_name)

    def get_rollup_store_path(self, site_name: str) -> Path | str:
        """Get the hemigrid rollup store path for a site.

        Parameters
        ----------
        site_name : str
            Site name.

        Returns
        -------
        Path | str
            Path to the site's hemigrid rollup store, or its ``s3://`` URL when
            ``stores_root_dir`` is one.
        """
        return self._site_store(site_name, self.rollup_store_name)

    def get_aux_data_dir(self) -> Path:
        """Get the directory for auxiliary data files.

        Returns
        -------
        Path
            Aux data directory (configured or system temp).
        """
        if self.aux_data_dir is not None:
            self.aux_data_dir.mkdir(parents=True, exist_ok=True)
            return self.aux_data_dir
        from tempfile import gettempdir

        return Path(gettempdir())

    def get_shared_aux_cache_dir(self) -> Path | None:
        """Get the network-wide shared aux cache directory, if configured.

        Returns
        -------
        Path | None
            The configured shared cache root, created if missing, or
            ``None`` when the feature is disabled (default).
        """
        if self.shared_aux_cache_dir is None:
            return None
        self.shared_aux_cache_dir.mkdir(parents=True, exist_ok=True)
        return self.shared_aux_cache_dir
