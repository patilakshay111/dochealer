# logutil.py: single place where logging is configured for the whole pipeline.
# Locally: timestamped single-line logs. In GitHub Actions (GITHUB_ACTIONS=true):
# workflow commands are emitted so steps get collapsible groups and annotations.
import logging
import os
import sys
from contextlib import contextmanager
from pathlib import Path


def in_github_actions() -> bool:
    return os.getenv("GITHUB_ACTIONS", "").lower() == "true"


class _GHAFormatter(logging.Formatter):
    # Maps levels to Actions commands: WARNING -> ::warning::, ERROR+ -> ::error::.
    # INFO stays plain (Actions adds its own timestamps).
    def format(self, record: logging.LogRecord) -> str:
        msg = record.getMessage()
        if record.levelno >= logging.ERROR:
            return f"::error::{msg}"
        if record.levelno >= logging.WARNING:
            return f"::warning::{msg}"
        if record.levelno <= logging.DEBUG:
            return f"::debug::{msg}"
        return msg


def setup_logging(level: str = "INFO", log_file: str = "") -> logging.Logger:
    # Timestamped locally; Actions-command format under GITHUB_ACTIONS.
    # Third-party chatter (chromadb, httpx, openai, onnxruntime) is capped at
    # WARNING so runs stay readable. Optional file handler always uses the
    # timestamped format so artifacts are greppable.
    lvl = getattr(logging, str(level or "INFO").upper(), logging.INFO)
    gha = in_github_actions()
    handlers: list = [logging.StreamHandler(sys.stdout)]
    handlers[0].setFormatter(
        _GHAFormatter() if gha
        else logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
                               datefmt="%H:%M:%S")
    )
    if log_file:
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(logging.Formatter(
            "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s", datefmt="%H:%M:%S"))
        handlers.append(file_handler)
    logging.basicConfig(level=lvl, handlers=handlers, force=True)
    for noisy in ("chromadb", "httpx", "httpcore", "openai", "onnxruntime",
                  "urllib3", "github", "charset_normalizer"):
        try:
            logging.getLogger(noisy).setLevel(logging.WARNING)
        except Exception:
            pass
    return logging.getLogger("dochealer")


def get_logger(name: str) -> logging.Logger:
    # Child logger so file/console output shows the area (pipeline, repair, checks)
    return logging.getLogger("dochealer." + name)


@contextmanager
def gha_group(title: str):
    # Collapsible group in Actions logs; plain INFO line locally.
    if in_github_actions():
        print(f"::group::{title}", flush=True)
        try:
            yield
        finally:
            print("::endgroup::", flush=True)
    else:
        get_logger("pipeline").info(title)
        yield
