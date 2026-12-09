---
name: deprecate
description: Deprecate a function, class, argument or command in canvodpy (decorator, warning text, docs, callers), and remove it with the next major version (stub that names the replacement). Use when code is superseded, duplicated or left over, or when a major version removes deprecated code.
---

# Deprecate code

Deprecated code keeps working until the next major version. That version
removes its logic and keeps the name as a stub that raises an error naming
the replacement; the major version after deletes the stub (ADR 0005,
ADR 0027). Delete code outright only when the user says so.

## 1. Find every user of it

```bash
just graph-affected <name>
```

Also search the demo notebooks (`demo/`), the docs (`docs/`) and
canvodpy-extensions. Move canvodpy's own callers to the replacement first;
nothing in a run may still call deprecated code.

## 2. Mark it

Use the decorator `deprecated` from
`packages/canvod-utils/src/canvod/utils/tools/deprecation.py`
(`from canvod.utils.tools import deprecated`). It emits `FutureWarning`,
which Python shows by default. A package that uses it lists canvod-utils
as a dependency.

The message says three things, in words a scientist understands:

```python
@deprecated(
    "`check_rinex` is left over from development and will be removed with "
    "the next major version. Use `check_day` instead."
)
```

1. it is left over from development (or why it is wrong, if it gives
   different results),
2. it will be removed with the next major version,
3. what to use instead.

A deprecated argument gets `deprecated_argument` (same module), which
warns when the argument is passed, with a message of the same three
parts:

```python
@deprecated_argument(
    "align",
    "The 'align' argument of from_datasets() is left over from development "
    "and will be removed with the next major version. Remove the argument.",
)
```

Leave the argument out of the docstring. A deprecated module says so in
its docstring and warns on use.

## 3. Same PR

- A test that the warning fires and that the old name still works
  (delegating to the replacement where possible).
- Docs: remove it from the guides and examples, teach the replacement.
  The API reference hides it on its own (`scripts/griffe_hide_deprecated.py`
  reads both decorators).
- The `AGENTS.md` of the package, if it names the code.
- Commit: `refactor(<scope>): deprecate <name>, use <replacement>`.

## 4. Remove it with the next major version

The major version replaces the logic with a stub. Keep the name and its
import path; drop the body, the old tests and every helper only it used:

```python
from canvod.utils.tools import removed


@removed(
    "`check_rinex` was deprecated in v1.0.0 and removed in v2.0.0. "
    "Use `check_day` instead."
)
def check_rinex(*args, **kwargs): ...
```

The message says when it was deprecated, that it was removed, and what to
use instead. A removed argument gets `removed_argument(name, message)`: the
argument stays in the signature with a default, the function ignores it,
and passing it raises. A removed class keeps only its name and
docstring: no base class, methods or attributes, so that no classmethod
constructor or pydantic `model_validate` still works (`removed` refuses
such a class). Instantiating it raises. All of these raise `RemovedError`
and are hidden from the API reference.

A removed module keeps its file with only a docstring and
`raise RemovedError("...")`, so importing it fails with the message.
When a package `__init__` imports names from that module, the `__init__`
stops importing it and defines `removed` stubs under those names itself;
otherwise importing the package fails for everyone. Only a direct import
of the module raises. Take the module out of the API reference pages
(`docs/api/`), since the extension hides decorated code only. Where a
module and a function share a name (`canvodpy.workflow`), say which of
the two is removed.

A removed command-line option is hidden from `--help` and exits with the
message when given. A removed command keeps its entry point, which
prints the message and exits with status 1 (`canvod-preflight`).

In the same PR:

- A test that the stub raises `RemovedError` with the replacement in the
  message, in place of the test that the warning fires.
- The upgrading guide lists the name and its replacement.
- Commit: `refactor(<scope>)!: remove <name>, use <replacement>`.

The major version after deletes the stubs and their tests. The upgrading
guide of the version that removed them keeps its list.
