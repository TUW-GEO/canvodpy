"""The store-wide figures, computed from what each group says it holds.

ADR 0026: each data group carries its own summary in its attributes
(:data:`GROUP_SUMMARY_ATTR`, made by :func:`summarize_group`), and the
store-wide figures (time coverage, totals, cadences, receivers) are
combined from them when read (:func:`store_updates`), so a commit of data
need not touch the root group. Until the commit writes the group summaries
(#737), every snapshot keeps its summary in the root group and these
functions are not used when reading a store.

The figures are those a full recompute from the data gives
(:func:`~canvod.store_metadata.summary.summarize_root`), except for the
epoch count. A full recompute counts the union of the epochs, by file
hash for day-block groups; a group summary keeps only counts per day, so
the count takes the largest group per day instead:

- Day-block groups: a receiver's epochs on a day are those of its group
  with the most epochs that day; the store's are the sum over receivers.
  A reference receiver has one group per canopy it is paired with. When
  these hold the same files on a day, the count equals a full recompute;
  when they hold different files (one the morning, the other the
  afternoon), it is that of the fuller group, less than a full recompute.
- Groups written by appending: per day, the largest count of any of them.
  This equals a full recompute when, on each day, one group's epochs
  contain the others'; when they cover different hours, it is less.
- Groups of no receiver of the repository metadata each count on their
  own, so files held by several of them count several times.

The receiver position is the median of its groups' median header
positions, which equals the median over its files when its groups hold
the same files.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from typing import Any

import numpy as np
import zarr

from .layout import is_day_block_group
from .summary import (
    _Coverage,
    _DaySpan,
    _group_summary,
    _groups_by_receiver,
    _header_positions,
    _log_book,
    _observation_groups,
    _stored_file_count,
    _summary_updates,
)

GROUP_SUMMARY_ATTR = "canvod:group_summary"
GROUP_SUMMARY_FORMAT = 1

_DAY_BLOCKS = "day_blocks"
_APPENDED = "appended"


def summarize_group(group: zarr.Group) -> dict[str, Any] | None:
    """The summary of one data group, as kept in its attributes.

    JSON with integer times (ns since 1970), so it reads back exactly:
    ``layout`` (``day_blocks`` or ``appended``), ``start_ns`` and ``end_ns``
    (first and last epoch of its data), ``days`` (per day: ``epochs`` with
    data and, when the day has a cadence, ``cadence_s``, ``first_ns`` and
    ``last_ns``), ``sids``, ``systems``, ``variables``, ``file_count`` and
    ``position_ecef_m`` (median header position of its files). In a
    day-block group a file's epochs count on the day it starts. ``None`` if
    the group holds no data.
    """
    book = _log_book(group)
    held = _group_summary(group, book)
    epochs, files = held["epochs"], held["files"]
    times = np.concatenate([epochs[:1], epochs[-1:], files.starts, files.ends])
    if not times.size:
        return None
    if is_day_block_group(group.attrs):
        layout = _DAY_BLOCKS
        day_of, weights = files.starts.astype("M8[D]"), files.counts
    else:
        layout = _APPENDED
        day_of, weights = epochs.astype("M8[D]"), np.ones(epochs.size, np.int64)
    counts: dict[str, int] = {}
    for day, n in zip(day_of, weights, strict=True):
        counts[str(day)] = counts.get(str(day), 0) + int(n)
    days: dict[str, dict[str, Any]] = {d: {"epochs": n} for d, n in counts.items()}
    for day, (cadence, first, last) in held["days"].items():
        days.setdefault(str(day), {"epochs": 0}).update(
            cadence_s=cadence, first_ns=_ns(first), last_ns=_ns(last)
        )
    positions = list(_header_positions(book).values())
    return {
        "format": GROUP_SUMMARY_FORMAT,
        "layout": layout,
        "start_ns": _ns(times.min()),
        "end_ns": _ns(times.max()),
        "days": dict(sorted(days.items())),
        "sids": sorted(held["sids"]),
        "systems": sorted(held["systems"]),
        "variables": list(held["variables"]),
        "file_count": _stored_file_count(book),
        "position_ecef_m": (
            [float(v) for v in np.median(np.array(positions), axis=0)]
            if positions
            else None
        ),
    }


def group_summaries(root: zarr.Group) -> dict[str, dict[str, Any] | None]:
    """The group summary each data group under ``root`` keeps, by path.

    Raises
    ------
    ValueError
        If a data group keeps none; partial figures are never given.
    """
    groups = _observation_groups(root)
    missing = sorted(
        name for name, g in groups.items() if GROUP_SUMMARY_ATTR not in g.attrs
    )
    if missing:
        msg = (
            f"The data groups {', '.join(missing)} keep no group summary: "
            "they were written before group summaries or by hand."
        )
        raise ValueError(msg)
    summaries: dict[str, dict[str, Any] | None] = {}
    for name, g in groups.items():
        summary = g.attrs[GROUP_SUMMARY_ATTR]
        summaries[name] = dict(summary) if isinstance(summary, Mapping) else None
    return summaries


def store_updates(
    summaries: Mapping[str, Mapping[str, Any] | None],
    receivers: Mapping[str, str],
) -> dict[str, Any]:
    """Dotted-key updates of the snapshot summary, from the group summaries.

    The same keys :func:`~canvod.store_metadata.summary.summarize_root`
    gives (see the module docstring for how epochs are counted). Empty if
    no group holds data.
    """
    held = {name: s for name, s in summaries.items() if s is not None}
    if not held:
        return {}
    by_receiver = _groups_by_receiver(receivers, list(held))
    owner = {
        name: receiver
        for receiver in sorted(by_receiver, reverse=True)
        for name in by_receiver[receiver]
    }
    scopes: dict[str, list[Mapping[str, Any]]] = {}
    for name, summary in held.items():
        scopes.setdefault(owner.get(name, f"group:{name}"), []).append(summary)

    receivers_held = {}
    for receiver in sorted(by_receiver):
        names = sorted(by_receiver[receiver])
        if not names:
            continue
        own = [held[name] for name in names]
        positions = [s["position_ecef_m"] for s in own if s["position_ecef_m"]]
        position = (
            [float(v) for v in np.median(np.array(positions), axis=0)]
            if positions
            else None
        )
        receivers_held[receiver] = (names, _coverage([own]), position)
    file_counts = [
        s["file_count"] for s in held.values() if s["file_count"] is not None
    ]
    groups = {
        name: {
            "sids": set(s["sids"]),
            "systems": set(s["systems"]),
            "variables": s["variables"],
        }
        for name, s in held.items()
    }
    return _summary_updates(
        groups, _coverage(list(scopes.values())), receivers_held, file_counts
    )


def _coverage(scopes: Collection[Collection[Mapping[str, Any]]]) -> _Coverage:
    """Epochs with data, first and last epoch, and days of groups in scopes.

    Day-block groups count, per day, their scope's largest group; the
    scopes add up. Groups written by appending count, per day, the largest
    of all of them.
    """
    every = [s for scope in scopes for s in scope]
    total = _daily_max(s for s in every if s["layout"] == _APPENDED)
    for scope in scopes:
        total += _daily_max(s for s in scope if s["layout"] == _DAY_BLOCKS)
    days: dict[np.datetime64, _DaySpan] = {}
    for summary in every:
        for day, entry in summary["days"].items():
            if "cadence_s" not in entry:
                continue
            span = (entry["cadence_s"], _dt(entry["first_ns"]), _dt(entry["last_ns"]))
            key = np.datetime64(day, "D")
            if key in days:
                c, f, la = days[key]
                span = (min(span[0], c), min(span[1], f), max(span[2], la))
            days[key] = span
    first = _dt(min(s["start_ns"] for s in every))
    last = _dt(max(s["end_ns"] for s in every))
    return total, first, last, days


def _daily_max(summaries: Iterable[Mapping[str, Any]]) -> int:
    """The sum over days of the largest epoch count of any of ``summaries``."""
    largest: dict[str, int] = {}
    for summary in summaries:
        for day, entry in summary["days"].items():
            largest[day] = max(largest.get(day, 0), int(entry["epochs"]))
    return sum(largest.values())


def _ns(t: np.datetime64) -> int:
    return int(np.datetime64(t, "ns").astype(np.int64))


def _dt(ns: int) -> np.datetime64:
    return np.datetime64(int(ns), "ns")
