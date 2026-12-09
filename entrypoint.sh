#!/bin/sh
# entrypoint.sh: map GitHub Action inputs (INPUT_*) to app env vars, then run
set -e
if [ -n "$INPUT_OPENAI_API_KEY" ]; then
  export OPENAI_API_KEY="$INPUT_OPENAI_API_KEY"
fi
if [ -n "$INPUT_SLACK_WEBHOOK_URL" ]; then
  export SLACK_WEBHOOK_URL="$INPUT_SLACK_WEBHOOK_URL"
fi
if [ -n "$INPUT_GITHUB_TOKEN" ]; then
  export GITHUB_TOKEN="$INPUT_GITHUB_TOKEN"
fi
if [ -n "$INPUT_CONFIDENCE_THRESHOLD" ]; then
  export CONFIDENCE_THRESHOLD="$INPUT_CONFIDENCE_THRESHOLD"
fi
if [ -n "$INPUT_AUTO_MERGE_HIGH_CONFIDENCE" ]; then
  export AUTO_MERGE_HIGH_CONFIDENCE="$INPUT_AUTO_MERGE_HIGH_CONFIDENCE"
fi
# INPUT_REPO_PATH / INPUT_DOCS_PATH are optional overrides
REPO_ARG="."
DOCS_ARG="docs"
if [ -n "$INPUT_REPO_PATH" ]; then
  REPO_ARG="$INPUT_REPO_PATH"
fi
if [ -n "$INPUT_DOCS_PATH" ]; then
  DOCS_ARG="$INPUT_DOCS_PATH"
fi
exec python main.py --repo "$REPO_ARG" --docs "$DOCS_ARG" --apply --json-out /tmp/heal-summary.json
