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
              "INPUT_LLM_BASE_URL", "LLM_BASE_URL", "OPENAI_API_KEY", "GITHUB_TOKEN"):
        os.environ.pop(k, None)
    os.environ.update(env)
    import config
    return importlib.reload(config)


def test_default_is_github_models():
    config = _reload_config({"GITHUB_TOKEN": "gh_test"})
    assert config.LLM_PROVIDER == "github-models"
    resolved = config.resolve_llm()
    assert resolved["provider"] == "github-models"
    assert resolved["base_url"] == config.GITHUB_MODELS_BASE_URL
    assert resolved["model"] == "openai/gpt-4o-mini"
    assert resolved["api_key"] == "gh_test"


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


def test_no_credentials_gives_none():
    config = _reload_config({})
    if not os.getenv("OPENAI_API_KEY") and not os.getenv("GITHUB_TOKEN"):
        resolved = config.resolve_llm()
        assert resolved["provider"] in ("github-models", "none")
        if resolved["provider"] == "github-models":
            assert resolved["api_key"] == ""
