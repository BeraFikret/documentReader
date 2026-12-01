# documentReader

PDF, TXT ve CSV belgelerinden **senin tanımladığın alanları** okuyan ve her
değerin **nereden okunduğunu** gösteren küçük bir Python aracı.

Hangi belgelerin okunacağı ve hangi alanların nasıl aranacağı koda değil, bir
ayar dosyasına (`config.yaml`) yazılır. Yeni bir belge türü için kod yazmak
gerekmez, yeni bir ayar dosyası yeterlidir. Araç komut satırından çalıştırılabilir
ya da başka bir projeye kütüphane olarak eklenebilir.

Her bulunan değer için kaynak verilir: PDF/TXT'de sayfa numarası ve geçtiği satır,
CSV'de satır numarası, sütun ve ham kayıt. Okunamayan alan için tahmin yapılmaz;
değer `null` bırakılır.

![Örnek çıktı](docs/screenshot.png)

## Hızlı başlangıç

Linux / macOS / WSL:

```bash
./run.sh
```

`run.sh` gerekirse `.venv` sanal ortamını kurar, bağımlılıkları yükler ve
`config.yaml` ile aracı çalıştırır. Sonuç `output/result.json` dosyasına yazılır
ve terminale de basılır.

Elle kurulum (Windows PowerShell dahil):

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m document_reader
```

Python 3.10 ve üzeri gerekir.

## Ayar dosyası

```yaml
sources:                          # okunacak belgeler
  spec: data/spec.pdf             # tür uzantıdan anlaşılır: pdf, txt, csv
  form:
    path: data/control_form.csv
    delimiter: ","                # isteğe bağlı (CSV)

fields:                           # çıkarılacak alanlar, yukarıdan aşağı çözülür
  product_code:
    source: spec
    pattern: 'Ürün\s+kodu\s*:\s*(?P<value>[A-Z0-9-]+)'
    ignore_case: true
    transform: upper

  screw_count:
    source: spec
    pattern: '\b(?P<value>\d+)\s+vida\b'
    type: int

  form_decision:
    source: form
    column: karar
    where:
      column: urun_kodu
      equals: '{product_code}'    # önceki bir alanın değerine göre satır seçer
```

**PDF / TXT alanları**

| Anahtar | Açıklama |
|---|---|
| `pattern` | Düzenli ifade. Değer `(?P<value>...)` grubundan, o yoksa ilk parantez grubundan, o da yoksa eşleşmenin tamamından alınır. Eşleşen satırın tamamı kanıt olur. |
| `type` | `str` (varsayılan), `int`, `float`. Dönüştürülemeyen eşleşme atlanır. |
| `transform` | `upper`, `lower`, `strip` |
| `ignore_case` | Büyük/küçük harf duyarsız arama (varsayılan `false`) |
| `pages` | Yalnızca belirli sayfalarda ara, ör. `[1, 2]` |

**CSV alanları**

| Anahtar | Açıklama |
|---|---|
| `column` | Okunacak sütun |
| `where` | Satır seçimi: `column` + `equals`. `equals` sabit bir değer ya da `{alan_adi}` ile daha önce tanımlanmış bir alanın değeri olabilir. |
| `type`, `transform` | PDF alanlarındaki gibi |

`where` yoksa ve CSV'de birden fazla kayıt varsa hangi satırın kastedildiği
bilinemeyeceği için değer `null` olur ve uyarı verilir.

Ayar hataları (bilinmeyen kaynak, bozuk düzenli ifade, desteklenmeyen dosya türü,
henüz tanımlanmamış alana başvuru) belge okunmadan önce yakalanır ve açık bir
mesajla bildirilir.

## Komut satırı

```bash
python -m document_reader --config benim_ayarim.yaml --out sonuc.json
python -m document_reader --source spec=baska/spec.pdf     # aynı ayar, farklı belge
```

## Kütüphane olarak kullanım

```python
from document_reader import read_documents

result = read_documents("config.yaml")           # ya da bir sözlük
result["values"]["screw_count"]                  # 4
result["sources"]["screw_count"]                 # {"file": "spec.pdf", "page": 1, "quote": "..."}
result["missing"]                                # bulunamayan alanlar
```

Ayarı sözlük olarak da verebilirsin; göreli yollar `base_dir` klasörüne göre çözülür:

```python
result = read_documents({
    "sources": {"fatura": "fatura.txt"},
    "fields": {"total": {"source": "fatura",
                         "pattern": r"Genel Toplam:\s*([\d.]+)", "type": "float"}},
}, base_dir="belgeler/")
```

## Çıktı yapısı

```json
{
  "values":   { "screw_count": 4, "form_decision": "uygun", "...": "..." },
  "sources": {
    "screw_count":   { "file": "spec.pdf", "page": 1, "quote": "Montajda 4 vida ve B etiketi bulunur." },
    "form_decision": { "file": "control_form.csv", "row": 2, "column": "karar", "quote": "DEMO-01,uygun" }
  },
  "missing":  [],
  "warnings": []
}
```

- `values`: alan adı → değer (bulunamazsa `null`)
- `sources`: alan adı → kaynak. `quote` belgeden okunan **gerçek metindir**, kodda sabit yazılmaz. CSV'de `row` dosyadaki fiziksel satırdır (başlık 1. satır).
- `missing`: bulunamayan alanlar
- `warnings`: okunamayan belge, eksik sütun, belirsiz eşleşme gibi açıklamalar

## Örnek senaryo

`config.yaml`, bir ürün şartnamesi ve kontrol formu üzerinde örnek olarak gelir:

| Kaynak | İçerik |
|---|---|
| `data/spec.pdf` | Ürün kodu DEMO-01, revizyon **B**, **4 vida**, **B etiketi** |
| `data/control_form.csv` | DEMO-01 için karar: **uygun** |

> ⚠️ **Örnek veri:** Bu belgeler `scripts/make_samples.py` ile tarafımdan
> üretilmiştir, gerçek şirket verisi içermez.

Testlerde ayrıca bu senaryoyla ilgisi olmayan bir fatura (TXT) ve ödeme listesi
(CSV, `;` ayraçlı) örneği de bulunur.

## Testler

```bash
python -m pytest -q
```

- Örnek ayarla tüm alanların ve kaynakların doğru çıkarılması
- Alıntıların kaynak dosyalarda birebir geçtiği
- Eksik alanların `null` olması
- `where` ile başka alanın değerine göre satır seçimi
- Okunamayan belgede çökmeden `null` + uyarı
- Farklı bir belge türü (fatura) ile aynı motorun çalışması
- Hatalı ayarların açık mesajla reddedilmesi
- Komut satırının çıktı yazması ve ayar hatasında 2 koduyla çıkması

## Proje yapısı

| Dosya | Görev |
|---|---|
| `document_reader/config.py` | Ayar dosyasını okur ve doğrular |
| `document_reader/readers.py` | PDF (`pdfplumber`), TXT ve CSV okuyucular |
| `document_reader/engine.py` | Alanları çözer, kaynakları toplar; `read_documents()` |
| `document_reader/__main__.py` | Komut satırı arayüzü |
| `config.yaml` | Örnek ayar |
| `scripts/make_samples.py` | Örnek PDF ve CSV üretici |

## Sınırlamalar

- **Yalnızca metni seçilebilir PDF** desteklenir. Taranmış (görüntü) PDF için OCR
  **yoktur**; böyle bir belgede alanlar `null` döner.
- PDF metni satır satır aranır; bir değer ile ona ait kelime farklı satırlara
  bölünmüşse kalıp eşleşmez. Tablo yapısı ayrıca okunmaz.
- Her alan için ilk eşleşme alınır.
- **Doğruluk oranı ölçülmemiştir.** Testler örnek belgeler ve testlerde üretilen
  varyasyonlar üzerinde çalışır.

## Lisanslar

Örnek PDF'te Türkçe karakterlerin doğru gömülmesi için DejaVu Sans fontu
kullanılır (`assets/fonts/`, lisansı `LICENSE-DejaVu.txt`).
