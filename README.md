# documentReader

PDF ve CSV belgelerinden belirli alanları okuyan ve **her değerin nereden
okunduğunu** gösteren küçük bir Python aracı.

Belgeden bir değer çekmek çoğu zaman yetmez; o değere güvenebilmek için hangi
sayfada, hangi cümlede geçtiğini de görmek gerekir. documentReader her alan için
değeri, kaynağıyla birlikte verir: PDF'te sayfa numarası ve geçtiği satır, CSV'de
satır numarası ve ham kayıt. Okunamayan alanı tahmin etmez, `null` bırakır.

> ⚠️ **Örnek veri:** `data/spec.pdf` ve `data/control_form.csv` bu proje için
> tarafımdan `scripts/make_samples.py` ile üretilmiş örnek belgelerdir. Gerçek
> şirket verisi içermezler.

![Örnek çıktı](docs/screenshot.png)

## Örnek senaryo

Araç, bir ürünün teknik şartnamesi ile o ürün için doldurulmuş bir kontrol
formu üzerinde gösterilir:

| Kaynak | İçerik |
|---|---|
| Şartname (`spec.pdf`) | Ürün kodu DEMO-01 (montaj plakası), revizyon **B**, **4 vida**, **B etiketi** |
| Kontrol formu (`control_form.csv`) | DEMO-01 için karar: **uygun** |

## Tek komutla çalıştırma

Linux / macOS / WSL:

```bash
./run.sh
```

`run.sh` gerekirse `.venv` sanal ortamını kurar, bağımlılıkları yükler ve aracı
çalıştırır. Sonuç `output/expected.json` dosyasına yazılır ve terminale de basılır.

Elle kurulum (Windows PowerShell dahil):

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m document_reader
```

Farklı dosyalarla çalıştırmak için:

```bash
python -m document_reader --spec yol/spec.pdf --form yol/form.csv --out yol/expected.json
```

Testler ve örnek belgeleri yeniden üretmek için:

```bash
python -m pytest -q
python scripts/make_samples.py
```

Python 3.10 ve üzeri gerekir.

## Çıktı (`output/expected.json`)

```json
{
  "product_code": "DEMO-01",
  "revision": "B",
  "screw_count": 4,
  "label": "B",
  "form_decision": "uygun",
  "evidence": {
    "spec": { "file": "spec.pdf", "page": 1, "quote": "Montajda 4 vida ve B etiketi bulunur." },
    "form": { "file": "control_form.csv", "row": 2, "quote": "DEMO-01,uygun" }
  },
  "field_sources": {
    "product_code": { "file": "spec.pdf", "page": 1, "quote": "Ürün kodu: DEMO-01" },
    "revision":     { "file": "spec.pdf", "page": 1, "quote": "Revizyon: B" },
    "screw_count":  { "file": "spec.pdf", "page": 1, "quote": "Montajda 4 vida ve B etiketi bulunur." },
    "label":        { "file": "spec.pdf", "page": 1, "quote": "Montajda 4 vida ve B etiketi bulunur." }
  }
}
```

## Kaynak gösterme yapısı

- **`evidence.spec`**: PDF'ten alınan kanıt. `page` sayfa numarasıdır (1'den
  başlar). `quote` o sayfanın metin katmanından okunan **gerçek satırdır**; kodda
  sabit yazılmaz. Öncelikle vida/etiket satırı seçilir, o yoksa bulunan başka bir
  alanın satırı gösterilir.
- **`evidence.form`**: CSV'den alınan kanıt. `row` dosyadaki fiziksel satır
  numarasıdır (başlık 1. satır, ilk kayıt 2. satır). `quote` o satırın ham metnidir.
- **`field_sources`**: PDF'ten okunan her alanın kendi kaynağı.
- **Eksik alan kuralı:** Okunamayan veya bulunamayan alan için tahmin yapılmaz.
  Değer `null` olur, ilgili kanıt da `null` olur. Komut hangi alanların boş
  kaldığını uyarı olarak yazar.

## Nasıl çalışır

| Dosya | Görev |
|---|---|
| `document_reader/pdf_reader.py` | `pdfplumber` ile sayfa sayfa metni okur, Unicode'u normalize eder, alanları bağlama bağlı regex'lerle arar |
| `document_reader/csv_reader.py` | Başlığa göre ürün kodu ve karar sütununu bulur, ilgili satırı ve satır numarasını döndürür |
| `document_reader/extract.py` | İki kaynağı tek JSON yapısında birleştirir |
| `document_reader/__main__.py` | Komut satırı arayüzü |
| `scripts/make_samples.py` | Örnek PDF ve CSV'yi üretir |

Revizyon da etiket de "B" olduğu için tek başına "B" harfi aranmaz. Revizyon
`Revizyon: X` kalıbından, etiket `X etiketi` kalıbından, vida sayısı `N vida`
kalıbından okunur.

## Testler

`tests/test_extract.py`:

1. Örnek belgelerden tüm alanların ve kaynakların doğru çıkarılması
2. Alıntıların kaynak dosyalarda birebir geçtiğinin doğrulanması
3. Vida/etiket cümlesi olmayan şartname ve kararı boş form → ilgili alanlar `null`
4. Formda ürün kodu eşleşmezse karar `null`
5. Komut satırının JSON çıktısını yazması

## Desteklenen belge biçimi ve sınırlamalar

- **Yalnızca metni seçilebilir PDF** desteklenir. Taranmış (görüntü) PDF'ler için
  OCR **yoktur**; böyle bir PDF'te alanlar `null` döner.
- **CSV:** UTF-8, virgülle ayrılmış, ilk satır başlık. Sütun adları `urun_kodu` ve
  `karar` (ya da `product_code` / `decision`).
- Tek ürün ve tek revizyon içeren belge varsayılır; birden çok eşleşmede ilk
  eşleşme alınır.
- Regex kalıpları örnek belgenin ifade biçimine göre yazılmıştır. Farklı yazılmış
  belgelerde kalıpların genişletilmesi gerekir.
- **Doğruluk oranı ölçülmemiştir.** Testler yalnızca örnek belgeler ve testlerde
  üretilen varyasyonlar üzerinde çalışır.

## Lisanslar

Örnek PDF'te Türkçe karakterlerin doğru gömülmesi için DejaVu Sans fontu
kullanılır (`assets/fonts/`, lisansı `LICENSE-DejaVu.txt`).
