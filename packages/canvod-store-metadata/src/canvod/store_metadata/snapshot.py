"""What every commit writes into a store that has repository metadata.

ADR 0014: each commit carries

- the **root copy**: the repository metadata in standard form, as flat CF
  and ACDD global attributes, the zarr conventions for ``proj``,
  ``license`` and ``stac``, and the lossless copy under
  ``canvod:repository_metadata``;
- the **snapshot summary**: what the committed data holds;
- the **commit metadata**: software, environment, settings;
- the ``uv.lock`` and ``pyproject.toml`` text, once per lockfile hash, as
  byte arrays in the reserved group ``canvod`` (as arrays, not attributes:
  Icechunk copies attributes into every later snapshot file).

:func:`canvod.store_metadata.io.commit_with_rebase` calls these.
"""

from __future__ import annotations

import copy as copy_module
import json
from collections.abc import Callable, Collection, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import zarr
from pydantic import ValidationError
from zarr_cm import license as zarr_license
from zarr_cm import proj as zarr_proj
from zarr_cm import stac as zarr_stac

from .collectors import (
    collect_config_snapshot,
    collect_environment,
    collect_processing_provenance,
    records_machine,
)
from .content import replay_content_changes
from .figures import (
    GROUP_ATTRIBUTE_KEYS,
    GROUP_SUMMARY_ATTR,
    group_attributes,
    group_summaries,
    store_updates,
    summarize_group,
)
from .location import SITE_MIGRATE_COMMAND, StoreLocation, store_location
from .schema import (
    _METADATA_KEY,
    ACDD_TYPES,
    FORM_VERSION,
    READ_CONTEXT,
    ConfigSnapshot,
    RepositoryMetadata,
    StoreMetadata,
    _set_field,
    validate_existing,
)
from .summary import _array, _observation_groups, summarize_root

#: The conventions the root group follows. CF 1.11 is the newest version
#: IOOS compliance-checker 6.1.0 checks.
CONVENTIONS = "CF-1.11, ACDD-1.3"
FEATURE_TYPE = "timeSeries"

#: The reserved top-level group; never data, never a receiver.
RESERVED_GROUP = "canvod"
ENVIRONMENTS_GROUP = f"{RESERVED_GROUP}/environments"

REPOSITORY_METADATA_ATTR = "canvod:repository_metadata"
SNAPSHOT_SUMMARY_ATTR = "canvod:snapshot_summary"
UUID_ATTR = "canvod:uuid"

# Every root attribute the root copy may write; a commit replaces them all.
_ROOT_COPY_KEYS = (
    "Conventions",
    "featureType",
    "title",
    "summary",
    "keywords",
    "id",
    "naming_authority",
    "date_created",
    "date_modified",
    "creator_name",
    "creator_email",
    "creator_url",
    "creator_type",
    "creator_institution",
    "institution",
    "publisher_name",
    "publisher_url",
    "publisher_type",
    "geospatial_lat_min",
    "geospatial_lat_max",
    "geospatial_lon_min",
    "geospatial_lon_max",
    "geospatial_vertical_min",
    "geospatial_vertical_max",
    "geospatial_vertical_positive",
    "geospatial_vertical_units",
    "platform",
    "instrument",
    "time_coverage_start",
    "time_coverage_end",
    "time_coverage_duration",
    "time_coverage_resolution",
    "proj:code",
    "license",
    "stac:link",
    "zarr_conventions",
    UUID_ATTR,
    REPOSITORY_METADATA_ATTR,
    SNAPSHOT_SUMMARY_ATTR,
    _METADATA_KEY,
)


def _acdd_type(value: str | None) -> str | None:
    """The ACDD word for a creator or publisher type.

    A value outside ``ACDD_TYPES`` is kept: the model refuses it in new
    metadata, and a store already holding one warns when read.
    """
    if value is None:
        return None
    return ACDD_TYPES.get(value, value)


def _acdd_keywords(keywords: list[str]) -> str | None:
    """ACDD keywords: comma-separated, an entry with a comma in quotes."""
    if not keywords:
        return None
    return ", ".join(f'"{k}"' if "," in k else k for k in keywords)


#: Computes the group summary of each named data group, in place of
#: :func:`~canvod.store_metadata.figures.summarize_group`: the summaries
#: kept commit by commit
#: (:class:`~canvod.store_metadata.summary_state.SummaryState`).
SummarizeGroups = Callable[[Collection[str]], Mapping[str, "dict[str, Any] | None"]]


def snapshot_summary(
    root: zarr.Group, repository: dict[str, Any], committed_at: str
) -> dict[str, Any]:
    """The snapshot summary of the data under ``root``, rebuilt in full."""
    updates = summarize_root(root, _receivers(repository))
    return _summary_from_updates(updates, repository, committed_at)


def store_summary(
    root: zarr.Group,
    repository: dict[str, Any],
    committed_at: str,
    store_size_mb: Callable[[], float | None] | None = None,
) -> dict[str, Any]:
    """The snapshot summary of a snapshot, as read.

    When every data group keeps a group summary (ADR 0026), the summary is
    combined from them (:mod:`~canvod.store_metadata.figures`), with
    ``committed_at`` (the snapshot's commit time) as its time and the
    result of ``store_size_mb`` as the store's size; ``store_size_mb`` is
    called only then. A summary still in the root group is then out of
    date and ignored. Otherwise the summary in the root group (every
    snapshot written before ADR 0026) is read as it is.

    Raises
    ------
    ValueError
        If a data group keeps no group summary and the root group holds no
        snapshot summary either.
    """
    kept = root.attrs.get(SNAPSHOT_SUMMARY_ATTR)
    groups = _observation_groups(root)
    complete = all(GROUP_SUMMARY_ATTR in g.attrs for g in groups.values())
    if isinstance(kept, dict) and not (groups and complete):
        return kept
    try:
        summaries = group_summaries(root)
    except ValueError as error:
        msg = f"{error} The root group holds no snapshot summary either."
        raise ValueError(msg) from error
    updates = store_updates(summaries, _receivers(repository))
    size = store_size_mb() if updates and store_size_mb is not None else None
    if size is not None:
        updates["summaries.store_size_mb"] = size
    return _summary_from_updates(updates, repository, committed_at)


def _receivers(repository: dict[str, Any]) -> dict[str, str]:
    """Each receiver of ``repository`` with its type."""
    return {
        name: receiver["type"]
        for name, receiver in repository.get("instruments", {})
        .get("receivers", {})
        .items()
    }


def _summary_from_updates(
    updates: Mapping[str, Any], repository: dict[str, Any], committed_at: str
) -> dict[str, Any]:
    """The snapshot summary from dotted-key ``updates``."""
    summary: dict[str, Any] = {
        "metadata_version": FORM_VERSION,
        "temporal": {"updated": committed_at},
        "spatial": {},
        "receivers": {},
        "summaries": {},
    }
    for key, value in updates.items():
        section, _, rest = key.partition(".")
        if section == "instruments":
            # instruments.receivers.<name>.<field>
            _, name, field = rest.split(".", 2)
            summary["receivers"].setdefault(name, {})[field] = value
        else:
            summary[section][rest] = value

    spatial = repository["spatial"]
    lat, lon = spatial.get("geospatial_lat"), spatial.get("geospatial_lon")
    if lat is not None and lon is not None:
        summary["spatial"].update(
            geospatial_lat_min=lat,
            geospatial_lat_max=lat,
            geospatial_lon_min=lon,
            geospatial_lon_max=lon,
            bbox=[lon, lat, lon, lat],
        )
    return summary


def root_copy(repository: dict[str, Any]) -> dict[str, Any]:
    """The root group attributes for ``repository`` (ADR 0026).

    Only what the repository metadata gives: the time coverage and
    ``date_modified`` are figures of the data, computed when read
    (:func:`store_summary`), and each data group holds its own.
    """
    identity = repository["identity"]
    creator = repository["creator"]
    publisher = repository.get("publisher", {})
    spatial = repository["spatial"]
    instruments = repository.get("instruments", {})
    lat, lon = spatial.get("geospatial_lat"), spatial.get("geospatial_lon")
    alt = spatial.get("geospatial_alt_m")

    flat: dict[str, Any] = {
        "Conventions": CONVENTIONS,
        "featureType": FEATURE_TYPE,
        "title": identity["title"],
        "summary": identity.get("description"),
        "keywords": _acdd_keywords(identity.get("keywords", [])),
        "id": identity["id"],
        "naming_authority": identity["naming_authority"],
        "date_created": repository["temporal"]["created"],
        "creator_name": creator["name"],
        "creator_email": creator["email"],
        "creator_url": creator.get("website"),
        "creator_type": _acdd_type(creator.get("type")),
        "creator_institution": creator.get("institution"),
        "institution": creator.get("institution"),
        "publisher_name": publisher.get("name"),
        "publisher_url": publisher.get("url"),
        "publisher_type": _acdd_type(publisher.get("type")),
        "geospatial_lat_min": lat,
        "geospatial_lat_max": lat,
        "geospatial_lon_min": lon,
        "geospatial_lon_max": lon,
        "geospatial_vertical_min": alt,
        "geospatial_vertical_max": alt,
        "geospatial_vertical_positive": "up" if alt is not None else None,
        "geospatial_vertical_units": "m" if alt is not None else None,
        "platform": instruments.get("platform"),
        "instrument": ", ".join(instruments.get("instruments", [])) or None,
        UUID_ATTR: identity["uuid"],
        REPOSITORY_METADATA_ATTR: repository,
    }
    attrs = {k: v for k, v in flat.items() if v is not None}

    attrs = zarr_proj.insert(
        attrs,
        zarr_proj.create(code=spatial.get("geospatial_vertical_crs", "EPSG:4979")),
    )
    if publisher.get("license") not in (None, "other"):
        attrs = zarr_license.insert(
            attrs, zarr_license.create(spdx=publisher["license"])
        )
    elif publisher.get("license_uri"):
        attrs = zarr_license.insert(
            attrs, zarr_license.create(url=publisher["license_uri"])
        )
    return zarr_stac.insert(
        attrs, zarr_stac.create(link={"href": identity["stac_link"], "rel": "item"})
    )


def _replay_amendments(
    copy: dict[str, Any],
    repository: dict[str, Any],
    form_before: str | None = None,
) -> bool:
    """Whether ``copy`` becomes ``repository`` by the amendments made since.

    ``form_before``: the commit moves the store from this form to the one
    ``repository`` records (see :func:`check_root_copy`).
    """
    done = copy.get("amendments", [])
    amendments = repository.get("amendments", [])
    if amendments[: len(done)] != done:
        return False
    replayed = copy_module.deepcopy({**copy, "amendments": amendments})
    # Content settings are written once into a store that has none
    # (canvodpy store migrate, ADR 0019); never changed after.
    if not copy.get("content_settings"):
        replayed["content_settings"] = repository.get("content_settings")
    elif repository.get("content_settings"):
        # ... except by a migration that changed the data to fit a new value
        # (canvodpy store migrate, #456), which records each change.
        replayed["content_settings"] = replay_content_changes(
            copy["content_settings"], repository["content_settings"]
        )
    for amendment in amendments[len(done) :]:
        _set_field(replayed, amendment["field"], amendment["new"])
    # The store's form changes only by its move to the current form
    # (canvodpy store migrate, ADR 0026), whose commit alone passes the
    # form it moves from. After it, a root copy in an older form was
    # written by an older canvodpy and is refused.
    if form_before is not None and copy.get("metadata_version") == form_before:
        replayed["metadata_version"] = repository.get("metadata_version")
    # An amendment under an unset section (e.g. a receiver's antenna) creates
    # the whole section, with defaults for the fields it does not name.
    try:
        replayed = RepositoryMetadata.model_validate(
            replayed, context=READ_CONTEXT
        ).model_dump(mode="json")
    except ValidationError:
        return False
    return replayed == repository


def check_root_copy(
    attrs: dict[str, Any],
    repository: dict[str, Any],
    store_path: StoreLocation | Path | str,
    *,
    form_before: str | None = None,
) -> None:
    """Refuse a root group that no longer matches the repository metadata.

    The root copy last committed must equal the repository metadata, up to
    the amendments made since (the commit of an amendment checks the copy
    from before it against the amended metadata). Its flat attributes must
    be the ones derived from it. ``form_before`` is set only by the commit
    that moves the store from that form to the current one
    (:func:`~canvod.store_metadata.migration.move_to_group_summaries`):
    the root copy's ``metadata_version`` may then be ``form_before``.

    Raises
    ------
    ValueError
        If the root group was written by an older canvodpy or edited by
        hand.
    """
    copy = attrs.get(REPOSITORY_METADATA_ATTR)
    if copy is None:
        return
    derived = root_copy(copy)
    differing = sorted(
        key
        for key in derived
        if key != REPOSITORY_METADATA_ATTR and attrs.get(key) != derived[key]
    )
    if not _replay_amendments(copy, repository, form_before):
        differing.insert(0, REPOSITORY_METADATA_ATTR)
    if differing:
        msg = (
            f"The root group of the store at {store_path} differs from its "
            f"repository metadata ({', '.join(differing)}): it was written by "
            "an older canvodpy or edited by hand. Upgrade canvodpy and run "
            "validate_all on the store; nothing was committed."
        )
        raise ValueError(msg)


def changed_groups(session: Any) -> set[str]:
    """Every group holding a node ``session`` created, changed or deleted.

    By path, without the leading ``/``: the node's parent groups, at every
    level, and the node itself (a data group may sit below the root, like a
    VOD store's analysis groups).
    """
    status = session.status()
    paths = [
        *status.new_groups,
        *status.new_arrays,
        *status.updated_groups,
        *status.updated_arrays,
        *status.updated_chunks,
        *status.deleted_groups,
        *status.deleted_arrays,
    ]
    changed: set[str] = set()
    for path in paths:
        parts = str(path).strip("/").split("/")
        changed.update("/".join(parts[:n]) for n in range(1, len(parts) + 1))
    changed.discard("")
    return changed


def check_store_format(
    repository: Mapping[str, Any], store_path: StoreLocation | Path | str
) -> None:
    """Refuse a store not in the current form (``FORM_VERSION``, ADR 0026).

    Raises
    ------
    ValueError
        If the repository metadata is in an older form; the message names
        the command that moves the store.
    """
    version = repository.get("metadata_version")
    if version == FORM_VERSION:
        return
    msg = (
        f"The store at {store_path} is in the form {version} of an older "
        f"canvodpy; this canvodpy writes the form {FORM_VERSION}, which "
        "keeps each group's summary in the group (ADR 0026). Nothing was "
        f"read or written. Move the store to the current form with:\n"
        f"  {SITE_MIGRATE_COMMAND} SITE"
    )
    raise ValueError(msg)


def commit_metadata(
    repository: dict[str, Any],
    config: Any,
    store_path: StoreLocation | Path | str,
    committed_at: str,
) -> tuple[dict[str, Any], dict[str, str | None]]:
    """The commit metadata, and the lockfile texts it refers to by hash.

    ``config`` is the settings object (or an already taken
    :class:`ConfigSnapshot`).
    """
    identity = repository["identity"]
    processing = collect_processing_provenance(
        identity["store_type"],
        identity["source_format"],
        repository.get("creator", {}).get("institution"),
    )
    processing.datetime = committed_at
    environment = collect_environment(
        store_location(store_path).local_path, record_machine=records_machine(config)
    )
    snapshot = (
        config
        if isinstance(config, ConfigSnapshot)
        else collect_config_snapshot(config)
    )
    texts = {
        "uv_lock_hash": environment.uv_lock_hash,
        "uv_lock": environment.uv_lock_text,
        "pyproject_toml": environment.pyproject_toml_text,
    }
    metadata = {
        "processing": processing.model_dump(mode="json"),
        "environment": environment.model_dump(
            mode="json", exclude={"uv_lock_text", "pyproject_toml_text"}
        ),
        "config": snapshot.model_dump(mode="json"),
    }
    return metadata, texts


def lockfile_stored(root: zarr.Group, lock_hash: str | None) -> bool:
    """Whether the lockfile texts for ``lock_hash`` are stored (or there are none)."""
    return lock_hash is None or f"{ENVIRONMENTS_GROUP}/{lock_hash}" in root


def _write_environment(root: zarr.Group, texts: dict[str, str | None]) -> None:
    """Store the lockfile texts once per hash."""
    lock_hash = texts["uv_lock_hash"]
    if lock_hash is None:
        return
    environments = root.require_group(ENVIRONMENTS_GROUP)
    if lock_hash in environments:
        return
    group = environments.require_group(lock_hash)
    for name in ("uv_lock", "pyproject_toml"):
        text = texts[name]
        if text is not None:
            group.create_array(name, data=np.frombuffer(text.encode(), dtype="u1"))


def prepare_commit(
    root: zarr.Group,
    repository: dict[str, Any],
    *,
    store_path: StoreLocation | Path | str,
    config: Any,
    groups: Collection[str] | None = None,
    write_environment: bool = True,
    summarize_groups: SummarizeGroups | None = None,
    form_before: str | None = None,
) -> dict[str, Any]:
    """Write the group summaries, root copy and lockfile text; return the commit metadata.

    ADR 0026: each data group of ``groups`` (the groups the commit
    changed; ``None``: every data group) gets its group summary and ACDD
    time coverage (:func:`~canvod.store_metadata.figures.group_attributes`);
    the root group gets the root copy of ``repository`` and loses the
    snapshot summary, ``date_modified`` and time coverage of the form
    before. Both are written only when they change, so a commit of data
    leaves the root group alone. ``summarize_groups`` computes the group
    summaries in place of a full read of each group.
    ``write_environment=False`` leaves the lockfile text out: a data commit
    finds it stored by a commit of its own before it (#352).
    ``form_before``: the commit moves the store from this form (see
    :func:`check_root_copy`).

    Raises
    ------
    ValueError
        If the root group last committed differs from the repository
        metadata (see :func:`check_root_copy`).
    """
    committed_at = datetime.now(UTC).isoformat()
    check_root_copy(dict(root.attrs), repository, store_path, form_before=form_before)
    metadata, texts = commit_metadata(repository, config, store_path, committed_at)
    if write_environment:
        _write_environment(root, texts)

    data_groups = _observation_groups(root)
    names = sorted(data_groups if groups is None else set(groups) & set(data_groups))
    summaries = (
        summarize_groups(names)
        if summarize_groups is not None
        else {name: summarize_group(data_groups[name]) for name in names}
    )
    for name in names:
        group = data_groups[name]
        kept = {k: v for k, v in group.attrs.items() if k not in GROUP_ATTRIBUTE_KEYS}
        write_attributes(group, {**kept, **group_attributes(summaries[name])})
    attrs = {k: v for k, v in root.attrs.items() if k not in _ROOT_COPY_KEYS}
    write_attributes(root, {**attrs, **root_copy(repository)})
    return metadata


def _deterministic_json(attrs: Mapping[str, Any]) -> str:
    """``attrs`` as JSON with sorted keys at every level."""
    return json.dumps(attrs, sort_keys=True)


def write_attributes(group: zarr.Group, attrs: Mapping[str, Any]) -> bool:
    """Write ``attrs`` as the attributes of ``group``, only if they changed.

    Icechunk compares a group's metadata as written: a commit that writes
    the same attributes in another key order still changes the group, and
    two sessions that both change it cannot be rebased onto each other
    (ADR 0026). The attributes are therefore written with sorted keys at
    every level, and not written when they equal what ``group`` holds in
    that form. Returns whether they were written. The values must be plain
    JSON types: a numpy integer or boolean raises ``TypeError``.
    """
    text = _deterministic_json(attrs)
    if text == _deterministic_json(dict(group.attrs)):
        return False
    group.attrs.put(json.loads(text))
    return True


def _environment_texts(root: zarr.Group, lock_hash: str | None) -> dict[str, str]:
    """The lockfile texts stored for ``lock_hash`` (see :func:`_write_environment`)."""
    path = f"{ENVIRONMENTS_GROUP}/{lock_hash}"
    if lock_hash is None or path not in root:
        return {}
    group = root[path]
    if not isinstance(group, zarr.Group):
        return {}
    return {
        f"{name}_text": bytes(np.asarray(_array(group, name)[...])).decode()
        for name in ("uv_lock", "pyproject_toml")
        if name in group
    }


def combined_metadata(
    root: zarr.Group,
    commit_metadata: dict[str, Any],
    committed_at: str,
    store_size_mb: Callable[[], float | None] | None = None,
) -> StoreMetadata:
    """One :class:`StoreMetadata` for a snapshot.

    From its root copy, its snapshot summary (:func:`store_summary`), its
    commit metadata, and the lockfile text stored for the commit's lockfile
    hash. ``store_size_mb`` gives the store's size when the summary is
    combined from the group summaries (see :func:`store_summary`).
    """
    repository = root.attrs[REPOSITORY_METADATA_ATTR]
    assert isinstance(repository, dict)
    summary = store_summary(root, repository, committed_at, store_size_mb)
    data = _combine(repository, summary, commit_metadata)
    if "environment" in data:
        data["environment"] = {
            **data["environment"],
            **_environment_texts(root, data["environment"].get("uv_lock_hash")),
        }
    return validate_existing(StoreMetadata, data)


def preview_metadata(root: zarr.Group, repository: dict[str, Any]) -> StoreMetadata:
    """The metadata a commit of ``root`` would give, before it is written.

    Repository metadata plus the snapshot summary of the data under
    ``root``; without commit metadata (software, environment, settings).
    """
    summary = snapshot_summary(root, repository, datetime.now(UTC).isoformat())
    return StoreMetadata.model_validate(_combine(repository, summary, {}))


def _combine(
    repository: dict[str, Any],
    summary: dict[str, Any],
    commit_metadata: dict[str, Any],
) -> dict[str, Any]:
    """Repository metadata, snapshot summary and commit metadata as one dict."""
    data: dict[str, Any] = {**repository}
    data["identity"] = {**data["identity"], "conventions": CONVENTIONS}
    data["temporal"] = {**data["temporal"], **summary["temporal"]}
    data["spatial"] = {**data["spatial"], **summary["spatial"]}
    receivers = data.get("instruments", {}).get("receivers", {})
    data["instruments"] = {
        **data.get("instruments", {}),
        "receivers": {
            name: {**receiver, **summary["receivers"].get(name, {})}
            for name, receiver in receivers.items()
        },
    }
    data["summaries"] = summary["summaries"]
    for section in ("processing", "environment", "config"):
        if section in commit_metadata:
            data[section] = commit_metadata[section]
    return data
