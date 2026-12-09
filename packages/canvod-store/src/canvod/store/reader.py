"""Stub of the second ingestion path, removed in v2.0.0."""

from typing import Any

from canvod.utils.tools import removed


@removed(
    "`IcechunkDataReader` was deprecated in v1.0.0 and removed in v2.0.0. Use "
    "`canvodpy run` or `canvodpy.Site(<site>).pipeline().process_date(<date>)` "
    "instead."
)
class IcechunkDataReader:
    """Removed in v2.0.0. Use `canvodpy run` or
    `canvodpy.Site(<site>).pipeline().process_date(<date>)` instead.
    """


@removed(
    "`canvod.store.reader.preprocess_rnx()` was part of `IcechunkDataReader`, "
    "which was deprecated in v1.0.0, and was removed with it in v2.0.0. Use "
    "`canvodpy run` or `canvodpy.Site(<site>).pipeline().process_date(<date>)` "
    "instead."
)
def preprocess_rnx(*args: Any, **kwargs: Any) -> Any:
    """Removed in v2.0.0 with `IcechunkDataReader`."""
