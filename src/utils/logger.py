import logging
from pathlib import Path


def get_logger(name: str) -> logging.Logger:
    """Return a concise file-and-console logger, configured once per name."""
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
    Path("logs").mkdir(exist_ok=True)
    for handler in (logging.StreamHandler(), logging.FileHandler("logs/etl_validation.log")):
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    return logger
