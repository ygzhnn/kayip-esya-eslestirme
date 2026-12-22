# Yapay Zekâ Destekli Kayıp Eşya Eşleştirme Sistemi — Proje Planı

## 1. Amaç

Üniversite, havalimanı, hastane, AVM gibi alanlarda **bulunan eşyaları** (fotoğraf + konum + tarih) kayıt altına almak ve
eşyasını **kaybeden kişinin** fotoğraf ya da yazılı tarifle verdiği ilanla en olası eşleşmeleri görevliye sıralamak.
Sisteme yeni bir bulunan eşya girildiğinde açık kayıp ilanlarıyla **otomatik** karşılaştırılır; görevli
adaylardan birini eşleştirince ilan sahibine **e-posta** gider.

## 2. Kararlar

| Konu | Karar |
|---|---|
| Teslim | Proje **Cuma 25 Aralık 2026**'da tamamen biter: çalışan demo, README ve sunum dahil |
| Arayüz | Görsel olarak düzgün, sade bir web arayüzü. FastAPI + Jinja2 şablonları + Tailwind (CDN); ayrı bir frontend projesi yok |
| Bildirim | Görevli eşleştirince ilan sahibine otomatik e-posta (SMTP). Geliştirmede Mailpit, gerçekte Gmail SMTP |
| Roller | **Kullanıcı** ve **görevli** ayrı; e-posta + şifre ile giriş, oturum çerezi |
| Güvenlik | Kullanıcı onaydan önce adayları, bulunan eşya fotoğraflarını ve aramayı göremez; sahte sahiplenmeyi önler |

### Roller ne yapar?

| Kullanıcı | Görevli |
|---|---|
| Kayıt olur, giriş yapar | Giriş yapar (hesabı seed script'iyle açılır) |
| Kayıp ilanı verir (fotoğraf ve/veya tarif, konum, tarih aralığı) | Bulunan eşya kaydeder (fotoğraf, kategori, konum, tarih) |
| İlanının durumunu görür ("görevli kontrolü bekleniyor") | Arama yapar, tüm ilanları ve ilan başına ilk 3 adayı görür |
| Onaylanan eşyasını görür | Eşleşmeyi onaylar / reddeder, eşyayı "teslim edildi" yapar |
| E-posta bildirimi alır | |

## 3. Modüller ve Teknolojiler

| Aşama | Açıklama | Teknolojiler |
|---|---|---|
| 1. Kayıt | Bulunan eşya ve kayıp ilanı formları, görsel yükleme | FastAPI, Pydantic, Pillow |
| 2. Ön işleme | Boyutlandırma, EXIF yön düzeltme | OpenCV / Pillow |
| 3. Metin–görüntü embedding | Tarif ↔ fotoğraf aynı uzayda; Türkçe tarif için çok dilli model | OpenCLIP (`xlm-roberta-base-ViT-B-32`) |
| 4. Görsel benzerlik | Fotoğraf ↔ fotoğraf ince ayrıntı benzerliği | DINOv2 (`dinov2_vitb14`) |
| 5. OCR | Eşya üzerindeki marka / yazı tespiti ve temizleme | EasyOCR (`tr`, `en`), regex, rapidfuzz |
| 6. Veritabanı | Kullanıcılar, kayıtlar, embedding'ler (BLOB), OCR, eşleşmeler, bildirimler | SQLite, SQLAlchemy |
| 7. Arama + skor | Vektör benzerliği + OCR eşleşmesi + tarih/kategori filtresi → tek skor | NumPy (kosinüs) |
| 8. Otomatik eşleştirme | Yeni bulunan eşya → açık ilanlar; eşiği geçen eşleşme kaydedilir | FastAPI BackgroundTasks |
| 9. Bildirim | Eşleşme olunca ilan sahibine e-posta | `smtplib`, Mailpit (geliştirme) |
| 10. Kimlik doğrulama | Kullanıcı / görevli rolleri, oturum | Starlette SessionMiddleware, bcrypt |
| 11. Arayüz | Giriş, ilan, arama, görevli paneli | Jinja2, Tailwind CSS |
| 12. Dağıtım | Uygulama + e-posta sunucusu tek komutla | Docker, Docker Compose, `.env` |
| 13. Logging | İşlem süreleri, model yükleme, hatalar | Python `logging` |

## 4. Mimari

```mermaid
flowchart LR
    U[Kullanıcı / Görevli<br/>tarayıcı] -->|HTML| APP[FastAPI + Jinja2]
    APP --> AUTH[Giriş / rol kontrolü]
    APP --> PRE[Ön işleme]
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
| Sadece fotoğraf | DINOv2 görsel–görsel + CLIP görsel–görsel + OCR metni |
| Sadece tarif | CLIP metin→görsel + tarifteki kelimeler ↔ OCR metni (ör. "Samsung", "ODTÜ") |
| Fotoğraf + tarif | Hepsi |

### Skor

```
skor = w_dino·sim_dino + w_clip_img·sim_clip_img + w_clip_txt·sim_clip_txt + w_ocr·sim_ocr
```

- Önce **filtre**: bulunma tarihi ≥ kayıp tarih aralığının başı; kategori girilmişse aynı kategori.
- Eksik sinyalin ağırlığı diğerlerine dağıtılır (tarif yoksa `w_clip_txt = 0`).
- Ağırlıklar ve otomatik eşleşme eşiği `configs/default.yaml` içinde; test setiyle ayarlanır.

### Otomatik eşleşme ve e-posta akışı

1. Görevli bulunan eşyayı kaydeder → embedding + OCR üretilir.
2. Arka planda tüm **açık** ilanlarla skor hesaplanır.
3. Eşiği geçen her ilan için `matches` kaydı (`suggested`) açılır. Kullanıcı yalnızca
   "görevli kontrolü bekleniyor" yazısını görür.
4. Görevli ilk 3 adaydan birini eşleştirince kullanıcıya "Eşyanızı teslim alabilirsiniz" e-postası gider.
5. Aynı ilan–eşya çifti için ikinci kez e-posta gitmez (`notifications` tablosu).

Ters yön de çalışır: yeni ilan verildiğinde mevcut bulunan eşyalarla hemen karşılaştırılır, adaylar görevliye düşer.

## 5. Veritabanı şeması

| Tablo | Alanlar |
|---|---|
| `users` | id, email (unique), name, password_hash, role (`user` / `staff`), created_at |
| `found_items` | id, created_by → users, title, category, description, location, found_at, image_path, status (`stored` / `returned`), created_at |
| `lost_reports` | id, user_id → users, description, category, location, lost_from, lost_to, image_path (boş olabilir), status (`open` / `matched` / `closed`), created_at |
| `embeddings` | id, owner_type (`found` / `lost`), owner_id, kind (`clip_img` / `clip_txt` / `dino`), dim, vector (BLOB) |
| `ocr_texts` | id, owner_type, owner_id, raw_text, clean_text, confidence |
| `matches` | id, lost_report_id, found_item_id, score, breakdown (JSON), status (`suggested` / `confirmed` / `rejected`), created_at |
| `notifications` | id, user_id, match_id, kind (`match_found` / `match_confirmed`), sent_at, error |

## 6. Klasör yapısı

```
kayip-esya-eslestirme/
├── src/lostfound/
│   ├── config.py            # .env + configs/default.yaml
│   ├── logging_setup.py
│   ├── db/                  # SQLAlchemy modelleri, oturum, repository
│   ├── auth/                # şifre hash, oturum, rol kontrolü
│   ├── embeddings/          # clip_encoder.py, dino_encoder.py
│   ├── ocr/                 # reader.py, postprocess.py
│   ├── matching/            # scorer.py, search.py, auto_match.py
│   ├── notify/              # mailer.py, e-posta şablonları
│   └── web/                 # main.py, routers/, templates/, static/
├── scripts/                 # seed_demo.py, create_staff.py, evaluate.py
├── tests/
├── configs/default.yaml
├── data/                    # git'e girmez: images/, lostfound.db, eval/
├── docs/PLAN.md
├── Dockerfile
├── docker-compose.yml       # app + mailpit
├── requirements.txt
├── .env.example
└── README.md
```

## 7. Gün gün yol haritası (21–25 Aralık)

| Gün | Hedef | Bitti sayılması için |
|---|---|---|
| **Pzt 21** | Kurulum | Repo iskeleti, venv, `requirements.txt`, `.gitignore`, `.env.example`, README taslağı; Docker Desktop + WSL2 kurulu; boş FastAPI uygulaması container'da açılıyor. Akşam: 15–20 eşyanın fotoğrafları (her eşya için 2 farklı ortam) |
| **Sal 22** | Model katmanı | `clip_encoder`, `dino_encoder`, `ocr/reader` çalışıyor; `scripts/evaluate.py` test setinde Recall@1/5 basıyor; çok dilli CLIP ile Türkçe tarif denendi |
| **Çar 23** | Veri + eşleştirme + e-posta | SQLite şeması, kayıt anında embedding/OCR, `scorer` + arama; ağırlık ve eşik `evaluate.py` ile ayarlandı; otomatik eşleştirme, Mailpit'e düşen e-posta |
| **Per 24** | Arayüz + roller + Docker | Giriş / kayıt, kullanıcı paneli (ilan ver, ara, eşleşmelerim), görevli paneli (eşya ekle, eşleşme onayla, teslim et), Tailwind ile düzgün görünüm. Akşam: `Dockerfile` + `docker-compose.yml` (app + Mailpit) ilk kez ayağa kalkıyor |
| **Cum 25** | Teslim | Sabah: kod incelemesi + hata düzeltme, temel testler, demo seed verisi. Öğlen: `docker compose up` ile sıfırdan uçtan uca demo. Öğleden sonra: README (kurulum, ekran görüntüleri, Recall@k sonuçları) + sunum; son PR `main`'e birleşir |

Cuma akşamı proje **bitmiş** olur; sonraya iş bırakılmaz. Her gün kendi branch'inde (`feat/kurulum`,
`feat/modeller`, ...) ilerler, gün sonunda PR ile `main`'e birleşir.

### Kayma olursa ne kısılır?

Sıra önemli: önce listenin başındakiler bırakılır, çekirdek akış (kayıt → embedding → arama → otomatik eşleşme → e-posta → Docker) asla.

1. Arayüz süslemeleri (animasyon, ekstra filtreler)
2. Birim testlerinin kapsamı (en azından skor ve giriş testleri kalır)

### Kapsam dışı (zaman kalırsa)

- YOLO ile eşyayı arka plandan kırpma
- FAISS (kayıt sayısı küçük, NumPy yeterli)
- Çoklu fotoğraf / eşya başına birden fazla görsel
- Şifre sıfırlama, e-posta doğrulama

## 8. Sayfalar ve uçlar

| Rol | Sayfa / uç | İş |
|---|---|---|
| Herkes | `GET/POST /login`, `/register`, `/logout` | Giriş, kayıt |
| Kullanıcı | `GET/POST /lost/new` | Kayıp ilanı ver |
| Görevli | `GET/POST /staff/search` | Fotoğraf ve/veya tarifle arama |
| Kullanıcı | `GET /me/reports` | Kendi ilanları ve durumları |
| Görevli | `GET/POST /staff/found/new` | Bulunan eşya kaydı → otomatik eşleştirme |
| Görevli | `GET /staff/matches` | Önerilen eşleşmeler, onay / ret |
| Görevli | `POST /staff/matches/{id}/undo` | Yanlış eşleştirmeyi geri al |
| Görevli | `POST /staff/found/{id}/returned` | Teslim edildi |
| Sistem | `GET /health` | Servis + model durumu |

## 9. Teknik notlar

- **Türkçe tarif:** Standart CLIP İngilizce eğitildi; çok dilli `xlm-roberta-base-ViT-B-32` kullanılacak.
- **OCR:** Eşya üzerindeki yazılar sahne metni (eğik, kavisli, küçük). EasyOCR bu tür metinde Tesseract'tan genelde iyi; zaman kısıtı yüzünden doğrudan EasyOCR ile başlanacak.
- **GPU:** Geliştirme makinesinde RTX 5070 Ti var; PyTorch'un CUDA 12.8+ derlemesi gerekiyor. Docker imajı CPU sürümüyle kurulur (her makinede çalışsın).
- **Model ağırlıkları** imaja gömülmez; ilk çalıştırmada indirilip `model-cache` volume'unda saklanır.
- **E-posta:** SMTP bilgileri `.env`'de. Gmail için uygulama şifresi gerekir; demo Mailpit ile yapılır (gönderilen postalar `localhost:8025`'te görünür).
- **Gizlilik:** Repo public. Gerçek kişilere ait fotoğraf, e-posta adresi ve `.env` repoya girmez; demo verisi kendi eşyalarımızdan.

## 10. Başarı ölçütleri

- Fotoğrafla aramada doğru eşya **ilk 5 sonuçta ≥ %80** (Recall@5).
- Tarifle aramada Recall@10 ölçülüp raporlanır.
- Bulunan eşya eklendikten sonra eşleşen ilanın sahibine e-posta birkaç saniye içinde düşer.
- `docker compose up` ile sıfır kurulumla çalışan demo.
