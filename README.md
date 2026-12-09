# <img src="assets/logo.svg" width="48" align="left" alt="DocHealer logo"> DocHealer

[![GitHub release](https://img.shields.io/github/release/patilakshay111/Project-self-healing-docs-with-PR.svg?label=Latest)](https://github.com/patilakshay111/Project-self-healing-docs-with-PR/releases/latest)
[![GitHub Marketplace](https://img.shields.io/badge/Marketplace-DocHealer-blue?logo=github)](https://github.com/marketplace/actions/dochealer)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue?logo=python)](https://www.python.org/)
[![OpenAI](https://img.shields.io/badge/OpenAI-GPT--4o--mini-green?logo=openai)](https://platform.openai.com/)
[![Docker](https://img.shields.io/badge/Docker-Ready-blue?logo=docker)](https://www.docker.com/)
[![GitHub Actions](https://img.shields.io/badge/CI-GitHub%20Actions-gray?logo=github-actions)](https://github.com/features/actions)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

**DocHealer keeps docs fresh on every PR.** It maps docs to code, detects meaningful diffs, asks an LLM if each section went stale, rewrites only the stale parts, validates with a second pass, then opens a fix PR, comments the report, and auto-merges pure high-confidence batches once CI is green.

> Short description (Marketplace): **DocHealer — self-healing docs for code changes. Stale-section detection, targeted LLM fixes, fix PRs, PR comments, CI-gated auto-merge.**

## What It Does

This project lives inside a CI/CD pipeline. It solves a universal engineering pain point that every team has experienced: documentation goes stale when code changes. The system:

1. **Parses the codebase** into semantic chunks (functions, classes, API endpoints, config schemas, CLI commands)
2. **Parses documentation** into sections by heading
3. **Builds a link graph** connecting doc sections to code chunks using heuristics and embeddings
4. **Detects meaningful changes** from git diffs on every PR
5. **Verifies staleness** with an LLM (old code, new code, doc section)
6. **Generates targeted corrections** preserving original style and structure
7. **Validates corrections** with a second LLM pass before creating a PR
8. **Posts PR comments** summarizing results

## Tech Stack

| Component | Tool / Library | Why This Choice |
|---|---|---|
| Language | Python 3.11+ | Works in GitHub Actions |
| Embeddings | OpenAI text-embedding-3-small | Cheap, fast, high quality |
| Vector Store | ChromaDB (file-based) | No server needed; persists to disk |
| LLM | GPT-4o / GPT-4o-mini | Strong code understanding |
| Git Integration | PyGithub + git diff | PR creation and diff parsing |
| CI/CD | GitHub Actions | Native integration, free tier |
| Containerization | Docker | Reproducible runs |

## Brand

| Asset | File | Use |
|---|---|---|
| Primary mark | `assets/logo.svg` | README, docs, social |
| Horizontal lockup | `assets/logo-horizontal.svg` | Marketplace header, blog |
| Favicon | `assets/favicon.svg` | Docs site, Streamlit |

Concept: white doc page (truth) + emerald healing cross (fix) + pulse-check line (verify) on DocHealer blue (`#2563EB → #1E40AF`, accent `#10B981`). Rounded square = app icon, GitHub badge, Docker layer.

## Project Structure

```
.
├── .env.example              # Template for API keys
├── .gitignore
├── requirements.txt
├── config.py                 # Env + INPUT_* + thresholds + merge method
├── main.py                   # Parse → link → detect → repair → PR/comment/merge
├── streamlit_app.py          # Local demo UI
├── Dockerfile / entrypoint.sh# Container for GitHub Action (workspace-aware)
├── action.yml                # DocHealer Marketplace definition
├── assets/                   # logo.svg, logo-horizontal.svg, favicon.svg
├── README.md
├── docs/
│   ├── api.md                # Sample docs
│   └── BRANCH_PROTECTION.md  # Required-checks setup for safe auto-merge
├── src/
│   ├── parser.py             # Codebase parser (semantic chunks)
│   ├── doc_parser.py         # Docs parser (sections by heading)
│   ├── link_graph.py         # Code-to-docs link graph (ChromaDB)
│   ├── change_detector.py    # Git diff + meaningful-change filter
│   ├── repair_engine.py      # LLM staleness check + correction + gate
│   └── pr_manager.py         # Branch/push/PR/comment/CI-gated auto-merge
└── .github/workflows/
    ├── doc-healer.yml        # PR detect + comment (skips docs/auto-fix-*)
    └── ci.yml                # Required `tests` job (pytest + smoke)
```

## Setup

### 1. Clone and install

```bash
git clone https://github.com/patilakshay111/Project-self-healing-docs-with-PR.git
cd Project-self-healing-docs-with-PR
pip install -r requirements.txt
pip install pytest
```

### 2. Configure environment

Copy `.env.example` to `.env` and fill in your values:

```bash
cp .env.example .env
```

Edit `.env`:
```
OPENAI_API_KEY=sk-your-key-here
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/your/webhook/url
GITHUB_TOKEN=ghp_your-token-here
CONFIDENCE_THRESHOLD=0.75
AUTO_MERGE_HIGH_CONFIDENCE=false
```

### 3. Run locally

```bash
python -m pytest tests/ -v
python main.py --repo . --docs docs --json-out heal-summary.json
python main.py --repo . --docs docs --apply --create-pr --comment-on-pr --auto-merge --merge-method squash --required-checks tests --wait-for-checks 300
```

Or run the Streamlit UI:

```bash
streamlit run streamlit_app.py
```

### 4. Use as a GitHub Action (Install from Marketplace)

Add this to your repository's `.github/workflows/doc-healer.yml`:

```yaml
name: Doc Healer
on:
  pull_request:
    paths:
      - '**.py'
      - '**.ts'
      - '**.tsx'
      - '**.js'
      - '**.jsx'
      - '**.md'

jobs:
  heal-docs:
    runs-on: ubuntu-latest
    permissions:
      contents: write
      pull-requests: write
    steps:
      - name: Checkout code
        uses: actions/checkout@v4
        with:
          fetch-depth: 0

      - name: DocHealer
        uses: patilakshay111/Project-self-healing-docs-with-PR@v0.2
        with:
          openai_api_key: ${{ secrets.OPENAI_API_KEY }}
          confidence_threshold: '0.75'
          create_pr: 'true'
          comment_on_pr: 'true'
          auto_merge_high_confidence: 'false'
          merge_method: 'squash'
          required_checks: 'tests'
          wait_for_checks_timeout: '300'
```

Replace `patilakshay111/Project-self-healing-docs-with-PR` with your fork if you forked the repo.

#### Required Secrets

Add these in your repository **Settings → Secrets and variables → Actions**:

| Secret | Required | Description |
|--------|----------|-------------|
| `OPENAI_API_KEY` | Yes | Your OpenAI API key |
| `SLACK_WEBHOOK_URL` | No | Slack webhook URL for alerts |
| `GITHUB_TOKEN` | No | Auto-provided by GitHub (`${{ secrets.GITHUB_TOKEN }}`) |

#### Publish to GitHub Marketplace (DocHealer)

Marketplace listing is created from a GitHub Release — it cannot be fully automated via API:

1. Make the repo **public**
2. Check `action.yml` is at repo root with `name: DocHealer` (done)
3. Create release `v0.2`:
```bash
git tag -a v0.2 -m "DocHealer: logo, CI-gated auto-merge, required checks"
git push origin v0.2
gh release create v0.2 --title "DocHealer v0.2" --notes "Self-healing docs: stale detection, fix PRs, PR comments, CI-gated auto-merge. See README."
```
4. Open the release page → check **Publish this Action to the Marketplace** → Category: **Utilities** (secondary: Code review) → Publish
5. Marketplace short description to paste:
> **DocHealer — self-healing docs for code changes. Stale-section detection, targeted LLM fixes, fix PRs, PR comments, CI-gated auto-merge.**

Users install with:

```yaml
- uses: patilakshay111/Project-self-healing-docs-with-PR@v0.2
```

## Sample Documentation

The `docs/` folder contains sample API documentation. When you change code that affects documented endpoints, the system will detect the staleness and propose corrections.

## How It Works (Interview Talking Points)

- **Code-to-docs mapping**: Parses code into semantic chunks and docs into sections, then links them via heuristics and embeddings (ChromaDB)
- **Change detection**: Parses git diffs, filters for meaningful changes (API signatures, config, new/removed features), maps to affected doc sections
- **Staleness verification**: LLM compares old code, new code, and doc content to determine if docs are still accurate
- **Targeted correction**: LLM rewrites only stale parts, preserving style and structure; a second LLM validates before PR creation
- **Confidence-based routing**: High confidence → auto-fix PR; low confidence → flag for human review with PR comment
- **ChromaDB**: Local vector store for embedding-based linking, no database server needed
- **GitHub Actions**: Runs on every PR, posts summary comments, creates fix PRs

## What to Avoid

- No hardcoded API keys (use `.env` and secrets)
- No separator lines in code (use blank lines and `#` comments)
- No overly complex logic in single functions (keep nodes small and focused)
- No external databases for the demo (ChromaDB is file-based)

## Author

Akshay Patil

## License

MIT
