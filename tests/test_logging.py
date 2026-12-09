# Offline tests for logging setup (no network, no keys needed)
import io
import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from logutil import setup_logging, get_logger, in_github_actions, gha_group, _GHAFormatter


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


def test_gha_formatter_commands():
    fmt = _GHAFormatter()
    assert fmt.format(logging.LogRecord("x", logging.WARNING, __file__, 1, "careful", None, None)).startswith("::warning::")
    assert fmt.format(logging.LogRecord("x", logging.ERROR, __file__, 1, "broken", None, None)).startswith("::error::")
    assert fmt.format(logging.LogRecord("x", logging.DEBUG, __file__, 1, "detail", None, None)).startswith("::debug::")
    assert fmt.format(logging.LogRecord("x", logging.INFO, __file__, 1, "plain", None, None)) == "plain"


def test_gha_group_local_and_actions(capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    assert in_github_actions() is False
    with gha_group("local-phase"):
        pass
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert in_github_actions() is True
    with gha_group("ci-phase"):
        pass
    out = capsys.readouterr().out
    assert "::group::ci-phase" in out and "::endgroup::" in out
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    setup_logging("INFO")
