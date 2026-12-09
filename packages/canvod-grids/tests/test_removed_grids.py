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
        "canvod.grids.analysis.analysis_storage",
        "AnalysisStorage",
        None,
        "v1.0.0",
        "canvod.store.AnalysisStorage",
    ),
    (
        "canvod.grids.operations",
        "add_cell_ids_to_ds_fast",
        "data_var",
        "v1.0.0",
        "add_cell_ids_to_ds_fast(ds",
    ),
    (
        "canvod.grids.operations",
        "add_cell_ids_to_vod_fast",
        None,
        "v1.0.0",
        "add_cell_ids_to_ds_fast()",
    ),
    (
        "canvod.grids.operations",
        "add_cell_ids_to_vod",
        None,
        "v1.0.0",
        "add_cell_ids_to_ds_fast()",
    ),
    (
        "canvod.grids.operations",
        "store_grid",
        None,
        "v1.0.0",
        "canvod.store.store_grid()",
    ),
    (
        "canvod.grids.operations",
        "store_dataset_with_cell_ids",
        None,
        "v1.0.0",
        "canvod.ops.assign_grid_cells_in_store()",
    ),
    (
        "canvod.grids.operations",
        "load_grid",
        None,
        "v1.0.0",
        "canvod.store.load_grid()",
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
