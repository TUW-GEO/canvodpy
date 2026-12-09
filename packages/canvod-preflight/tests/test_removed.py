"""The mapping and validation API of canvod-preflight was removed in v2.0.0."""

from __future__ import annotations

import importlib
import subprocess
import sys

import pytest

import canvod.preflight as preflight
from canvod.utils.tools import RemovedError

RECIPES = "naming recipes"
VALIDATE = "canvodpy config validate"


@pytest.mark.parametrize(
    ("name", "replacement"),
    [
        ("SiteNamingConfig", RECIPES),
        ("ReceiverNamingConfig", RECIPES),
        ("DirectoryLayout", RECIPES),
        ("FilenameMapper", RECIPES),
        ("VirtualFile", RECIPES),
        ("SourcePattern", RECIPES),
        ("match_pattern", RECIPES),
        ("DataDirectoryValidator", VALIDATE),
        ("ValidationReport", VALIDATE),
    ],
)
def test_a_removed_name_names_its_replacement(name, replacement) -> None:
    with pytest.raises(
        RemovedError,
        match=f"deprecated in v1.0.0 and removed in v2.0.0. Use {replacement}",
    ):
        getattr(preflight, name)()


def test_the_removed_pattern_registry_names_its_replacement() -> None:
    with pytest.raises(RemovedError, match=f"BUILTIN_PATTERNS .*Use {RECIPES}"):
        from canvod.preflight import BUILTIN_PATTERNS  # noqa: F401


@pytest.mark.parametrize(
    ("module", "replacement"),
    [
        ("config_models", RECIPES),
        ("mapping", RECIPES),
        ("patterns", RECIPES),
        ("validator", VALIDATE),
    ],
)
def test_a_removed_module_names_its_replacement(module, replacement) -> None:
    with pytest.raises(RemovedError, match=f"removed in v2.0.0. Use {replacement}"):
        importlib.import_module(f"canvod.preflight.{module}")


def test_the_removed_command_names_its_replacement() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "canvod.preflight.cli", "some/dir"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "removed in v2.0.0. Use canvodpy config validate" in result.stderr


def test_the_filename_convention_stays() -> None:
    assert (
        preflight.CanVODFilename.from_filename(
            "FANR01INK_R_20250010000_01D_05S_AA.rnx"
        ).period
        == "01D"
    )
