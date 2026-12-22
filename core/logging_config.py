import logging
from logging.handlers import RotatingFileHandler

from core.config import ConfigError, Settings, get_settings

LOG_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"


def setup_logging(settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    if settings.log_level not in logging.getLevelNamesMapping():
        raise ConfigError(f"Unknown LOG_LEVEL {settings.log_level!r}")

    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if settings.log_file:
        settings.log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(
            RotatingFileHandler(
                settings.log_file, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
            )
        )

    logging.basicConfig(
        level=settings.log_level, format=LOG_FORMAT, handlers=handlers, force=True
    )
    for name in ("httpx", "httpcore", "comtypes"):
        logging.getLogger(name).setLevel(logging.WARNING)
