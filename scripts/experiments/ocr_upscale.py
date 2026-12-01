# Deney: küçük/bulanık yazıda hangi OCR ayarı Türkçe harfleri daha iyi okuyor?
# Sentetik isim belgeleri üretir; testset/holdout kullanılmaz. Çalıştırma: python scripts/experiments/ocr_upscale.py (repo kökünden)
# Sonuç (Tesseract 5.3.4, 30 belge / 180 ad): tur+eng x1 %96,7 · tur+eng x1,5 %98,9 · tur+eng x2 %98,3 · tur x2 %98,9 · eng+tur x1 (daha kolay set) %92,5
import random, sys, io, itertools, unicodedata
sys.path.insert(0, "scripts"); sys.path.insert(0, ".")
from PIL import Image, ImageFilter
from make_testset import render_lines, add_noise
import pytesseract

FIRST = ["Işıl","Çağrı","Gülşah","Ilgın","Şükrü","Ayşegül","Barış","Sıla","Ömür","Doğan","Kıvanç","Ufuk","Irmak","Yağız","Müge","Tığ"]
LAST = ["Aydın","Yıldırım","Sarıkaya","Kılıç","Doğanay","Şimşek","Çalışkan","Akgündüz","Işık","Özdemir","Tunç","Kırık"]
KEYS = ["Alıcı","Gönderici","Teslim Alan","Yetkili","Sürücü","Kayıt Sahibi"]

def make(seed):
    r = random.Random(seed)
    names = [f"{r.choice(FIRST)} {r.choice(LAST)}" for _ in range(6)]
    lines = ["KAYIT (ÖRNEK)"] + [f"{k}: {n}" for k, n in zip(r.sample(KEYS, 6), names)]
    mono = r.random() < .5
    img = render_lines(lines, 1100, r.choice([22,25,28,32]), margin=60, mono=mono, bg=r.choice([228,236,244]))
    bg = Image.new("L", (img.width+260, img.height+260), r.choice([90,110,130]))
    bg.paste(img, (120,130))
    bg = bg.rotate(r.uniform(-3.2,3.2), resample=Image.BICUBIC, fillcolor=100)
    bg = bg.filter(ImageFilter.GaussianBlur(r.uniform(1.2,1.8)))
    bg = add_noise(bg, 45000, 45, r)
    buf = io.BytesIO(); bg.convert("RGB").save(buf, "JPEG", quality=r.choice([45,55,65])); buf.seek(0)
    return Image.open(buf).convert("L"), names

def score(text, names):
    TR = set("ıİşŞğĞçÇöÖüÜ")
    total = wrong = name_ok = 0
    for n in names:
        name_ok += n in text
        for ch in n:
            if ch in TR: total += 1
    # Türkçe harf hatası: ad, harf karşılıkları ASCII'ye inmiş haliyle geçiyor ama doğru haliyle geçmiyor
    for n in names:
        if n not in text:
            for ch in n:
                if ch in TR: wrong += 1
    return name_ok, len(names)

def ocr(img, lang, scale, psm=3):
    if scale != 1:
        img = img.resize((int(img.width*scale), int(img.height*scale)), Image.LANCZOS)
    return unicodedata.normalize("NFC", pytesseract.image_to_string(img, lang=lang, config=f"--psm {psm}"))

samples = [make(s) for s in range(200, 230)]
for lang, scale in [("tur+eng",1),("tur+eng",1.5)]:
    ok = tot = 0
    for img, names in samples:
        a, b = score(ocr(img, lang, scale), names); ok += a; tot += b
    print(f"{lang:10} x{scale}: adların tam doğru okunduğu: {ok}/{tot} = {ok/tot:.1%}")
