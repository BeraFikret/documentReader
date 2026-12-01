"""documentReader: PDF, TXT ve CSV belgelerinden, ayar dosyasında tanımlanan
alanları nereden okunduklarını göstererek çıkarır.

Kütüphane olarak kullanım:

    from document_reader import read_documents
    result = read_documents("config.yaml")
    result["values"]["screw_count"]   # -> 4
    result["sources"]["screw_count"]  # -> {"file": "spec.pdf", "page": 1, "quote": "..."}
"""

from .config import ConfigError, load_config
from .engine import read_documents

__all__ = ["read_documents", "load_config", "ConfigError"]
__version__ = "0.2.0"
