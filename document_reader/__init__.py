"""documentReader: PDF (taranmış dahil), resim, TXT ve CSV belgelerinden değişkenleri
nereden okunduklarını göstererek çıkarır.

Kütüphane olarak kullanım:

    from document_reader import scan
    ir = scan("belge.pdf")            # ayarsız: değişkenleri kendiliğinden bulur
    ir["values"]["maliyet"]          # -> 12500.0

Hedefli (ayar dosyalı) mod:

    from document_reader import read_documents
    result = read_documents("config.yaml")
    result["values"]["screw_count"]   # -> 4
    result["sources"]["screw_count"]  # -> {"file": "spec.pdf", "page": 1, "quote": "..."}
"""

from .config import ConfigError, load_config
from .engine import read_documents
from .scan import render_template, scan

__all__ = ["scan", "render_template", "read_documents", "load_config", "ConfigError"]
__version__ = "0.3.0"
