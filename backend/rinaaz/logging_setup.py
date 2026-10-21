"""File logging for the `rinaaz` logger: 1 MB x 5 rotating files. Log only ids, usernames, ips, exception types and
paths: never passwords, cookies, request bodies or secrets."""
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_NAME = "rinaaz"
_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def setup(log_dir) -> logging.Logger:
    """Attach the file handler (replacing one from an earlier call, so lines are never doubled)."""
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(LOG_NAME)
    for old in [h for h in logger.handlers if getattr(h, "_rinaaz_file", False)]:
        logger.removeHandler(old)
        old.close()
    handler = RotatingFileHandler(log_dir / "rinaaz.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8")
    handler.setFormatter(logging.Formatter(_FORMAT))
    handler._rinaaz_file = True
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    return logger
