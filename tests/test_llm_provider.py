# Offline tests for LLM provider resolution (no network, no keys needed)
import importlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))


def _reload_config(env: dict):
    for k in ("INPUT_LLM_PROVIDER", "LLM_PROVIDER", "INPUT_LLM_MODEL", "LLM_MODEL",
              "INPUT_LLM_BASE_URL", "LLM_BASE_URL", "OPENAI_API_KEY", "GEMINI_API_KEY",
              "GOOGLE_API_KEY", "GITHUB_TOKEN"):
        os.environ.pop(k, None)
    os.environ.update(env)
    import config
    return importlib.reload(config)


def test_default_is_openai():
    config = _reload_config({})
    assert config.LLM_PROVIDER == "openai"
    resolved = config.resolve_llm()
    assert resolved["provider"] == "openai"
    assert resolved["model"] == "gpt-4o-mini"
    assert resolved["api_key"] == ""


def test_gemini_free_tier():
    config = _reload_config({"LLM_PROVIDER": "gemini", "GEMINI_API_KEY": "g-test"})
    resolved = config.resolve_llm()
    assert resolved["provider"] == "gemini"
    assert resolved["model"] == "gemini-2.0-flash"
    assert resolved["base_url"] == config.GEMINI_BASE_URL
    assert resolved["api_key"] == "g-test"


def test_openai_switch():
    config = _reload_config({"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "sk-test"})
    resolved = config.resolve_llm()
    assert resolved["provider"] == "openai"
    assert resolved["model"] == "gpt-4o-mini"
    assert resolved["api_key"] == "sk-test"
    assert resolved["base_url"] == ""


def test_custom_gateway_for_claude_via_openrouter():
    config = _reload_config({
        "LLM_PROVIDER": "custom",
        "LLM_BASE_URL": "https://openrouter.ai/api/v1",
        "LLM_MODEL": "anthropic/claude-sonnet-4",
        "OPENAI_API_KEY": "or-test",
    })
    resolved = config.resolve_llm()
    assert resolved["provider"] == "custom"
    assert resolved["base_url"] == "https://openrouter.ai/api/v1"
    assert resolved["model"] == "anthropic/claude-sonnet-4"


def test_auto_prefers_keys_and_falls_back_to_none():
    config = _reload_config({"LLM_PROVIDER": "auto", "GEMINI_API_KEY": "g-test"})
    assert config.resolve_llm()["provider"] == "gemini"
    config = _reload_config({"LLM_PROVIDER": "auto", "OPENAI_API_KEY": "sk-test"})
    assert config.resolve_llm()["provider"] == "openai"
    config = _reload_config({"LLM_PROVIDER": "auto"})
    if not os.getenv("OPENAI_API_KEY") and not os.getenv("GEMINI_API_KEY"):
        assert config.resolve_llm()["provider"] == "none"
