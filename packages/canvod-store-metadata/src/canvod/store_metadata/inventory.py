"""Store catalog builder: scan directories for Icechunk stores."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import polars as pl

from canvod.utils.tools import removed

from .io import (
    SITE_MIGRATE_COMMAND,
    _written_before_metadata,
    read_metadata,
)
from .location import StoreLocation, open_repository, store_exists
from .schema import StoreMetadata


def _store_candidates(root_dir: Path, recursive: bool = True) -> list[Path]:
    """The folders under root_dir that may hold an Icechunk store.

    A folder with a ``snapshots`` folder is a candidate; Icechunk decides
    whether it holds a repository (:func:`store_exists`).
    """
    if not root_dir.is_dir():
        return []
    # snapshots/ is always non-empty and reliably findable; refs/ may be empty
    # in v2 so we glob on snapshots/ only.
    pattern = "**/snapshots" if recursive else "*/snapshots"
    return sorted({marker.parent for marker in root_dir.glob(pattern)})


def _find_icechunk_stores(root_dir: Path, recursive: bool = True) -> list[Path]:
    """Find the Icechunk stores under root_dir."""
    return [
        candidate
        for candidate in _store_candidates(root_dir, recursive)
        if store_exists(candidate)
    ]


def _metadata_to_row(
    store_path: StoreLocation | Path | str, meta: StoreMetadata
) -> dict[str, Any]:
    """Convert metadata to a flat dict for a DataFrame row."""
    return {
        "id": meta.identity.id,
        "title": meta.identity.title,
        "store_type": meta.identity.store_type,
        "source_format": meta.identity.source_format,
        "site": meta.spatial.site.name,
        "creator": meta.creator.name,
        "institution": meta.creator.institution,
        "license": meta.publisher.license,
        "created": meta.temporal.created,
        "updated": meta.temporal.updated,
        "time_start": meta.temporal.collected_start,
        "time_end": meta.temporal.collected_end,
        "lat": meta.spatial.geospatial_lat,
        "lon": meta.spatial.geospatial_lon,
        "total_epochs": meta.summaries.total_epochs,
        "total_sids": meta.summaries.total_sids,
        "file_count": meta.summaries.file_count,
        "store_size_mb": meta.summaries.store_size_mb,
        "path": str(store_path),
        "needs_migration": False,
        "migrate_command": None,
    }


def _empty_row(store_path: StoreLocation | Path | str) -> dict[str, Any]:
    """Row for a store without metadata."""
    return {
        "id": None,
        "title": None,
        "store_type": None,
        "source_format": None,
        "site": None,
        "creator": None,
        "institution": None,
        "license": None,
        "created": None,
        "updated": None,
        "time_start": None,
        "time_end": None,
        "lat": None,
        "lon": None,
        "total_epochs": None,
        "total_sids": None,
        "file_count": None,
        "store_size_mb": None,
        "path": str(store_path),
        "needs_migration": False,
        "migrate_command": None,
    }


_SCHEMA = {
    "id": pl.Utf8,
    "title": pl.Utf8,
    "store_type": pl.Utf8,
    "source_format": pl.Utf8,
    "site": pl.Utf8,
    "creator": pl.Utf8,
    "institution": pl.Utf8,
    "license": pl.Utf8,
    "created": pl.Utf8,
    "updated": pl.Utf8,
    "time_start": pl.Utf8,
    "time_end": pl.Utf8,
    "lat": pl.Float64,
    "lon": pl.Float64,
    "total_epochs": pl.Int64,
    "total_sids": pl.Int64,
    "file_count": pl.Int64,
    "store_size_mb": pl.Float64,
    "path": pl.Utf8,
    "needs_migration": pl.Boolean,
    "migrate_command": pl.Utf8,
}


def _store_state(store_path: StoreLocation | Path | str) -> str:
    """``"current"``, ``"needs_migration"`` or ``"empty"`` (no metadata, no data)."""
    repo = open_repository(store_path)
    if repo.get_metadata():
        return "current"
    return "needs_migration" if _written_before_metadata(repo) else "empty"


def _row(store_path: StoreLocation | Path | str) -> dict[str, Any]:
    """A store's catalog row; one needing migration says so, with the command."""
    state = _store_state(store_path)
    if state == "empty":
        return _empty_row(store_path)
    if state == "current":
        return _metadata_to_row(store_path, read_metadata(store_path))
    try:
        meta = read_metadata(store_path)
    except KeyError:  # data, but not even old-form metadata
        row, command = _empty_row(store_path), f"{SITE_MIGRATE_COMMAND} SITE"
    else:
        row = _metadata_to_row(store_path, meta)
        command = f"{SITE_MIGRATE_COMMAND} {meta.spatial.site.name}"
    return {**row, "needs_migration": True, "migrate_command": command}


def scan_stores(root_dir: Path, recursive: bool = True) -> pl.DataFrame:
    """List the Icechunk stores under a directory, one row per store.

    A store written before stores kept repository metadata is listed with
    ``needs_migration`` and the command that migrates it.

    Returns
    -------
    pl.DataFrame
        One row per store with metadata columns.
    """
    store_paths = _find_icechunk_stores(root_dir, recursive)
    rows = [_row(sp) for sp in store_paths]

    if not rows:
        return pl.DataFrame(schema=_SCHEMA)

    return pl.DataFrame(rows)


@removed(
    "`scan_stores_as_stac` was deprecated in v1.0.0 and removed in v2.0.0. Use "
    "`canvod.store_metadata.build_catalog` instead: it builds the STAC catalog of "
    "every store under the data root."
)
def scan_stores_as_stac(*args: Any, **kwargs: Any) -> Any:
    """Removed in v2.0.0. Use `canvod.store_metadata.build_catalog` instead: it
    builds the STAC catalog of every store under the data root.
    """


@removed(
    "`to_stac_collection` was deprecated in v1.0.0 and removed in v2.0.0. Use "
    "`canvod.store_metadata.store_item(store_path)` instead: it gives the STAC item "
    "of one store."
)
def to_stac_collection(*args: Any, **kwargs: Any) -> Any:
    """Removed in v2.0.0. Use `canvod.store_metadata.store_item(store_path)`
    instead: it gives the STAC item of one store.
    """


@removed(
    "`to_stac_collection_json` was deprecated in v1.0.0 and removed in v2.0.0. Use "
    "`canvod.store_metadata.store_item(store_path)` instead: it gives the STAC item "
    "of one store; `json.dumps(item.to_dict())` is its JSON."
)
def to_stac_collection_json(*args: Any, **kwargs: Any) -> Any:
    """Removed in v2.0.0. Use `canvod.store_metadata.store_item(store_path)`
    instead: it gives the STAC item of one store; `json.dumps(item.to_dict())`
    is its JSON.
    """


@removed(
    "`write_stac_collection` was deprecated in v1.0.0 and removed in v2.0.0. Use "
    "`canvod.store_metadata.write_catalog` (or `canvodpy stac write`) instead: it "
    "writes each store's item into the catalog at the data root."
)
def write_stac_collection(*args: Any, **kwargs: Any) -> Any:
    """Removed in v2.0.0. Use `canvod.store_metadata.write_catalog` (or `canvodpy
    stac write`) instead: it writes each store's item into the catalog at the
    data root.
    """


@removed(
    "`write_stac_catalog` was deprecated in v1.0.0 and removed in v2.0.0. Use "
    "`canvod.store_metadata.write_catalog` (or `canvodpy stac write`) instead: it "
    "writes the catalog at the data root."
)
def write_stac_catalog(*args: Any, **kwargs: Any) -> Any:
    """Removed in v2.0.0. Use `canvod.store_metadata.write_catalog` (or `canvodpy
    stac write`) instead: it writes the catalog at the data root.
    """
