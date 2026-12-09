# Removed public code leaves a stub that names its replacement

*2026-12-08 (#744), for v2.0.0. Amends ADR 0005.*

ADR 0005 keeps deprecated code working until the next major version and
then removes it. Deleted outright, a removed name fails with an
`AttributeError` or `ImportError` that names nothing, and a scientist
whose script last ran with 1.x has to search the docs for what replaced
it. From v2.0.0 a major version removes the **logic** of deprecated code
but keeps its **name** as a stub. Using the stub raises `RemovedError`
with a message that says when the code was deprecated and removed and
what to use instead:

```python
@removed(
    "`check_rinex` was deprecated in v1.0.0 and removed in v2.0.0. "
    "Use `check_day` instead."
)
def check_rinex(*args, **kwargs): ...
```

A removed argument stays in the signature and raises `RemovedError` when
it is passed (`removed_argument`). The decorators `removed` and
`removed_argument` live next to `deprecated` in canvod-utils, and the API
reference hides what they mark, as it hides deprecated code. A removed
class keeps only its name: `removed` refuses a class with a base class,
methods or attributes, which could still be used without instantiating
it. A removed module keeps its file, which raises `RemovedError` when
imported. A package `__init__` that imported names from it stops
importing the module and defines stubs under those names, so that
importing the package still works. A removed command-line option is
hidden from the help and fails with the same kind of message. A removed
command stays installed and exits with that message.

A stub raises; it does not warn and go on. Without its logic it cannot
return a correct result, and a warning followed by `None` would be a
silent failure (ADR 0004). The stubs are deleted with the major version
after the one that removed the code: the stubs of v2.0.0 go in v3.0.0.

An old settings key is handled the same way, without a stub: reading it
fails with an error that names the key replacing it. There is no command
that rewrites old settings files.

## Considered options

- **Delete the names with the code** (ADR 0005 as written). Rejected: the
  error names no replacement.
- **Keep the name and forward to the replacement, with a warning.**
  Rejected: that is the deprecated code of 1.x again, and a major version
  that keeps every old path working has removed nothing.
