"""Native KQL adapter for local emulator correctness tests."""

from cvf_iotql.backends.kql.config import KustoSettings, load_kusto_settings
from cvf_iotql.backends.kql.execution import KustoBackend

__all__ = ["KustoBackend", "KustoSettings", "load_kusto_settings"]
