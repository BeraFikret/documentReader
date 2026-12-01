# documentReader

Bir belgeyi (PDF, **taranmış PDF**, fotoğraf, TXT, CSV) okuyup içindeki
değişkenleri **kendiliğinden bulan**, değerlerini makinenin anlayacağı türlere
çeviren ve her birinin **nereden okunduğunu** gösteren bir Python aracı.
İstenirse kullanıcının **kendi dil modeli** bağlanarak düz cümlelerden değişken
ve komut da çıkarılabilir; modelin her cevabı belgeye karşı doğrulanır.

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

## İsteğe bağlı: kendi dil modelini bağla

Araç modelsiz, kurallar ve OCR ile çalışır. İstersen kendi modelini bağlayarak
şunları da yaptırabilirsin:

- **Düz cümlelerden değişken çıkarma:** "Montajda 4 vida ve B etiketi bulunur." → `vida_sayisi = 4`
- **Cümlelerden komut çıkarma:** "5. saniyede 4 tane kutu oluştur." → `{"action": "olustur", "args": {"nesne": "kutu", "adet": 4, "zaman_sn": 5}}`
- **OCR düzeltme önerisi:** şüpheli işaretli değerler için ("Aydin" → "Aydın?") öneri
- **Görüntüyle okuma (`--llm-mode vision`):** sayfa görüntüleri de modele gösterilir

Model, piyasadaki iki yaygın protokolden biriyle bağlanır:

| `--llm-provider` | Kapsadığı servisler |
|---|---|
| `openai` | OpenAI uyumlu her servis: OpenAI, **Ollama (yerel, ücretsiz)**, LM Studio, vLLM, Groq, OpenRouter, DeepSeek, Mistral, Google Gemini'nin OpenAI uyumlu uç noktası… (`--llm-base-url` ile) |
| `anthropic` | Claude modelleri |

**Ücretsiz, yerel kurulum (Ollama, WSL/Ubuntu):**

```bash
curl -fsSL https://ollama.com/install.sh | sh     # ollama.com'daki resmi kurulum betiği
ollama pull qwen2.5:7b                            # ya da istediğin başka bir model
./run.sh scan data/spec.pdf --schema examples/schemas/montaj_sartnamesi.yaml \
  --llm-provider openai --llm-base-url http://localhost:11434/v1 --llm-model qwen2.5:7b
```

**Bulut API ile:** anahtar **yalnızca ortam değişkeninden** okunur, komut satırına
ya da dosyaya yazılmaz ve çıktıya hiçbir zaman eklenmez.

```bash
export OPENAI_API_KEY=...          # ya da ANTHROPIC_API_KEY / DOCREADER_API_KEY
./run.sh scan belge.pdf --llm-provider openai --llm-model gpt-4o-mini
```

### Şema: alanlar ve izin verilen eylemler

Araç hiçbir alan, eylem ya da hedef program bilmez. Hepsini şemada sen tanımlarsın:

```yaml
fields:                       # modelin araması istenen alanlar (isteğe bağlı)
  vida_sayisi: {type: number, description: "montajda kullanılan vida sayısı"}
actions:                      # cümlelerden çıkarılabilecek eylemler (isteğe bağlı)
  olustur:
    description: "bir nesne oluştur"
    args: {nesne: text, adet: number, zaman_sn: number}
```

Argüman türleri: `text`, `number`, `bool`, `date`, `time`, `money`, `percent`, `any`.
Örnekler: `examples/schemas/`. Çıkan komutları bir hedefin diline dökmek için
şablon kullan (örnek: `examples/templates/komut_listesi.txt.j2`).

### Model sonuçları nasıl doğrulanır

Modelin hiçbir cevabı olduğu gibi kabul edilmez:

| Kontrol | Başarısızsa |
|---|---|
| Alıntı (`quote`) belgenin okunan metninde geçiyor mu? | reddedilir |
| Ham değer (`raw`) alıntının içinde geçiyor mu? | reddedilir |
| Eylem şemada var mı, argümanlar tanımlı ve doğru türde mi? | reddedilir |
| Kural tabanlı mod bu değişkeni zaten bulmuş mu? | kural tabanlı sonuç korunur |
| OCR düzeltme önerisi | değerin yerine yazılmaz; `suggestion` alanına konur |

Reddedilenler gerekçesiyle `llm.rejected` altında listelenir. Model sonuçlarının
kaynağı `"method": "llm"` ve `"verified": true` ile işaretlenir. `vision` kipinde
belgenin metni okunamazsa (ör. OCR kurulu değilse) sonuçlar doğrulanamaz;
`"verified": false` ve `needs_review` ile işaretlenir.

Modelin ölçüm setlerine etkisini kendi modelinle ölçebilirsin:

```bash
python scripts/evaluate.py --llm-model qwen2.5:7b --llm-base-url http://localhost:11434/v1
```

> **Not:** Model katmanı, iki protokolü taklit eden yerel bir sahte sunucuyla test
> edilmiştir (`tests/test_llm.py`). Gerçek bir modelle henüz ölçülmemiştir; gerçek
> modellerin bu biçimde ne kadar iyi cevap verdiği modele göre değişir.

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
| `testset/dev` | 8 belge, 71 değişken: tablolu fatura, telefonla çekilmiş fiş, taranmış sertifika, iki sütunlu sınav belgesi, İngilizce ekstre, düşük kaliteli tarama, Türkçe harfli adlar içeren ziyaretçi kaydı fotoğrafı (JPEG), kısa anahtarlı paket kartı | Hatalarına bakılarak araç iyileştirildi |
| `testset/holdout` | 4 belge, 36 değişken: kira özeti, taranmış elektrik faturası, eğik kargo fişi fotoğrafı (JPEG), düşük kaliteli İngilizce fatura | Araç bu belgelere **bakılmadan** geliştirildi, yalnızca ölçüldü |

```bash
python scripts/evaluate.py                          # holdout
python scripts/evaluate.py --testset testset/dev --details
```

Ölçüm geçmişi (Tesseract 5.3.4, `tur+eng`. 2. aşamanın holdout sonucu Tesseract 5.5.0'da da aynı çıktı):

| Aşama | dev | holdout |
|---|---|---|
| 1. ilk sürüm | 49/55 (%89,1) | — |
| 2. sütun boşluğu, OCR çöpü, `en` tarih | 54/55 (%98,2) | **34/36 (%94,4)** |
| 3. dev'e 2 belge eklendi (iyileştirmeden önce) | 68/71 (%95,8) | — |
| 4. OCR büyütme, `;` ayracı | 69/71 (%97,2) | **34/36 (%94,4)** |

Bu sayılar **yalnızca bu sentetik setler içindir**. Gerçek belgelerde ve farklı
tarama kalitelerinde sonuç değişebilir.

**Holdout'taki kalan hatalar:** OCR "Aydın"ı "Aydin" okudu (işaretlenmedi);
"Desi" anahtarını "Desin" okudu (değer yanlış adla kaydedildi). 4. aşamadaki
iyileştirmeler bu iki hatayı gidermedi.

**Dev'deki kalan hatalar:** fişte OCR "16,32"yi hiç okumadı; ziyaretçi kaydında
"09:40"ı yüksek güvenle "09:49" okudu (işaretlenmedi). İkisi için de belgeye
özgü olmayan bir çözüm bulunamadı.

**Bilgi sızıntısı notu:** 3. aşamada dev'e eklenen belgeler, holdout'ta görülen
hata *türlerine* (Türkçe harf, kısa anahtar) bakılarak tasarlandı; holdout
belgelerinin kendisine göre ayar yapılmadı. Yine de bu, holdout'un tamamen
bağımsızlığını biraz zayıflatır.

**Neler denendi, neler seçildi:**
- Sütun boşluğu algılama, OCR'ın satır başına eklediği çöp karakterleri yok
  sayma, `en` yerelinde ay/gün/yıl tarih: dev'i %89,1 → %98,2 yaptı.
- Tesseract sayfa düzeni kipi 3, 4, 6 ve 11 ölçüldü; 3 hiç yanlış değer üretmedi.
- Küçük yazıda görüntüyü büyütme: `scripts/experiments/ocr_upscale.py` deneyinde
  (30 belge, 180 Türkçe harfli ad) tam doğru okunan ad oranını %96,7'den
  %98,9'a çıkardı. 2× büyütme dev'i %95,8 → %91,5 **düşürdü** (gürültüde rakam
  hataları); 1,5× dev'i bozmadı ve seçildi.
- Dil sırası: `eng+tur` deneyde %92,5'te kaldı; `tur+eng` korundu.
- OCR'ın `:` yerine okuduğu `;`: yalnızca form etiketi gibi görünen anahtarlarda
  (en çok 3 kelime, her biri büyük harfle) ayraç kabul edilir.

### Gerçek belgelerle ölçüm: FUNSD

Sentetik setler aracın kendi kurallarına göre hazırlanmış temiz belgelerdir.
Gerçek dünyayı görmek için araç, **FUNSD** veri setinin test bölümünde ölçüldü:
1980-90'lardan kalma, gerçek kurumlara ait 50 taranmış İngilizce form; düşük
çözünürlüklü (754×1000), faks gürültülü, düzenleri birbirinden çok farklı. Her
formdaki anahtar-değer bağlantıları insanlar tarafından etiketlenmiştir (820 çift).

> Jaume, Ekenel, Thiran. *FUNSD: A Dataset for Form Understanding in Noisy Scanned
> Documents.* ICDAR-OST 2019. https://guillaumejaume.github.io/FUNSD/

Veri seti bu depoda **yoktur**; kendin indirip açmalısın:

```bash
unzip dataset.zip -d datasets/funsd           # datasets/ git'e eklenmez
python scripts/benchmarks/funsd.py --data datasets/funsd --details --examples 3
python scripts/benchmarks/funsd_diagnose.py datasets/funsd/dataset testing
```

**Sonuç** (araç hiç FUNSD'ye göre ayarlanmadan; Tesseract 5.3.4, `eng`, model yok):

| Eşleştirme | Bulunan çift | Eşleşen | Kesinlik | Duyarlılık | F1 |
|---|---|---|---|---|---|
| Esnek (benzerlik ≥ 0,8) | 309 | 112 / 820 | %36,2 | %13,7 | **%19,8** |
| Katı (birebir) | 309 | 58 / 820 | %18,8 | %7,1 | %10,3 |

Yani gerçek, eski ve gürültülü formlarda araç anahtar-değer çiftlerinin yalnızca
yaklaşık **yedide birini** buluyor; bulduklarının da üçte biri doğru. Sentetik
setlerdeki %94-97 ile arasındaki fark, sentetik ölçümlerin tek başına neden
yeterli olmadığını gösteriyor.

**Neden** (teşhis betiğinin çıktısı, aynı 820 çift üzerinde):

| Bulgu | Oran | Anlamı |
|---|---|---|
| Değer anahtarın **altında** | %46 | Araç yalnızca aynı satırdaki çiftleri arıyor; bunları hiç göremiyor |
| Değer anahtarın sağında, aynı satırda | %48 | Aracın arayabildiği tek düzen |
| Değerin metni OCR çıktısında hiç yok (≥0,8 benzer bile değil) | %52 | Bu taramalarda OCR metnin yarısını doğru okuyamıyor; eşleştirme kuralı ne olursa olsun bulunamaz |

Kısacası iki darboğaz var: **düzen** (alt alta çiftler) ve **OCR kalitesi**
(düşük çözünürlüklü faks).

FUNSD'nin eğitim bölümü (149 form) geliştirme için, test bölümü (50 form)
yalnızca ölçüm için kullanılmalıdır; yukarıdaki sonuç test bölümündendir.

## Testler

```bash
.venv/bin/python -m pytest -q
```

Değer çözme (para, yüzde, tarih, saat, birim, yerel sayı biçimi), ad üretimi,
metinli ve taranmış PDF'ten ayarsız tarama, CSV tablosu, aynı satırda birden çok
çift, OCR'ın yanlış okuduğu değerin işaretlenmesi, Python şablonu çıktısının
`import` edilip kullanılabilmesi, şablonun Python iç yapılarına erişememesi ve
komut satırı. Model katmanı için (sahte sunucuyla): uydurma alıntıların ve şema
dışı eylemlerin reddedilmesi, düzeltme önerisinin değeri değiştirmemesi, iki
protokolün doğru istek kurması, görüntü gönderimi ve API anahtarının çıktıya ya
da hata mesajına sızmaması. Tesseract kurulu değilse OCR testleri atlanır;
model testleri internet ya da API anahtarı gerektirmez.

## Sınırlamalar

- Gerçek, eski ve gürültülü taranmış formlarda (FUNSD) F1 yalnızca %19,8'dir
  (bkz. Ölçüm). Sentetik setlerdeki yüksek oranlar gerçek belgeleri temsil etmez.
- Değeri anahtarın altında yazılmış çiftler bulunmaz; yalnızca aynı satırdaki
  çiftler aranır.
- OCR'ın başarısı taramanın kalitesine bağlıdır. Yüzde (`%`) gibi semboller ve
  Türkçe harfler (`ı` → `i`) yanlış okunabilir. Güven eşiği her hatayı yakalamaz,
  yalnızca şüpheli olanları işaretler.
- OCR, bazı sütunlu satırlarda sağdaki sayıyı hiç okumayabilir (dev setindeki
  fişte "Toplam KDV 16,32").
- OCR bazen bir rakamı yüksek güvenle yanlış okur ("09:40" → "09:49"); güven
  eşiği bunu yakalamaz.
- **El yazısı** desteklenmez.
- Model olmadan değişken bulma kalıp tabanlıdır: "anahtar: değer" biçiminde
  olmayan bilgileri ve düz cümlelerin anlamını çıkarmaz (bunun için model katmanı).
- Metin içindeki tablolar (PDF tabloları) henüz tablo olarak okunmaz; satır
  satır değerlendirilir.

## Yol haritası

FUNSD ölçümüne göre öncelik sırası:

1. **Dikey eşleştirme:** değeri anahtarın altında arama (FUNSD'de çiftlerin %46'sı).
   FUNSD eğitim bölümünde geliştirilip test bölümünde bir kez ölçülmeli.
2. **OCR kalitesi:** düşük çözünürlüklü taramalar için ön işleme ya da daha güçlü
   bir OCR motoru; ya da görüntü destekli bir modelle (`--llm-mode vision`)
   okuma. Değerlerin %52'si şu an OCR metninde hiç yok.
3. Model katmanını gerçek modellerle (yerel ve bulut) FUNSD'de ölçmek.
4. PDF tablolarını tablo olarak okuma.
5. Kanıtın sayfadaki konumunu işaretleyen görsel çıktı.

## Lisanslar

Örnek belgelerde Türkçe karakterler için DejaVu Sans fontu kullanılır
(`assets/fonts/`, lisansı `LICENSE-DejaVu.txt`).
