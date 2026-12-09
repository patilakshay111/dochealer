# Offline tests for logging setup (no network, no keys needed)
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from logutil import setup_logging, get_logger


def test_setup_logging_levels_and_format():
    log = setup_logging("DEBUG")
    assert log.getEffectiveLevel() == logging.DEBUG
    assert logging.getLogger("chromadb").level >= logging.WARNING
    assert logging.getLogger("httpx").level >= logging.WARNING
    assert logging.getLogger("openai").level >= logging.WARNING
    log2 = setup_logging("WARNING")
    assert log2.getEffectiveLevel() == logging.WARNING
    setup_logging("INFO")


def test_setup_logging_to_file(tmp_path):
    target = tmp_path / "run.log"
    log = setup_logging("INFO", str(target))
    get_logger("test").info("hello-log-file")
    for h in logging.getLogger().handlers:
        try:
            h.flush()
        except Exception:
            pass
    assert target.exists()
    assert "hello-log-file" in target.read_text(encoding="utf-8")
    setup_logging("INFO")
