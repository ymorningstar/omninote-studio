"""omninote-studio: LAN-accessible, source-grounded notebook studio."""

from .duck import TableStore
from .indexer import KnowledgeIndex
from .providers import PROVIDERS, Router
from .vault import Vault

__all__ = ["KnowledgeIndex", "PROVIDERS", "Router", "TableStore", "Vault"]
__version__ = "0.1.0"
