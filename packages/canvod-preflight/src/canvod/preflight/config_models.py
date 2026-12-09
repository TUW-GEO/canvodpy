"""Removed in v2.0.0: the module ``canvod.preflight.config_models`` (ADR 0027).

Importing this module raises ``RemovedError``. Use naming recipes (canvod-filemap) instead.
"""

from canvod.utils.tools import RemovedError

raise RemovedError(
    "canvod.preflight.config_models, the naming settings (SiteNamingConfig, ReceiverNamingConfig, DirectoryLayout), was deprecated in v1.0.0 and "
    "removed in v2.0.0. Use naming recipes (canvod-filemap) instead."
)
