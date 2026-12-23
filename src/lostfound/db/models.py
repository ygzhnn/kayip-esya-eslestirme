import secrets
from datetime import date, datetime

from sqlalchemy import JSON, ForeignKey, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

CATEGORIES = [
    "Cüzdan / kartlık",
    "Anahtar",
    "Çanta",
    "Elektronik",
    "Matara / termos",
    "Gözlük",
    "Kırtasiye",
    "Giyim / aksesuar",
    "Takı / saat",
    "Şemsiye",
    "Diğer",
]
OTHER = "Diğer"


class Base(DeclarativeBase):
    pass


class User(Base):
    """Görevli hesabı; ilan verenin hesabı yoktur."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)


class FoundItem(Base):
    __tablename__ = "found_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(100))
    category: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(default="")
    location: Mapped[str] = mapped_column(String(150))
    found_at: Mapped[date]
    image_path: Mapped[str]
    status: Mapped[str] = mapped_column(String(10), default="stored")  # stored / returned
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)

    matches: Mapped[list["Match"]] = relationship(back_populates="found_item")


class LostReport(Base):
    __tablename__ = "lost_reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254))
    # ilanın gizli adresi; bilen kişi ilanın sahibi sayılır
    token: Mapped[str] = mapped_column(String(32), unique=True, default=lambda: secrets.token_hex(16))
    description: Mapped[str] = mapped_column(default="")
    category: Mapped[str] = mapped_column(String(40))
    location: Mapped[str] = mapped_column(String(150), default="")
    lost_from: Mapped[date]
    lost_to: Mapped[date]
    image_path: Mapped[str | None]
    status: Mapped[str] = mapped_column(String(10), default="open")  # open / matched / closed
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)

    matches: Mapped[list["Match"]] = relationship(back_populates="lost_report", order_by="Match.score.desc()")

    @property
    def pickup_code(self) -> str:
        """Onay e-postasında yazar, görevli eşyayı vermeden önce sorar."""
        return self.token[:6].upper()


class Embedding(Base):
    __tablename__ = "embeddings"
    __table_args__ = (UniqueConstraint("owner_type", "owner_id", "kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_type: Mapped[str] = mapped_column(String(5))  # found / lost
    owner_id: Mapped[int]
    kind: Mapped[str] = mapped_column(String(10))  # Features'taki vektör alanının adı
    dim: Mapped[int]
    vector: Mapped[bytes] = mapped_column(LargeBinary)


class OcrText(Base):
    __tablename__ = "ocr_texts"
    __table_args__ = (UniqueConstraint("owner_type", "owner_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_type: Mapped[str] = mapped_column(String(5))
    owner_id: Mapped[int]
    raw_text: Mapped[str]
    clean_text: Mapped[str]
    confidence: Mapped[float]


class Match(Base):
    __tablename__ = "matches"
    __table_args__ = (UniqueConstraint("lost_report_id", "found_item_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    lost_report_id: Mapped[int] = mapped_column(ForeignKey("lost_reports.id"))
    found_item_id: Mapped[int] = mapped_column(ForeignKey("found_items.id"))
    score: Mapped[float]
    breakdown: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(10), default="suggested")  # suggested / confirmed / rejected / dropped
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)

    lost_report: Mapped[LostReport] = relationship(back_populates="matches")
    found_item: Mapped[FoundItem] = relationship(back_populates="matches")
    notifications: Mapped[list["Notification"]] = relationship()


class Notification(Base):
    __tablename__ = "notifications"
    # aynı eşleşme için aynı e-posta iki kez gitmesin
    __table_args__ = (UniqueConstraint("match_id", "kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"))
    kind: Mapped[str] = mapped_column(String(20))  # match_confirmed / match_cancelled
    sent_at: Mapped[datetime | None]
    error: Mapped[str | None]
