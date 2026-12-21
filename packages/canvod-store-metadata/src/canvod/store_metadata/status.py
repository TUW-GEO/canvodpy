"""The read-only status of a store (#701).

A published store (a reference store, a store whose snapshot was released)
is marked read-only, so nothing writes to it by mistake. The status is
Icechunk's repository status (``Repository.set_status``, Icechunk 2.0):
Icechunk refuses writable sessions, commits, tags, branches, repository
metadata and maintenance while it is set; reading is not affected. It is
kept with the repository, not with a snapshot, so it applies to every
branch and is not part of the store's history.

canvodpy requires a reason, both to set the status and to clear it, and
names the reason and the command that clears the status whenever it
refuses a write.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import icechunk

from .location import StoreLocation, open_repository, store_exists, store_location

#: The command that sets and clears the read-only status.
READ_ONLY_COMMAND = "canvodpy store read-only"


class StoreReadOnlyError(icechunk.ReadOnlyError):
    """A write to a store marked read-only.

    The message names the reason the status was set with and the command
    that clears it. A subclass of Icechunk's ``ReadOnlyError``, so code
    that catches that one catches this one too.
    """


@dataclass(frozen=True)
class StoreStatus:
    """The read-only status of a store, as Icechunk keeps it.

    Attributes
    ----------
    read_only
        Whether writes are refused.
    reason
        The reason given when the status was last set or cleared; ``None``
        for a store whose status was never set.
    set_at
        When the status was last set or cleared (UTC).
    """

    read_only: bool
    reason: str | None
    set_at: dt.datetime


def _status(repo: icechunk.Repository) -> StoreStatus:
    status = repo.get_status()
    return StoreStatus(
        read_only=status.availability == icechunk.RepoAvailability.read_only,
        reason=status.limited_availability_reason,
        set_at=status.set_at,
    )


def store_status(location: StoreLocation | Path | str) -> StoreStatus:
    """The read-only status of the store at ``location``.

    Raises
    ------
    FileNotFoundError
        If no store is at ``location``.
    """
    return _status(open_repository(location))


def _checked_reason(reason: str) -> str:
    reason = reason.strip()
    if not reason:
        msg = "A reason is required, so the next person who sees the status knows why."
        raise ValueError(msg)
    return reason


def set_read_only(location: StoreLocation | Path | str, reason: str) -> StoreStatus:
    """Mark the store at ``location`` read-only, with ``reason``.

    Setting it again replaces the reason.

    Raises
    ------
    ValueError
        If ``reason`` is empty.
    FileNotFoundError
        If no store is at ``location``.
    """
    reason = _checked_reason(reason)
    repo = open_repository(location)
    repo.set_status(
        icechunk.RepoStatus(
            icechunk.RepoAvailability.read_only,
            limited_availability_reason=reason,
        )
    )
    return _status(repo)


def clear_read_only(location: StoreLocation | Path | str, reason: str) -> StoreStatus:
    """Allow writes to the store at ``location`` again, with ``reason``.

    Clearing the status of a store that is not read-only only records the
    reason.

    Raises
    ------
    ValueError
        If ``reason`` is empty.
    FileNotFoundError
        If no store is at ``location``.
    """
    reason = _checked_reason(reason)
    repo = open_repository(location)
    repo.set_status(
        icechunk.RepoStatus(
            icechunk.RepoAvailability.online,
            limited_availability_reason=reason,
        )
    )
    return _status(repo)


def clear_command(location: StoreLocation | Path | str) -> str:
    """The command line that clears the read-only status of a store."""
    return (
        f'{READ_ONLY_COMMAND} --path {store_location(location)} --clear --reason "..."'
    )


def describe(status: StoreStatus) -> str:
    """One line on a store's status, for ``canvodpy store info``."""
    when = f"{status.set_at:%Y-%m-%d %H:%M} UTC"
    if status.read_only:
        return f"read-only since {when}: {status.reason}"
    if status.reason is None:
        return "writable"
    return f"writable (read-only cleared {when}: {status.reason})"


def read_only_error(
    status: StoreStatus, location: StoreLocation | Path | str
) -> StoreReadOnlyError:
    """The error for a write to a read-only store."""
    msg = (
        f"The store at {store_location(location)} is read-only since "
        f"{status.set_at:%Y-%m-%d %H:%M} UTC: {status.reason}\n"
        "Nothing was written. To write to it again, clear the status:\n"
        f"  {clear_command(location)}"
    )
    return StoreReadOnlyError(msg)


def refuse_read_only(location: StoreLocation | Path | str) -> None:
    """Refuse to write to the store at ``location`` if it is read-only.

    Writing operations call it before they start, so a run stops before it
    reads any file. No store at ``location`` is not read-only.

    Raises
    ------
    StoreReadOnlyError
        If the store is read-only.
    """
    if not store_exists(location):
        return
    status = store_status(location)
    if status.read_only:
        raise read_only_error(status, location)


#: The oldest write session canVODpy commits (#838). Garbage collection
#: deletes the chunks of a session that opened before its cutoff, at least
#: ``MIN_MAINTENANCE_DAYS`` (7) ago, and it can't tell them from abandoned
#: ones; a run whose session got this old hung, and its unit is redone.
MAX_SESSION_AGE = dt.timedelta(days=1)

_OPENED_AT = "_canvod_opened_at"


class SessionTooOldError(RuntimeError):
    """A write session is older than :data:`MAX_SESSION_AGE`.

    A ``RuntimeError``, as other failed commits: a run records the day as
    failed and the next run writes it again.
    """


def writable_session(
    repo: icechunk.Repository,
    branch: str,
    location: StoreLocation | Path | str,
) -> icechunk.Session:
    """``repo.writable_session(branch)``, refused with the reason and command.

    The session notes when it opened, so that a commit refuses it once it
    is older than :data:`MAX_SESSION_AGE` (:func:`refuse_old_session`).

    Raises
    ------
    StoreReadOnlyError
        If the store is read-only.
    """
    with refusing_read_only(repo, location):
        session = repo.writable_session(branch)
    setattr(session, _OPENED_AT, dt.datetime.now(dt.UTC))
    return session


def refuse_old_session(
    session: icechunk.Session,
    location: StoreLocation | Path | str,
    now: dt.datetime | None = None,
) -> None:
    """Refuse to commit a session older than :data:`MAX_SESSION_AGE`.

    Only sessions opened through :func:`writable_session` know their age;
    every write of canVODpy opens its sessions there.

    Raises
    ------
    SessionTooOldError
        If the session opened more than :data:`MAX_SESSION_AGE` ago.
    """
    opened = getattr(session, _OPENED_AT, None)
    if opened is None:
        return
    age = (now or dt.datetime.now(dt.UTC)) - opened
    if age > MAX_SESSION_AGE:
        msg = (
            f"A write session to the store at {location} opened "
            f"{opened.isoformat()}, {age} ago, longer than canVODpy commits "
            f"({MAX_SESSION_AGE}): garbage collection may have deleted chunks "
            "it wrote. Its changes are dropped; run the days again. If its "
            "sessions stay open this long on every run, process fewer days "
            "at a time."
        )
        raise SessionTooOldError(msg)


@contextmanager
def refusing_read_only(
    repo: icechunk.Repository, location: StoreLocation | Path | str
) -> Generator[None]:
    """Turn Icechunk's refusal of a read-only store into ``StoreReadOnlyError``.

    For changes Icechunk refuses while the status is set that open no
    session: branches and tags.

    Raises
    ------
    StoreReadOnlyError
        If Icechunk refuses the change because the store is read-only.
    """
    try:
        yield
    except icechunk.ReadOnlyError as error:
        if isinstance(error, StoreReadOnlyError):
            raise
        raise read_only_error(_status(repo), location) from error
