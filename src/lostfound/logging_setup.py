import logging


def setup_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # model yüklenirken kütüphanelerin satırları kendi kayıtlarımızı boğmasın
    for name in ("httpx", "httpx2", "huggingface_hub"):
        logging.getLogger(name).setLevel(logging.WARNING)
    # model diskte yokken "indirilemedi" diye hata yazıyor, oysa hemen ardından indiriyoruz
    logging.getLogger("open_clip").setLevel(logging.CRITICAL)
