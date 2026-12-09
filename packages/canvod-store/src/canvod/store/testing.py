"""Build stores the way canvodpy 1.x wrote them, for tests.

See :func:`write_appended`, for example
``write_appended(store, "canopy_01", ds_a, ds_b)``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import xarray as xr

if TYPE_CHECKING:
    from canvod.store.store import MyIcechunkStore


def write_appended(
    store: MyIcechunkStore,
    group: str,
    *datasets: xr.Dataset,
    branch: str = "main",
    action: str = "write",
    commit_message: str | None = None,
) -> None:
    """Write ``datasets`` into ``group`` the way 1.x runs did: appended.

    canvodpy 1.x appended each file to the group's epoch axis; runs now
    write day blocks (ADR 0016) and 1.x stores are moved to day blocks by
    ``canvodpy store migrate``. Tests of reading, comparing or moving such
    a store build it with this, one commit per file with its log-book row.

    Parameters
    ----------
    store : MyIcechunkStore
        The store to write into.
    group : str
        The group, for example ``"canopy_01"``. The first dataset creates
        it if it does not exist; every later one is appended.
    *datasets : xr.Dataset
        The files' datasets, in the order they are written. Each needs a
        ``"File Hash"`` attribute, the hash of its log-book row.
    branch : str
        The branch to write on.
    action : str
        The action of the log-book rows, as 1.x wrote it (``"write"`` or
        ``"append"``).
    commit_message : str, optional
        Replaces the commit message of every file. By default it is
        ``"{action} {File Hash} to '{group}'"``.
    """
    import zarr

    from canvod.store_metadata.io import commit_with_rebase

    for ds in datasets:
        ds = store._normalize_encodings(ds)
        exists = store.group_exists(group, branch)
        with store.writable_session(branch) as session:
            if exists:
                store._to_icechunk(ds, session, group=group, append_dim="epoch")
            else:
                if ds.chunks and store.chunk_strategy:
                    ds = ds.chunk(
                        {d: n for d, n in store.chunk_strategy.items() if d in ds.dims}
                    )
                store._to_icechunk(
                    ds,
                    session,
                    group=group,
                    mode="w",
                    encoding=store.chunk_encoding_for(ds),
                )
            message = commit_message or (
                f"{action} {ds.attrs['File Hash']} to '{group}'"
            )
            store._append_metadata_row(
                zroot=zarr.open_group(session.store, mode="a"),
                group_name=group,
                rinex_hash=ds.attrs["File Hash"],
                start=ds.epoch.min().values,
                end=ds.epoch.max().values,
                snapshot_id="",
                action=action,
                commit_msg=message,
                dataset_attrs=ds.attrs,
            )
            commit_with_rebase(
                session, message, store_path=store.store_path, config=store.settings
            )
