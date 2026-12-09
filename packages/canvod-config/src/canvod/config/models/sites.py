"""Research site and receiver configuration."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator

from canvod.utils.tools import deprecated

from .base import _StrictModel


class ReceiverHardwareConfig(_StrictModel):
    """The GNSS receiver itself, for the store metadata. All optional."""

    manufacturer: str | None = Field(None, description="Receiver manufacturer")
    model: str | None = Field(None, description="Receiver model")
    serial_number: str | None = Field(None, description="Receiver serial number")
    firmware: str | None = Field(None, description="Firmware version")


class AntennaConfig(_StrictModel):
    """The receiver's antenna, for the store metadata. All optional."""

    manufacturer: str | None = Field(None, description="Antenna manufacturer")
    model: str | None = Field(None, description="Antenna model, as its IGS name")
    radome: str | None = Field(None, description="Radome, as its IGS name")
    serial_number: str | None = Field(None, description="Antenna serial number")
    height_m: float | None = Field(None, description="Antenna height in meters")
    choke_ring: bool | None = Field(None, description="Whether a choke ring is used")
    polarization: Literal["RHCP", "LHCP", "dual-pol"] | None = Field(
        None,
        description=(
            "Polarization the antenna receives: 'RHCP' (the standard), 'LHCP' "
            "or 'dual-pol'"
        ),
    )


class ReceiverConfig(_StrictModel):
    """Receiver configuration."""

    type: Literal["reference", "canopy"] = Field(
        ...,
        description=(
            "Receiver role: 'canopy' = placed under the vegetation canopy; "
            "'reference' = open-sky baseline above or outside the canopy"
        ),
    )
    directory: str = Field(..., description="Subdirectory for receiver data")
    paired_canopies: str | list[str] | None = Field(
        None,
        description=(
            "The canopy receivers to pair with this reference: 'all' or a list "
            "of canopy names. Required for reference receivers; must not be set "
            "for canopy receivers."
        ),
    )
    description: str | None = Field(
        None,
        description="Human-readable description",
    )
    naming: dict | None = Field(
        None,
        description=(
            "Deprecated, not used for file discovery. Set 'recipe' for "
            "non-canonical filenames instead."
        ),
    )
    metadata: dict[str, str | int | float | bool] | None = Field(
        None,
        description=(
            "Your own receiver metadata, added to the attributes of every "
            "file of the receiver that is written to the GNSS store: the log "
            "book keeps them per file, and a new group also takes them from "
            "its first file. Attributes a file already has are kept. Example "
            "keys: site_url, antenna_height, species."
        ),
    )
    receiver_hardware: ReceiverHardwareConfig | None = Field(
        None,
        description=(
            "Optional: the receiver's manufacturer, model, serial number and "
            "firmware, copied into the GNSS store's metadata."
        ),
    )
    antenna: AntennaConfig | None = Field(
        None,
        description=(
            "Optional: the antenna's manufacturer, model and radome (IGS "
            "names), serial number and height, copied into the GNSS store's "
            "metadata."
        ),
    )
    reader_format: str = Field(
        "auto",
        description=(
            "Reader for the receiver's files: 'rinex3' (RINEX 3), "
            "'rinex3_stripped' (RINEX 3 with signal strengths only, faster), "
            "'rinex2' (RINEX 2.11), 'sbf' (Septentrio binary), 'nmea', or the "
            "name of an installed reader plugin. "
            "'auto': detected per day from the files (SBF and NMEA by file "
            "type, RINEX 2 or 3 from the header; never a plugin); a day whose "
            "files need different readers is an error."
        ),
    )

    @field_validator("reader_format")
    @classmethod
    def _known_reader_format(cls, v: str) -> str:
        known = reader_formats()
        if v not in known:
            raise ValueError(
                f"Unknown reader_format {v!r}. Known: {', '.join(known)}. A "
                "reader plugin is known once its package is installed."
            )
        return v

    nav_directory: str | None = Field(
        None,
        description=(
            "Subdirectory for the receiver's RINEX navigation files, relative "
            "to the site data root like 'directory' (it may be the same "
            "folder). Needed with ephemeris_source broadcast for a receiver "
            "with RINEX files: the satellite positions come from these files. "
            "In shared-position mode a reference receiver uses its canopy's "
            "files instead: it needs none, and its own are not read. They "
            "need canonical names of type 'nav'."
        ),
    )

    nav_recipe: str | None = Field(
        None,
        description=(
            "Naming recipe of the files in 'nav_directory', given like "
            "'recipe' (a name or a raw GitHub URL), with file_type 'nav' and "
            "sampling '00U'. Needs canvod-filemap 1.1.0 or later; without a "
            "recipe the navigation files need canonical canVOD names."
        ),
    )

    recipe: str | None = Field(
        None,
        description=(
            "Naming recipe: a name (for example 'examplesite_reference'), "
            "read from <config dir>/recipes/<site>/{recipe}.yaml, or a raw "
            "GitHub URL, fetched by every run "
            "('https://raw.githubusercontent.com/<account>/<repo>/<commit, "
            "tag or branch>/.../{name}.yaml'); stores record only its file "
            "name. A recipe in a private "
            "repository needs a token in GH_TOKEN or GITHUB_TOKEN. Without a "
            "recipe, only files with canonical canVOD names are processed."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _migrate_scs_from(cls, data: object) -> object:
        if isinstance(data, dict) and "scs_from" in data:
            import warnings

            warnings.warn(
                "The receiver setting 'scs_from' is left over from development and will be removed with the next major version. "
                "Rename it to 'paired_canopies' in your site configuration.",
                FutureWarning,
                stacklevel=2,
            )
            data = dict(data)
            data["paired_canopies"] = data.pop("scs_from")
        return data

    @model_validator(mode="before")
    @classmethod
    def _warn_naming(cls, data: object) -> object:
        if isinstance(data, dict) and data.get("naming") is not None:
            import warnings

            warnings.warn(
                "The receiver setting 'naming' is left over from development and will be removed with the next major version. "
                "Use 'recipe' instead (create one with: just naming-init <site> <recipe>).",
                FutureWarning,
                stacklevel=2,
            )
        return data

    @model_validator(mode="after")
    def _nav_recipe_needs_nav_directory(self) -> ReceiverConfig:
        """``nav_recipe`` names the files of ``nav_directory``; refused without it."""
        if self.nav_recipe is not None and self.nav_directory is None:
            msg = (
                "nav_recipe names the files in nav_directory: set nav_directory "
                "as well, or remove nav_recipe"
            )
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def validate_paired_canopies(self) -> ReceiverConfig:
        """Validate paired_canopies is required for reference, forbidden for canopy."""
        if self.type == "reference" and self.paired_canopies is None:
            msg = "paired_canopies is required for reference receivers"
            raise ValueError(msg)
        if self.type == "canopy" and self.paired_canopies is not None:
            msg = "paired_canopies must not be set for canopy receivers"
            raise ValueError(msg)
        return self


def reference_store_group(reference_receiver: str, canopy_receiver: str) -> str:
    """Icechunk store group name holding a reference receiver's paired data.

    Reference receiver data is always written to the GNSS store under this
    paired name (see ``PipelineOrchestrator._group_by_date_and_receiver``),
    never under the bare receiver name -- one reference can be paired with
    several canopies, each getting its own group. This is the single place
    that derives that name; every reader of the store should call this (or
    ``VodAnalysisConfig.reference_store_group``) instead of formatting the
    f-string locally.

    Parameters
    ----------
    reference_receiver : str
        Bare reference receiver name (matches a ``receivers`` config key).
    canopy_receiver : str
        Bare canopy receiver name it is paired with.

    Returns
    -------
    str
        Store group name, e.g. ``"reference_01_canopy_01"``.
    """
    return f"{reference_receiver}_{canopy_receiver}"


#: The top-level groups a store keeps for itself: its metadata
#: (``canvod.store_metadata.RESERVED_GROUP``) and its grids
#: (``canvod.store.grid_storage.GRIDS_GROUP``). A receiver or VOD analysis
#: with one of these names would write its group onto them.
RESERVED_STORE_GROUPS = frozenset({"canvod", "grids"})

#: File format read by each reader format; ``rinex3_stripped`` reads RINEX 3.
_FILE_FORMAT: dict[str, str] = {"rinex3_stripped": "rinex3"}

#: Reader formats of canvodpy itself; plugins add more (:func:`reader_formats`).
BUILT_IN_READER_FORMATS = ("auto", "rinex3", "rinex3_stripped", "rinex2", "sbf", "nmea")

#: Receiver settings that name a naming recipe (a name or a URL).
RECIPE_SETTINGS = ("recipe", "nav_recipe")

#: Reader formats of RINEX observation files: with the broadcast ephemeris,
#: a receiver with one of them needs ``nav_directory`` (ADR 0023).
RINEX_READER_FORMATS = ("rinex3", "rinex3_stripped", "rinex2")


def reader_formats() -> list[str]:
    """Values ``reader_format`` accepts: the built-in formats and plugins.

    Plugin names come from the entry point group ``canvodpy.readers`` of
    the installed packages, without importing them.
    """
    from canvod.utils.plugins import READER_GROUP, plugin_names

    return [*BUILT_IN_READER_FORMATS, *plugin_names(READER_GROUP)]


def mixed_format_error(
    canopy: str, canopy_format: str, reference: str, reference_format: str
) -> str | None:
    """Error message if a canopy and its reference record different file formats.

    A canopy receiver and its reference receiver must record the same file
    format (e.g. both SBF): the reference's position is read from the
    canopy's files with the reference's reader, and both receivers' epochs
    must be in the same time scale. ``"auto"`` is not checked here; check
    again once the format is detected from the files.

    Returns
    -------
    str | None
        The message, or ``None`` if the formats agree or one is ``"auto"``.
    """
    if "auto" in (canopy_format, reference_format):
        return None
    if _FILE_FORMAT.get(canopy_format, canopy_format) == _FILE_FORMAT.get(
        reference_format, reference_format
    ):
        return None
    return (
        f"Canopy receiver '{canopy}' records {canopy_format!r} files, its "
        f"reference receiver '{reference}' records {reference_format!r} files. "
        "A canopy and its reference must record the same file format; "
        "mixed formats are not supported."
    )


def broadcast_ephemeris_error(
    site_name: str, site: SiteConfig, receiver_position_mode: str
) -> str | None:
    """Error message if a site's receivers cannot use the broadcast ephemeris.

    NMEA receivers are refused: their angles come only from the precise
    ephemeris. Receivers with RINEX files need ``nav_directory``; in
    shared-position mode a reference receiver takes the angles from its
    canopy's navigation files and needs none of its own. A receiver whose
    ``reader_format`` is ``auto`` or a plugin format is checked by the run,
    once its files show the format.

    The check is per site: a settings file can hold sites that a run with
    ``ephemeris_source: broadcast`` does not process.

    Returns
    -------
    str | None
        The message, or ``None`` if every receiver of the site can use it.
    """
    nmea = [
        f"{site_name}.{name}"
        for name, receiver in site.receivers.items()
        if receiver.reader_format == "nmea"
    ]
    if nmea:
        return (
            "ephemeris_source 'broadcast' supports SBF and RINEX files; "
            f"{', '.join(nmea)} read nmea: use ephemeris_source 'precise'."
        )
    shared = receiver_position_mode == "shared"
    missing = [
        f"{site_name}.{name}"
        for name, receiver in site.receivers.items()
        if receiver.reader_format in RINEX_READER_FORMATS
        and receiver.nav_directory is None
        and not (shared and receiver.type == "reference")
    ]
    if missing:
        return (
            "ephemeris_source 'broadcast' takes the satellite positions for "
            "RINEX files from navigation files: set nav_directory "
            f"for {', '.join(missing)} (sites.<site>.receivers.<receiver>)."
        )
    return None


class VodAnalysisConfig(_StrictModel):
    """VOD analysis pair configuration."""

    canopy_receiver: str = Field(..., description="Canopy receiver name")
    reference_receiver: str = Field(
        ...,
        description=("Reference receiver name, as named under 'receivers'"),
    )
    description: str | None = Field(None, description="Analysis description")

    @property
    def reference_store_group(self) -> str:
        """Icechunk store group name for this analysis's reference data.

        See :func:`reference_store_group` (module-level) for why this is
        distinct from ``reference_receiver``.
        """
        return reference_store_group(self.reference_receiver, self.canopy_receiver)


class SiteConfig(_StrictModel):
    """Research site configuration."""

    gnss_site_data_root: str = Field(
        ..., description="Root directory for site GNSS data"
    )
    description: str | None = Field(None, description="Site description")
    store_description: str | None = Field(
        None,
        description=(
            "What the site's stores hold (for example 'GNSS-T observations below "
            "a beech canopy'): written to StoreIdentity.description. "
            "Required when a store of the site is created."
        ),
    )
    country: str | None = Field(None, description="Country code (ISO 3166-1)")
    latitude: float | None = Field(None, description="WGS84 latitude")
    longitude: float | None = Field(None, description="WGS84 longitude")
    altitude_m: float | None = Field(None, description="Altitude in meters")
    receivers: dict[str, ReceiverConfig] = Field(
        ..., description="The site's receivers, each named by its key"
    )
    vod_analyses: dict[str, VodAnalysisConfig] | None = Field(
        None,
        description=(
            "The site's VOD analyses, each named by its key: a canopy receiver "
            "and its reference receiver"
        ),
    )
    naming: dict | None = Field(
        None,
        description=(
            "Deprecated, not used for file discovery. Set 'recipe' on each "
            "receiver with non-canonical filenames instead."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _warn_naming(cls, data: object) -> object:
        if isinstance(data, dict) and data.get("naming") is not None:
            import warnings

            warnings.warn(
                "The site setting 'naming' is left over from development and will be removed with the next major version. "
                "Use 'recipe' on each receiver instead (create one with: just naming-init <site> <recipe>).",
                FutureWarning,
                stacklevel=2,
            )
        return data

    @model_validator(mode="after")
    def _no_reserved_group_names(self) -> SiteConfig:
        """Refuse a receiver or VOD analysis named like a reserved store group."""
        for kind, names in (
            ("receiver", self.receivers),
            ("VOD analysis", self.vod_analyses or {}),
        ):
            for name in names:
                if name in RESERVED_STORE_GROUPS:
                    msg = (
                        f"The {kind} name '{name}' is reserved: the stores keep "
                        f"their own groups under {sorted(RESERVED_STORE_GROUPS)}. "
                        "Rename it"
                    )
                    raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def validate_paired_canopies_targets(self) -> SiteConfig:
        """Validate that paired_canopies entries reference existing canopy receivers."""
        canopy_names = self.get_canopy_receiver_names()
        for name, cfg in self.receivers.items():
            if cfg.type != "reference" or cfg.paired_canopies is None:
                continue
            if isinstance(cfg.paired_canopies, str) and cfg.paired_canopies == "all":
                continue
            targets = (
                cfg.paired_canopies
                if isinstance(cfg.paired_canopies, list)
                else [cfg.paired_canopies]
            )
            for target in targets:
                if target not in canopy_names:
                    msg = (
                        f"Receiver '{name}' paired_canopies references '{target}' "
                        f"which is not a canopy receiver. "
                        f"Available canopy receivers: {canopy_names}"
                    )
                    raise ValueError(msg)
        return self

    def get_base_path(self) -> Path:
        """Get gnss_site_data_root as a Path.

        Returns
        -------
        Path
            Site data root directory as a Path object.
        """
        return Path(self.gnss_site_data_root)

    def get_canopy_receiver_names(self) -> list[str]:
        """Get names of all canopy receivers.

        Returns
        -------
        list[str]
            Canopy receiver names.
        """
        return [name for name, cfg in self.receivers.items() if cfg.type == "canopy"]

    def receiver_of_group(self, group: str) -> str | None:
        """The receiver whose data a GNSS store group holds.

        A canopy receiver's group is its name; a reference receiver has one
        group per paired canopy (:func:`reference_store_group`).

        Parameters
        ----------
        group : str
            Group name in the GNSS store, e.g. ``"reference_01_canopy_01"``.

        Returns
        -------
        str or None
            The receiver's name in ``receivers``, or None for a group no
            receiver writes.
        """
        if group in self.receivers and self.receivers[group].type == "canopy":
            return group
        for reference, canopy in self.get_reference_canopy_pairs():
            if reference_store_group(reference, canopy) == group:
                return reference
        return None

    def resolve_paired_canopies(self, receiver_name: str) -> list[str]:
        """Resolve paired_canopies for a reference receiver to a list of canopy names.

        Parameters
        ----------
        receiver_name : str
            Name of the reference receiver.

        Returns
        -------
        list[str]
            List of canopy receiver names paired with this reference.
        """
        cfg = self.receivers[receiver_name]
        if cfg.type != "reference":
            msg = f"resolve_paired_canopies only applies to reference receivers, got '{cfg.type}'"
            raise ValueError(msg)
        if cfg.paired_canopies == "all":
            return self.get_canopy_receiver_names()
        if isinstance(cfg.paired_canopies, list):
            return cfg.paired_canopies
        # Single canopy name as string
        if cfg.paired_canopies is None:
            msg = f"Receiver '{receiver_name}' has no paired_canopies configured"
            raise ValueError(msg)
        return [cfg.paired_canopies]

    @deprecated(
        "SiteConfig.resolve_scs_from() is left over from development and will be removed with the next major version. "
        "Use SiteConfig.resolve_paired_canopies() instead."
    )
    def resolve_scs_from(self, receiver_name: str) -> list[str]:
        """Deprecated: use resolve_paired_canopies instead."""
        return self.resolve_paired_canopies(receiver_name)

    @model_validator(mode="after")
    def _auto_derive_vod_analyses(self) -> SiteConfig:
        """Fill vod_analyses from paired_canopies when not explicitly set."""
        if self.vod_analyses is not None:
            return self
        pairs = self.get_reference_canopy_pairs()
        if not pairs:
            return self
        self.vod_analyses = {
            f"{canopy}_vs_{ref}": VodAnalysisConfig(
                canopy_receiver=canopy,
                reference_receiver=ref,
            )
            for ref, canopy in pairs
        }
        return self

    @model_validator(mode="after")
    def validate_same_file_format(self) -> SiteConfig:
        """Reject a canopy and reference that record different file formats."""
        pairs = set(self.get_reference_canopy_pairs())
        pairs |= {
            (a.reference_receiver, a.canopy_receiver)
            for a in (self.vod_analyses or {}).values()
        }
        for ref, canopy in sorted(pairs):
            if ref not in self.receivers or canopy not in self.receivers:
                continue
            msg = mixed_format_error(
                canopy,
                self.receivers[canopy].reader_format,
                ref,
                self.receivers[ref].reader_format,
            )
            if msg:
                raise ValueError(msg)
        return self

    def get_reference_canopy_pairs(self) -> list[tuple[str, str]]:
        """Expand paired_canopies into (reference_name, canopy_name) pairs.

        Returns
        -------
        list[tuple[str, str]]
            List of (reference_name, canopy_name) pairs.
        """
        pairs = []
        for name, cfg in self.receivers.items():
            if cfg.type != "reference":
                continue
            for canopy_name in self.resolve_paired_canopies(name):
                pairs.append((name, canopy_name))
        return pairs


class SitesConfig(_StrictModel):
    """All research sites.

    An empty ``sites: {}`` is a valid, unwarned state: config loading is a
    foundation-layer concern used by every ``canvod-*`` package, most of
    which never touch sites at all (see ``CLAUDE.md``'s "package-standalone
    usage" goal). The actionable error for a *missing* site belongs at the
    point where a site is actually looked up by name --
    ``GnssResearchSite.__init__`` (canvod-store/manager.py) already raises
    a ``KeyError`` listing available sites there.
    """

    sites: dict[str, SiteConfig] = Field(
        ...,
        description=(
            "A research site, named by its key: its data folder, receivers, and "
            "VOD analyses"
        ),
    )
