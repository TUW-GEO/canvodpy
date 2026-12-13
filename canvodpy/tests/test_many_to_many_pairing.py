"""A run with several canopy and several reference receivers (#700).

Each reference is paired with both canopies (``paired_canopies: all``), so
the run has four pairs: four VOD analyses and four reference groups in the
GNSS store. The second canopy reads the files of the test data's reference
receiver and the second reference those of its canopy receiver, so the two
canopies stand at different positions (about 500 m apart).
"""

from __future__ import annotations

from itertools import product
from pathlib import Path

import numpy as np
import pytest
import xarray as xr
from synthetic_days import day_files

from canvod.config.models import ReceiverConfig, VodAnalysisConfig
from canvod.store import MyIcechunkStore
from canvod.store.day_blocks import load_group
from canvod.utils import testing

pytestmark = pytest.mark.integration

DAY = "2025001"
CANOPIES = ("canopy_01", "canopy_02")
REFERENCES = ("reference_01", "reference_02")
PAIRS = tuple(product(CANOPIES, REFERENCES))
# The folder of the test data each receiver reads, and the receiver part
# of its canonical file names (discovery takes the receiver from it).
SOURCES = {
    "canopy_01": ("02_canopy/01_GNSS/01_raw", "ROSA01"),
    "canopy_02": ("01_reference/01_GNSS/01_raw", "ROSA02"),
    "reference_01": ("01_reference/01_GNSS/01_raw", "ROSR01"),
    "reference_02": ("02_canopy/01_GNSS/01_raw", "ROSR02"),
}


def _analysis(canopy: str, reference: str) -> str:
    return f"{canopy}_vs_{reference}"


def _site_data(root: Path) -> Path:
    """One folder per receiver, holding the files of its source."""
    for receiver, (source, name) in SOURCES.items():
        target = root / receiver / DAY[2:]
        target.mkdir(parents=True)
        for f in day_files(DAY, source, root / "unused"):
            (target / f"{name}{f.name[6:]}").symlink_to(f)
    return root


def _run(config, stores: Path, pairs, file_pairing: str = "complete"):
    """Run the day with the receivers and VOD analyses of ``pairs``."""
    from canvodpy import Site

    canopies = sorted({c for c, _ in pairs})
    references = sorted({r for _, r in pairs})
    receivers = {c: ReceiverConfig(type="canopy", directory=c) for c in canopies}
    for reference in references:
        paired = [c for c, r in pairs if r == reference]
        receivers[reference] = ReceiverConfig(
            type="reference",
            directory=reference,
            paired_canopies="all" if paired == list(CANOPIES) else paired,
        )
    site = config.sites.sites[testing.SITE_KEY]
    site.receivers = receivers
    site.vod_analyses = {
        _analysis(c, r): VodAnalysisConfig(canopy_receiver=c, reference_receiver=r)
        for c, r in pairs
    }
    config.processing.storage.stores_root_dir = stores
    config.processing.params.file_pairing = file_pairing
    config.processing.params.receiver_position_mode = "shared"

    run_site = Site(testing.SITE_KEY)
    with run_site.pipeline(n_workers=2) as pipeline:
        units = list(pipeline.run(DAY, DAY))
    assert pipeline.failed_receiver_days == ()
    return run_site, units


@pytest.fixture
def config(rosalia_site, tmp_path):
    config, _ = rosalia_site
    site = config.sites.sites[testing.SITE_KEY]
    site.gnss_site_data_root = str(_site_data(tmp_path / "data"))
    return config


def _vod(site, canopy: str, reference: str) -> xr.Dataset:
    with site.vod_store.readonly_session("main") as session:
        return load_group(
            session.store,
            f"tau_omega/{_analysis(canopy, reference)}",
            drop_empty=True,
        ).load()


@pytest.mark.parametrize("file_pairing", ["complete", "paired"])
def test_every_pair_gets_its_reference_group_and_its_vod(
    config, tmp_path, file_pairing
) -> None:
    site, units = _run(config, tmp_path / "stores", PAIRS, file_pairing)

    reference_groups = {f"{r}_{c}" for c, r in PAIRS}
    gnss = MyIcechunkStore(site.gnss_store.store_path, store_type="gnss_store")
    assert set(gnss.list_groups()) == set(CANOPIES) | reference_groups
    (stored,) = [unit.days[DAY] for unit in units]
    assert sorted(stored) == sorted(set(CANOPIES) | reference_groups)

    # Each canopy is written once: one row per file in its log book.
    n_files = len(day_files(DAY, SOURCES["canopy_01"][0], tmp_path / "unused"))
    with gnss.readonly_session("main") as session:
        for canopy in CANOPIES:
            rows = gnss.read_metadata_table(session, canopy)
            assert rows.height == n_files, canopy
            assert rows["rinex_hash"].n_unique() == n_files, canopy

    assert site.vod_store.list_data_groups() == sorted(
        f"tau_omega/{_analysis(c, r)}" for c, r in PAIRS
    )
    for canopy, reference in PAIRS:
        assert np.isfinite(_vod(site, canopy, reference)["VOD"]).any()


def test_each_reference_group_takes_the_position_of_its_canopy(
    config, tmp_path
) -> None:
    site, _ = _run(config, tmp_path / "stores", PAIRS)

    gnss = MyIcechunkStore(site.gnss_store.store_path, store_type="gnss_store")
    canopies = {c: gnss.read_group(c, drop_empty=True) for c in CANOPIES}
    # The canopies stand at different positions: their angles differ.
    first, second = xr.align(*canopies.values(), join="inner")
    both = np.isfinite(first["theta"]) & np.isfinite(second["theta"])
    assert both.sum() > 1000
    assert not np.allclose(first["theta"].values[both], second["theta"].values[both])

    for canopy, reference in PAIRS:
        group = gnss.read_group(f"{reference}_{canopy}", drop_empty=True)
        own, group = xr.align(canopies[canopy], group, join="inner")
        both = np.isfinite(own["theta"]) & np.isfinite(group["theta"])
        assert both.sum() > 1000, (canopy, reference)
        for angle in ("theta", "phi"):
            np.testing.assert_allclose(
                group[angle].values[both],
                own[angle].values[both],
                atol=1e-9,
                err_msg=f"{reference}_{canopy} {angle}",
            )


def test_each_pair_has_the_vod_of_the_pair_run_alone(config, tmp_path) -> None:
    site, _ = _run(config, tmp_path / "together", PAIRS)
    together = {pair: _vod(site, *pair) for pair in PAIRS}

    for pair in PAIRS:
        alone_site, _ = _run(config, tmp_path / "_".join(pair), [pair])
        alone = _vod(alone_site, *pair)
        xr.testing.assert_identical(together[pair]["VOD"], alone["VOD"])
