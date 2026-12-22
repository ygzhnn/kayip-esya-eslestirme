import secrets
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SECRET = "degistir-beni"


class Settings(BaseSettings):
    """Ortam değişkenleri ve .env dosyası."""

    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    secret_key: str = DEFAULT_SECRET
    database_url: str = "sqlite:///data/lostfound.db"
    image_dir: str = "data/images"
    base_url: str = "http://localhost:8000"
    load_models: bool = True
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = "kayip-esya@example.com"

    @property
    def image_path(self) -> Path:
        return ROOT / self.image_dir


@lru_cache
def get_settings() -> Settings:
    return Settings()


def get_secret_key() -> str:
    """Oturum anahtarı; .env'de değiştirilmemişse data/ altında rastgele üretilir."""
    key = get_settings().secret_key
    if key and key != DEFAULT_SECRET:
        return key
    path = get_settings().image_path.parent / "secret.key"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_hex(32), encoding="utf-8")
    return path.read_text(encoding="utf-8")


@lru_cache
def _load_config() -> dict:
    with open(ROOT / "configs" / "default.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_scoring_config() -> dict:
    """configs/default.yaml içindeki skor ayarları."""
    return _load_config()["scoring"]


def get_ocr_config() -> dict:
    return _load_config()["ocr"]
