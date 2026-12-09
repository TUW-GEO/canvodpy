"""Stubs of the augmentation framework, removed in v2.0.0.

Spherical coordinates: `canvod.auxiliary.position.add_spherical_coords_to_dataset`;
other steps: a `canvod.ops.Op` in a `canvod.ops.Pipeline`.
"""

from typing import Any

from canvod.utils.tools import removed


@removed(
    "`AugmentationContext` was deprecated in v1.0.0 and removed in v2.0.0. Write a "
    "`canvod.ops.Op` and run it in a `canvod.ops.Pipeline` instead."
)
class AugmentationContext:
    """Removed in v2.0.0. Write a `canvod.ops.Op` and run it in a
    `canvod.ops.Pipeline` instead.
    """


@removed(
    "`AugmentationStep` was deprecated in v1.0.0 and removed in v2.0.0. Write a "
    "`canvod.ops.Op` and run it in a `canvod.ops.Pipeline` instead."
)
class AugmentationStep:
    """Removed in v2.0.0. Write a `canvod.ops.Op` and run it in a
    `canvod.ops.Pipeline` instead.
    """


@removed(
    "`SphericalCoordinateAugmentation` was deprecated in v1.0.0 and removed in "
    "v2.0.0. Use `canvod.auxiliary.position.add_spherical_coords_to_dataset` instead."
)
class SphericalCoordinateAugmentation:
    """Removed in v2.0.0. Use
    `canvod.auxiliary.position.add_spherical_coords_to_dataset` instead.
    """


@removed(
    "`ClockCorrectionAugmentation` was deprecated in v1.0.0 and removed in v2.0.0. It"
    " left the data unchanged; drop it."
)
class ClockCorrectionAugmentation:
    """Removed in v2.0.0. It left the data unchanged; drop it."""


@removed(
    "`AuxDataAugmenter` was deprecated in v1.0.0 and removed in v2.0.0. Use "
    "`canvod.auxiliary.position.add_spherical_coords_to_dataset` instead."
)
class AuxDataAugmenter:
    """Removed in v2.0.0. Use
    `canvod.auxiliary.position.add_spherical_coords_to_dataset` instead.
    """


"""
Example usage of the Augmentation Framework

Demonstrates:
1. Creating an augmentation pipeline
2. Augmenting RINEX datasets with spherical coordinates
3. Using default and custom augmentation steps
4. Caching receiver position across multiple files

"""


@removed(
    "`example_basic_augmentation` was deprecated in v1.0.0 and removed in v2.0.0. Use"
    " `canvod.auxiliary.position.add_spherical_coords_to_dataset` instead."
)
def example_basic_augmentation(*args: Any, **kwargs: Any) -> Any:
    """Removed in v2.0.0. Use
    `canvod.auxiliary.position.add_spherical_coords_to_dataset` instead.
    """

    # Load a RINEX dataset (example - replace with actual dataset)
    # rinex_ds = xr.open_dataset('/path/to/rinex.nc')

    # Augment the dataset
    # augmented_ds = augmenter.augment_dataset(
    #     rinex_ds,
    #     receiver_type='canopy',
    #     compute_receiver_position=True
    # )

    # print(f"\nOriginal variables: {list(rinex_ds.data_vars)}")
    # print(f"Augmented variables: {list(augmented_ds.data_vars)}")
    # print(f"\nNew variables added: phi, theta, r")
    # print(f"  phi (azimuth): {augmented_ds.phi.attrs}")
    # print(f"  theta (polar angle): {augmented_ds.theta.attrs}")
    # print(f"  r (distance): {augmented_ds.r.attrs}")


@removed(
    "`example_custom_augmentation_step` was deprecated in v1.0.0 and removed in "
    "v2.0.0. Use `canvod.auxiliary.position.add_spherical_coords_to_dataset` instead."
)
def example_custom_augmentation_step(*args: Any, **kwargs: Any) -> Any:
    """Removed in v2.0.0. Use
    `canvod.auxiliary.position.add_spherical_coords_to_dataset` instead.
    """


@removed(
    "`example_augmentation_pipeline` was deprecated in v1.0.0 and removed in v2.0.0. "
    "Use `canvod.auxiliary.position.add_spherical_coords_to_dataset` instead."
)
def example_augmentation_pipeline(*args: Any, **kwargs: Any) -> Any:
    """Removed in v2.0.0. Use
    `canvod.auxiliary.position.add_spherical_coords_to_dataset` instead.
    """

    # Save augmented dataset
    # augmented_ds.to_netcdf(rinex_file.replace('.nc', '_augmented.nc'))


@removed(
    "`example_integration_with_icechunk` was deprecated in v1.0.0 and removed in "
    "v2.0.0. Use `canvod.auxiliary.position.add_spherical_coords_to_dataset` instead."
)
def example_integration_with_icechunk(*args: Any, **kwargs: Any) -> Any:
    """Removed in v2.0.0. Use
    `canvod.auxiliary.position.add_spherical_coords_to_dataset` instead.
    """


@removed(
    "`example_adding_custom_steps` was deprecated in v1.0.0 and removed in v2.0.0. "
    "Use `canvod.auxiliary.position.add_spherical_coords_to_dataset` instead."
)
def example_adding_custom_steps(*args: Any, **kwargs: Any) -> Any:
    """Removed in v2.0.0. Use
    `canvod.auxiliary.position.add_spherical_coords_to_dataset` instead.
    """


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("AUGMENTATION FRAMEWORK EXAMPLES")
    print("=" * 60)

    example_basic_augmentation()
    example_custom_augmentation_step()
    example_augmentation_pipeline()
    example_integration_with_icechunk()
    example_adding_custom_steps()

    print("\n" + "=" * 60)
    print("Examples complete!")
    print("=" * 60)
