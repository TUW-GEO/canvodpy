---
title: Versioning with Icechunk
description: The Icechunk format of the stores, the Icechunk settings, and reading earlier states of a store.
---

# Versioning with Icechunk

The GNSS store and the VOD store are [Icechunk](https://icechunk.io/)
repositories. Icechunk stores Zarr v3 arrays and records every write as a
commit, with a snapshot ID. A store keeps its earlier snapshots until they
are expired, so you can read the state of a store at an earlier commit.

This page describes the store format and the Icechunk settings, and how to
read history and earlier states. For the chunks of the stores, see
[Chunks](chunks.md).

## What's on disk

canVODpy creates stores in Icechunk format version 2 and requires
`icechunk>=2.4.2,<3`: Icechunk 3 writes a new store format that
Icechunk 2 can't read. A store is a directory:

```text
gnss/
├── repo           # branches, tags, and the list of snapshots
├── snapshots/     # one file per snapshot
├── transactions/  # the changes of each commit
├── manifests/     # where each chunk is stored
├── chunks/        # chunk data, once data larger than the inline threshold is written
└── overwritten/   # earlier versions of the repo file
```

Don't change these files by hand; use the store's methods or
`canvodpy store`.

canVODpy opens stores on a local or network file system, and on S3
([Stores on S3](../../guides/s3.md)). Which of them several runs may
write at the same time is in
[How a run writes](overview.md#how-a-run-writes).

## Chunks

A Zarr array is stored in chunks: the unit that is read, compressed, and
written. How the two stores are chunked, how to choose the chunk sizes,
and how reads load chunks is described in [Chunks](chunks.md).

## Settings

The Icechunk settings are under `processing.icechunk` in
`canvod-settings.yaml`:

```yaml
processing:
  icechunk:
    compression_level: 3
    chunk_strategies:
      gnss_store:
        epoch: 180
        sid: -1
      vod_store:
        epoch: 180
        sid: -1
    manifest_splitting_enabled: true
    manifest_splitting_epoch_range: 17280
```

Every setting is optional. A setting of `null` leaves the value to
Icechunk or Zarr; the table names their defaults for Icechunk 2.3 and Zarr
3.4. The [Settings reference](../../guides/settings.md#processing-icechunk)
lists the same settings with their types and limits.

| Setting | Default | Description |
|---|---|---|
| `compression_algorithm` | `zstd` | Compression of Icechunk's own metadata files (snapshots, manifests), not of the data chunks. The only algorithm Icechunk 2 offers. |
| `compression_level` | `3` | Zstandard level, 0 to 22, of the same metadata files. |
| `inline_chunk_threshold_bytes` | `512` | Chunks up to this size are stored in the manifest instead of in `chunks/`. |
| `get_partial_values_concurrency` | `1` | Concurrent requests when reading part of a chunk. |
| `max_concurrent_requests` | `null` | Limit on concurrent storage requests. |
| `chunk_strategies` | see [Chunks](chunks.md) | Chunk shape per store. |
| `manifest_splitting_enabled` | `true` | Splits manifests along `epoch` every `manifest_splitting_epoch_range` epoch chunks. |
| `manifest_splitting_epoch_range` | `17280` | Epoch chunks per manifest. The value counts chunks, not epochs: with the default chunks, a GNSS store manifest covers $17280 \times 180$ epochs (180 days at 5 s). |
| `manifest_preload_enabled` | `false` | Reads the manifests of matching arrays when a store is opened. |
| `manifest_preload_max_refs` | `10000` | Limit on the chunk references read in advance. |
| `manifest_preload_max_arrays_to_scan` | `500` | Limit on the arrays checked for reading in advance. |
| `manifest_preload_pattern` | `^(epoch\|sid)$` | Regular expression for the names of the arrays to read in advance. |
| `cache_num_chunk_refs` | `null` | Number of chunk references Icechunk keeps in memory; Icechunk's default is 15,000,000. |
| `cache_num_bytes_chunks` | `null` | Bytes of chunk data Icechunk keeps in memory; Icechunk's default is 0. |
| `num_updates_per_repo_info_file` | `null` | Number of updates that share one `repo` file before Icechunk starts a new one. |
| `repo_update_max_tries` | `null` | Attempts to update the `repo` file; Icechunk's default is 100. |
| `repo_update_initial_backoff_ms` | `null` | First wait between attempts; Icechunk's default is 50 ms. |
| `repo_update_max_backoff_ms` | `null` | Longest wait between attempts; Icechunk's default is 30,000 ms. |

## History

```python
from canvodpy import Site

store = Site("ExampleSite").gnss_store

# Commits on main, newest first
for entry in store.get_history(limit=20):
    print(entry["snapshot_id"][:8], entry["written_at"], entry["commit_msg"])
store.print_history(limit=20)

# Commit graph: SVG in a notebook, colored text in a terminal
store.plot_commit_graph()

# Operations on the store: commits, branch operations, expiry, garbage collection
store.print_ops_log(limit=30)

# One snapshot, or the difference between two
store.get_snapshot_info(snapshot_id)
store.compare_snapshots(snapshot_id_1, snapshot_id_2)
```

## Read an earlier state

To read a store as it was at an earlier commit, create a branch at that
snapshot and read from the branch:

```python
store.create_branch("before_reprocessing", snapshot_id)
ds = store.read_group("canopy_01", branch="before_reprocessing")
```

The snapshot can be on any branch or tag. Its full ID or a prefix of it,
such as the 8 characters `store.plot_commit_graph()` shows, is accepted.

A snapshot stays readable until it's expired. `canvodpy store maintain`
expires old snapshots and collects garbage; without `--execute`, it only
reports what it would delete.
It keeps the latest commit of every claim branch (`claims/<group>`) and
never deletes one; see
[ADR 0029](../../adr/0029-distributed-runs-claim-groups-in-the-store.md).

## File hash

The `File Hash` attribute of a file's dataset, and the hash in the log book
(`rinex_hash`), come from the reader's `file_hash`: the first 16 characters
of the SHA-256 hex digest of the file. For every file of a group, the log
book holds its hash, canonical name, and path. The group itself holds
none of them (since v2.0.0; before, it held those of its first file).
