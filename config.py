# Load configuration from environment variables for the DocHealer project
import os
from typing import Dict
from dotenv import load_dotenv

load_dotenv()

# Quiet noisy libraries before they initialise
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
os.environ.setdefault("CHROMA_TELEMETRY_ENABLED", "False")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")


def _get_env(*names: str, default: str = "") -> str:
    # Supports both plain env vars and GitHub Docker-action INPUT_* vars
    for name in names:
        value = os.getenv(name)
        if value not in (None, ""):
            return value
    return default


# OpenAI API configuration (INPUT_OPENAI_API_KEY comes from action.yml)
OPENAI_API_KEY = _get_env("INPUT_OPENAI_API_KEY", "OPENAI_API_KEY")

# Slack webhook for alerts
SLACK_WEBHOOK_URL = _get_env("INPUT_SLACK_WEBHOOK_URL", "SLACK_WEBHOOK_URL")

# GitHub token for PR creation and diff parsing
GITHUB_TOKEN = _get_env("INPUT_GITHUB_TOKEN", "GITHUB_TOKEN")

# LLM provider (default: github-models = Copilot-powered, no OpenAI key needed).
# Switch with LLM_PROVIDER=openai|github-models|ollama|custom.
# openai needs OPENAI_API_KEY. github-models needs GITHUB_TOKEN (models:read).
# Claude/others work via an OpenAI-compatible gateway: provider=custom + LLM_BASE_URL + key.
LLM_PROVIDER = _get_env("INPUT_LLM_PROVIDER", "LLM_PROVIDER", default="github-models").lower()
if LLM_PROVIDER not in ("auto", "openai", "github-models", "ollama", "custom"):
    LLM_PROVIDER = "github-models"

# LLM model (override with LLM_MODEL env if needed)
LLM_MODEL = _get_env("INPUT_LLM_MODEL", "LLM_MODEL", default="gpt-4o-mini")

# Custom base URL for ollama/custom providers (e.g. http://localhost:11434/v1)
LLM_BASE_URL = _get_env("INPUT_LLM_BASE_URL", "LLM_BASE_URL", default="")

GITHUB_MODELS_BASE_URL = "https://models.github.ai/inference"
GITHUB_MODELS_DEFAULT_MODEL = "openai/gpt-4o-mini"


def _normalize_github_models_name(name: str) -> str:
    # GitHub Models uses publisher/model IDs; accept bare gpt-4o-mini too
    n = (name or "").strip()
    if not n or n == "gpt-4o-mini":
        return GITHUB_MODELS_DEFAULT_MODEL
    if "/" in n:
        return n
    if n.startswith("gpt-"):
        return f"openai/{n}"
    return n


def resolve_llm() -> Dict[str, str]:
    # Returns {provider, model, base_url, api_key, source} - never raises
    provider = LLM_PROVIDER
    if provider == "auto":
        if OPENAI_API_KEY:
            provider = "openai"
        elif GITHUB_TOKEN:
            provider = "github-models"
        else:
            return {"provider": "none", "model": LLM_MODEL, "base_url": "", "api_key": "", "source": "none"}
    if provider == "openai":
        return {"provider": "openai", "model": LLM_MODEL or "gpt-4o-mini",
                "base_url": LLM_BASE_URL, "api_key": OPENAI_API_KEY, "source": "OPENAI_API_KEY"}
    if provider == "github-models":
        return {"provider": "github-models", "model": _normalize_github_models_name(LLM_MODEL),
                "base_url": LLM_BASE_URL or GITHUB_MODELS_BASE_URL,
                "api_key": GITHUB_TOKEN, "source": "GITHUB_TOKEN via GitHub Models"}
    # ollama / custom: OpenAI-compatible endpoint
    return {"provider": provider, "model": LLM_MODEL or "gpt-4o-mini",
            "base_url": LLM_BASE_URL, "api_key": OPENAI_API_KEY or GITHUB_TOKEN or "ollama",
            "source": "custom base_url"}


def _get_threshold() -> float:
    raw = _get_env("INPUT_CONFIDENCE_THRESHOLD", "CONFIDENCE_THRESHOLD", default="0.75")
    try:
        value = float(raw)
    except ValueError:
        return 0.75
    return max(0.0, min(1.0, value))


# Confidence threshold for auto-fixing vs human review
CONFIDENCE_THRESHOLD = _get_threshold()

# Whether to auto-merge high-confidence fixes
AUTO_MERGE_HIGH_CONFIDENCE = _get_env(
    "INPUT_AUTO_MERGE_HIGH_CONFIDENCE", "AUTO_MERGE_HIGH_CONFIDENCE", default="false"
).lower() == "true"

# Merge method for auto-merge: squash | merge | rebase
MERGE_METHOD = _get_env("INPUT_MERGE_METHOD", "MERGE_METHOD", default="squash").lower()
if MERGE_METHOD not in ("squash", "merge", "rebase"):
    MERGE_METHOD = "squash"

# Comma-separated required check names that must be green before immediate merge.
# Empty = all checks on the fix-PR head SHA must be green.
REQUIRED_CHECKS = [c.strip() for c in _get_env("INPUT_REQUIRED_CHECKS", "REQUIRED_CHECKS", default="").split(",") if c.strip()]

# Seconds to wait for pending checks before falling back to auto-merge request (0 = no wait)
WAIT_FOR_CHECKS_TIMEOUT = int(_get_env("INPUT_WAIT_FOR_CHECKS_TIMEOUT", "WAIT_FOR_CHECKS_TIMEOUT", default="0") or "0")

# ChromaDB persistence directory for the code-to-docs link graph
CHROMA_PERSIST_DIR = _get_env("CHROMA_PERSIST_DIR", default=".chroma")

# Directories to skip when parsing the codebase
SKIP_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules", ".chroma", ".github", "dist", "build"}

# File extensions actually parsed (parser supports Python + TS/JS; keep in sync)
CODE_EXTENSIONS = {".py", ".ts", ".tsx", ".js", ".jsx"}

# Documentation file extensions
DOC_EXTENSIONS = {".md", ".mdx", ".rst"}

# Maximum number of characters per code chunk
MAX_CHUNK_CHARS = int(_get_env("MAX_CHUNK_CHARS", default="2000") or "2000")

# Similarity threshold for linking doc sections to code chunks via embeddings
SIMILARITY_THRESHOLD = 0.35

# Logging: LOG_LEVEL=DEBUG|INFO|WARNING|ERROR, LOG_FILE optional path
LOG_LEVEL = _get_env("INPUT_LOG_LEVEL", "LOG_LEVEL", default="INFO").upper()
if LOG_LEVEL not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
    LOG_LEVEL = "INFO"
LOG_FILE = _get_env("INPUT_LOG_FILE", "LOG_FILE", default="")
