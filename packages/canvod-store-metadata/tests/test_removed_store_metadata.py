"""Names removed in v2.0.0 raise RemovedError naming their replacement (ADR 0027)."""

from __future__ import annotations

import importlib
from typing import Any

import pytest

from canvod.utils.tools import RemovedError

#: (module, name, removed argument or None, version that deprecated it,
#: part of the message that names the replacement)
REMOVED = [
    (
        "canvod.store_metadata.inventory",
        "scan_stores_as_stac",
        None,
        "v1.0.0",
        "`canvod.store_metadata.build_catalog`",
    ),
    (
        "canvod.store_metadata.inventory",
        "to_stac_collection",
        None,
        "v1.0.0",
        "`canvod.store_metadata.store_item(store_path)`",
    ),
    (
        "canvod.store_metadata.inventory",
        "to_stac_collection_json",
        None,
        "v1.0.0",
        "`canvod.store_metadata.store_item(store_path)`",
    ),
    (
        "canvod.store_metadata.inventory",
        "write_stac_collection",
        None,
        "v1.0.0",
        "`canvod.store_metadata.write_catalog`",
    ),
    (
        "canvod.store_metadata.inventory",
        "write_stac_catalog",
        None,
        "v1.0.0",
        "`canvod.store_metadata.write_catalog`",
    ),
    (
        "canvod.store_metadata.io",
        "apply_updates",
        None,
        "v1.0.0",
        "Change a store's description with",
    ),
    (
        "canvod.store_metadata.io",
        "update_metadata",
        None,
        "v1.0.0",
        "Every commit now writes the snapshot summary",
    ),
    (
        "canvod.store_metadata.schema",
        "StoreMetadata.from_root_attrs",
        None,
        "v1.0.0",
        "read_metadata()",
    ),
]


def _use(module: str, qualname: str, argument: str | None) -> Any:
    """Call, instantiate or read the removed name, or pass its argument."""
    owner: Any = importlib.import_module(module)
    *path, name = qualname.split(".")
    for part in path:
        owner = getattr(owner, part)
    raw = vars(owner)[name] if path else getattr(owner, name)
    kwargs = {argument: True} if argument else {}
    if isinstance(raw, property):
        return raw.fget(None)
    if isinstance(raw, classmethod):
        return raw.__func__(owner, **kwargs)
    if path:
        return raw(None, **kwargs)
    return raw(**kwargs)


@pytest.mark.parametrize(
    ("module", "qualname", "argument", "version", "replacement"),
    REMOVED,
    ids=[f"{q}({a})" if a else q for _, q, a, _, _ in REMOVED],
)
def test_a_removed_name_names_its_replacement(
    module: str, qualname: str, argument: str | None, version: str, replacement: str
) -> None:
    with pytest.raises(RemovedError) as info:
        _use(module, qualname, argument)
    message = str(info.value)
    assert f"deprecated in {version} and removed in v2.0.0" in message
    assert replacement in message


def test_the_stored_history_is_ignored_and_names_the_commit_log() -> None:
    from canvod.store_metadata.schema import Summaries

    summaries = Summaries.model_validate({"total_epochs": 1, "history": ["run"]})
    assert summaries.total_epochs == 1
    with pytest.raises(RemovedError, match=r"deprecated in v1\.0\.0 .*commit log"):
        _ = summaries.history


def test_receiver_names_without_types_name_the_mapping() -> None:
    from canvod.store_metadata.summary import _groups_by_receiver

    with pytest.raises(TypeError, match=r"deprecated in v1\.0\.0 .*mapping"):
        _groups_by_receiver(["canopy_01"], ["canopy_01"])
