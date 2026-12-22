from sqlalchemy import select
from sqlalchemy.orm import Session

from lostfound.auth.passwords import hash_password, verify_password
from lostfound.db.models import User


def find_user(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email.strip().lower()))


def create_user(db: Session, email: str, name: str, password: str, role: str = "user") -> User:
    user = User(email=email.strip().lower(), name=name.strip(), password_hash=hash_password(password), role=role)
    db.add(user)
    db.commit()
    return user


def authenticate(db: Session, email: str, password: str) -> User | None:
    user = find_user(db, email)
    return user if verify_password(password, user.password_hash if user else None) else None
