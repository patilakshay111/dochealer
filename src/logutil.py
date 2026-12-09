# logutil.py: single place where logging is configured for the whole pipeline
import logging
import os
import sys
from pathlib import Path
from typing import Optional


def setup_logging(level: str = "INFO", log_file: str = "") -> logging.Logger:
    # Timestamped, single-line logs. Third-party chatter (chromadb, httpx,
    # openai, onnxruntime) is capped at WARNING so runs stay readable.
    lvl = getattr(logging, str(level or "INFO").upper(), logging.INFO)
    handlers = [logging.StreamHandler(sys.stdout)]
    if log_file:
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    logging.basicConfig(
        level=lvl,
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
        handlers=handlers,
        force=True,
    )
    for noisy in ("chromadb", "httpx", "httpcore", "openai", "onnxruntime",
                  "urllib3", "github", "charset_normalizer"):
        try:
            logging.getLogger(noisy).setLevel(logging.WARNING)
        except Exception:
            pass
    return logging.getLogger("dochealer")


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"dochealer.{name}")
