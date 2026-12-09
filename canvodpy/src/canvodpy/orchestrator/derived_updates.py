"""Call the installed derived-store updaters after a commit (ADR 0028).

The GNSS phase calls :func:`update_derived_stores` once per unit of days
that wrote data, the VOD phase once per committed unit. Each installed
updater (entry point group ``canvodpy.derived_store_updaters``) gets the
commit; one that raises is logged with its package's name and returned
as an :class:`UpdateFailure`, and the others still run. With no updater
installed, nothing happens.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from canvod.store.derived import StoreCommit
from canvod.utils.plugins import (
    DERIVED_STORE_UPDATER_GROUP,
    load_plugins,
    plugin_package,
)


@dataclass(frozen=True)
class UpdateFailure:
    """A derived-store updater that raised on a commit.

    Attributes
    ----------
    updater : str
        The updater's entry point name.
    package : str
        The installed package that declares it.
    commit : StoreCommit
        The commit it was called with.
    error : str
        The exception, as ``Type: message``.
    """

    updater: str
    package: str
    commit: StoreCommit
    error: str

    def describe(self) -> str:
        """One line for the run's summary."""
        first, last = self.commit.days[0], self.commit.days[-1]
        days = str(first) if first == last else f"{first} to {last}"
        return (
            f"derived-store updater '{self.updater}' of {self.package} "
            f"({self.commit.store} store, {days}): {self.error}"
        )


def updaters_installed() -> bool:
    """Whether any derived-store updater is installed.

    Callers check this before they look up a snapshot, so that a run with
    no updater installed does nothing more than before.
    """
    return bool(load_plugins(DERIVED_STORE_UPDATER_GROUP))


def update_derived_stores(commit: StoreCommit, *, log: Any) -> list[UpdateFailure]:
    """Call every installed updater with ``commit``.

    Parameters
    ----------
    commit : StoreCommit
        The commit that wrote data; ``commit.days`` must not be empty.
    log : structlog logger
        Where the calls and failures are logged.

    Returns
    -------
    list[UpdateFailure]
        The updaters that raised, in the order they ran; empty if all
        succeeded or none is installed.
    """
    failures: list[UpdateFailure] = []
    for name, cls in sorted(load_plugins(DERIVED_STORE_UPDATER_GROUP).items()):
        package = plugin_package(DERIVED_STORE_UPDATER_GROUP, name)
        try:
            cls().update(commit)
        except Exception as exc:
            log.exception(
                "derived_store_update_failed",
                updater=name,
                package=package,
                store=commit.store,
                snapshot_id=commit.snapshot_id,
                days=[str(day) for day in commit.days],
            )
            failures.append(
                UpdateFailure(
                    updater=name,
                    package=package,
                    commit=commit,
                    error=f"{type(exc).__name__}: {exc}",
                )
            )
        else:
            log.info(
                "derived_store_updated",
                updater=name,
                package=package,
                store=commit.store,
                snapshot_id=commit.snapshot_id,
                days=len(commit.days),
            )
    return failures
