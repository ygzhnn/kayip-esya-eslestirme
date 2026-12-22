# Kayıp Eşya Eşleştirme

Yapay zekâ destekli kayıp eşya eşleştirme sistemi. Bulunan eşyaların fotoğrafları kayıt altına alınır; eşyasını
kaybeden kullanıcı fotoğraf ya da yazılı tarifle ilan verir. Sistem ikisini görsel ve anlamsal benzerliğe göre
otomatik karşılaştırır ve en iyi 3 adayı görevliye gösterir. Görevli eşleştirince ilan sahibine e-posta gider.
Kullanıcı adayları göremez; böylece başkasının eşyasını görüp sahiplenemez.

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

İlk açılışta model ağırlıkları iner (yaklaşık 2 GB). `/health` cevabında `"models": "ready"` görününce hazırdır.

Görevli hesabı açmak için:

```
docker compose exec app python scripts/create_staff.py gorevli@ornek.com "Ad Soyad"
```

Test seti varsa demo verisi (yalnızca yerel deneme için, hesaplar `scripts/seed_demo.py` içinde):

```
docker compose exec app python scripts/seed_demo.py
```

Kayıtlar `data/lostfound.db` ve `data/images/` içindedir.

### Yerelde

```
python -m venv .venv
.venv\Scripts\activate
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
pip install -r requirements.txt
copy .env.example .env
uvicorn lostfound.web.main:app --reload --app-dir src
```

E-posta denemek için `docker compose up -d mailpit` çalıştırılır ve `.env` içinde `SMTP_HOST=localhost` yazılır.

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
