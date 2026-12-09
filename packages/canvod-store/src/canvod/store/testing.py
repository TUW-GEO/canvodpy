"""Build stores the way canvodpy 1.x wrote them, for tests.

canvodpy 1.x appended each file to a group's epoch axis. Runs now write
day blocks (ADR 0016), and ``canvodpy store migrate`` moves 1.x stores
to day blocks. Tests of reading, comparing or moving such a store build
it with :func:`write_appended`:

    from canvod.store.testing import write_appended

    write_appended(store, "canopy_01", ds_a, ds_b)
"""

from __future__ import annotations

import xarray as xr


def write_appended(
    store,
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
    A dataset needs a ``"File Hash"`` attribute. ``commit_message``
    replaces the commit message of every file it writes.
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
