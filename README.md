# Kayıp Eşya Eşleştirme

Yapay zekâ destekli kayıp eşya eşleştirme sistemi. Bulunan eşyaların fotoğrafları kayıt altına alınır; eşyasını
kaybeden kişi hesap açmadan ilan verir ve e-posta adresini bırakır. Fotoğrafı yoksa ayrıntılı bir tarif yeter. Sistem
ilanı eşyalarla görsel ve anlamsal benzerliğe göre otomatik karşılaştırır ve en iyi 3 adayı görevliye gösterir. Aday
çıkmazsa görevli depoda kendisi arayıp eşyayı ilanla eşleştirebilir. Görevli eşleştirince ilan sahibine e-posta gider.
İlan sahibi adayları göremez; böylece başkasının eşyasını görüp sahiplenemez.

![Ana sayfa: "Kaybettiğiniz eşya bizde olabilir" yazısı, askıda asılı etiketli eşyalar ve Kayıp ilanı ver düğmesi](docs/images/landing.jpg)

Teknolojiler: OpenCLIP, DINOv2, EasyOCR, SQLite, FastAPI, Docker.

- Tasarım ve yol haritası: [docs/PLAN.md](docs/PLAN.md)
- Adım adım, resimli elle test rehberi: [docs/TEST.md](docs/TEST.md)

## Ekranlar

### İlan veren

Eşyasını kaybeden kişi giriş yapmadan ilan verir, haber almak için e-posta adresini yazar. Fotoğraf eklemezse form en az
5 kelimelik bir tarif ister ve neleri yazması gerektiğini söyler: rengi, markası, üzerindeki yazı, çizikler.

Her ilanın tahmin edilemeyen bir bağlantısı vardır; durumuna oradan bakılır, ilan oradan kapatılır ya da silinir. Aday
çıktığı ilan sahibine söylenmez, sayfada eşleşme olursa e-posta geleceği yazar. Görevli eşyayı eşleştirince e-posta gider,
bulunan eşya ancak o zaman görünür. E-postadaki teslim kodu, eşya alınırken görevliye söylenir.

<p>
  <img src="docs/images/phone-report.jpg" width="32%" alt="Telefonda ilan formu: tarif, kategori, tarih ve e-posta adresi">
  <img src="docs/images/phone-status.jpg" width="32%" alt="İlanın sayfası: eşleşme olursa e-posta ile bilgilendirileceksiniz yazıyor">
  <img src="docs/images/phone-email.jpg" width="32%" alt="Eşyanızı teslim alabilirsiniz başlıklı, teslim kodu yazan e-posta">
</p>

### Görevli

Giriş yalnızca görevli içindir. Genel bakış günün işini gösterir: karar bekleyen ilanlar, eşyasını almaya gelen kişinin
teslim kodu, adayı çıkmayan ilanlar ve depoda ne olduğu.

![Genel bakış: karar bekleyen üç ilan, teslim kodu alanı, adayı çıkmayan ilan, kategorilere göre depo ve son kaydedilenler](docs/images/home.jpg)

Eşleşmeler sayfasında ilan solda, en benzer en fazla üç eşya sağında durur; görevli doğru olanı seçer. Adaylar birbirine
çok benziyorsa sayfa uyarır.

![Eşleşmeler sayfası: solda kayıp matara ilanı, yanında iki aday ve neyin ne kadar benzediği](docs/images/matches.jpg)

Eşya önce fotoğrafta bulunur ve zemininden ayrılır, arkadaki koltuk ya da masa sonucu etkilemesin. Puanın yanında neyin
benzediği de yazar:

| Satır | Neyi karşılaştırır | Model |
|---|---|---|
| Tarif | Yazılı tarif ile bulunan eşyanın fotoğrafı ve görevlinin notu | OpenCLIP |
| Tarifteki renk | Tarifte söylenen renk eşyada var mı; "yeşil ipi var" denen çantanın ipi maviyse puan düşer | OpenCLIP |
| Ayrıntılar | İki fotoğraftaki eşyanın yakın planları: işaret, çıkartma, dikiş | OpenCLIP |
| Genel görünüm | İki fotoğraftaki eşyanın bütünü | OpenCLIP |
| Biçim | İki fotoğraftaki eşyanın biçimi ve dokusu | DINOv2 |
| Üzerindeki yazı | Eşyada okunan yazı ile ilandaki yazı ve tarif | EasyOCR |

Aday çıkmazsa ya da hiçbiri doğru değilse görevli ilan için depoda arar. Son kararı puan değil görevli verir: aşağıda ilk
iki kartlığın puanı neredeyse aynı, ilanda yazan çizik yalnızca birinde var.

![İlan için depoda arama: tarifle verilmiş kartlık ilanı ve en benzer üç eşya](docs/images/search.jpg)

Ekranlardaki isim ve adresler uydurma, eşya fotoğrafları yapaydır.

## Kurulum

### Docker ile (önerilen)

git ve [Docker Desktop](https://www.docker.com/products/docker-desktop/) kurulu, Docker Desktop açık olmalı.

```
git clone https://github.com/ygzhnn/kayip-esya-eslestirme.git
cd kayip-esya-eslestirme
copy .env.example .env
docker compose up -d --build
```

Linux ve macOS'te `copy` yerine `cp` yazılır.

- Uygulama: http://localhost:8000
- Gönderilen e-postalar (Mailpit): http://localhost:8025

İlk açılışta model ağırlıkları iner (yaklaşık 2 GB); hızlı internette kurulumun tamamı yaklaşık 3 dakika sürer.
`docker compose ps` çıktısında `healthy` yazınca hazırdır. Bu sırada verilen ilanlar kaydedilir, modeller hazır olunca
karşılaştırılır. Sonraki açılışlar yaklaşık 20 saniye sürer ve internet gerektirmez.

Görevli hesabı açmak için:

```
docker compose exec app python scripts/create_staff.py gorevli@ornek.com "Ad Soyad"
```

Demo verisi (yalnızca yerel deneme için, görevli hesabı `scripts/seed_demo.py` içinde). Fotoğraflar git'te yoktur, önce test
seti `data/eval/` klasörüne konur:

```
docker compose exec app python scripts/seed_demo.py
```

Kayıtlar `data/lostfound.db` ve `data/images/` içindedir. Baştan başlamak için `docker compose down` ile durdurup
bu ikisini silin, sonra yeniden başlatın.

### Gerçek e-posta

Örnek ayarlar e-postaları Mailpit'te tutar, kimseye göndermez. Gmail ile göndermek için Google hesabından bir uygulama
şifresi alın, `.env` içinde şu satırları doldurun ve `docker compose up -d` ile yeniden başlatın:

```
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=adresiniz@gmail.com
SMTP_PASSWORD=uygulama-sifresi
MAIL_FROM=adresiniz@gmail.com
```

### Yerelde

Python 3.12 gerekir.

```
python -m venv .venv
.venv\Scripts\activate
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
pip install -r requirements-dev.txt
copy .env.example .env
uvicorn lostfound.web.main:app --reload --app-dir src
```

NVIDIA kartı yoksa adresin sonundaki `cu128` yerine `cpu` yazılır. Model ağırlıkları ilk çalıştırmada iner.

E-posta denemek için `docker compose up -d mailpit` çalıştırılır ve `.env` içinde `SMTP_HOST=localhost` yazılır.

Testler `pytest` ile çalışır; model yüklemez, e-posta göndermez, kendi geçici veritabanını kullanır.

Sayfaların CSS'i derlenmiş hâlde repodadır (`static/app.css`). Şablonda yeni bir Tailwind sınıfı kullanılınca
`npm install` (bir kez) ve `npm run css` ile yeniden derlenir.

## Başarı

15 eşyalık yapay test setinde (üç çift bilerek birbirine çok benzer seçildi) doğru eşyanın sırası:

| Arama | İlk sırada | İlk 3'te |
|---|---|---|
| Fotoğraf | %87 | %100 |
| Tarif | %87 | %100 |
| Fotoğraf + tarif | %93 | %100 |

Docker'da, ekran kartı olmadan (8 çekirdek) fotoğraflı ilan yaklaşık 3 saniyede, yalnızca tarifli ilan yarım saniyede
işlenir; 2000 eşyayla karşılaştırma 80 ms sürer.

Ölçümü tekrarlamak için:

```
python scripts/evaluate.py --compare-clip
```

Test seti `data/eval/` altında durur (git'e girmez): `fotograflar/01_a.jpg` sahibinin fotoğrafı, `01_b.jpg` aynı
eşyanın bulunmuş hâli; `tarifler.csv` tarifler, `test.csv` birbirine benzeyen eşya çiftleri.

Aralık 2026'daki ilk sürümden kalan kayıtlar, yeni sürümün ilk açılışında yeniden işlenir; kayıt başına iki üç saniye
sürer, verilmiş kararlar değişmez. Bundan sonra model, OCR ayarı ya da çıkarma kodu değişirse veritabanındaki `embeddings`
ve `ocr_texts` tablolarını boşaltıp uygulamayı yeniden başlatmak gerekir.

## Klasörler

| Klasör | İçerik |
|---|---|
| `src/lostfound/` | Uygulama kodu (web, db, auth, embeddings, ocr, matching, notify) |
| `configs/` | Skor ağırlıkları, eşikler ve OCR ayarları |
| `scripts/` | Görevli hesabı, demo verisi ve değerlendirme |
| `tests/` | Testler |
| `data/` | Veritabanı ve yüklenen görseller (git'e girmez) |
| `docs/` | Proje planı, elle test rehberi ve görseller |
