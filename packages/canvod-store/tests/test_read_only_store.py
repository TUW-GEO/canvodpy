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


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(
            lambda store, tip: store.create_branch("explore", tip), id="create_branch"
        ),
        pytest.param(
            lambda store, tip: store.delete_branch("explore"), id="delete_branch"
        ),
        pytest.param(
            lambda store, tip: store.create_release_tag("v1", tip),
            id="create_release_tag",
        ),
        pytest.param(lambda store, tip: store.delete_tag("v0"), id="delete_tag"),
    ],
)
def test_a_branch_or_tag_change_to_a_read_only_store_names_the_reason_and_the_command(
    tmp_path, change
):
    store = new_gnss_store(tmp_path / "gnss")
    write_appended(store, GROUP, make_synthetic_dataset(slot=0))
    tip = store.repo.lookup_branch("main")
    store.create_branch("explore", tip)
    store.create_release_tag("v0", tip)
    set_read_only(store.store_path, "published")

    with pytest.raises(StoreReadOnlyError) as refused:
        change(store, tip)

    assert "published" in str(refused.value)
    assert "canvodpy store read-only --path" in str(refused.value)
    assert sorted(store.repo.list_branches()) == ["explore", "main"]
    assert sorted(store.list_tags()) == ["v0"]
