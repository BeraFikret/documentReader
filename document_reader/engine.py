"""Ayara göre belgeleri okuyup her alanı kaynağıyla birlikte çözer.

Kurallar:
- Bulunamayan, okunamayan ya da belirsiz olan alan için tahmin yapılmaz; değer None olur.
- Her bulunan değerin yanında kaynağı (dosya + sayfa/satır + gerçek alıntı) verilir.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .config import (
    TRANSFORMS,
    VALUE_TYPES,
    Config,
    TableField,
    TextField,
    load_config,
)
from .readers import CsvTable, read_csv, read_pdf_lines, read_txt_lines


def read_documents(config: str | Path | dict[str, Any] | Config,
                   base_dir: str | Path | None = None,
                   overrides: dict[str, str | Path] | None = None) -> dict[str, Any]:
    """Kütüphane olarak kullanım için ana giriş noktası.

    config:    ayar dosyası yolu, sözlük ya da hazır Config
    overrides: kaynak adı -> başka dosya yolu (aynı ayarı farklı belgelerle çalıştırmak için)

    Dönen sözlük:
        values:   alan adı -> değer (bulunamazsa None)
        sources:  alan adı -> kaynak bilgisi (bulunamazsa None)
        missing:  bulunamayan alanların listesi
        warnings: belge açılamadı, belirsiz eşleşme gibi açıklamalar
    """
    cfg = config if isinstance(config, Config) else load_config(config, base_dir)
    if overrides:
        for name, path in overrides.items():
            if name not in cfg.sources:
                raise KeyError(f"Bilinmeyen kaynak: {name}")
            cfg.sources[name].path = Path(path)

    warnings: list[str] = []
    loaded: dict[str, Any] = {}
    for name, src in cfg.sources.items():
        try:
            if not src.path.exists():
                raise FileNotFoundError(src.path)
            if src.type == "pdf":
                loaded[name] = read_pdf_lines(src.path)
            elif src.type == "txt":
                loaded[name] = read_txt_lines(src.path, src.encoding)
            else:
                loaded[name] = read_csv(src.path, src.delimiter, src.encoding)
        except Exception as e:  # okunamayan belge, alanlarını None bırakır
            loaded[name] = None
            warnings.append(f"'{name}' kaynağı okunamadı ({src.path.name}): {type(e).__name__}: {e}")

    values: dict[str, Any] = {}
    sources: dict[str, Any] = {}
    for f in cfg.fields:
        src = cfg.sources[f.source]
        data = loaded[f.source]
        found = None
        if data is not None:
            if isinstance(f, TextField):
                found = _resolve_text(f, data, src.path.name)
            else:
                found = _resolve_table(f, data, src.path.name, values, warnings)
        if found is None:
            values[f.name], sources[f.name] = None, None
        else:
            values[f.name], sources[f.name] = found

    return {
        "values": values,
        "sources": sources,
        "missing": [k for k, v in values.items() if v is None],
        "warnings": warnings,
    }


def _convert(raw: str, value_type: str, transform: str | None):
    raw = raw.strip()
    if not raw:
        return None
    if transform:
        raw = TRANSFORMS[transform](raw)
    try:
        return VALUE_TYPES[value_type](raw)
    except ValueError:
        return None


def _match_value(m) -> str:
    # Öncelik: "value" adlı grup > ilk grup > eşleşmenin tamamı
    if "value" in m.re.groupindex:
        return m.group("value") or ""
    if m.re.groups:
        return m.group(1) or ""
    return m.group(0)


def _resolve_text(f: TextField, lines, file_name: str):
    for page, line in lines:
        if f.pages and page not in f.pages:
            continue
        m = f.pattern.search(line)
        if not m:
            continue
        value = _convert(_match_value(m), f.value_type, f.transform)
        if value is None:
            continue
        return value, {"file": file_name, "page": page, "quote": line}
    return None


def _resolve_table(f: TableField, table: CsvTable, file_name: str,
                   values: dict[str, Any], warnings: list[str]):
    if f.column not in table.header:
        warnings.append(f"'{f.name}': '{file_name}' içinde '{f.column}' sütunu yok.")
        return None

    rows = table.rows
    if f.where_column is not None:
        if f.where_column not in table.header:
            warnings.append(f"'{f.name}': '{file_name}' içinde '{f.where_column}' sütunu yok.")
            return None
        target = values.get(f.where_field) if f.where_field else f.where_equals
        if target is None:
            return None  # bağlı olduğu alan bulunamadı; tahmin yok
        target = str(target).casefold()
        rows = [r for r in rows if r.cells.get(f.where_column, "").casefold() == target]
    elif len(rows) > 1:
        warnings.append(f"'{f.name}': '{file_name}' birden çok kayıt içeriyor; "
                        f"hangisinin kullanılacağı için 'where' tanımlayın.")
        return None

    if not rows:
        return None
    row = rows[0]
    value = _convert(row.cells.get(f.column, ""), f.value_type, f.transform)
    if value is None:
        return None
    return value, {"file": file_name, "row": row.row, "column": f.column, "quote": row.raw}
