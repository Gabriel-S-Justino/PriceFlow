"""Register the API modules on a shared Blueprint."""
from .api_common import bp
from . import dashboard, catalog, updates, items, exports  # noqa: F401

__all__ = ["bp"]
