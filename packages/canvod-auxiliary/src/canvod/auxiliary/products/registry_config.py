"""Configuration-based product registry with Pydantic validation."""

import difflib
import re
import string
import tomllib
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from canvod.utils.tools import YYYYDOY, removed

#: Every registry product file covers one day.
FILE_DURATION = "01D"


#: Fields a server path template may use: the GPS week of the day, its year,
#: and the file name with ``.gz``.
PATH_FIELDS = frozenset({"gps_week", "year", "file"})


def _check_path_template(template: str) -> str:
    """Refuse a path template with a field other than :data:`PATH_FIELDS`."""
    fields = {name for _, name, _, _ in string.Formatter().parse(template) if name}
    unknown = fields - PATH_FIELDS
    if unknown:
        msg = (
            f"Unknown field(s) {sorted(unknown)} in the path {template!r}; "
            f"a path may use {sorted(PATH_FIELDS)}"
        )
        raise ValueError(msg)
    if "file" not in fields:
        raise ValueError(f"The path {template!r} has no {{file}}")
    return template


class FtpServerConfig(BaseModel):
    """A server that hosts a product: FTP, FTPS or HTTPS.

    ``path`` is the file's path on this server, for a server laid out
    differently from the product's ``ftp_path`` (CODE's HTTPS server is
    laid out by year, ESA and NASA by GPS week). It may use the fields of
    :data:`PATH_FIELDS`.

    Notes
    -----
    This is a Pydantic `BaseModel`.
    """

    model_config = ConfigDict(extra="forbid")

    url: str = Field(pattern=r"^(ftps?|https)://")
    priority: int = Field(ge=1, le=100)
    description: str = ""
    requires_auth: bool = False
    path: str | None = Field(
        None, description="Path template on this server; default: the product's"
    )

    @field_validator("path")
    @classmethod
    def validate_path(cls, v: str | None) -> str | None:
        """Allow only the fields of :data:`PATH_FIELDS`."""
        return None if v is None else _check_path_template(v)


#: Product types the registry supports. Ultra-rapid products are issued
#: several times a day and are half predicted; their file names carry the
#: issue hour, which the readers do not handle.
PRODUCT_TYPES = ("final", "rapid")


class UnknownProductError(KeyError):
    """No registry product for the requested agency and product type."""

    def __str__(self) -> str:
        """Return the message without the quotes ``KeyError`` adds."""
        return str(self.args[0]) if self.args else ""


class ProductSpec(BaseModel):
    """
    Product specification with structural validation.

    A product is published as one SP3 and, if it has clocks, one CLK file
    per day. Agencies have changed the sampling of their files over the
    years, so ``sp3_samplings`` and ``clk_samplings`` list every sampling
    the product has been published with, in the order they are tried.

    Validates data structure only (fast). FTP availability is checked
    during download, and for the whole registry by
    ``python -m canvod.auxiliary.products.check`` (``just check-products``).

    Notes
    -----
    This is a Pydantic `BaseModel`.
    """

    model_config = ConfigDict(extra="forbid")

    agency_code: str = Field(
        min_length=3,
        max_length=3,
        pattern=r"^[A-Z]{3}$",
    )
    agency_name: str
    product_type: Literal["final", "rapid"]
    prefix: str = Field(
        min_length=9,
        max_length=10,
        pattern=r"^[A-Z0-9]+$",
    )
    sp3_samplings: list[str] = Field(min_length=1)
    clk_samplings: list[str] = Field(
        default_factory=list,
        description="Empty if the product publishes no clock files",
    )
    systems: str = Field(
        "",
        pattern=r"^[GRECJIS]*$",
        description="GNSS covered by the orbits (G, R, E, C, J, I, S)",
    )
    ftp_servers: list[FtpServerConfig]
    ftp_path_pattern: str
    description: str = ""

    @field_validator("ftp_path_pattern")
    @classmethod
    def validate_ftp_path_pattern(cls, v: str) -> str:
        """Allow only the fields of :data:`PATH_FIELDS`."""
        return _check_path_template(v)

    @field_validator("sp3_samplings", "clk_samplings")
    @classmethod
    def validate_samplings(cls, v: list[str]) -> list[str]:
        """Validate sampling codes such as ``05M`` or ``30S``."""
        for sampling in v:
            if not re.fullmatch(r"\d{2}[SMHD]", sampling):
                raise ValueError(f"Sampling must look like 05M or 30S: {sampling!r}")
        return v

    @model_validator(mode="before")
    @classmethod
    def _refuse_single_sampling(cls, data: object) -> object:
        if isinstance(data, dict) and (
            {"sampling_rate", "duration", "available_formats"} & data.keys()
        ):
            msg = (
                "The ProductSpec fields 'sampling_rate', 'duration' and "
                "'available_formats' were deprecated in v1.0.0 and removed in "
                "v2.0.0. Use 'sp3_samplings' and 'clk_samplings' (empty: no "
                "clock files) instead."
            )
            raise ValueError(msg)
        return data

    @field_validator("prefix")
    @classmethod
    def validate_prefix_matches_agency(cls, v: str, info) -> str:
        """Validate prefix starts with agency code."""
        if "agency_code" in info.data:
            agency = info.data["agency_code"]
            if not v.startswith(agency):
                raise ValueError(f"Prefix must start with agency code {agency}")
        return v

    @property
    def has_clock(self) -> bool:
        """Whether the product publishes CLK files."""
        return bool(self.clk_samplings)

    @property
    def available_formats(self) -> list[str]:
        """File formats the product publishes."""
        return ["SP3", "CLK"] if self.has_clock else ["SP3"]

    @property
    @removed(
        "ProductSpec.sampling_rate was deprecated in v1.0.0 and removed in v2.0.0. "
        "Use ProductSpec.sp3_samplings instead."
    )
    def sampling_rate(self) -> Any:
        """Removed in v2.0.0. Use ProductSpec.sp3_samplings instead."""

    @property
    @removed(
        "ProductSpec.duration was deprecated in v1.0.0 and removed in v2.0.0. Every "
        "registry product file covers one day ('01D')."
    )
    def duration(self) -> Any:
        """Removed in v2.0.0. Every registry product file covers one day ('01D')."""

    def server_url(self, server: FtpServerConfig, filename: str) -> str:
        """URL of a product file on one of the product's servers.

        Parameters
        ----------
        server : FtpServerConfig
            One of :attr:`ftp_servers`.
        filename : str
            One of :meth:`sp3_filenames` or :meth:`clk_filenames`; the day is
            read from it.

        Returns
        -------
        str
            The URL of the server's ``.gz`` copy, by ``server.path`` if the
            server has one, else by the product's path.
        """
        day = YYYYDOY.from_str(filename.split("_")[1][:7])
        path = (server.path or self.ftp_path_pattern).format(
            gps_week=day.gps_week, year=day.year, file=f"{filename}.gz"
        )
        return f"{server.url.rstrip('/')}{path}"

    def sp3_filenames(self, yyyydoy: str) -> list[str]:
        """SP3 file names for one day, in the order they are tried.

        Parameters
        ----------
        yyyydoy : str
            Day as ``YYYYDOY``.

        Returns
        -------
        list[str]
            One name per sampling, without the ``.gz`` of the server copy.
        """
        return [
            f"{self.prefix}_{yyyydoy}0000_{FILE_DURATION}_{s}_ORB.SP3"
            for s in self.sp3_samplings
        ]

    def clk_filenames(self, yyyydoy: str) -> list[str]:
        """CLK file names for one day, in the order they are tried.

        Parameters
        ----------
        yyyydoy : str
            Day as ``YYYYDOY``.

        Returns
        -------
        list[str]
            One name per sampling; empty if the product has no clocks.
        """
        return [
            f"{self.prefix}_{yyyydoy}0000_{FILE_DURATION}_{s}_CLK.CLK"
            for s in self.clk_samplings
        ]


class ProductRegistry:
    """Product registry loaded from TOML configuration.

    Allows users to:
    - Add custom products without editing code
    - Configure custom FTP servers
    - Override default products
    - Version control their configurations

    Parameters
    ----------
    config_path : Path, optional
        Path to products.toml (defaults to package location).
    """

    def __init__(self, config_path: Path | None = None):
        """Initialize registry from config file."""
        if config_path is None:
            # Default: package-provided config
            config_path = Path(__file__).parent / "products.toml"

        self.config_path = Path(config_path)
        self._products: dict[tuple[str, str], ProductSpec] = {}
        self._agencies: dict[str, str] = {}

        # Load configuration
        self._load_config()

    def _load_config(self) -> None:
        """Load products from TOML file with Pydantic validation."""
        if not self.config_path.exists():
            raise FileNotFoundError(
                f"Config not found: {self.config_path}\n"
                f"Expected location: {Path(__file__).parent / 'products.toml'}"
            )

        with open(self.config_path, "rb") as f:
            config = tomllib.load(f)

        # Load agency metadata
        self._agencies = config.get("agencies", {})

        # Load products with Pydantic validation
        for product_data in config.get("products", []):
            # Build ProductSpec with Pydantic validation
            spec = ProductSpec(
                agency_code=product_data["agency"],
                agency_name=self._agencies.get(
                    product_data["agency"], f"{product_data['agency']} Analysis Center"
                ),
                product_type=product_data["type"],
                prefix=product_data["prefix"],
                sp3_samplings=product_data["sp3_sampling"],
                clk_samplings=product_data["clk_sampling"],
                systems=product_data["systems"],
                ftp_servers=[
                    FtpServerConfig(**server)
                    for server in product_data.get("ftp_servers", [])
                ],
                ftp_path_pattern=product_data["ftp_path"],
                description=product_data.get("description", ""),
            )

            # Store by (agency, type) key
            key = (spec.agency_code, spec.product_type)
            self._products[key] = spec

    def get_product_spec(self, agency: str, product_type: str) -> ProductSpec:
        """Get product specification.

        Parameters
        ----------
        agency : str
            Agency code (e.g., "COD", "GFZ").
        product_type : str
            Product type ("final" or "rapid").

        Returns
        -------
        ProductSpec
            Product specification.

        Raises
        ------
        UnknownProductError
            If product not found (a ``KeyError``); the message names the
            closest products.
        """
        key = (agency.upper(), product_type.lower())

        if key not in self._products:
            raise UnknownProductError(self._unknown_product_message(*key))

        return self._products[key]

    def product_of_file(self, filename: str) -> ProductSpec:
        """Product of an SP3 or CLK file, from the prefix of its name.

        Parameters
        ----------
        filename : str
            File name, e.g. ``COD0OPSRAP_20250010000_01D_05M_ORB.SP3``.

        Returns
        -------
        ProductSpec
            The registry product with that prefix.

        Raises
        ------
        UnknownProductError
            If no registry product has the prefix.
        """
        prefix = filename.split("_", 1)[0].upper()
        for spec in self._products.values():
            if spec.prefix == prefix:
                return spec
        msg = (
            f"No registry product has the file name prefix {prefix!r} "
            f"({filename}). Prefixes: "
            + ", ".join(sorted(s.prefix for s in self._products.values()))
            + f"\nTo add a product, edit: {self.config_path}"
        )
        raise UnknownProductError(msg)

    def _unknown_product_message(self, agency: str, product_type: str) -> str:
        """Name the products closest to an unknown agency/product type."""
        lines = [f"Product not found: {agency}/{product_type}"]
        agencies = self.list_agencies()
        if agency in agencies:
            types = self.get_products_for_agency(agency)
            lines.append(f"{agency} publishes: {', '.join(types)}")
        else:
            match = difflib.get_close_matches(agency, agencies, n=1)
            if match:
                lines.append(f"Did you mean agency '{match[0]}'?")
        if product_type not in PRODUCT_TYPES:
            lines.append(
                f"Product types: {', '.join(PRODUCT_TYPES)} (ultra-rapid, "
                "real-time and near-real-time products are not supported)"
            )
        lines.append(
            "Available products: "
            + ", ".join(f"{ag}/{pt}" for ag, pt in self.list_products())
        )
        lines.append(f"To add a product, edit: {self.config_path}")
        return "\n".join(lines)

    def list_agencies(self) -> list[str]:
        """List all registered agencies."""
        return sorted(set(agency for agency, _ in self._products.keys()))

    def list_products(self) -> list[tuple[str, str]]:
        """List all registered (agency, product_type) combinations."""
        return sorted(self._products.keys())

    def get_products_for_agency(self, agency: str) -> list[str]:
        """Get all product types for an agency."""
        agency_upper = agency.upper()
        return sorted(
            product_type
            for (ag, product_type) in self._products.keys()
            if ag == agency_upper
        )

    def get_agency_name(self, agency: str) -> str:
        """Get full agency name."""
        return self._agencies.get(agency.upper(), f"{agency.upper()} Analysis Center")


# Global registry instance (lazy-loaded)
_registry: ProductRegistry | None = None


def get_registry(config_path: Path | None = None) -> ProductRegistry:
    """Get global registry instance.

    Parameters
    ----------
    config_path : Path, optional
        Optional custom config path.

    Returns
    -------
    ProductRegistry
        Global registry instance.
    """
    global _registry

    if _registry is None or config_path is not None:
        _registry = ProductRegistry(config_path)

    return _registry


# Convenience functions
def get_product_spec(agency: str, product_type: str) -> ProductSpec:
    """Get product spec from global registry."""
    return get_registry().get_product_spec(agency, product_type)


def check_product(agency: str, product_type: str, fetch_clock: bool) -> ProductSpec:
    """Check the configured product before any file is downloaded.

    Parameters
    ----------
    agency : str
        Agency code, ``processing.aux_data.agency``.
    product_type : str
        ``processing.aux_data.product_type``.
    fetch_clock : bool
        ``processing.aux_data.fetch_clock``.

    Returns
    -------
    ProductSpec
        The product.

    Raises
    ------
    UnknownProductError
        If the registry has no such product; the message names the closest.
    ValueError
        If clocks are to be fetched but the product publishes none.
    """
    spec = get_product_spec(agency, product_type)
    if fetch_clock and not spec.has_clock:
        msg = (
            f"{spec.agency_code}/{spec.product_type} publishes no clock files, "
            "but processing.aux_data.fetch_clock is true. Set it to false, or "
            "choose a product with clocks."
        )
        raise ValueError(msg)
    return spec


def list_agencies() -> list[str]:
    """List agencies from global registry."""
    return get_registry().list_agencies()


def list_products() -> list[tuple[str, str]]:
    """List all products from global registry."""
    return get_registry().list_products()


def get_products_for_agency(agency: str) -> list[str]:
    """Get products for agency from global registry."""
    return get_registry().get_products_for_agency(agency)


def get_agency_name(agency: str) -> str:
    """Get full agency name from global registry."""
    return get_registry().get_agency_name(agency)
