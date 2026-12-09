"""Names removed in v2.0.0 raise RemovedError naming their replacement (ADR 0027)."""

from __future__ import annotations

import importlib
from typing import Any

import pytest

from canvod.utils.tools import RemovedError

#: (module, name, removed argument or None, version that deprecated it,
#: part of the message that names the replacement)
REMOVED = [
    (
        "canvod.auxiliary.augmentation",
        "AugmentationContext",
        None,
        "v1.0.0",
        "Write a `canvod.ops.Op` and run it in a",
    ),
    (
        "canvod.auxiliary.augmentation",
        "AugmentationStep",
        None,
        "v1.0.0",
        "Write a `canvod.ops.Op` and run it in a",
    ),
    (
        "canvod.auxiliary.augmentation",
        "SphericalCoordinateAugmentation",
        None,
        "v1.0.0",
        "`canvod.auxiliary.position.add_spherical_coords_to_dataset`",
    ),
    (
        "canvod.auxiliary.augmentation",
        "ClockCorrectionAugmentation",
        None,
        "v1.0.0",
        "It left the data unchanged",
    ),
    (
        "canvod.auxiliary.augmentation",
        "AuxDataAugmenter",
        None,
        "v1.0.0",
        "`canvod.auxiliary.position.add_spherical_coords_to_dataset`",
    ),
    (
        "canvod.auxiliary.augmentation",
        "example_basic_augmentation",
        None,
        "v1.0.0",
        "`canvod.auxiliary.position.add_spherical_coords_to_dataset`",
    ),
    (
        "canvod.auxiliary.augmentation",
        "example_custom_augmentation_step",
        None,
        "v1.0.0",
        "`canvod.auxiliary.position.add_spherical_coords_to_dataset`",
    ),
    (
        "canvod.auxiliary.augmentation",
        "example_augmentation_pipeline",
        None,
        "v1.0.0",
        "`canvod.auxiliary.position.add_spherical_coords_to_dataset`",
    ),
    (
        "canvod.auxiliary.augmentation",
        "example_integration_with_icechunk",
        None,
        "v1.0.0",
        "`canvod.auxiliary.position.add_spherical_coords_to_dataset`",
    ),
    (
        "canvod.auxiliary.augmentation",
        "example_adding_custom_steps",
        None,
        "v1.0.0",
        "`canvod.auxiliary.position.add_spherical_coords_to_dataset`",
    ),
    (
        "canvod.auxiliary.core.base",
        "AuxFile.generate_filename_based_on_type",
        None,
        "v1.0.0",
        "AuxFile.candidate_filenames()",
    ),
    (
        "canvod.auxiliary.interpolation.interpolator",
        "Sp3Config.__init__",
        "use_velocities",
        "v1.1.0",
        "It had no effect",
    ),
    (
        "canvod.auxiliary.interpolation.interpolator",
        "Sp3Config.__init__",
        "fallback_method",
        "v1.1.0",
        "It had no effect",
    ),
    (
        "canvod.auxiliary.products.registry_config",
        "ProductSpec.sampling_rate",
        None,
        "v1.0.0",
        "ProductSpec.sp3_samplings",
    ),
    (
        "canvod.auxiliary.products.registry_config",
        "ProductSpec.duration",
        None,
        "v1.0.0",
        "Every registry product file covers one day",
    ),
]


def _use(module: str, qualname: str, argument: str | None) -> Any:
    """Call, instantiate or read the removed name, or pass its argument."""
    owner: Any = importlib.import_module(module)
    *path, name = qualname.split(".")
    for part in path:
        owner = getattr(owner, part)
    raw = vars(owner)[name] if path else getattr(owner, name)
    kwargs = {argument: True} if argument else {}
    if isinstance(raw, property):
        return raw.fget(None)
    if isinstance(raw, classmethod):
        return raw.__func__(owner, **kwargs)
    if path:
        return raw(None, **kwargs)
    return raw(**kwargs)


@pytest.mark.parametrize(
    ("module", "qualname", "argument", "version", "replacement"),
    REMOVED,
    ids=[f"{q}({a})" if a else q for _, q, a, _, _ in REMOVED],
)
def test_a_removed_name_names_its_replacement(
    module: str, qualname: str, argument: str | None, version: str, replacement: str
) -> None:
    with pytest.raises(RemovedError) as info:
        _use(module, qualname, argument)
    message = str(info.value)
    assert f"deprecated in {version} and removed in v2.0.0" in message
    assert replacement in message


@pytest.mark.parametrize("field", ["sampling_rate", "duration", "available_formats"])
def test_a_removed_product_field_names_its_replacement(field: str) -> None:
    from canvod.auxiliary.products.registry_config import ProductSpec

    with pytest.raises(ValueError, match=r"deprecated in v1\.0\.0 .*sp3_samplings"):
        ProductSpec.model_validate({field: "05M"})
