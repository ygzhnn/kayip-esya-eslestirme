# Yapay Zekâ Destekli Kayıp Eşya Eşleştirme Sistemi — Proje Planı

## 1. Amaç

Üniversite, havalimanı, hastane, AVM gibi alanlarda **bulunan eşyaları** (fotoğraf + konum + tarih) kayıt altına almak ve
eşyasını **kaybeden kişinin** fotoğraf ya da yazılı tarifle verdiği ilanla en olası eşleşmeleri görevliye sıralamak.
Sisteme yeni bir bulunan eşya girildiğinde açık kayıp ilanlarıyla **otomatik** karşılaştırılır; görevli
adaylardan birini eşleştirince ilan sahibine **e-posta** gider.

## 2. Kararlar

| Konu | Karar |
|---|---|
| Teslim | Proje **Cuma 25 Aralık 2026**'da tamamen biter: çalışan demo ve README dahil |
| Arayüz | Görsel olarak düzgün, sade bir web arayüzü. FastAPI + Jinja2 şablonları + Tailwind (önceden derlenmiş CSS, yazı tipleri de repoda); ayrı bir frontend projesi yok |
| Bildirim | Görevli eşleştirince ilan sahibine otomatik e-posta (SMTP). Geliştirmede Mailpit, gerçekte Gmail SMTP |
| Roller | **Görevli** e-posta + şifre ile giriş yapar (oturum çerezi). **İlan veren** hesap açmaz, yalnızca e-posta adresini yazar |
| Güvenlik | İlan veren onaydan önce adayları, bulunan eşya fotoğraflarını ve aramayı göremez; sahte sahiplenmeyi önler |
| İlana erişim | Her ilanın tahmin edilemeyen bir adresi vardır (`/lost/{token}`); ilanı bu adresi bilen görür, kapatır, siler |
| Teslim | İlanda ad olmadığı için kimlik yerine onay e-postasındaki **teslim kodu** sorulur |

### Roller ne yapar?

| İlan veren | Görevli |
|---|---|
| Giriş yapmaz, e-posta adresini yazar | Giriş yapar (hesabı `create_staff.py` ile açılır) |
| Kayıp ilanı verir (fotoğraf ve/veya tarif, konum, tarih aralığı); fotoğrafı yoksa ayrıntılı tarif yazar | Bulunan eşya kaydeder (fotoğraf, ad, kategori, konum, tarih, isteğe bağlı not) |
| İlanının durumunu görür; aday çıktığı söylenmez, eşleşme olursa e-posta geleceği yazar | Arama yapar, tüm ilanları ve ilan başına ilk 3 adayı görür |
| Onaylanan eşyasını, haber e-postası gittikten sonra görür | Eşleşmeyi onaylar / reddeder, teslim kodunu sorup eşyayı "teslim edildi" yapar |
| E-posta bildirimi ve teslim kodu alır | Yanlış onayı geri alır, elenen adayı geri getirir, gitmeyen e-postayı yeniden gönderir |
| İlanını kapatır, kapalı ilanını siler | Aday çıkmayan ilanı, aramada bulduğu eşyayla kendisi eşleştirir |
| | İlanının adresini kaybeden kişi için ilanı kapatır, siler |

## 3. Modüller ve Teknolojiler

| Aşama | Açıklama | Teknolojiler |
|---|---|---|
| 1. Kayıt | Bulunan eşya ve kayıp ilanı formları, görsel yükleme | FastAPI, Pydantic, Pillow |
| 2. Ön işleme | Boyutlandırma, EXIF yön düzeltme; eşyayı fotoğrafta bulup zemininden ayırma, yakın planlara bölme | Pillow, DINOv2, OpenCV |
| 3. Metin–görüntü embedding | Tarif ↔ fotoğraf aynı uzayda; Türkçe tarif için çok dilli model | OpenCLIP (`xlm-roberta-base-ViT-B-32`) |
| 4. Görsel benzerlik | Fotoğraf ↔ fotoğraf: ayrıntılar, genel görünüm, biçim ve doku | OpenCLIP, DINOv2 (`facebook/dinov2-base`) |
| 5. OCR | Eşya üzerindeki marka / yazı tespiti ve temizleme | EasyOCR (`tr`, `en`), regex, rapidfuzz |
| 6. Veritabanı | Görevli hesapları, kayıtlar, embedding'ler (BLOB), OCR, eşleşmeler, bildirimler | SQLite, SQLAlchemy |
| 7. Arama + skor | Vektör benzerliği + OCR eşleşmesi + tarih ve kategori kuralı → tek skor | NumPy (kosinüs) |
| 8. Otomatik eşleştirme | Yeni bulunan eşya → açık ilanlar; eşiği geçen eşleşme kaydedilir | FastAPI BackgroundTasks |
| 9. Bildirim | Eşleşme olunca ilan sahibine e-posta | `smtplib`, Mailpit (geliştirme) |
| 10. Kimlik doğrulama | Görevli girişi ve oturumu; ilan veren için gizli ilan adresi | Starlette SessionMiddleware, bcrypt, `secrets` |
| 11. Arayüz | İlan formu, ilanın sayfası, görevli girişi ve paneli | Jinja2, Tailwind CSS |
| 12. Dağıtım | Uygulama + e-posta sunucusu tek komutla | Docker, Docker Compose, `.env` |
| 13. Logging | İşlem süreleri, model yükleme, hatalar | Python `logging` |

## 4. Mimari

```mermaid
flowchart LR
    U[İlan veren / Görevli<br/>tarayıcı] -->|HTML| APP[FastAPI + Jinja2]
    APP --> AUTH[Görevli girişi / gizli ilan adresi]
    APP --> PRE[Ön işleme<br/>eşyayı bulma]
    PRE --> CLIP[OpenCLIP]
    PRE --> DINO[DINOv2]
    PRE --> OCR[EasyOCR]
    CLIP --> DB[(SQLite)]
    DINO --> DB
    OCR --> DB
    APP --> SEARCH[Arama + skor]
    SEARCH --> DB
    APP -->|yeni bulunan eşya| AUTO[Otomatik eşleştirme]
    AUTO --> SEARCH
    AUTO -->|görevli onayı| MAIL[E-posta]
    MAIL --> SMTP[Mailpit / Gmail SMTP]
```

### Arama senaryoları

| Sorgu | Kullanılan sinyaller |
|---|---|
| Sadece fotoğraf | CLIP ile ayrıntılar ve genel görünüm + DINOv2 ile biçim + OCR metni |
| Sadece tarif | CLIP metin→görsel + tarifteki renkler + CLIP metin→metin (görevlinin notu) + tarifteki kelimeler ↔ OCR metni (ör. "Samsung", "ODTÜ") |
| Fotoğraf + tarif | Hepsi |

### Skor

```
skor = 0,35·tarif + 0,30·ayrıntılar + 0,10·genel görünüm + 0,10·biçim + 0,15·yazı  −  renk ve kategori cezası
```

- Her benzerlik önce `ranges` sınırlarıyla 0-1 arasına çekilir. Eksik sinyalin ağırlığı diğerlerine dağıtılır (tarif yoksa
  yalnızca fotoğraf sayılır).
- **Eşyayı bulma:** DINOv2 fotoğrafın tamamına bakar; kenarlara benzemeyen ve modelin dikkat ettiği parçalar eşyadır
  (`embeddings/focus.py`). Karşılaştırmaya kırpılmış eşya girer, tarif ve biçim için zemini griye çevrilir. Böylece "mavi
  ip" arkadaki mavi koltukla eşleşmez.
- **Ayrıntılar:** İki fotoğraf, yarı yarıya üst üste binen 3×3 yakın planla karşılaştırılır; her parça karşıdaki en
  benzeriyle eşlenir. İlan fotoğrafı yan ya da ters çekilmiş olabileceği için dört yöne de çevrilir.
- **Tarif:** Eşyanın bütününe ve 5×5 yakın planından en çok uyana bakar, yakın plan iki kat sayılır.
- **Tarifteki renk:** CLIP "yeşil ip" ile "mavi ip"i neredeyse aynı görüyor. Bu yüzden tarifteki her renk aynı söz
  öbeğinde öteki temel renklerle de sorulur (`matching/colors.py`); söylenen renk eşyanın hiçbir yerinde öne çıkmıyorsa
  puandan en fazla 0,15 düşülür (`color_penalty`).
- **Tarih:** En erken kayıp tarihinden önce bulunan eşya karşılaştırılmaz.
- **Kategori:** İlan ve eşya farklı kategoride kaydedildiyse skordan 0,10 düşülür; kategoriyi yanlış seçen kişinin eşyası
  gözden kaçmaz.
- **Görevlinin araması:** Puanı 0,15'in altındaki eşyalar gösterilmez; seçilen kategoridekiler ve ilanın kendi
  kategorisindekiler ise puanı ne olursa olsun listelenir. İlandan arama önce ilanın kategorisini açar.
- **Fotoğrafsız ilan:** Tarif en az 5 kelime olmalı (`min_description_words`), form neleri yazmak gerektiğini söyler.
  Yapay sette elle yazılmış tariflerle denendi: ayırt eden bir iz anlatan 45 tarifin hepsinde doğru eşya ilk 3 adayın
  içindeydi, 42'sinde ilk sıradaydı. "Çok sevdiğim bir kartlıktı, bulan haber versin" gibi uzun ama ayrıntısız 15 tarifin
  yalnızca 6'sında aday çıktı.
- **Görevlinin notu:** Tarifin parçaları notun parçalarıyla da karşılaştırılır. Notta tarifteki bir ayrıntı varsa ("içinde
  öğrenci kartı var") tarif puanı en fazla 0,20 artar (`note_bonus`); ilgisiz not puanı düşürmez. Eşyanın adı
  karşılaştırılmaz: "Siyah kartlık" gibi genel bir ad, her siyah kartlığı öne çıkarıyordu.
- **Kategori adı:** CLIP'e verilen tarifin sonuna kategori eklenir ("siyah, köşesi çizik, cüzdan / kartlık"); eşyanın ne
  olduğunu yazmayan kişinin tarifi de doğru türe bakar.
- **Uzun tarif:** CLIP yaklaşık 40 kelimeden sonrasını görmediği için tarif 35 kelimelik, üst üste binen parçalara
  bölünür; en iyi parça sayılır.
- **Yazı:** Fotoğraftaki her yazı dört yönde okunur, emin olunan okumalar saklanır. Tarifte yazıdan söz edilmemesi puan düşürmez.
- Ağırlıklar ve otomatik eşleşme eşiği `configs/default.yaml` içinde; test setiyle ayarlanır.

### Otomatik eşleşme ve e-posta akışı

1. Görevli bulunan eşyayı kaydeder → embedding + OCR üretilir.
2. Arka planda tüm **açık** ilanlarla skor hesaplanır.
3. Eşiği geçen her ilan için `matches` kaydı (`suggested`) açılır. İlan sahibinin sayfası değişmez; aday olsa da olmasa
   da "Eşleşme olursa e-posta ile bilgilendirileceksiniz." yazar. Adres doğrulanmadığı için ilan verilince e-posta
   gönderilmez.
4. Görevli ilk 3 adaydan birini eşleştirince ilan sahibine teslim kodunun ve ilan bağlantısının olduğu "Eşyanızı teslim
   alabilirsiniz" e-postası gider. Doğru eşya aday olmadıysa görevli ilandaki "Depoda ara" ile bulup aynı düğmeyle eşleştirir.
5. Aynı onay için ikinci kez e-posta gitmez (`notifications` tablosu); geri alınıp yeniden eşleştirilirse gider.
   Gönderilemezse görevli "Yeniden gönder"i görür; ilan sahibinin sayfasında e-posta gidene kadar eşya görünmez.
6. Görevli onayı geri alırsa kişiye düzeltme e-postası gider, ilan yeniden açılır ve bu arada gelen kayıtlarla da karşılaştırılır.

Ters yön de çalışır: yeni ilan verildiğinde mevcut bulunan eşyalarla hemen karşılaştırılır, adaylar görevliye düşer.

## 5. Veritabanı şeması

| Tablo | Alanlar |
|---|---|
| `users` | Yalnızca görevliler: id, email (unique), name, password_hash, created_at |
| `found_items` | id, created_by → users, title, category, description, location, found_at, image_path, status (`stored` / `returned`), created_at |
| `lost_reports` | id, email, token (unique, ilanın gizli adresi; ilk 6 hanesi teslim kodu), description, category, location, lost_from, lost_to, image_path (boş olabilir), status (`open` / `matched` / `closed`), created_at |
| `embeddings` | id, owner_type (`found` / `lost`), owner_id, kind (`clip_img`, `clip_tile`, `clip_cut`, `dino`, `clip_txt`, `clip_part`, `clip_color`; anlamları `scorer.py`'de), dim, vector (BLOB) |
| `ocr_texts` | id, owner_type, owner_id, raw_text, clean_text, confidence |
| `matches` | id, lost_report_id, found_item_id, score, breakdown (JSON), status (`suggested` / `confirmed` / `rejected` görevli eledi / `dropped` başka onay yüzünden düştü), created_at |
| `notifications` | id, match_id, kind (`match_confirmed` / `match_cancelled`), sent_at, error |

## 6. Klasör yapısı

```
kayip-esya-eslestirme/
├── src/lostfound/
│   ├── config.py            # .env + configs/default.yaml
│   ├── logging_setup.py
│   ├── images.py            # fotoğraf doğrulama, kaydetme, küçük kopya
│   ├── db/                  # SQLAlchemy modelleri, oturum
│   ├── auth/                # şifre hash, görevli hesapları, hatalı giriş sınırı
│   ├── embeddings/          # clip_encoder.py, dino_encoder.py, focus.py (eşyayı bulma, kırpma)
│   ├── ocr/                 # reader.py, postprocess.py
│   ├── matching/            # extractor.py, colors.py, scorer.py, search.py, store.py, service.py, desk.py (görevlinin listeleri)
│   ├── notify/              # mailer.py, service.py, e-posta şablonu
│   └── web/                 # main.py, deps.py, routers/, templates/, static/, tailwind.css
├── scripts/                 # seed_demo.py, create_staff.py, evaluate.py
├── tests/
├── configs/default.yaml
├── data/                    # git'e girmez: images/, lostfound.db, eval/
├── docs/                    # PLAN.md, TEST.md (elle test rehberi), görseller, test fotoğrafları
├── Dockerfile
├── docker-compose.yml       # app + mailpit
├── requirements.txt         # testler için ayrıca requirements-dev.txt
├── package.json             # yalnızca CSS derlemek için
├── .env.example
└── README.md
```

## 7. Gün gün yol haritası (21–25 Aralık)

| Gün | Hedef | Bitti sayılması için |
|---|---|---|
| **Pzt 21** | Kurulum | Repo iskeleti, venv, `requirements.txt`, `.gitignore`, `.env.example`, README taslağı; Docker Desktop + WSL2 kurulu; boş FastAPI uygulaması container'da açılıyor. Akşam: 15–20 eşyanın fotoğrafları (her eşya için 2 farklı ortam) |
| **Sal 22** | Model katmanı | `clip_encoder`, `dino_encoder`, `ocr/reader` çalışıyor; `scripts/evaluate.py` test setinde Recall@1/5 basıyor; çok dilli CLIP ile Türkçe tarif denendi |
| **Çar 23** | Veri + eşleştirme + e-posta | SQLite şeması, kayıt anında embedding/OCR, `scorer` + arama; ağırlık ve eşik `evaluate.py` ile ayarlandı; otomatik eşleştirme, Mailpit'e düşen e-posta |
| **Per 24** | Arayüz + roller + Docker | Görevli girişi, girişsiz ilan formu ve ilanın sayfası, görevli paneli (eşya ekle, ara, eşleşme onayla, teslim et), Tailwind ile düzgün görünüm. Akşam: `Dockerfile` + `docker-compose.yml` (app + Mailpit) ilk kez ayağa kalkıyor |
| **Cum 25** | Teslim | Sabah: kod incelemesi + hata düzeltme, temel testler, demo seed verisi. Öğlen: `docker compose up` ile sıfırdan uçtan uca demo. Öğleden sonra: README (kurulum, ekran görüntüleri, Recall@k sonuçları); son PR `main`'e birleşir |

Cuma akşamı proje **bitmiş** olur; sonraya iş bırakılmaz. Her gün kendi branch'inde (`feat/kurulum`,
`feat/modeller`, ...) ilerler, gün sonunda PR ile `main`'e birleşir.

### Kayma olursa ne kısılır?

Sıra önemli: önce listenin başındakiler bırakılır, çekirdek akış (kayıt → embedding → arama → otomatik eşleşme → e-posta → Docker) asla.

1. Arayüz süslemeleri (animasyon, ekstra filtreler)
2. Birim testlerinin kapsamı (en azından skor ve giriş testleri kalır)

### Kapsam dışı (zaman kalırsa)

- FAISS (kayıt sayısı küçük, NumPy yeterli)
- Çoklu fotoğraf / eşya başına birden fazla görsel
- Şifre sıfırlama, e-posta doğrulama

## 8. Sayfalar ve uçlar

| Rol | Sayfa / uç | İş |
|---|---|---|
| Herkes | `GET /` | Tanıtım |
| Herkes | `GET/POST /lost/new` | Kayıp ilanı ver |
| İlan sahibi | `GET /lost/{token}` | İlanın durumu; onay e-postası gidince bulunan eşya ve teslim kodu |
| İlan sahibi | `GET /lost/{token}/photo`, `/item` | İlan fotoğrafı; onay e-postası gidince eşyanın fotoğrafı |
| İlan sahibi | `POST /lost/{token}/close`, `/delete` | İlanı kapat, kapalı ilanı sil |
| Görevli | `GET/POST /login`, `POST /logout` | Giriş, çıkış |
| Görevli | `GET /staff` | Genel bakış: karar bekleyenler, teslim kodu, adayı çıkmayan ilanlar, depo |
| Görevli | `GET /staff/matches` | İlan başına ilk 3 aday; `?report={id}` ilanın bulunduğu sayfayı açar |
| Görevli | `GET /staff/handover` | Teslim koduyla eşya bulma (`?code=`), teslim bekleyenler |
| Görevli | `POST /staff/matches/{id}/confirm`, `/reject` | "Bununla eşleştir", "Bu eşya değil" |
| Görevli | `POST /staff/matches` | Aramada bulunan eşyayı ilanla eşleştir |
| Görevli | `POST /staff/matches/{id}/undo`, `/mail` | Yanlış eşleştirmeyi geri al, e-postayı yeniden gönder |
| Görevli | `GET /staff/found`, `GET/POST /staff/found/new` | Eşya listesi; yeni kayıt → otomatik eşleştirme |
| Görevli | `POST /staff/found/{id}/returned` | Teslim edildi |
| Görevli | `GET /staff/reports`, `POST /staff/reports/{id}/restore` | Tüm ilanlar, elenen adayları geri getir |
| Görevli | `POST /staff/reports/{id}/close`, `/delete` | İlanı sahibinin yerine kapat, sil |
| Görevli | `GET/POST /staff/search` | Fotoğraf ve/veya tarifle arama; `?report={id}` ile ilanın kendisiyle |
| Görevli | `GET /images/found/{id}`, `/images/lost/{id}` | Fotoğraflar; `small=1` küçük kopya |
| Sistem | `GET /health` | Servis + model durumu |

## 9. Teknik notlar

- **Türkçe tarif:** Standart CLIP İngilizce eğitildi; çok dilli `xlm-roberta-base-ViT-B-32` kullanılıyor.
- **OCR:** Eşya üzerindeki yazılar sahne metni (eğik, kavisli, küçük). EasyOCR bu tür metinde Tesseract'tan genelde iyi olduğu için o kullanılıyor.
- **GPU:** Geliştirme makinesinde RTX 5070 Ti var; PyTorch'un CUDA 12.8+ derlemesi gerekiyor. Docker imajı CPU sürümüyle kurulur (her makinede çalışsın).
- **Model ağırlıkları** imaja gömülmez; ilk çalıştırmada indirilip `model-cache` volume'unda saklanır; sonraki açılışlarda internet gerekmez.
- **E-posta:** SMTP bilgileri `.env`'de. Gmail için uygulama şifresi gerekir; demo Mailpit ile yapılır (gönderilen postalar `localhost:8025`'te görünür).
- **Gizlilik:** Repo public. Gerçek kişilere ait fotoğraf, e-posta adresi ve `.env` repoya girmez; demo ve test seti yapay görsellerden oluşur.

## 10. Başarı ölçütleri

- Fotoğrafla aramada doğru eşya **ilk 5 sonuçta ≥ %80** (Recall@5). Yapay test setinde: ilk 3'te %100, ilk sırada %87.
- Tarifle aramada başarı ölçülüp raporlanır. Yapay test setinde: ilk 3'te %100, ilk sırada %87; fotoğraf ve tarif birlikteyken %93.
- Görevli eşleştirince ilan sahibine e-posta birkaç saniye içinde düşer.
- `docker compose up` ile sıfır kurulumla çalışan demo.
