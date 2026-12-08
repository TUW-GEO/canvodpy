"""canvodpy store interact: a store in a marimo notebook of its own.

The notebook is written to a temporary folder and opened with
``marimo edit --sandbox``: uv installs the canvodpy and marimo versions of
this command into an environment of the notebook's own, from the
notebook's inline script metadata (PEP 723). The notebook opens the store
without settings (``CANVOD_CONFIG_DIR`` points at an empty folder), so
canvodpy refuses every commit, expiry and garbage collection on it. The
folder is deleted when marimo stops.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from importlib.metadata import distribution, metadata, version
from pathlib import Path
from subprocess import Popen, TimeoutExpired

from canvodpy.cli.theme import console

NOTEBOOK = '''# /// script
# requires-python = "{requires_python}"
# dependencies = [
#     "canvodpy=={canvodpy}",
#     "marimo=={marimo}",
# ]
# ///

import marimo

__generated_with = "{marimo}"
app = marimo.App(width="full")


@app.cell
def _():
    import marimo as mo
    from canvod.store import MyIcechunkStore

    return MyIcechunkStore, mo


@app.cell
def _(mo):
    mo.md("""
    **{location_md}**

    Opened without settings: canvodpy refuses commits, expiry, and
    garbage collection on this store. This notebook is deleted when marimo stops; save a copy
    from marimo's menu to keep your work.
    """)
    return


@app.cell
def _(MyIcechunkStore):
    store = MyIcechunkStore({location!r}, store_type={store_type!r})
    store
    return (store,)


if __name__ == "__main__":
    app.run()
'''


def interact_notebook(location: str, store_type: str) -> str:
    """The notebook that opens the store at ``location``, pinned to the
    canvodpy and marimo versions of this command."""
    return NOTEBOOK.format(
        requires_python=metadata("canvodpy")["Requires-Python"],
        canvodpy=version("canvodpy"),
        marimo=version("marimo"),
        location=location,
        location_md=_python_string_body(_code_span(location)),
        store_type=store_type,
    )


def _code_span(text: str) -> str:
    """``text`` as a Markdown code span, shown as it is.

    A code span takes no escapes; its fence is one backtick longer than the
    longest run of backticks in ``text`` (CommonMark 0.31.2, section 6.1,
    https://spec.commonmark.org/0.31.2/#code-spans). marimo's ``mo.md``
    renders with Python-Markdown, which reads code spans the same way
    (https://python-markdown.github.io/#differences).
    """
    longest = run = 0
    for char in text:
        run = run + 1 if char == "`" else 0
        longest = max(longest, run)
    fence = "`" * (longest + 1)
    return f"{fence} {text} {fence}"


def _python_string_body(text: str) -> str:
    """``text`` escaped for the inside of a triple-quoted Python string."""
    return text.replace("\\", "\\\\").replace('"', '\\"')


def _checkout_warning() -> str | None:
    """A warning when this canvodpy is an editable checkout.

    The notebook installs canvodpy from PyPI at this version; a checkout may
    carry a version PyPI doesn't have yet. Only editable installs are
    recognized; a non-editable install from a path or git gets no warning.
    An editable install records
    ``"editable": true`` in its ``direct_url.json`` (PEP 610,
    https://packaging.python.org/en/latest/specifications/direct-url-data-structure/).
    """
    import json

    raw = distribution("canvodpy").read_text("direct_url.json")
    if raw is None or not json.loads(raw).get("dir_info", {}).get("editable"):
        return None
    return (
        f"This canvodpy is a checkout. The notebook installs canvodpy "
        f"{version('canvodpy')} from PyPI, not this checkout; if PyPI doesn't "
        "have that version yet, uv stops before marimo opens."
    )


#: Ctrl-C presses after which canvodpy stops marimo itself.
_INTERRUPTS_BEFORE_STOP = 3


def run_interact(location: str, store_type: str) -> int:
    """Open the store in a sandboxed marimo notebook; marimo's exit code."""
    if shutil.which("uv") is None:
        console.print(
            "[canvod.error]❌ store interact needs uv on the PATH:[/canvod.error] "
            "it builds the notebook's environment. "
            "https://docs.astral.sh/uv/getting-started/installation/"
        )
        return 1

    with tempfile.TemporaryDirectory(prefix="canvodpy-interact-") as tmp:
        notebook = Path(tmp) / "store.py"
        notebook.write_text(interact_notebook(location, store_type), encoding="utf-8")
        no_settings = Path(tmp) / "no-settings"
        no_settings.mkdir()
        env = os.environ | {"CANVOD_CONFIG_DIR": str(no_settings)}

        console.print(
            f"Opening {location} without settings in marimo, with canvodpy "
            f"{version('canvodpy')} in an environment of its own. "
            "The first start installs it and takes a while. Ctrl-C stops marimo."
        )
        warning = _checkout_warning()
        if warning is not None:
            console.print(f"[canvod.warning]⚠ {warning}[/canvod.warning]")
        process = Popen(
            [sys.executable, "-m", "marimo", "edit", "--sandbox", str(notebook)],
            env=env,
        )
        return _wait_for(process)


def _wait_for(process: Popen) -> int:
    """Wait for marimo; its exit code.

    marimo receives Ctrl-C itself and asks before it quits, so a press only
    waits on, letting marimo shut its kernel down. After
    ``_INTERRUPTS_BEFORE_STOP`` presses canvodpy stops a marimo that doesn't
    respond: terminate, then kill after 10 s or at the next press.

    It waits in steps of 0.5 s: canvodpy's libraries run threads of their
    own, and a signal one of them receives raises KeyboardInterrupt only
    once the main thread runs Python again, never inside a blocking wait
    (https://docs.python.org/3/library/signal.html#signals-and-threads).
    """
    presses = 0
    while True:
        try:
            return process.wait(timeout=0.5)
        except TimeoutExpired:
            continue
        except KeyboardInterrupt:
            presses += 1
            if presses < _INTERRUPTS_BEFORE_STOP:
                continue
            console.print("Stopping marimo.")
            process.terminate()
            try:
                return process.wait(timeout=10)
            except TimeoutExpired, KeyboardInterrupt:
                process.kill()
                return process.wait()
