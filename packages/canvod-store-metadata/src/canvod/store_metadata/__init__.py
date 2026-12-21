"""canvod-store-metadata: store-level provenance for Icechunk stores.

This package manages *store metadata*: identity, creator, environment,
software provenance, and standards compliance (DataCite/ACDD/STAC).

Not to be confused with the *file registry* in ``canvod.store``
(``{group}/metadata/table``), which tracks individual ingested files.
"""

from .amend import amend_metadata
from .catalog import build_catalog, create_release, store_item, write_catalog
from .collectors import (
    collect_config_snapshot,
    collect_metadata,
    missing_store_settings,
    missing_store_settings_message,
)
from .content import (
    ContentSettingsError,
    MissingContentSettingsError,
    check_content_settings,
    check_gnss_hash,
)
from .inventory import (
    scan_stores,
    scan_stores_as_stac,
    to_stac_collection,
    to_stac_collection_json,
    write_stac_catalog,
    write_stac_collection,
)
from .io import (
    COMMIT_LOCK_NAME,
    amendments_since,
    apply_updates,
    check_receivers,
    check_recipes,
    check_vod_analyses,
    commit_lock,
    commit_with_rebase,
    ensure_metadata,
    ensure_store_metadata,
    metadata_exists,
    read_metadata,
    read_repository_metadata,
    rewrite_manifests,
    store_command,
    update_metadata,
    write_metadata,
)
from .location import (
    MIGRATE_COMMAND,
    SITE_MIGRATE_COMMAND,
    LocalStoreLocation,
    S3StoreLocation,
    StorageUnreachableError,
    StoreLocation,
    get_workload,
    open_repository,
    read_store_uuid,
    repository_config,
    set_workload,
    store_exists,
    store_location,
)
from .migration import migrate_metadata
from .schema import MetadataRuleWarning, StoreMetadata
from .settings_file import PLACEHOLDER, settings_from_store
from .show import extract_env, format_metadata, show_metadata
from .snapshot import RESERVED_GROUP
from .status import (
    MAX_SESSION_AGE,
    READ_ONLY_COMMAND,
    SessionTooOldError,
    StoreReadOnlyError,
    StoreStatus,
    clear_read_only,
    refuse_read_only,
    set_read_only,
    store_status,
)
from .summary import summarize_store
from .validate import validate_all, validate_datacite, validate_fair

__all__ = [
    "COMMIT_LOCK_NAME",
    "MAX_SESSION_AGE",
    "MIGRATE_COMMAND",
    "PLACEHOLDER",
    "READ_ONLY_COMMAND",
    "RESERVED_GROUP",
    "SITE_MIGRATE_COMMAND",
    "ContentSettingsError",
    "LocalStoreLocation",
    "MetadataRuleWarning",
    "MissingContentSettingsError",
    "S3StoreLocation",
    "SessionTooOldError",
    "StorageUnreachableError",
    "StoreLocation",
    "StoreMetadata",
    "StoreReadOnlyError",
    "StoreStatus",
    "amend_metadata",
    "amendments_since",
    "apply_updates",
    "build_catalog",
    "check_content_settings",
    "check_gnss_hash",
    "check_receivers",
    "check_recipes",
    "check_vod_analyses",
    "clear_read_only",
    "collect_config_snapshot",
    "collect_metadata",
    "commit_lock",
    "commit_with_rebase",
    "create_release",
    "ensure_metadata",
    "ensure_store_metadata",
    "extract_env",
    "format_metadata",
    "get_workload",
    "metadata_exists",
    "migrate_metadata",
    "missing_store_settings",
    "missing_store_settings_message",
    "open_repository",
    "read_metadata",
    "read_repository_metadata",
    "read_store_uuid",
    "refuse_read_only",
    "repository_config",
    "rewrite_manifests",
    "scan_stores",
    "scan_stores_as_stac",
    "set_read_only",
    "set_workload",
    "settings_from_store",
    "show_metadata",
    "store_command",
    "store_exists",
    "store_item",
    "store_location",
    "store_status",
    "summarize_store",
    "to_stac_collection",
    "to_stac_collection_json",
    "update_metadata",
    "validate_all",
    "validate_datacite",
    "validate_fair",
    "write_catalog",
    "write_metadata",
    "write_stac_catalog",
    "write_stac_collection",
]
