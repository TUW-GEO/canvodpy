"""The group summaries of a store, kept up to date commit by commit.

ADR 0021 (#418, #422), amended by ADR 0026: the group summary a commit
writes into each data group it changed is updated from the log-book rows
that commit adds, not rebuilt from the whole log book. A
:class:`SummaryState` holds, for each day-block group of one branch of
one store, what the group summary needs of its log book: each stored
file's epoch count and first and last epoch, the header positions, the
block index and each day's span. At a commit it reads only the rows past
those it knows, so a commit's summary costs the same on day 365 as on
day 1. Rows another run added to the same group (a commit rebased onto
that run's commits) are read the same way: the log book only grows at its
end. Groups the commit does not change are not read at all. The rows come
from :class:`~canvod.store_metadata.log_book.LogBooks`, one per store and
branch: the log books at the snapshot the commit builds on (kept), then
the commit's own rows (read, not kept). The state follows only committed
rows: a commit's own rows go onto a copy of it. So a commit that fails
(another run committed to the same group first) leaves the state as it
was, and after the unit is planned again on the new tip, its commit reads
only the rows the other run added (ADR 0026).

A group's state is rebuilt from its whole log book at the first commit
in a process that changes it, and when its log book no longer starts with
the rows the state knows: its columns changed, it shrank, or its last
known row differs (a table written again). The whole state is dropped
when reading it fails, so the next commit starts from the store.

A group written by appending (before day blocks), or with a log book
without row numbers (``index``) or with a stored row without a first or
last epoch, is summarized in full (:func:`~.figures.summarize_group`).
"""

from __future__ import annotations

import threading
from collections import Counter, defaultdict
from collections.abc import Collection, Hashable, Mapping
from pathlib import Path
from typing import Any

import icechunk
import numpy as np
import polars as pl
import zarr

from .figures import DAY_BLOCKS, group_summary, summarize_group
from .layout import DAY_BLOCK_INDEX_ATTR, is_day_block_group
from .location import StoreLocation, store_location
from .log_book import LogBooks
from .summary import _array, _header_positions, _key_array

_NS_PER_DAY = 86_400 * 10**9
_NAT = np.iinfo(np.int64).min

# A stored file: epochs with data, first and last epoch (ns since 1970).
_Entry = tuple[int, int, int]
# A day's cadence (s) and first and last epoch with data (ns).
_Span = tuple[float, int, int]


class _FullRebuildError(Exception):
    """The store holds something the state does not follow: summarize in full."""


class _Rows:
    """New log-book rows, read like a whole log book (``_LogBook``)."""

    def __init__(self, frame: pl.DataFrame) -> None:
        self._frame = frame
        self.columns = set(frame.columns)
        self._values: dict[str, np.ndarray] = {}

    def __contains__(self, column: str) -> bool:
        return column in self.columns

    def __getitem__(self, column: str) -> np.ndarray:
        if column not in self._values:
            self._values[column] = self.read(column)
        return self._values[column]

    def read(self, column: str) -> np.ndarray:
        values = self._frame[column]
        if values.dtype == pl.Utf8:
            return np.asarray(values.to_list(), dtype=object)
        return values.to_numpy()


class _Group:
    """What the summary needs of one day-block group's log book."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.columns: frozenset[str] = frozenset()
        self.rows = 0
        self.last_row = pl.DataFrame()
        self.files: dict[str, _Entry] = {}
        self.positions: dict[str, tuple[float, float, float]] = {}
        self.index: dict[int, tuple[int, int]] = {}
        self.day_keys: dict[int, set[str]] = defaultdict(set)
        self.days: dict[int, _Span] = {}
        # Per day a file starts on: its files and their epochs.
        self.day_counts: Counter[int] = Counter()
        self.day_starts: Counter[int] = Counter()

    def copy(self) -> _Group:
        """A copy to take a commit's own rows, which may never be committed."""
        other = _Group(self.path)
        other.columns = self.columns
        other.rows = self.rows
        other.last_row = self.last_row
        other.files = dict(self.files)
        other.positions = dict(self.positions)
        other.index = dict(self.index)
        other.day_keys = defaultdict(set, {d: set(k) for d, k in self.day_keys.items()})
        other.days = dict(self.days)
        other.day_counts = Counter(self.day_counts)
        other.day_starts = Counter(self.day_starts)
        return other

    @property
    def file_count(self) -> int | None:
        """Distinct stored files, as ``_stored_file_count`` counts them."""
        if not {"rinex_hash", "action"} <= self.columns:
            return None
        return len(self.files)

    def refresh(
        self, group: zarr.Group, frame: pl.DataFrame | None
    ) -> tuple[bool, set[str], set[int], dict[str, tuple[float, float, float]]]:
        """Take the rows of ``frame`` (the group's log book) past those known.

        Returns whether the group was read again from its first row, and
        the keys, days and header positions the new rows changed.
        """
        if frame is None:
            _key_array(None, group.path)  # raises: no log book
        assert frame is not None
        if "index" not in frame.columns:
            raise _FullRebuildError
        columns = frozenset(frame.columns)
        known = (
            columns == self.columns
            and frame.height >= self.rows
            and (
                self.rows == 0
                # By name: reads may give the columns in another order.
                or frame.slice(self.rows - 1, 1)
                .select(self.last_row.columns)
                .equals(self.last_row)
            )
        )
        again = not known and self.rows > 0
        if not known:
            self.__init__(self.path)  # type: ignore[misc]
            self.columns = columns
        self._read_index(group)
        if frame.height == self.rows:
            return again, set(), set(), {}
        book = _Rows(frame.slice(self.rows))
        keys, days = self._apply(book)
        positions = (
            _header_positions(book)
            if {"rinex_hash", "action", "attrs"} <= columns
            else {}
        )
        self.positions.update(positions)
        self.rows = frame.height
        self.last_row = frame.slice(frame.height - 1, 1)
        return again, keys, days, positions

    def _read_index(self, group: zarr.Group) -> None:
        """Add the days new to the block index (a day's entry never changes)."""
        index = group.attrs.get(DAY_BLOCK_INDEX_ATTR)
        if not isinstance(index, Mapping):
            msg = (
                f"Day-block group {group.path} has no block index; its cadences "
                "cannot be summarized"
            )
            raise ValueError(msg)
        if len(index) == len(self.index):
            return
        for day, entry in index.items():
            number = int(np.datetime64(str(day), "D").astype(np.int64))
            if number not in self.index:
                assert isinstance(entry, Mapping)
                cadence_ns, slots = entry["cadence_ns"], entry["slots"]
                assert isinstance(cadence_ns, int) and isinstance(slots, int)
                self.index[number] = (cadence_ns, slots)

    def _apply(self, book: _Rows) -> tuple[set[str], set[int]]:
        """Take the stored rows of ``book``; return the keys and days changed."""
        keys = _key_array(book, self.path)
        if not {"end", "epochs"} <= book.columns:
            msg = (
                f"Day-block group {self.path} has no log book with the columns "
                "end, epochs; its epoch count cannot be summarized"
            )
            raise ValueError(msg)
        stored = np.flatnonzero(keys != None)  # noqa: E711 (element-wise)
        counts = np.asarray(book["epochs"])[stored].astype(np.int64)
        starts = np.asarray(book["start"])[stored].astype("M8[ns]").view(np.int64)
        ends = np.asarray(book["end"])[stored].astype("M8[ns]").view(np.int64)
        negative = np.flatnonzero(counts < 0)
        if negative.size:
            msg = (
                f"Log book of day-block group {self.path} has a stored row "
                f"without an epoch count ({keys[stored][negative[0]]})"
            )
            raise ValueError(msg)
        if (starts == _NAT).any() or (ends == _NAT).any():
            raise _FullRebuildError
        changed_keys: set[str] = set()
        changed_days: set[int] = set()
        for key, count, start, end in zip(
            keys[stored].tolist(), counts.tolist(), starts.tolist(), ends.tolist(),
            strict=True,
        ):  # fmt: skip
            old = self.files.get(key)
            new = (count, start, end)
            if old == new:
                continue
            for entry, sign in ((old, -1), (new, 1)):
                if entry is None:
                    continue
                start_day = entry[1] // _NS_PER_DAY
                self.day_counts[start_day] += sign * entry[0]
                self.day_starts[start_day] += sign
                if not self.day_starts[start_day]:
                    del self.day_starts[start_day], self.day_counts[start_day]
            for entry, add in ((old, False), (new, True)):
                if entry is None or entry[0] == 0:
                    continue
                for day in _covered_days(entry):
                    if add:
                        self.day_keys[day].add(key)
                    else:
                        self.day_keys[day].discard(key)
                    changed_days.add(day)
            self.files[key] = new
            changed_keys.add(key)
        for day in changed_days:
            self._day_span(day)
        return changed_keys, changed_days

    def _day_span(self, day: int) -> None:
        """Recompute one day's span from the files covering it (``_block_days``)."""
        keys = self.day_keys.get(day)
        if not keys:
            self.day_keys.pop(day, None)
            self.days.pop(day, None)
            return
        if day not in self.index:
            raise KeyError(np.datetime64(day, "D"))
        cadence_ns, slots = self.index[day]
        day_ns = day * _NS_PER_DAY
        last_slot = day_ns + (slots - 1) * cadence_ns
        first = min(max(self.files[k][1], day_ns) for k in keys)
        last = max(min(self.files[k][2], last_slot) for k in keys)
        self.days[day] = (cadence_ns / 1e9, first, last)


def _covered_days(entry: _Entry) -> range:
    """The days (since 1970) from a file's first epoch to its last."""
    first = entry[1] // _NS_PER_DAY
    return range(first, max(entry[2] // _NS_PER_DAY + 1, first))


class SummaryState:
    """The group summaries' view of one branch of one store, kept across commits."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._log_books = LogBooks()
        self._groups: dict[str, _Group] = {}

    def reset(self) -> None:
        self._log_books = LogBooks()
        self._groups = {}

    def group_summaries(
        self,
        session: icechunk.Session,
        repo: icechunk.Repository,
        names: Collection[str],
    ) -> dict[str, dict[str, Any] | None]:
        """The group summary of each data group ``names`` for ``session``.

        ``session`` is the session about to be committed, rebased onto the
        branch tip; ``repo`` its repository. Equal to
        :func:`~.figures.summarize_group` of each group; reads only the
        log-book rows added since the last call (see the module docstring).
        """
        root = zarr.open_group(session.store, mode="r")
        with self._lock:
            try:
                return {
                    name: self._summary(root[name], name, session, repo)
                    for name in names
                }
            except BaseException:
                self.reset()
                raise

    def _summary(
        self,
        group: Any,
        name: str,
        session: icechunk.Session,
        repo: icechunk.Repository,
    ) -> dict[str, Any] | None:
        assert isinstance(group, zarr.Group)
        if not is_day_block_group(group.attrs):
            self._groups.pop(name, None)
            return summarize_group(group)
        # The state follows the snapshot this commit builds on, which is
        # committed; the commit's own rows go onto a copy, so a commit that
        # fails leaves the state as it was (ADR 0026). The log books keep
        # only committed rows too (LogBooks).
        base = repo.readonly_session(snapshot_id=session.snapshot_id)
        try:
            committed = self._log_books.rows(base, name)
            state = self._groups.setdefault(name, _Group(group.path))
            if committed is not None:
                base_group = zarr.open_group(base.store, mode="r", path=name)
                # A group the commit moves to day blocks, or gives its
                # block index (a migration), has no committed state yet.
                if (
                    is_day_block_group(base_group.attrs)
                    and DAY_BLOCK_INDEX_ATTR in base_group.attrs
                ):
                    state.refresh(base_group, committed)
            frame = self._log_books.rows(session, name)
            if frame is not committed:
                state = state.copy()
                state.refresh(group, frame)
        except _FullRebuildError:
            self._groups.pop(name, None)
            return summarize_group(group)
        files = state.files.values()
        return group_summary(
            DAY_BLOCKS,
            counts=state.day_counts,
            spans=state.days,
            times=(
                (min(f[1] for f in files), max(f[2] for f in files)) if files else None
            ),
            facts=_group_facts(group),
            file_count=state.file_count,
            positions=list(state.positions.values()),
        )


def _group_facts(group: zarr.Group) -> dict[str, Any]:
    """Sids, systems and variables of a group: small, read at every commit."""
    variables = sorted(name for name, arr in group.arrays() if len(arr.shape) >= 2)
    sids = np.asarray(_array(group, "sid")[...]) if "sid" in group else np.array([])
    systems = (
        {str(s) for s in np.asarray(_array(group, "system")[...])}
        if "system" in group
        else set()
    )
    return {"sids": {str(s) for s in sids}, "variables": variables, "systems": systems}


_states: dict[tuple[Hashable, str], SummaryState] = {}
_states_guard = threading.Lock()


def _key(store_path: StoreLocation | Path | str) -> Hashable:
    """One key per store, however its path is written."""
    location = store_location(store_path)
    local = location.local_path
    return local.resolve() if local is not None else location


def summary_state(store_path: StoreLocation | Path | str, branch: str) -> SummaryState:
    """The summary state of ``branch`` of the store in this process."""
    with _states_guard:
        return _states.setdefault((_key(store_path), branch), SummaryState())


__all__ = ["SummaryState", "summary_state"]
