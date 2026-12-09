"""Derived-store updaters: plugins that update derived stores during runs.

A derived store (a rollup or statistics store, for example) is computed
from the GNSS store or the VOD store. An installed package keeps one up to
date by declaring an updater (ADR 0028)::

    [project.entry-points."canvodpy.derived_store_updaters"]
    my_rollup = "my_package.rollup:MyRollupUpdater"

``canvodpy run`` (and ``Site.pipeline()``, the Airflow tasks and
``Site.vod``) then calls the updater's :meth:`DerivedStoreUpdater.update`
once per commit that wrote data to the GNSS store or the VOD store, after
the commit. The updater reads the source store at ``commit.snapshot_id``,
read-only, and writes only its own store.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

SourceStore = Literal["gnss", "vod"]


@dataclass(frozen=True)
class StoreCommit:
    """A commit of a run to the GNSS store or the VOD store.

    Attributes
    ----------
    site : str
        Name of the research site.
    store : {"gnss", "vod"}
        Which of the site's stores was written.
    store_path : Path or str
        The store's location: a local path or an ``s3://`` URL.
    snapshot_id : str
        The store's snapshot after the commit. Read the store at this
        snapshot, not at the tip of its branch: another run may commit
        after it.
    days : tuple of datetime.date
        The days the commit wrote data for, in order.
    groups : tuple of str
        The groups the commit wrote: receiver names in the GNSS store,
        ``<calculator>/<analysis>`` in the VOD store, in order.
    """

    site: str
    store: SourceStore
    store_path: Path | str
    snapshot_id: str
    days: tuple[date, ...]
    groups: tuple[str, ...]


class DerivedStoreUpdater(ABC):
    """Base class of a derived-store updater plugin.

    canvodpy creates the updater with no arguments for each commit and
    calls :meth:`update`. An exception from :meth:`update` is logged with
    the plugin's package name; the run goes on and ends with the exit code
    of failed receiver-days (``canvodpy run``: 3). The source store was
    committed before the call, so a failing updater leaves it as it is.

    A later run calls the updater again for the days it writes, not for the
    days of a failed update: an updater that needs every day catches up by
    itself, for example by comparing its store with the source store.
    """

    @abstractmethod
    def update(self, commit: StoreCommit) -> None:
        """Update the derived store from ``commit``.

        Parameters
        ----------
        commit : StoreCommit
            The commit: site, source store, snapshot, days and groups.
        """
