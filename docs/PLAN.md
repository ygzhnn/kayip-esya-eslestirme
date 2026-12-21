# Yapay Zekâ Destekli Kayıp Eşya Eşleştirme Sistemi — Proje Planı

## 1. Amaç

Üniversite, havalimanı, hastane, AVM gibi alanlarda **bulunan eşyaları** (fotoğraf + konum + tarih) kayıt altına almak ve
eşyasını **kaybeden kişinin** fotoğraf ya da yazılı tarifle yaptığı aramayı en olası eşleşmelere göre sıralamak.
Sisteme yeni bir bulunan eşya girildiğinde açık kayıp ilanlarıyla **otomatik** karşılaştırılır.

## 2. Modüller ve Teknolojiler

| Aşama | Açıklama | Teknolojiler |
|---|---|---|
| 1. Kayıt (Ingestion) | Bulunan eşya: fotoğraf, kategori, konum, tarih, not. Kayıp ilanı: fotoğraf ve/veya tarif, konum, tarih aralığı, iletişim | FastAPI, Pydantic, Pillow |
| 2. Ön işleme | Görseli boyutlandırma, EXIF yön düzeltme, (opsiyonel) eşyayı arka plandan kırpma | OpenCV, (ops.) YOLOv8 / rembg |
| 3. Metin–görüntü embedding | Tarif ↔ fotoğraf aynı uzayda; Türkçe tarif için çok dilli model | OpenCLIP (`xlm-roberta-base-ViT-B-32`) |
| 4. Görsel benzerlik | Fotoğraf ↔ fotoğraf ince ayrıntı benzerliği (renk, desen, çizik) | DINOv2 (`dinov2_vitb14`) |
| 5. OCR | Eşya üzerindeki marka / yazı / etiket tespiti, temizleme | EasyOCR veya Tesseract (`tur+eng`), regex, rapidfuzz (Levenshtein) |
| 6. Veritabanı | Kayıtlar, embedding'ler (BLOB), OCR metinleri, eşleşmeler | SQLite, SQLAlchemy |
| 7. Arama ve skor birleştirme | Vektör benzerliği + OCR eşleşmesi + tarih/konum/kategori filtresi → tek skor | NumPy (kosinüs), ileride FAISS |
| 8. Otomatik eşleştirme | Yeni bulunan eşya → açık ilanlarla karşılaştır, eşiği geçenleri `matches` tablosuna yaz | FastAPI BackgroundTasks |
| 9. Arayüz | Eşya kaydı, arama, eşleşme listesi, onay/ret | Streamlit |
| 10. Dağıtım | API + arayüz tek komutla ayağa kalkar | Docker, Docker Compose, `.env` |
| 11. Logging & hata yönetimi | İşlem süreleri, model yükleme, hatalar | Python `logging`, try/except |
| 12. Değerlendirme | Recall@1/5/10, MRR; ağırlık ve eşik ayarı | Kendi test seti, `scripts/evaluate.py` |

## 3. Mimari

```mermaid
flowchart LR
    UI[Streamlit arayüz] -->|HTTP| API[FastAPI]
    API --> PRE[Ön işleme]
    PRE --> CLIP[OpenCLIP<br/>görsel + metin]
    PRE --> DINO[DINOv2<br/>görsel]
    PRE --> OCR[OCR<br/>marka / yazı]
    CLIP --> DB[(SQLite)]
    DINO --> DB
    OCR --> DB
    API --> SEARCH[Arama + skor birleştirme]
    SEARCH --> DB
    API -->|yeni bulunan eşya| AUTO[Otomatik eşleştirme]
    AUTO --> SEARCH
    AUTO --> DB
```

### Arama senaryoları

| Sorgu | Kullanılan sinyaller |
|---|---|
| Sadece fotoğraf | DINOv2 görsel–görsel + CLIP görsel–görsel + OCR metin eşleşmesi |
| Sadece tarif | CLIP metin→görsel + tarifteki kelimeler ↔ OCR metni (ör. "Samsung", "ODTÜ") |
| Fotoğraf + tarif | Hepsi |

### Skor

```
skor = w_dino·sim_dino + w_clip_img·sim_clip_img + w_clip_txt·sim_clip_txt + w_ocr·sim_ocr
```

- Önce **sert filtreler**: bulunma tarihi ≥ kayıp tarih aralığının başı, kategori (girilmişse).
- Konum yakınlığı küçük bir bonus olarak eklenir (aynı bina/alan).
- Eksik sinyalin ağırlığı diğerlerine dağıtılır (ör. tarif yoksa `w_clip_txt = 0`).
- Ağırlıklar ve otomatik eşleşme eşiği test setiyle ayarlanır, `configs/default.yaml` içinde tutulur.

## 4. Veritabanı şeması (ilk sürüm)

| Tablo | Alanlar |
|---|---|
| `found_items` | id, title, category, description, location, found_at, image_path, status (`stored` / `returned`), created_at |
| `lost_reports` | id, description, category, location, lost_from, lost_to, contact, image_path (boş olabilir), status (`open` / `matched` / `closed`), created_at |
| `embeddings` | id, owner_type (`found` / `lost`), owner_id, kind (`clip_img` / `clip_txt` / `dino`), dim, vector (BLOB) |
| `ocr_texts` | id, owner_type, owner_id, raw_text, clean_text, confidence |
| `matches` | id, lost_report_id, found_item_id, score, breakdown (JSON), status (`suggested` / `confirmed` / `rejected`), created_at |

Kayıt sayısı birkaç on bini geçene kadar tüm vektörleri belleğe alıp NumPy ile kosinüs benzerliği yeterli.
Arama katmanı bir arayüzün arkasında tutulur; gerekirse FAISS'e geçmek tek dosyalık değişiklik olur.

## 5. Klasör yapısı

```
kayip-esya-eslestirme/
├── src/lostfound/
│   ├── config.py            # .env + configs/*.yaml okuma
│   ├── logging_setup.py
│   ├── db/                  # SQLAlchemy modelleri, repository
│   ├── preprocessing/       # boyutlandırma, kırpma
│   ├── embeddings/          # clip_encoder.py, dino_encoder.py
│   ├── ocr/                 # reader.py, postprocess.py
│   ├── matching/            # index.py, scorer.py, auto_match.py
│   └── api/                 # main.py, routers/, schemas.py
├── ui/streamlit_app.py
├── scripts/                 # seed_demo.py, evaluate.py, reindex.py
├── notebooks/               # model denemeleri
├── tests/
├── configs/default.yaml
├── data/                    # git'e girmez: images/, lostfound.db, eval/
├── docs/PLAN.md
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── .env.example
└── README.md
```

## 6. Yol haritası

Her aşama ayrı bir branch (`feat/...`) ve GitHub'da bir PR olarak ilerler. Süreler kaba tahmindir.

| # | Aşama | Çıktı | Süre |
|---|---|---|---|
| 0 | **Kurulum** | Repo iskeleti, venv, `requirements.txt`, `.gitignore`, README; Docker Desktop + WSL2 kurulumu; "hello" FastAPI'nin container'da çalışması | 1–2 gün |
| 1 | **Test veri seti** | 30–50 eşyanın 2–3 farklı koşulda fotoğrafı (sahibin çektiği ↔ bulunan hâli), her biri için Türkçe tarif; `data/eval/pairs.csv` | 2 gün |
| 2 | **Model denemeleri** | OpenCLIP ve DINOv2 ile embedding çıkarma, baseline Recall@k; OCR karşılaştırması (EasyOCR vs Tesseract); Türkçe tarif için çok dilli CLIP vs çeviri karşılaştırması | 3–4 gün |
| 3 | **Veritabanı + kayıt** | Şema, repository katmanı, görsel saklama, kayıt anında embedding + OCR üretimi | 2–3 gün |
| 4 | **Arama + skor birleştirme** | `scorer.py`, filtreler, `evaluate.py` ile ağırlık/eşik ayarı | 3 gün |
| 5 | **Otomatik eşleştirme** | Yeni bulunan eşya → açık ilanlar; `matches` kaydı, log; ilan sahibine bildirim (şimdilik log/tablo) | 1–2 gün |
| 6 | **API + arayüz** | FastAPI uçları, Streamlit sayfaları (kayıt, arama, eşleşmeler) | 3 gün |
| 7 | **Docker Compose** | `api` + `ui` servisleri, `data` ve model cache volume'ları, `.env`; tek komutla çalışan demo | 1–2 gün |
| 8 | **Kalite + teslim** | Birim testleri, logging, hata yönetimi, README, demo verisi, sunum | 2–3 gün |

### Planlanan API uçları

| Metot | Yol | İş |
|---|---|---|
| POST | `/found-items` | Bulunan eşya kaydı (multipart: görsel + alanlar), otomatik eşleştirmeyi tetikler |
| POST | `/lost-reports` | Kayıp ilanı (görsel ve/veya tarif) |
| POST | `/search` | Anlık arama, sıralı sonuç + skor dökümü |
| GET | `/lost-reports/{id}/matches` | İlana önerilen eşleşmeler |
| POST | `/matches/{id}/confirm` · `/reject` | Görevlinin onayı / reddi |
| GET | `/health` | Servis + model durumu |

## 7. Teknik notlar

- **Türkçe tarif:** Standart CLIP modelleri İngilizce eğitildi. Çok dilli `xlm-roberta-base-ViT-B-32` (LAION) ile
  "tarifi İngilizceye çevirip standart CLIP'e verme" yöntemi 2. aşamada karşılaştırılacak.
- **OCR:** Eşya üzerindeki yazılar belge değil sahne metni (eğik, kavisli, küçük). Bu tür metinde EasyOCR genelde
  Tesseract'tan iyi; ikisi test setinde denenip seçilecek. Çıkan metin regex + Levenshtein ile temizlenip tarifle eşleştirilecek.
- **GPU:** Geliştirme makinesinde RTX 5070 Ti (Blackwell) var; bu kart PyTorch'un CUDA 12.8+ derlemelerini istiyor.
  Docker imajı varsayılan olarak **CPU** sürümüyle kurulacak (imaj küçük kalsın, her makinede çalışsın);
  GPU'lu compose profili opsiyonel.
- **Model ağırlıkları** imaja gömülmez; ilk çalıştırmada indirilip bir volume'da (`model-cache`) saklanır.
- **Gizlilik:** Repo public. Gerçek kişilere ait fotoğraf, iletişim bilgisi ve `.env` repoya girmez; demo verisi kendi eşyalarımızdan.

## 8. Başarı ölçütleri

- Fotoğrafla aramada doğru eşya **ilk 5 sonuçta ≥ %80** (Recall@5).
- Tarifle aramada Recall@10 ölçülüp raporlanır.
- 1.000 kayıtlık veritabanında arama < 1 sn (CPU).
- `docker compose up` ile sıfır kurulumla çalışan demo.

## 9. Açık sorular

- Teslim tarihi / toplam süre?
- Arayüz Streamlit ile yeterli mi, yoksa ayrı bir web önyüzü mü bekleniyor?
- Bildirim gerçekten gönderilecek mi (e-posta), yoksa sistem içinde listelemek yeterli mi?
- Kullanıcı / görevli ayrımı (giriş sistemi) kapsamda mı?
