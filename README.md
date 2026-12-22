# Kayıp Eşya Eşleştirme

Yapay zekâ destekli kayıp eşya eşleştirme sistemi. Bulunan eşyaların fotoğrafları kayıt altına alınır; eşyasını
kaybeden kullanıcı fotoğraf ya da yazılı tarifle arama yapar. Sistem eşyaları görsel ve anlamsal benzerliğe göre
sıralar, yeni bulunan eşya açık kayıp ilanlarıyla otomatik karşılaştırılır ve eşleşme olursa ilan sahibine e-posta gider.

Teknolojiler: OpenCLIP, DINOv2, EasyOCR, SQLite, FastAPI, Docker.
Tasarım ve yol haritası: [docs/PLAN.md](docs/PLAN.md)

> Proje geliştirme aşamasında; kurulum adımları aşağıda, özellikler ilerledikçe eklenecek.

## Kurulum

### Docker ile (önerilen)

```
copy .env.example .env
docker compose up --build
```

- Uygulama: http://localhost:8000 (sağlık kontrolü: `/health`)
- Gönderilen e-postalar (Mailpit): http://localhost:8025

### Yerelde

```
python -m venv .venv
.venv\Scripts\activate
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
pip install -r requirements.txt
copy .env.example .env
uvicorn lostfound.web.main:app --reload --app-dir src
```

NVIDIA kartı yoksa adresin sonundaki `cu128` yerine `cpu` yazılır. Model ağırlıkları ilk çalıştırmada iner.

Testler: `pytest`

## Model değerlendirme

```
python scripts/evaluate.py --compare-clip
```

Test seti `data/eval/` altında durur (git'e girmez): `fotograflar/01_a.jpg` sahibinin fotoğrafı, `01_b.jpg` aynı
eşyanın bulunmuş hâli; `tarifler.csv` tarifler, `test.csv` birbirine benzeyen eşya çiftleri.

## Klasörler

| Klasör | İçerik |
|---|---|
| `src/lostfound/` | Uygulama kodu (web, db, auth, embeddings, ocr, matching, notify) |
| `configs/` | Skor ağırlıkları ve eşikler |
| `scripts/` | Seed ve değerlendirme script'leri |
| `tests/` | Testler |
| `data/` | Veritabanı ve yüklenen görseller (git'e girmez) |
| `docs/` | Proje planı |
