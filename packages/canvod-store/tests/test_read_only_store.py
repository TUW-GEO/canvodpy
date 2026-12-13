"""Data writes to a read-only store are refused (#701).

Seam: ``write_appended`` through ``MyIcechunkStore``'s writable session,
the session every data write of the store opens.
"""

from __future__ import annotations

import pytest
from _helpers import make_synthetic_dataset, new_gnss_store

from canvod.store.testing import write_appended
from canvod.store_metadata import StoreReadOnlyError, clear_read_only, set_read_only

GROUP = "canopy_01"


def test_a_data_write_to_a_read_only_store_names_the_reason_and_the_command(
    tmp_path,
):
    store = new_gnss_store(tmp_path / "gnss")
    write_appended(store, GROUP, make_synthetic_dataset(slot=0))
    set_read_only(store.store_path, "published")

    with pytest.raises(StoreReadOnlyError) as refused:
        write_appended(store, GROUP, make_synthetic_dataset(slot=1))

    assert "published" in str(refused.value)
    assert "canvodpy store read-only --path" in str(refused.value)
    assert (
        store.read_group(GROUP).sizes["epoch"]
        == (make_synthetic_dataset(slot=0).sizes["epoch"])
    )


def test_after_clearing_the_status_data_is_written_again(tmp_path):
    store = new_gnss_store(tmp_path / "gnss")
    write_appended(store, GROUP, make_synthetic_dataset(slot=0))
    set_read_only(store.store_path, "published")
    clear_read_only(store.store_path, "a correction is due")

    write_appended(store, GROUP, make_synthetic_dataset(slot=1))

    assert (
        store.read_group(GROUP).sizes["epoch"]
        == 2 * (make_synthetic_dataset(slot=0).sizes["epoch"])
    )
