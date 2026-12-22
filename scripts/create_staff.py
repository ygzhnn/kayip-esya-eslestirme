"""Görevli hesabı açar: python scripts/create_staff.py e-posta "Ad Soyad" """

import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from lostfound.auth.passwords import password_error  # noqa: E402
from lostfound.auth.users import create_user, find_user  # noqa: E402
from lostfound.db.session import SessionLocal, init_db  # noqa: E402

if len(sys.argv) != 3:
    sys.exit(__doc__)
email, name = sys.argv[1:]
init_db()
with SessionLocal() as db:
    if find_user(db, email):
        sys.exit("Bu e-posta zaten kayıtlı.")
    password = getpass.getpass("Şifre: ")
    if error := password_error(password):
        sys.exit(error)
    create_user(db, email, name, password, role="staff")
print("Görevli hesabı açıldı.")
