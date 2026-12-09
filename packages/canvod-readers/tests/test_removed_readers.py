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
        "canvod.readers.gnss_specs.models",
        "VodDataValidator",
        None,
        "v1.0.0",
        "`canvod.readers.validate_vod_dataset`",
    ),
    (
        "canvod.readers.gnss_specs.utils",
        "file_hash",
        None,
        "v1.0.0",
        "`canvod.utils.tools.file_hash`",
    ),
    (
        "canvod.readers.gnss_specs.utils",
        "isfloat",
        None,
        "v1.0.0",
        "`canvod.utils.tools.isfloat`",
    ),
    (
        "canvod.readers.matching.dir_matcher",
        "DataDirMatcher",
        None,
        "v1.0.0",
        "canvodpy.Site(<site>).pipeline()",
    ),
    (
        "canvod.readers.matching.dir_matcher",
        "PairDataDirMatcher",
        None,
        "v1.0.0",
        "canvodpy.Site(<site>).pipeline()",
    ),
    (
        "canvod.readers.rinex.v2_11",
        "_register_factory",
        None,
        "v1.0.0",
        "It never registered anything. Rnxv2Obs is",
    ),
    (
        "canvod.readers.rinex.v3_04",
        "Rnxv3Obs.parse_observation_slice",
        None,
        "v1.0.0",
        "Rnxv3Obs.iter_epochs()",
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
