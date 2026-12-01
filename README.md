# documentReader

Bir belgeyi (PDF, **taranmış PDF**, fotoğraf, TXT, CSV) okuyup içindeki
değişkenleri **kendiliğinden bulan**, değerlerini makinenin anlayacağı türlere
çeviren ve her birinin **nereden okunduğunu** gösteren bir Python aracı.

```
"Maliyet: 12.500,00 TL"  →  maliyet = 12500.0   (tür: money, birim: TRY, kaynak: sayfa 1)
```

Çıktı standart bir JSON'dur. Başka bir programa olduğu gibi verilebilir ya da
senin yazdığın bir şablonla istediğin biçime (Python modülü, JavaScript, .env,
rapor...) dökülebilir. Araç hiçbir hedef programı tanımaz; hedefe özgü her şey
şablonda durur.

![Örnek çıktı](docs/screenshot.png)

## Kurulum

Ubuntu / WSL:

```bash
sudo apt install tesseract-ocr tesseract-ocr-tur     # taranmış belgeler için OCR
./run.sh                                             # örnek taranmış belgeyi tarar
```

`run.sh` gerekirse `.venv` sanal ortamını kurar, Python bağımlılıklarını yükler ve
çalıştırır. Tesseract yalnızca metin katmanı olmayan belgeler için gerekir;
metinli PDF, TXT ve CSV onsuz da okunur.

Python 3.10 ve üzeri gerekir.

## Kullanım

```bash
./run.sh scan belge.pdf                       # JSON olarak ekrana
./run.sh scan belge.pdf --out sonuc.json      # dosyaya da yaz
./run.sh scan fatura.jpg --format env         # ANAHTAR="değer" satırları
./run.sh scan belge.pdf --template examples/templates/python_module.py.j2 --out degiskenler.py
```

| Seçenek | Açıklama |
|---|---|
| `--format json\|env` | Hazır çıktı biçimleri |
| `--template ŞABLON` | Kendi Jinja2 şablonunla çıktı üret |
| `--locale tr\|en` | Sayı biçimi: `tr` = 12.500,75 · `en` = 12,500.75 |
| `--ocr-lang` | Tesseract dilleri (varsayılan `tur+eng`) |
| `--force-ocr` | Metin katmanı olsa bile OCR kullan |
| `--review-below` | OCR güveni bunun altındaki değerleri işaretle (varsayılan 0.85) |

Kütüphane olarak:

```python
from document_reader import scan

ir = scan("belge.pdf")
ir["values"]["maliyet"]          # 12500.0
ir["needs_review"]               # OCR'ın emin olmadığı değişkenler
```

## Neyi değişken sayar

Ayar dosyası olmadan, şu genel kalıplar aranır:

| Kalıp | Örnek |
|---|---|
| Anahtar: Değer (`:` ya da `=`) | `Fatura Tarihi: 15.11.2026` |
| Aynı satırda birden çok çift | `Tarih: 01.12.2026 Saat: 09:15 Süre: 45 dk` |
| Noktalı/çizgili satır | `Ara Toplam ........ 12.500,00 TL` |
| Anahtar + sayısal değer | `Genel Toplam 15.000,00 TL` |
| CSV | Tek satırlıysa her sütun bir değişken; çok satırlıysa türlü tablo |

Düz cümleler ("Montajda 4 vida ve B etiketi bulunur.") değişken sayılmaz;
cümleden anlam çıkarmak bu kurallı modun işi değildir (bkz. Yol haritası).

## Değer türleri

| Ham metin | Tür | Değer | Birim |
|---|---|---|---|
| `12.500,00 TL`, `₺12.500`, `12,500.00 USD` | `money` | `12500.0` | `TRY` / `USD` |
| `%20`, `18 %` | `percent` | `0.2` | |
| `15.11.2026`, `2026-11-15` | `date` | `"2026-11-15"` | |
| `14:30` | `time` | `"14:30:00"` | |
| `3,5 kg`, `30 gün` | `number` | `3.5` | `kg` |
| `1.250.000`, `-3,25` | `number` | `1250000`, `-3.25` | |
| `Evet`, `Hayır` | `bool` | `true` | |
| diğer | `text` | olduğu gibi | |

Değişken adları programlarda kullanılabilecek biçimdedir:
`"KDV Oranı (%)"` → `kdv_orani`. Aynı ad tekrar ederse `tutar`, `tutar_2` olur.

## Çıktı yapısı (`document-reader/v1`)

```json
{
  "schema": "document-reader/v1",
  "document": { "file": "muhasebe_taranmis.pdf", "pages": 1, "methods": { "1": "ocr" } },
  "values": { "maliyet": 12500.0, "kdv_orani": 9620, "...": "..." },
  "needs_review": ["kdv_orani"],
  "variables": [
    {
      "name": "maliyet", "label": "Maliyet",
      "value": 12500.0, "type": "money", "unit": "TRY",
      "raw": "12.500,00 TL", "needs_review": false,
      "source": { "file": "muhasebe_taranmis.pdf", "page": 1,
                  "quote": "Maliyet: 12.500,00 TL",
                  "method": "ocr", "ocr_confidence": 0.92 }
    }
  ],
  "tables": []
}
```

- `values`: hızlı erişim için ad → değer
- `variables`: her değişkenin tüm bilgisi. Alanlar her zaman vardır (`unit` yoksa `null`).
- `source.quote`: belgeden okunan gerçek satır. `method`: `text` (metin katmanı) ya da `ocr`.
- `source.ocr_confidence`: değeri oluşturan kelimelerin en düşük OCR güveni (0-1).
- `needs_review`: OCR güveni eşiğin altında kalan değişkenler. **Bu değerlere
  körü körüne güvenme.** Örnekteki `kdv_orani`, `%20` yerine `9620` okunmuş ve
  araç bunu işaretlemiştir.

## Şablonlar: başka programlara besleme

Şablonlar `examples/templates/` altındadır ve araçtan bağımsız, senin
dosyalarındır. Şablonda `document`, `values`, `variables`, `tables` ve
`needs_review` kullanılabilir. Filtreler: `json` (JSON değeri), `py` (Python değeri).

| Şablon | Üretilen |
|---|---|
| `python_module.py.j2` | `import` edilebilir Python modülü (`MALIYET = 12500.0`) |
| `javascript_module.mjs.j2` | `export const values = {...}` |
| `report.md.j2` | Kaynaklı Markdown tablo raporu |

Yeni bir hedef için yeni bir şablon yazman yeterli; aracın koduna dokunmazsın.
Şablonlar korumalı (sandbox) ortamda çalışır: dosya sistemine ya da Python iç
yapılarına erişemez, tanımsız bir değişken kullanılırsa açık hata verir.

## Hedefli mod (ayar dosyası)

Belirli alanları kendi kalıplarınla aramak istersen:

```bash
./run.sh extract --config config.yaml
```

`config.yaml` kaynakları ve alanları tanımlar; CSV'de `where` ile başka bir
alanın değerine göre satır seçilebilir. Ayrıntılar dosyanın içindeki açıklamalarda.

## Örnek belgeler

`data/` altındaki belgeler `scripts/make_samples.py` ile **tarafımdan üretilmiş
örneklerdir**, gerçek şirket verisi içermez:

- `muhasebe.pdf`: metni seçilebilir muhasebe belgesi
- `muhasebe_taranmis.pdf`: aynı belgenin taranmış hali. Metin katmanı yoktur;
  hafif eğim, bulanıklık ve gren eklenmiş bir görüntüdür.
- `spec.pdf`, `control_form.csv`: hedefli mod örneği

## Ölçüm

`testset/` altında, `scripts/make_testset.py` ile üretilmiş **sentetik** iki set
vardır. Belgeler uydurmadır ve "ÖRNEK" ibaresi taşır. Her birinin doğru cevapları
`truth.json` dosyasındadır.

| Set | İçerik | Rolü |
|---|---|---|
| `testset/dev` | 6 belge, 55 değişken: tablolu fatura, telefonla çekilmiş fiş, taranmış sertifika, iki sütunlu sınav belgesi, İngilizce ekstre, düşük kaliteli tarama | Hatalarına bakılarak araç iyileştirildi |
| `testset/holdout` | 4 belge, 36 değişken: kira özeti, taranmış elektrik faturası, eğik kargo fişi fotoğrafı (JPEG), düşük kaliteli İngilizce fatura | Araç bu belgelere **bakılmadan** geliştirildi, yalnızca ölçüldü |

```bash
python scripts/evaluate.py                          # holdout
python scripts/evaluate.py --testset testset/dev --details
```

Son ölçüm (Tesseract 5.3.4, `tur+eng`):

| Set | Doğru | Yanlış | Kaçan |
|---|---|---|---|
| dev (iyileştirmeden önce) | 49/55 (%89,1) | 2 | 4 |
| dev (iyileştirmeden sonra) | 54/55 (%98,2) | 0 | 1 |
| **holdout** | **34/36 (%94,4)** | 1 | 1 |

Bu sayılar **yalnızca bu sentetik setler içindir**. Gerçek belgelerde, farklı
tarama kalitelerinde ya da farklı bir Tesseract sürümünde sonuç değişebilir.
Holdout'taki hatalar: OCR "Aydın" adını "Aydin" okudu (işaretlenmedi), "Desi"
anahtarını "Desin" okudu (değer yanlış adla kaydedildi).

dev setine bakılarak yapılan iyileştirmeler (hepsi genel kurallar, belgeye özgü değil):
satır içi sütun boşluğunu algılama, OCR'ın satır başına eklediği çöp karakterleri
yok sayma, `en` yerelinde ay/gün/yıl tarih. Tesseract sayfa düzeni kipi 3, 4, 6
ve 11 ölçülerek seçildi (3: hiç yanlış değer üretmedi).

## Testler

```bash
.venv/bin/python -m pytest -q
```

Değer çözme (para, yüzde, tarih, saat, birim, yerel sayı biçimi), ad üretimi,
metinli ve taranmış PDF'ten ayarsız tarama, CSV tablosu, aynı satırda birden çok
çift, OCR'ın yanlış okuduğu değerin işaretlenmesi, Python şablonu çıktısının
`import` edilip kullanılabilmesi, şablonun Python iç yapılarına erişememesi ve
komut satırı. Tesseract kurulu değilse OCR testleri atlanır.

## Sınırlamalar

- Doğruluk yalnızca sentetik setlerde ölçülmüştür (bkz. Ölçüm); gerçek belgeler
  üzerinde ölçülmemiştir.
- OCR'ın başarısı taramanın kalitesine bağlıdır. Yüzde (`%`) gibi semboller ve
  Türkçe harfler (`ı` → `i`) yanlış okunabilir. Güven eşiği her hatayı yakalamaz,
  yalnızca şüpheli olanları işaretler.
- OCR, bazı sütunlu satırlarda sağdaki sayıyı hiç okumayabilir (dev setindeki
  fişte "Toplam KDV 16,32").
- **El yazısı** desteklenmez.
- Değişken bulma kalıp tabanlıdır: "anahtar: değer" biçiminde olmayan bilgileri
  ve düz cümlelerin anlamını çıkarmaz.
- Metin içindeki tablolar (PDF tabloları) henüz tablo olarak okunmaz; satır
  satır değerlendirilir.

## Yol haritası

1. **Cümleden anlam çıkarma.** Bir dil modeliyle serbest cümlelerden değişken ve
   komut çıkarmak. İzin verilen komutlar araca gömülmeyecek, kullanıcının
   verdiği bir şema dosyasından okunacak. Modelin verdiği her değerin alıntısı
   belgede birebir aranacak, bulunamayan değer reddedilecek.
2. PDF tablolarını tablo olarak okuma.
3. Kanıtın sayfadaki konumunu işaretleyen görsel çıktı.

## Lisanslar

Örnek belgelerde Türkçe karakterler için DejaVu Sans fontu kullanılır
(`assets/fonts/`, lisansı `LICENSE-DejaVu.txt`).
