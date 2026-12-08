"""Shared decorators for deprecated and removed code in canVODpy packages.

``deprecated`` and ``deprecated_argument`` warn while the old code still
works (until the next major version). ``removed`` and ``removed_argument``
mark what that major version removed: the name stays, without its logic,
and raises ``RemovedError`` with a message that names the replacement.
Such a stub is deleted with the major version after that (ADR 0027).
"""

from __future__ import annotations

import functools
import inspect
import types
import warnings
from collections.abc import Callable
from typing import Any


class RemovedError(RuntimeError):
    """A function, class or argument that a major version removed was used.

    The message says when it was deprecated and removed, and what to use
    instead.
    """


def _passed_argument(func: Callable[..., Any], name: str, kind: str) -> Any:
    """The signature of *func*, checked to be a function with argument *name*."""
    if not isinstance(func, types.FunctionType):
        msg = f"{kind} decorates functions, not {func!r}"
        raise TypeError(msg)
    signature = inspect.signature(func)
    if name not in signature.parameters:
        msg = f"{func.__qualname__}() has no argument {name!r}"
        raise TypeError(msg)
    return signature


def deprecated(message: str) -> Callable[[Any], Any]:
    """Emit a ``FutureWarning`` when the decorated object is used.

    ``FutureWarning`` rather than ``DeprecationWarning``, because Python
    shows it by default, also when the call comes from library code.

    Applied to a function, wraps the call. Applied to a class, wraps
    ``__init__`` so the warning fires on instantiation.
    """

    def decorator(obj: Any) -> Any:
        if inspect.isclass(obj):
            original_init = obj.__init__

            def new_init(self: Any, *args: Any, **kwargs: Any) -> None:
                warnings.warn(message, FutureWarning, stacklevel=2)
                original_init(self, *args, **kwargs)

            obj.__init__ = functools.wraps(original_init)(new_init)
            return obj

        @functools.wraps(obj)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            warnings.warn(message, FutureWarning, stacklevel=2)
            return obj(*args, **kwargs)

        return wrapper

    return decorator


def deprecated_argument(name: str, message: str) -> Callable[[Any], Any]:
    """Emit a ``FutureWarning`` when the argument *name* is passed.

    For an argument that is left over from development while the function
    itself stays. The warning fires whether the argument is passed by
    position or by keyword, also with its default value. Leave the
    argument out of the docstring: the API reference hides it.

    Decorates functions only; on a method, put it below ``@classmethod``
    or ``@staticmethod``. Anything else raises ``TypeError``.
    """

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        signature = _passed_argument(func, name, "deprecated_argument")

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            if name in signature.bind_partial(*args, **kwargs).arguments:
                warnings.warn(message, FutureWarning, stacklevel=2)
            return func(*args, **kwargs)

        return wrapper

    return decorator


class _Empty:
    """A class statement with nothing but a docstring."""


#: What every class body has; a removed class may have nothing else.
_EMPTY_CLASS_ATTRIBUTES = frozenset(vars(_Empty))


def removed(message: str) -> Callable[[Any], Any]:
    """Raise ``RemovedError`` when the decorated stub is used.

    For a function or class that a major version removed: keep the name as
    a stub without its logic, so that old code fails with *message* (when
    it was deprecated and removed, and what to use instead) rather than
    with an ``AttributeError`` or ``ImportError`` that names nothing.

    Applied to a function, every call raises. Applied to a class,
    instantiating it raises. A removed class keeps only its name: a class
    with a base class, methods or attributes raises ``TypeError`` here,
    since those could still be used (a ``from_*`` classmethod, or
    pydantic's ``model_validate``, which skips ``__init__``).
    """

    def decorator(obj: Any) -> Any:
        if inspect.isclass(obj):
            kept = sorted(set(vars(obj)) - _EMPTY_CLASS_ATTRIBUTES)
            if obj.__bases__ != (object,) or kept:
                raise TypeError(
                    f"removed: the stub {obj.__qualname__} keeps only its name "
                    f"and docstring, but has bases {obj.__bases__} and {kept}"
                )

            def new_init(self: Any, *args: Any, **kwargs: Any) -> None:
                raise RemovedError(message)

            obj.__init__ = functools.wraps(obj.__init__)(new_init)
            return obj

        @functools.wraps(obj)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            raise RemovedError(message)

        return wrapper

    return decorator


def removed_argument(name: str, message: str) -> Callable[[Any], Any]:
    """Raise ``RemovedError`` when the removed argument *name* is passed.

    For an argument that a major version removed while the function itself
    stays. The argument stays in the signature with a default, so that a
    call passing it, by position or by keyword, fails with *message* (what
    to do instead). The function ignores it otherwise. Leave the argument
    out of the docstring: the API reference hides it.

    Decorates functions only; on a method, put it below ``@classmethod``
    or ``@staticmethod``. Anything else raises ``TypeError``.
    """

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        signature = _passed_argument(func, name, "removed_argument")

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            if name in signature.bind_partial(*args, **kwargs).arguments:
                raise RemovedError(message)
            return func(*args, **kwargs)

        return wrapper

    return decorator
