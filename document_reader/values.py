"""Metin halindeki bir değeri makinenin anlayacağı türe çevirir.

"12.500,00 TL" -> {"type": "money", "value": 12500.0, "unit": "TRY"}
"%20"          -> {"type": "percent", "value": 0.2}
"15.11.2026"   -> {"type": "date", "value": "2026-11-15"}
"3,5 kg"       -> {"type": "number", "value": 3.5, "unit": "kg"}
"Evet"         -> {"type": "bool", "value": true}
diğer          -> {"type": "text", "value": "..."}

Sayı biçimi yerele göre çözülür: "tr" (12.500,75) ya da "en" (12,500.75).
Her iki ayraç birlikte geçiyorsa yerelden bağımsız olarak sondaki ondalıktır.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

CURRENCIES = {
    "tl": "TRY", "₺": "TRY", "try": "TRY", "ytl": "TRY",
    "$": "USD", "usd": "USD", "dolar": "USD",
    "€": "EUR", "eur": "EUR", "euro": "EUR", "avro": "EUR",
    "£": "GBP", "gbp": "GBP", "sterlin": "GBP",
}
TRUE_WORDS = {"evet", "var", "true", "yes", "doğru", "dogru"}
FALSE_WORDS = {"hayır", "hayir", "yok", "false", "no", "yanlış", "yanlis"}

NUM = r"[-+]?\d[\d.,' ]*\d|[-+]?\d"
CUR_SYMBOLS = r"₺|\$|€|£"
CUR_WORDS = r"TL|TRY|YTL|USD|EUR|GBP|dolar|euro|avro|sterlin"

MONEY_RE = re.compile(
    rf"^(?:(?P<pre>{CUR_SYMBOLS})\s*)?(?P<num>{NUM})\s*(?:(?P<post>{CUR_SYMBOLS}|{CUR_WORDS})\.?)?$",
    re.IGNORECASE,
)
PERCENT_RE = re.compile(rf"^(?:%\s*(?P<a>{NUM})|(?P<b>{NUM})\s*%)$")
UNIT_RE = re.compile(rf"^(?P<num>{NUM})\s*(?P<unit>[^\W\d_][\w/²³°.]{{0,11}})$")
DATE_DMY = re.compile(r"^(?P<d>\d{1,2})(?P<sep>[./-])(?P<m>\d{1,2})(?P=sep)(?P<y>\d{4})$")
DATE_YMD = re.compile(r"^(?P<y>\d{4})-(?P<m>\d{2})-(?P<d>\d{2})$")
TIME_RE = re.compile(r"^(?P<h>\d{1,2})[:.](?P<mi>\d{2})(?:[:.](?P<s>\d{2}))?$")


def parse_number(text: str, locale: str = "tr") -> float | int | None:
    s = text.strip().replace(" ", "").replace("'", "")
    if not re.fullmatch(r"[-+]?[\d.,]+", s) or not re.search(r"\d", s):
        return None
    sign = -1 if s.startswith("-") else 1
    s = s.lstrip("+-")
    dot, comma = "." in s, "," in s
    dec_sep = "," if locale == "tr" else "."
    thou_sep = "." if locale == "tr" else ","

    if dot and comma:
        dec_sep = "," if s.rfind(",") > s.rfind(".") else "."
        thou_sep = "." if dec_sep == "," else ","
    elif dot or comma:
        sep = "." if dot else ","
        parts = s.split(sep)
        if len(parts) > 2:
            thou_sep, dec_sep = sep, None          # 1.250.000 -> binlik
        elif len(parts[1]) == 3 and sep == thou_sep:
            dec_sep = None                          # 12.500 (tr) -> binlik
        else:
            dec_sep, thou_sep = sep, None           # 12,5 / 1250.50 -> ondalık
    if thou_sep:
        groups = s.split(dec_sep)[0].split(thou_sep) if dec_sep else s.split(thou_sep)
        if any(len(g) != 3 for g in groups[1:]) or not groups[0]:
            return None                             # 1.23.4 gibi bozuk gruplama
        s = s.replace(thou_sep, "")
    if dec_sep and dec_sep in s:
        whole, frac = s.split(dec_sep)
        if not whole or not frac:
            return None
        return sign * float(f"{whole}.{frac}")
    return sign * int(s)


def parse_value(raw: str, locale: str = "tr") -> dict:
    original = unicodedata.normalize("NFC", raw).strip()
    text = original.rstrip(".;")
    low = text.casefold()

    if low in TRUE_WORDS:
        return {"type": "bool", "value": True}
    if low in FALSE_WORDS:
        return {"type": "bool", "value": False}

    m = DATE_DMY.match(text) or DATE_YMD.match(text)
    if m:
        day, month = int(m["d"]), int(m["m"])
        # "en" yerelinde eğik çizgili tarih ay/gün/yıl yazılır: 11/30/2026
        if locale == "en" and m.re is DATE_DMY and m["sep"] == "/":
            day, month = month, day
        try:
            d = date(int(m["y"]), month, day)
            return {"type": "date", "value": d.isoformat()}
        except ValueError:
            pass

    m = TIME_RE.match(text)
    if m and int(m["h"]) < 24 and int(m["mi"]) < 60:
        sec = int(m["s"] or 0)
        return {"type": "time", "value": f"{int(m['h']):02d}:{m['mi']}:{sec:02d}"}

    m = PERCENT_RE.match(text)
    if m:
        n = parse_number(m["a"] or m["b"], locale)
        if n is not None:
            return {"type": "percent", "value": round(n / 100, 10)}

    m = MONEY_RE.match(text)
    if m and (m["pre"] or m["post"]):
        n = parse_number(m["num"], locale)
        if n is not None:
            cur = CURRENCIES.get((m["pre"] or m["post"]).casefold())
            return {"type": "money", "value": float(n), "unit": cur}

    n = parse_number(text, locale)
    if n is not None:
        return {"type": "number", "value": n}

    m = UNIT_RE.match(text)
    if m:
        n = parse_number(m["num"], locale)
        if n is not None:
            return {"type": "number", "value": n, "unit": m["unit"]}

    return {"type": "text", "value": original}


_TR_ASCII = str.maketrans("çğıöşüÇĞİÖŞÜâîûÂÎÛ", "cgiosuCGIOSUaiuAIU")


def to_identifier(label: str) -> str:
    """'Fatura Tarihi' -> 'fatura_tarihi'; programlarda değişken adı olarak kullanılabilir."""
    s = label.translate(_TR_ASCII)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^0-9a-zA-Z]+", "_", s).strip("_").lower()
    if not s:
        s = "alan"
    if s[0].isdigit():
        s = "_" + s
    return s
