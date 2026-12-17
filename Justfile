# ============================================================================
# canVODpy Monorepo - Root Justfile
# ============================================================================

# Use Git Bash on Windows (installed with Git for Windows)
# Full path avoids resolving to WSL's bash on GitHub Actions runners
set windows-shell := ["C:/Program Files/Git/bin/bash.exe", "-c"]

# ANSI color codes
GREEN := '\033[0;32m'
BOLD := '\033[1m'
NORMAL := '\033[0m'

# Configuration directory for the canvodpy commands below, e.g.
#   just config_dir=~/my_config config-check-data rosalia
# Empty: $CANVOD_CONFIG_DIR, else config/, else ~/.config/canvodpy.
config_dir := ""
config_flag := if config_dir != "" { "--config-dir " + quote(config_dir) } else { "" }

# Default command lists all available recipes
_default:
    @just --list --unsorted

alias c := clean
alias d := dist
alias h := hooks
alias q := check
alias t := test

# ============================================================================
# Code graph (graphify): free and local, no LLM, no API key
# ============================================================================

# graphify builds a graph of the code from its syntax tree. Only commands that
# never call an LLM are used here (`extract --code-only`, `affected`, `path`,
# `explain`); LLM API keys are removed from their environment as well.
# Never run `graphify label`, `graphify cluster-only` (its output suggests it),
# a full `graphify extract`, or its assistant skill:
# those call paid language-model APIs.
graphify := "env -u ANTHROPIC_API_KEY -u ANTHROPIC_BASE_URL -u OPENAI_API_KEY -u OPENAI_BASE_URL -u GEMINI_API_KEY -u GOOGLE_API_KEY -u MOONSHOT_API_KEY -u DEEPSEEK_API_KEY -u AZURE_OPENAI_API_KEY -u OLLAMA_API_KEY GRAPHIFY_NO_TIPS=1 uvx -q --from graphifyy==0.9.75 graphify"
graph_file := ".graphify/graphify-out/graph.json"

# rebuild the code graph (.graphify/, git-ignored; git hooks run this after commits, merges and checkouts)
[group('code graph')]
graph:
    @{{ graphify }} extract . --code-only --force --out .graphify

# everything that calls, imports or subclasses NAME (impact of a change)
[group('code graph')]
graph-affected NAME:
    @{{ graphify }} affected {{ quote(NAME) }} --graph {{ graph_file }}

# how NAME_A reaches NAME_B (caller first), e.g. just graph-path VodComputer TauOmegaZerothOrder
[group('code graph')]
graph-path NAME_A NAME_B:
    @{{ graphify }} path {{ quote(NAME_A) }} {{ quote(NAME_B) }} --graph {{ graph_file }}

# a node and its neighbours in plain words
[group('code graph')]
graph-explain NAME:
    @{{ graphify }} explain {{ quote(NAME) }} --graph {{ graph_file }}

# ============================================================================
# Agent workflow (mattpocock-skills, see docs/guides/ai-development.md)
# ============================================================================

# install or update the shared agent workflow skills (Claude Code plugin from GitHub mattpocock/skills, enabled in .claude/settings.json)
[group('setup')]
agent-skills:
    #!/usr/bin/env bash
    set -euo pipefail
    if ! command -v claude >/dev/null 2>&1; then
        echo "Claude Code ('claude') is not installed: https://code.claude.com/docs" >&2
        echo "Other coding agents: npx skills@latest add mattpocock/skills" >&2
        exit 1
    fi
    # the author's own marketplace (GitHub mattpocock/skills): its latest release,
    # which the official Claude marketplace may lag behind
    claude plugin marketplace add mattpocock/skills --scope project
    claude plugin install mattpocock-skills@mattpocock --scope project
    claude plugin marketplace update mattpocock
    claude plugin update mattpocock-skills@mattpocock --scope project
    echo "Done. Restart Claude Code in this repository; /ask-matt shows which skill fits a task."

# ============================================================================
# Code Quality (All Packages)
# ============================================================================

# check uv.lock is up to date
[group('code quality')]
check-lock:
    uv lock --check

# check the locked dependencies against known vulnerabilities (pip-audit); `just audit --ignore-vuln ID` skips one
[group('code quality')]
audit *args:
    #!/usr/bin/env bash
    set -euo pipefail
    req="$(mktemp)"
    trap 'rm -f "$req"' EXIT
    # pip-audit checks a requirements file with hashes.
    uv export --frozen --format requirements-txt --no-emit-workspace \
        --all-extras --all-groups --quiet --output-file "$req"
    uvx pip-audit@2.10.1 --disable-pip --requirement "$req" {{args}}

# check that every package builds without the workspace sources, as the release workflow builds them for PyPI
[group('build and release')]
check-build:
    #!/usr/bin/env bash
    set -euo pipefail
    out="$(mktemp -d)"
    trap 'rm -rf "$out"' EXIT
    uv build --all-packages --no-sources --out-dir "$out"

# lint python code using ruff
[group('code quality')]
[private]
check-lint:
    uv run ruff check . --fix

# lint python code without auto-fixing (for CI)
[group('code quality')]
check-lint-only:
    uv run ruff check .

# format python code using ruff
# Markdown: ruff format also formats the fenced Python code blocks in
# Markdown files, so the examples in the docs look like the code; put a
# long trailing comment on its own line above, or ruff wraps the statement.
# --exclude "demo": same nested-config issue -- root's `exclude = ["demo"]`
# only actually takes effect for pre-commit's explicit-filename hook
# invocation (force-exclude); a directory walk from `.` (what this recipe
# and CI do) still descends into demo/ once it finds demo/pyproject.toml,
# even though that file has no [tool.ruff] section of its own. Verified
# empirically: root's `exclude` alone does not stop demo/*.py from being
# reformatted here, only a CLI-level --exclude does.
[group('code quality')]
[private]
check-format:
    uv run ruff format . --exclude "demo"

# check formatting without modifying files (for CI)
[group('code quality')]
check-format-only:
    uv run ruff format --check . --exclude "*.ipynb" --exclude "demo"

# run the type checker ty (config lives in [tool.ty] in pyproject.toml)
[group('code quality')]
check-types:
    uv run ty check

# check that every file has its license and copyright (REUSE 3.3)
[group('code quality')]
check-reuse:
    uvx --from 'reuse[charset-normalizer]' reuse lint

# check that AGENTS.md files and skills name only existing paths and recipes
[group('code quality')]
check-agent-docs:
    uv run --script scripts/check_agent_docs.py

# check that the one-week-wait exemptions name every canvodpy-extensions package
[group('code quality')]
check-wait-exemptions:
    uv run --script scripts/check_wait_exemptions.py

# check that each package imports with only its own declared dependencies
[group('code quality')]
check-package-imports *PACKAGES:
    uv run --script scripts/check_package_imports.py {{PACKAGES}}

# lint, format and type-check (all packages), check the agent docs
[group('code quality')]
check: check-lint check-format check-types check-agent-docs

# ============================================================================
# Testing (All Packages)
# ============================================================================

# run tests for all packages, on every core (as CI)
[group('tests')]
test:
    uv run pytest -n auto --dist worksteal

# fuzz one reader for SECONDS: rinex3, rinex2, nav, nmea, sbf or filename
# (Linux x86_64 only; crashes land in .fuzz/)
[group('tests')]
fuzz TARGET="sbf" SECONDS="60":
    mkdir -p .fuzz/{{TARGET}}
    uv run --group fuzz python fuzz/fuzz_{{TARGET}}.py \
        -max_total_time={{SECONDS}} -timeout=10 -rss_limit_mb=2048 \
        -artifact_prefix=.fuzz/{{TARGET}}- .fuzz/{{TARGET}} fuzz/corpus/{{TARGET}}

# run tests for all packages, skipping integration tests that need real
# credentials/network/test data (e.g. NASA Earthdata for ephemeris downloads)
[group('tests')]
test-fast:
    uv run pytest -m "not integration" -n auto --dist worksteal

# run the network tests: every registry product on the FTP servers, real
# SP3/CLK downloads, a run that downloads its products (never in CI; NASA
# CDDIS only when the settings hold the NASA Earthdata e-mail)
[group('tests')]
test-network:
    #!/usr/bin/env -S uv run python
    import os
    import subprocess
    import sys

    os.environ["CANVOD_CONFIG_DIR"] = {{ quote(config_dir) }}
    from canvod.config import load_config

    loaded = True
    try:
        mail = load_config().nasa_earthdata_acc_mail
    except Exception as error:
        print(f"Settings not loaded ({error}); NASA CDDIS is not checked.")
        mail, loaded = None, False
    env = {**os.environ, "CANVOD_NETWORK_TESTS": "1"}
    env.pop("CANVOD_CONFIG_DIR")
    if mail:
        env["CANVOD_CDDIS_MAIL"] = str(mail)
    elif loaded:
        print("NASA CDDIS not checked (no NASA Earthdata e-mail in the settings).")
    failed = 0
    for tests in ("packages/canvod-auxiliary/tests", "canvodpy/tests"):
        failed |= subprocess.call(
            ["uv", "run", "pytest", "-m", "network", "--no-cov", tests], env=env
        )
    sys.exit(failed)

# run tests for all supported Python versions
[group('tests')]
testall:
    uv run --python=3.14 pytest -n auto --dist worksteal

# run tests per package to avoid namespace collisions (for CI)
[group('tests')]
test-all-packages:
    @echo "Running tests per package to avoid namespace collisions..."
    uv run pytest canvodpy/tests/ -n auto --dist worksteal --verbose --color=yes
    uv run pytest packages/canvod-auxiliary/tests/ -n auto --dist worksteal --verbose --color=yes
    uv run pytest packages/canvod-config/tests/ -n auto --dist worksteal --verbose --color=yes
    uv run pytest packages/canvod-readers/tests/ -n auto --dist worksteal --verbose --color=yes
    uv run pytest packages/canvod-store/tests/ -n auto --dist worksteal --verbose --color=yes
    uv run pytest packages/canvod-grids/tests/ -n auto --dist worksteal --verbose --color=yes
    uv run pytest packages/canvod-viz/tests/ -n auto --dist worksteal --verbose --color=yes
    uv run pytest packages/canvod-preflight/tests/ -n auto --dist worksteal --verbose --color=yes
    uv run pytest packages/canvod-vod/tests/ -n auto --dist worksteal --verbose --color=yes
    uv run pytest packages/canvod-ops/tests/ -n auto --dist worksteal --verbose --color=yes
    uv run pytest packages/canvod-store-metadata/tests/ -n auto --dist worksteal --verbose --color=yes

# run tests with coverage report
[group('tests')]
test-coverage:
    uv run pytest -n auto --dist worksteal

# run all formatting, linting, and testing commands
[group('tests')]
ci PYTHON="3.14":
    uv run --python={{ PYTHON }} ruff format .
    uv run --python={{ PYTHON }} ruff check . --fix
    uv run --python={{ PYTHON }} ty check .
    uv run --python={{ PYTHON }} pytest -n auto --dist worksteal

# ============================================================================
# Configuration
# ============================================================================

# validate canvod-settings.yaml and the receiver data of all sites
[group('run and settings')]
config-validate:
    uv run canvodpy config validate {{ config_flag }}

# check one site's receiver data (alias of: canvodpy config validate --site SITE)
[group('run and settings')]
config-check-data SITE:
    uv run canvodpy config validate --site {{ SITE }} {{ config_flag }}

# process a site's GNSS data and compute VOD for days START to END (YYYYDOY)
[group('run and settings')]
run SITE START END:
    uv run canvodpy run --site {{ SITE }} --start {{ START }} --end {{ END }} {{ config_flag }}

# build the reference stores of every setting profile (reference/profiles), or of the named PROFILES, into OUT, a new folder
[group('reference stores')]
reference-stores OUT *PROFILES:
    uv run python scripts/reference_stores.py build {{ OUT }} {{ PROFILES }}

# zip each store of BUILD, a build of every setting profile, into OUT and write OUT/SHA256SUMS: the files to upload
[group('reference stores')]
reference-pack BUILD OUT:
    uv run python scripts/reference_stores.py pack {{ BUILD }} {{ OUT }}

# run every setting profile again and compare with the reference stores: REF is a build or packed zips, default the published zips; exits 1 and writes REPORT on a difference
[group('reference stores')]
reference-check REF="" REPORT="reference-check.txt":
    uv run python scripts/reference_stores.py check {{ REF }} --report {{ REPORT }}

# compare every array of new reference stores (NEW: a build or packed zips) with the old ones (OLD, default the published zips) bit for bit; lists each array that differs and writes REPORT
[group('reference stores')]
reference-diff NEW OLD="" REPORT="reference-diff.txt":
    uv run python scripts/reference_stores.py diff {{ NEW }} {{ OLD }} --report {{ REPORT }}

# create naming recipe NAME of SITE in <config dir>/recipes/SITE/ (non-canonical filenames)
[group('run and settings')]
naming-init SITE NAME:
    #!/usr/bin/env -S uv run python
    import os
    import sys

    os.environ["CANVOD_CONFIG_DIR"] = {{ quote(config_dir) }}
    from canvod.config.loader import get_default_config_dir
    from canvodpy.orchestrator.discovery import FILEMAP_INSTALL_HINT

    try:
        from canvod.filemap import create_recipe
    except ImportError:
        sys.exit(f"Naming recipes need canvod-filemap. {FILEMAP_INSTALL_HINT}")
    try:
        path = create_recipe(get_default_config_dir(), {{ quote(SITE) }}, {{ quote(NAME) }})
    except FileExistsError as exc:
        sys.exit(f"{exc}. Edit it directly, or delete it first to start over.")
    print(f"Created {path}")
    print("Next: fill in the receiver identity and the fields of your file names,")
    print("then check them with: just config-check-data {{ SITE }}")

# check every orbit/clock product of the registry against the FTP servers (days as YYYYDOY; default: 2025001 and three weeks ago)
[group('run and settings')]
check-products *DAYS:
    #!/usr/bin/env -S uv run python
    import os
    import sys

    os.environ["CANVOD_CONFIG_DIR"] = {{ quote(config_dir) }}
    from canvod.auxiliary.products.check import main
    from canvod.config import load_config

    mail = load_config().nasa_earthdata_acc_mail
    sys.exit(main("{{ DAYS }}".split() + (["--cddis-mail", mail] if mail else [])))

# show the current configuration
[group('run and settings')]
config-show:
    uv run canvodpy config show {{ config_flag }}

# initialize configuration from template
[group('run and settings')]
config-init:
    uv run canvodpy config init {{ config_flag }}

# initialize configuration via guided interactive wizard
[group('run and settings')]
config-init-interactive:
    uv run canvodpy config init --interactive {{ config_flag }}

# open canvod-settings.yaml in $EDITOR
[group('run and settings')]
config-edit:
    uv run canvodpy config edit {{ config_flag }}

# report canvodpy's version, environment, and config resolution
[group('run and settings')]
doctor:
    uv run canvodpy doctor {{ config_flag }}

# delete canvod-settings.yaml (destructive, requires typed confirmation)
[group('run and settings')]
config-delete CONFIG_DIR="config":
    #!/usr/bin/env bash
    set -euo pipefail
    target="{{ CONFIG_DIR }}/canvod-settings.yaml"
    if [ ! -f "$target" ]; then
        echo "Nothing to delete: $target does not exist."
        exit 0
    fi
    echo -e "{{ BOLD }}This will permanently delete: $target{{ NORMAL }}"
    read -p "Type 'yes' to confirm: " confirm
    if [ "$confirm" != "yes" ]; then
        echo "Aborted -- no changes made."
        exit 1
    fi
    rm -f "$target"
    echo -e "{{ GREEN }}Deleted $target{{ NORMAL }}"

# ============================================================================
# Store Inspection
# ============================================================================

# list every configured site's gnss/vod store paths and status
[group('stores')]
store-list:
    uv run canvodpy store list {{ config_flag }}

# show branches, groups, and stats for one site's store (STORE: gnss|vod)
[group('stores')]
store-info SITE STORE="gnss":
    uv run canvodpy store info {{ SITE }} --store {{ STORE }} {{ config_flag }}

# show a group's full dataset + metadata table for one site's store
[group('stores')]
store-info-group SITE GROUP STORE="gnss":
    uv run canvodpy store info {{ SITE }} --store {{ STORE }} --group {{ GROUP }} {{ config_flag }}

# show commit history as a graph for one site's store (STORE: gnss|vod)
[group('stores')]
store-log SITE STORE="gnss":
    uv run canvodpy store log {{ SITE }} --store {{ STORE }} {{ config_flag }}

# show the ops audit trail for one site's store (STORE: gnss|vod)
[group('stores')]
store-ops SITE STORE="gnss":
    uv run canvodpy store log {{ SITE }} --store {{ STORE }} --ops {{ config_flag }}

# move a site's stores from any older canVODpy to the current form; shows the steps, asks first (ARGS: options such as --dry-run or --gnss-set identity.description="Beech forest site")
[group('stores')]
[positional-arguments]
store-migrate SITE *ARGS:
    site="$1"; shift; uv run canvodpy store migrate "$site" "$@" {{ config_flag }}

# write the STAC catalog of every store under the data root (storage.stores_root_dir), beside the stores
[group('stores')]
stac-write:
    uv run canvodpy stac write {{ config_flag }}

# publish a release: tag every store under the data root with TAG and write releases/TAG/ (no '/' in TAG)
[group('stores')]
stac-release TAG:
    uv run canvodpy stac release {{ TAG }} {{ config_flag }}

# ============================================================================
# Store Metadata
# ============================================================================

# show full metadata report for a store
[group('stores')]
metadata-show STORE_PATH:
    uv run python -m canvod.store_metadata.show {{ STORE_PATH }}

# show a specific metadata section (identity, creator, temporal, spatial, env, processing, summaries, validation, reproduce, uv, toml)
[group('stores')]
metadata-section STORE_PATH SECTION:
    uv run python -m canvod.store_metadata.show {{ STORE_PATH }} {{ SECTION }}

# validate store metadata against zarr conventions, ACDD, DataCite, STAC and FAIR;
# fails on a failure, not on recommendations, FAIR advice or warnings
[group('stores')]
metadata-validate STORE_PATH:
    uv run python -c "import sys; from pathlib import Path; from canvod.store_metadata import read_metadata, validate_all; from canvod.store_metadata.show import format_validation; meta = read_metadata(Path('{{ STORE_PATH }}')); print(format_validation(meta, Path('{{ STORE_PATH }}'))); sys.exit(1 if any(validate_all(meta, recommended=False).values()) else 0)"

# scan a directory for stores and print inventory table
[group('stores')]
metadata-inventory ROOT_DIR:
    uv run python -c "from pathlib import Path; from canvod.store_metadata import scan_stores; df = scan_stores(Path('{{ ROOT_DIR }}')); print(df)"

# extract pyproject.toml + uv.lock from a store for environment reproduction
[group('stores')]
metadata-extract-env STORE_PATH OUTPUT_DIR:
    uv run python -c "from pathlib import Path; from canvod.store_metadata import extract_env; p = extract_env(Path('{{ STORE_PATH }}'), Path('{{ OUTPUT_DIR }}')); print(f'Extracted to {p}. Run: cd {p} && uv sync --frozen')"

# run canvod-store-metadata tests
[group('stores')]
metadata-test:
    uv run pytest packages/canvod-store-metadata/tests/ -n auto --dist worksteal -v

# ============================================================================
# Utilities
# ============================================================================

# check if required development tools are installed
[group('setup')]
check-dev-tools:
    @bash scripts/check_dev_tools.sh

# setup the pre-commit hooks
[group('setup')]
hooks:
    uv run pre-commit install --hook-type pre-commit --hook-type commit-msg --hook-type pre-push --hook-type post-merge --hook-type post-commit --hook-type post-checkout

# ============================================================================
# uv venv and Dependency Management
# ============================================================================

# upgrade every locked package to its newest version and install them
[group('setup')]
venv-upgrade:
    uv lock --upgrade
    uv sync

# ============================================================================
# Release Management
# ============================================================================

# Lists the commits since each package's last release tag that touched its
# folder, to choose the versions of a release.
# show each package's version, last tag and commits since
[group('build and release')]
release-status:
    uv run --script scripts/release.py status

# Read-only: is the repository ready for `just release`? One line per check
# (✓ pass, ⚠ warning, ✗ fail): main and CI, the version and its increment,
# the submodule pointers, the demo notebook headers, the release notebook.
# Exits 1 on any ✗ (docs/RELEASING.md).
# check before releasing canvodpy 1.1.0: just release-check 1.1.0
[group('build and release')]
release-check VERSION:
    uv run --script scripts/release.py check {{VERSION}}

# Runs the tests, checks the choice (canvodpy always included, its
# increment at least the largest, ranges admit the new versions), writes the
# versions, canvodpy's pins, the changelogs, the citation files and uv.lock,
# and commits them on release/v<canvodpy version>; no tag (docs/RELEASING.md).
# prepare a release: just release canvod-store=1.1.0 canvodpy=1.1.0
[group('build and release')]
release +VERSIONS: test
    uv run --script scripts/release.py prepare {{VERSIONS}}

# Run on the merged release commit on main; does not push.
# tag every package version without a tag (canvod-store-v1.1.0, v1.1.0)
[group('build and release')]
tag-release:
    uv run --script scripts/release.py tag

# Run after tag-release, on the merged release commit on main: pushes its
# release tags that origin lacks, canvodpy's tag on its own first (more than
# three tags in one push start no workflow), with --no-follow-tags.
# push the release tags (v1.1.0 first, then the package tags)
[group('build and release')]
push-release-tags:
    uv run --script scripts/release.py push

# ============================================================================
# Build & Publish Recipes
# ============================================================================

# Build all packages (outputs to workspace root dist/)
[group('build and release')]
build-all:
    @echo "🔨 Building every workspace package..."
    @rm -rf dist/
    @mkdir -p dist/
    uv build --all-packages --out-dir dist/
    @echo "✅ Built $(ls dist/*.whl | wc -l | tr -d ' ') wheels to dist/"
    @ls -lh dist/*.whl

# print the current status of the project
[group('setup')]
status:
    @echo "canVODpy Monorepo"
    @echo "Running on: `uname`"

# clean all python build/compilation files and directories
[group('build and release')]
clean: clean-build clean-pyc clean-test

# remove build artifacts
[group('build and release')]
[private]
clean-build:
    rm -fr build/
    rm -fr _build/
    rm -fr dist/
    rm -fr .eggs/
    find . -name '*.egg-info' -exec rm -fr {} +
    find . -name '*.egg' -exec rm -f {} +

# remove Python file artifacts
[group('build and release')]
[private]
clean-pyc:
    find . -name '*.pyc' -exec rm -f {} +
    find . -name '*.pyo' -exec rm -f {} +
    find . -name '*~' -exec rm -f {} +
    find . -name '__pycache__' -exec rm -fr {} +

# remove test and coverage artifacts
[group('build and release')]
[private]
clean-test:
    rm -f .coverage
    rm -fr htmlcov/
    rm -fr .pytest_cache

# install all packages in workspace and ensure all git hooks are active
[group('setup')]
sync:
    uv sync
    uv run pre-commit install --hook-type pre-commit --hook-type commit-msg --hook-type pre-push --hook-type post-merge --hook-type post-commit --hook-type post-checkout

# update the submodules (demo + test_data) to their latest remote commits and commit the new
# pointers on the current feature branch (refused on main: pointers reach main through a PR)
[group('setup')]
update-submodules:
    @if [ "$(git branch --show-current)" = "main" ]; then echo "On main: switch to a feature branch first" >&2; exit 1; fi
    git submodule update --remote --merge demo
    git submodule update --remote --merge packages/canvod-readers/tests/test_data
    git add demo packages/canvod-readers/tests/test_data
    git diff --cached --quiet -- demo packages/canvod-readers/tests/test_data || git commit -m "chore: update submodule pointers (demo + test_data)" -- demo packages/canvod-readers/tests/test_data

# ============================================================================
# Version Management
# ============================================================================
# Note: Version management should be done at the package level
# Use: just build-package <package-name>
# Workspace root does not have a version

# [confirm("Do you really want to bump? (y/n)")]
# [private]
# prompt-confirm:

# bump the version, commit and add a tag <major|minor|patch|...>
# bump INCREMENT="patch": && tag
#     @uv version --bump {{ INCREMENT }} --dry-run
#     @just prompt-confirm
#     uv version --bump {{ INCREMENT }}

# tag the latest version
# tag VERSION=`uv version --short`:
#     git add pyproject.toml
#     git add uv.lock
#     git commit -m "Bumped version to {{VERSION}}"
#     git tag -a "v{{VERSION}}"
#     @echo "{{ GREEN }}{{ BOLD }}Version has been bumped to {{VERSION}}.{{ NORMAL }}"

# ============================================================================
# Building & Distribution
# ============================================================================

# build the source distribution and wheel file
[group('build and release')]
dist:
    uv build

# ============================================================================
# Per-Package Commands
# ============================================================================

# run check for a specific package (canvodpy or canvod-*)
[group('code quality')]
check-package PACKAGE:
    cd {{ if PACKAGE == "canvodpy" { "canvodpy" } else { "packages/" + PACKAGE } }} && uv run ruff check . --fix && uv run ruff format . && uv run ty check

# run tests for a specific package, e.g. canvod-readers (canvodpy: the umbrella package)
[group('tests')]
test-package PACKAGE:
    cd {{ if PACKAGE == "canvodpy" { "canvodpy" } else { "packages/" + PACKAGE } }} && uv run pytest -n auto --dist worksteal

# build a specific package
[group('build and release')]
build-package PACKAGE:
    cd {{ if PACKAGE == "canvodpy" { "canvodpy" } else { "packages/" + PACKAGE } }} && uv build

# ============================================================================
# Notebooks (marimo)
# ============================================================================

# list all marimo notebooks in demo/ (numbered files only -- excludes
# helper modules like _paths.py, _download.py, _live_store.py)
[group('notebooks')]
notebooks:
    @echo "{{ GREEN }}{{ BOLD }}Available notebooks:{{ NORMAL }}"
    @ls demo/[0-9]*.py | sed 's|demo/||' | sort

# check the format of the release notebooks (release-notes/); they are not
# run, since some cells only show code that needs the reader's own data
[group('notebooks')]
check-release-notes:
    uv run marimo check --strict release-notes/*.py

# open a marimo notebook for editing (e.g. just open-notebook grids_overview.py)
# uvx (not `uv run`) so this never touches the workspace venv/uv.lock --
# --sandbox installs the notebook's own PEP 723 deps into a throwaway venv
[group('notebooks')]
open-notebook NAME:
    uvx marimo edit --sandbox demo/{{ NAME }}

# run a marimo notebook as a read-only app (e.g. just app-notebook grids_overview.py)
[group('notebooks')]
app-notebook NAME:
    uvx marimo run --sandbox demo/{{ NAME }}

# start the hemisphere API server (run from repo root; see .icechunk_gridding_claude/RUNNING.md)
[group('notebooks')]
hemi-serve:
    CATALOG=.icechunk_gridding_claude/_out/catalog.json \
      uv run --with fastapi --with uvicorn --with xpublish \
      python .icechunk_gridding_claude/serve_hemisphere.py

# open the VOD hemisphere viewer notebook for interactive editing
[group('notebooks')]
hemi-view:
    uv run --with marimo --with plotly --with wigglystuff --with httpx \
      --with ipywidgets \
      marimo edit .icechunk_gridding_claude/view_vod_cube.py

# ============================================================================
# Documentation
# ============================================================================

# preview the documentation locally
[group('docs')]
docs:
    uv run zensical serve --open

# build the documentation
[group('docs')]
docs-build:
    uv run zensical build

# render the light and dark SVGs of every Typst diagram in docs/diagrams (needs typst)
[group('docs')]
diagrams:
    #!/usr/bin/env bash
    set -euo pipefail
    command -v typst >/dev/null || { echo "typst is not installed: https://github.com/typst/typst#installation" >&2; exit 1; }
    for src in docs/diagrams/*.typ; do
        for theme in light dark; do
            out="${src%.typ}-$theme.svg"
            typst compile --input theme="$theme" "$src" "$out"
            printf '\n' >> "$out"  # the end-of-file hook wants a final newline
        done
        echo "rendered ${src%.typ}-{light,dark}.svg"
    done

# check the language of the docs pages, README.md and CONTRIBUTING.md (Vale, Google style)
[group('docs')]
docs-lint *FILES="docs README.md CONTRIBUTING.md":
    uvx --from vale vale sync
    uvx --from vale vale {{ FILES }}

# check the language of the docs pages, README.md and CONTRIBUTING.md changed since BASE (Vale; what CI runs)
[group('docs')]
docs-lint-changed BASE="origin/main":
    #!/usr/bin/env bash
    set -euo pipefail
    files=$(git diff --name-only --diff-filter=d "{{ BASE }}...HEAD" -- 'docs/*.md' 'docs/**/*.md' README.md CONTRIBUTING.md)
    if [ -z "$files" ]; then echo "No docs pages, README.md or CONTRIBUTING.md changed since {{ BASE }}."; exit 0; fi
    uvx --from vale vale sync
    uvx --from vale vale $files

# build the demo data zips for Hugging Face from the test data (prints each sha256)
[group('reference stores')]
demo-archives OUT="dev/demo_archives" TEST_DATA="packages/canvod-readers/tests/test_data/valid":
    uv run --no-sync python scripts/build_demo_archives.py "{{ OUT }}" "{{ TEST_DATA }}"

# write the command-line reference page (docs/api/cli.md) from the --help texts
[group('docs')]
cli-docs:
    uv run python scripts/cli_docs.py

# check that the command-line reference page matches the --help texts
[group('docs')]
cli-docs-check:
    uv run python scripts/cli_docs.py --check

# write the settings reference page from the descriptions on the models
[group('docs')]
settings-docs:
    uv run python scripts/settings_docs.py

# check that the settings reference page matches the descriptions
[group('docs')]
settings-docs-check:
    uv run python scripts/settings_docs.py --check

# write the supported-signals page (docs/packages/readers/signals.md) from the constellation models
[group('docs')]
signals-docs:
    uv run python scripts/signals_docs.py

# check that the supported-signals page matches the constellation models
[group('docs')]
signals-docs-check:
    uv run python scripts/signals_docs.py --check

# check every link of the built docs site and of README.md (lychee; brew install lychee)
[group('docs')]
docs-links:
    @command -v lychee >/dev/null || { echo "lychee is not installed: brew install lychee" >&2; exit 1; }
    uv run zensical build --clean
    lychee --root-dir "$(pwd)/site" 'site/**/*.html' README.md


# deploy the documentation via GitHub Actions
[group('docs')]
docs-deploy:
    gh workflow run "Deploy Docs"

# ============================================================================
# Dependency Analysis
# ============================================================================

# dependencies between the packages, coupling per package (Markdown; fails on a dependency on a higher layer)
[group('dependencies')]
deps-report:
    @uv run --script scripts/analyze_dependencies.py --format report

# dependency graph of the packages, grouped by layer (Mermaid)
[group('dependencies')]
deps-mermaid:
    @uv run --script scripts/analyze_dependencies.py --format mermaid

# ============================================================================
# Initialization
# ============================================================================

# ============================================================================
# Danger Zone (destructive operations with confirmation)
# ============================================================================

# delete all log files
[group('danger zone')]
[confirm("This will delete ALL log files. Continue? (y/n)")]
danger-delete-logs:
    uv run python scripts/danger_zone.py delete-logs

# delete downloaded auxiliary data (SP3, CLK) and Zarr caches
[group('danger zone')]
[confirm("This will delete auxiliary data. Continue? (y/n)")]
danger-delete-aux:
    uv run python scripts/danger_zone.py delete-aux

# delete a specific Icechunk store (rinex or vod) for a site
[group('danger zone')]
[confirm("This will PERMANENTLY delete store data. Continue? (y/n)")]
danger-delete-store SITE STORE:
    uv run python scripts/danger_zone.py delete-store {{ SITE }} {{ STORE }}

# delete ALL Icechunk stores for a site
[group('danger zone')]
[confirm("This will PERMANENTLY delete ALL stores. Continue? (y/n)")]
danger-delete-all-stores SITE:
    uv run python scripts/danger_zone.py delete-all-stores {{ SITE }}

# ============================================================================
# Initialization
# ============================================================================

# initialize a git repo and add all files
[group('setup')]
init: sync
    git init --initial-branch=main
    git add .
    git commit -m "initial commit"
    @echo "{{ GREEN }}{{ BOLD }}Git has been initialized{{ NORMAL }}"
