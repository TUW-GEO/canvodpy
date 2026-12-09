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
        "canvod.store.manager",
        "GnssResearchSite.ingest_receiver_data",
        None,
        "v1.0.0",
        "Runs write files into day blocks (ADR 0016)",
    ),
    (
        "canvod.store.manager",
        "GnssResearchSite.store_vod_analysis",
        None,
        "v1.0.0",
        "canvodpy.Site(<site>).vod.compute_days(<days>)",
    ),
    (
        "canvod.store.manager",
        "GnssResearchSite.store_vod_analyses_batch",
        None,
        "v1.0.0",
        "canvodpy.Site(<site>).vod.compute_days(<days>)",
    ),
    (
        "canvod.store.manager",
        "GnssResearchSite.calculate_vod",
        None,
        "v1.0.0",
        "canvodpy.Site(<site>).vod.compute_bulk(<analysis>",
    ),
    (
        "canvod.store.manager",
        "GnssResearchSite.store_vod",
        None,
        "v1.0.0",
        "canvodpy.Site(<site>).vod.compute_days(<days>)",
    ),
    ("canvod.store.reader", "IcechunkDataReader", None, "v1.0.0", "`canvodpy"),
    (
        "canvod.store.store",
        "MyIcechunkStore.read_group_deduplicated",
        None,
        "v1.0.0",
        "`read_group()`",
    ),
    (
        "canvod.store.store",
        "MyIcechunkStore.write_initial_group",
        None,
        "v1.0.0",
        "Runs write files into day blocks (ADR 0016)",
    ),
    (
        "canvod.store.store",
        "MyIcechunkStore.overwrite_file_in_group",
        None,
        "v1.0.0",
        "Runs write files into day blocks (ADR 0016)",
    ),
    (
        "canvod.store.store",
        "MyIcechunkStore.append_to_group",
        None,
        "v1.0.0",
        "Runs write files into day blocks (ADR 0016)",
    ),
    (
        "canvod.store.store",
        "MyIcechunkStore.write_or_append_group",
        None,
        "v1.0.0",
        "Runs write files into day blocks (ADR 0016)",
    ),
    (
        "canvod.store.store",
        "MyIcechunkStore.write_or_append_vod_group",
        None,
        "v1.0.0",
        "`write_or_append_vod_groups_batch()`",
    ),
    ("canvod.store.store", "create_gnss_store", None, "v1.0.0", "open_gnss_store()"),
    ("canvod.store.store", "create_vod_store", None, "v1.0.0", "open_vod_store()"),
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


def test_the_reader_helper_names_its_replacement() -> None:
    from canvod.store.reader import preprocess_rnx

    with pytest.raises(RemovedError, match=r"deprecated in v1\.0\.0.*canvodpy run"):
        preprocess_rnx("file.25o")
