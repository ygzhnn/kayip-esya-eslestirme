"""Test setindeki eşyalarla demo verisi oluşturur. Yalnızca yerel deneme içindir."""

import csv
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sqlalchemy import func, select  # noqa: E402

from lostfound.auth.users import create_user, find_user  # noqa: E402
from lostfound.db.models import FoundItem, LostReport  # noqa: E402
from lostfound.db.session import SessionLocal, init_db  # noqa: E402
from lostfound.images import open_upload, save_image  # noqa: E402
from lostfound.logging_setup import setup_logging  # noqa: E402
from lostfound.matching.extractor import get_extractor  # noqa: E402
from lostfound.matching.service import process_found_item, process_lost_report  # noqa: E402

DATA = ROOT / "data" / "eval"

# demo hesapları
STAFF = ("gorevli@example.com", "Demo Görevli")
MEMBER = ("kullanici@example.com", "Demo Kullanıcı")
PASSWORD = "demo-sifre-1"

ITEMS = {
    "01": ("Siyah kartlık", "Cüzdan / kartlık", "A blok koridoru"),
    "02": ("Ördekli anahtarlık", "Anahtar", "Ana giriş önü"),
    "03": ("Krem kulaklık", "Elektronik", "Bekleme salonu"),
    "04": ("Yeşil matara", "Matara / termos", "Bahçe bankı"),
    "05": ("Bordo sırt çantası", "Çanta", "Servis aracı"),
    "06": ("Beyaz şarj adaptörü", "Elektronik", "Toplantı odası"),
    "07": ("Taşınabilir şarj cihazı", "Elektronik", "Danışma bankosu"),
    "08": ("Papatyalı kalemlik", "Kırtasiye", "Derslik 204"),
    "09": ("Yuvarlak gözlük", "Gözlük", "Kafeterya"),
    "10": ("Şeritli siyah cüzdan", "Cüzdan / kartlık", "Dış merdiven"),
    "11": ("Sarı defter", "Kırtasiye", "Konferans salonu"),
    "12": ("Puantiyeli şemsiye", "Şemsiye", "Giriş holü"),
    "13": ("Çizikli siyah kartlık", "Cüzdan / kartlık", "Kafeterya"),
    "14": ("Hilalli yeşil matara", "Matara / termos", "Spor salonu"),
    "15": ("Rozetli bordo çanta", "Çanta", "Amfi 1"),
}
# önce ilan verilir, eşya sonra bulunur; adaylar görevlinin Eşleşmeler sayfasına düşer
REPORTS = {"04": True, "10": True, "11": False}  # id: fotoğraf var mı


def main() -> None:
    setup_logging()
    if not (DATA / "tarifler.csv").exists():
        sys.exit("Test seti yok: data/eval/ klasörüne koyun (içeriği README'de).")
    init_db()
    with open(DATA / "tarifler.csv", encoding="utf-8-sig", newline="") as f:
        rows = {r["id"]: r for r in csv.DictReader(f)}
    with SessionLocal() as db:
        if db.scalar(select(func.count(FoundItem.id))) or find_user(db, STAFF[0]):
            sys.exit("Veritabanında kayıt var, demo verisi eklenmedi.")
        get_extractor()  # modeller yüklenmeden karşılaştırma yapılmaz
        staff = create_user(db, *STAFF, PASSWORD, role="staff")
        member = create_user(db, *MEMBER, PASSWORD)
        for key, with_photo in REPORTS.items():
            row = rows[key]
            image = open_upload((DATA / row["sahip"]).read_bytes()) if with_photo else None
            day = date.today() - timedelta(days=7)
            report = LostReport(
                user_id=member.id,
                description=row["tarif"],
                category=ITEMS[key][1],
                lost_from=day,
                lost_to=day,
                image_path=save_image(image) if image else None,
            )
            db.add(report)
            db.commit()
            process_lost_report(db, report)
        ids = []
        for n, (key, (title, category, location)) in enumerate(ITEMS.items()):
            item = FoundItem(
                created_by=staff.id,
                title=title,
                category=category,
                location=location,
                found_at=date.today() - timedelta(days=n % 5),
                image_path=save_image(open_upload((DATA / rows[key]["bulunan"]).read_bytes())),
            )
            db.add(item)
            db.commit()
            ids.append(item.id)
    for item_id in ids:
        process_found_item(item_id)
    print(f"{len(ids)} eşya ve {len(REPORTS)} ilan eklendi. Hesaplar bu dosyanın başında.")


if __name__ == "__main__":
    main()
