from functools import lru_cache
from pathlib import Path

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Ortam değişkenleri ve .env dosyası."""

    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    secret_key: str = "degistir-beni"
    database_url: str = "sqlite:///data/lostfound.db"
    image_dir: str = "data/images"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = "kayip-esya@example.com"


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def get_scoring_config() -> dict:
    """configs/default.yaml içindeki skor ayarları."""
    with open(ROOT / "configs" / "default.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)["scoring"]
