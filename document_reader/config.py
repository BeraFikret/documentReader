"""Ayar dosyasını (YAML/JSON ya da Python sözlüğü) okur ve doğrular.

Ayar iki bölümden oluşur:

sources:  okunacak belgeler (ad -> dosya yolu, isteğe bağlı tür)
fields:   çıkarılacak alanlar (ad -> hangi kaynaktan, nasıl bulunacağı)

Hatalı ayar, belge okunmaya başlamadan ConfigError ile durdurulur; böylece
yanlış yazılmış bir kalıp sessizce "null" sonuç üretmez.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SOURCE_TYPES = ("pdf", "csv", "txt")
VALUE_TYPES = {"str": str, "int": int, "float": float}
TRANSFORMS = {
    "upper": str.upper,
    "lower": str.lower,
    "strip": str.strip,
}
REF_RE = re.compile(r"^\{(\w+)\}$")


class ConfigError(ValueError):
    """Ayar dosyasında, belgeye bakmadan tespit edilebilen bir hata."""


@dataclass
class Source:
    name: str
    path: Path
    type: str
    delimiter: str = ","
    encoding: str = "utf-8-sig"


@dataclass
class TextField:
    """PDF veya TXT içinde düzenli ifadeyle aranan alan."""

    name: str
    source: str
    pattern: re.Pattern
    value_type: str = "str"
    transform: str | None = None
    pages: list[int] | None = None


@dataclass
class TableField:
    """CSV içinde bir sütundan okunan alan."""

    name: str
    source: str
    column: str
    where_column: str | None = None
    where_equals: str | None = None      # sabit değer
    where_field: str | None = None       # başka bir alanın değeri
    value_type: str = "str"
    transform: str | None = None


@dataclass
class Config:
    sources: dict[str, Source]
    fields: list[TextField | TableField] = field(default_factory=list)


def load_config(spec: str | Path | dict[str, Any], base_dir: str | Path | None = None) -> Config:
    """Dosya yolu ya da sözlükten Config üretir.

    Göreli belge yolları, ayar dosyasının bulunduğu klasöre göre çözülür
    (sözlük verildiyse base_dir'e, o da yoksa çalışma klasörüne göre).
    """
    if isinstance(spec, dict):
        raw = spec
        base = Path(base_dir) if base_dir else Path.cwd()
    else:
        path = Path(spec)
        if not path.exists():
            raise ConfigError(f"Ayar dosyası bulunamadı: {path}")
        text = path.read_text(encoding="utf-8")
        if path.suffix.lower() == ".json":
            raw = json.loads(text)
        else:
            import yaml

            raw = yaml.safe_load(text)
        base = Path(base_dir) if base_dir else path.parent
    if not isinstance(raw, dict):
        raise ConfigError("Ayar dosyası bir sözlük (anahtar: değer) olmalı.")
    return _parse(raw, base)


def _parse(raw: dict[str, Any], base: Path) -> Config:
    raw_sources = raw.get("sources")
    raw_fields = raw.get("fields")
    if not isinstance(raw_sources, dict) or not raw_sources:
        raise ConfigError("'sources' bölümü eksik ya da boş.")
    if not isinstance(raw_fields, dict) or not raw_fields:
        raise ConfigError("'fields' bölümü eksik ya da boş.")

    sources = {name: _parse_source(name, s, base) for name, s in raw_sources.items()}

    fields: list[TextField | TableField] = []
    seen: set[str] = set()
    for name, f in raw_fields.items():
        if not isinstance(f, dict):
            raise ConfigError(f"'{name}' alanının ayarı sözlük olmalı.")
        src_name = f.get("source")
        if src_name not in sources:
            raise ConfigError(
                f"'{name}' alanı bilinmeyen kaynağa bağlı: {src_name!r}. "
                f"Tanımlı kaynaklar: {', '.join(sources)}"
            )
        src = sources[src_name]
        value_type = f.get("type", "str")
        if value_type not in VALUE_TYPES:
            raise ConfigError(f"'{name}' alanının türü geçersiz: {value_type!r} "
                              f"(geçerli: {', '.join(VALUE_TYPES)})")
        transform = f.get("transform")
        if transform is not None and transform not in TRANSFORMS:
            raise ConfigError(f"'{name}' alanının dönüşümü geçersiz: {transform!r} "
                              f"(geçerli: {', '.join(TRANSFORMS)})")

        if src.type == "csv":
            fields.append(_parse_table_field(name, f, src_name, value_type, transform, seen))
        else:
            fields.append(_parse_text_field(name, f, src_name, value_type, transform))
        seen.add(name)

    return Config(sources=sources, fields=fields)


def _parse_source(name: str, s: Any, base: Path) -> Source:
    if isinstance(s, str):
        s = {"path": s}
    if not isinstance(s, dict) or "path" not in s:
        raise ConfigError(f"'{name}' kaynağı için 'path' gerekli.")
    path = Path(s["path"])
    if not path.is_absolute():
        path = base / path
    src_type = (s.get("type") or path.suffix.lstrip(".")).lower()
    if src_type not in SOURCE_TYPES:
        raise ConfigError(f"'{name}' kaynağının türü desteklenmiyor: {src_type!r} "
                          f"(desteklenen: {', '.join(SOURCE_TYPES)})")
    return Source(
        name=name,
        path=path,
        type=src_type,
        delimiter=s.get("delimiter", ","),
        encoding=s.get("encoding", "utf-8-sig"),
    )


def _parse_text_field(name, f, src_name, value_type, transform) -> TextField:
    pattern = f.get("pattern")
    if not pattern:
        raise ConfigError(f"'{name}' alanı için 'pattern' (düzenli ifade) gerekli.")
    flags = re.IGNORECASE if f.get("ignore_case", False) else 0
    try:
        compiled = re.compile(pattern, flags)
    except re.error as e:
        raise ConfigError(f"'{name}' alanının kalıbı hatalı: {e}") from e
    pages = f.get("pages")
    if pages is not None:
        if isinstance(pages, int):
            pages = [pages]
        if not all(isinstance(p, int) and p >= 1 for p in pages):
            raise ConfigError(f"'{name}' alanının 'pages' değeri 1'den başlayan sayılar olmalı.")
    return TextField(name, src_name, compiled, value_type, transform, pages)


def _parse_table_field(name, f, src_name, value_type, transform, seen) -> TableField:
    column = f.get("column")
    if not column:
        raise ConfigError(f"'{name}' alanı için 'column' (sütun adı) gerekli.")
    where = f.get("where")
    where_column = where_equals = where_field = None
    if where is not None:
        if not isinstance(where, dict) or "column" not in where or "equals" not in where:
            raise ConfigError(f"'{name}' alanının 'where' bölümü 'column' ve 'equals' içermeli.")
        where_column = where["column"]
        equals = str(where["equals"])
        ref = REF_RE.match(equals)
        if ref:
            where_field = ref.group(1)
            if where_field not in seen:
                raise ConfigError(
                    f"'{name}' alanı '{{{where_field}}}' alanına bakıyor ama o alan "
                    f"daha önce tanımlanmamış. Başvurulan alan listede önce gelmeli."
                )
        else:
            where_equals = equals
    return TableField(name, src_name, column, where_column, where_equals, where_field,
                      value_type, transform)
