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
if [ -n "$INPUT_MERGE_METHOD" ]; then
  export MERGE_METHOD="$INPUT_MERGE_METHOD"
fi
if [ -n "$INPUT_REQUIRED_CHECKS" ]; then
  export REQUIRED_CHECKS="$INPUT_REQUIRED_CHECKS"
fi
if [ -n "$INPUT_WAIT_FOR_CHECKS_TIMEOUT" ]; then
  export WAIT_FOR_CHECKS_TIMEOUT="$INPUT_WAIT_FOR_CHECKS_TIMEOUT"
fi
if [ -n "$INPUT_LOG_LEVEL" ]; then
  export LOG_LEVEL="$INPUT_LOG_LEVEL"
fi
if [ -n "$INPUT_LLM_PROVIDER" ]; then
  export LLM_PROVIDER="$INPUT_LLM_PROVIDER"
fi
if [ -n "$INPUT_LLM_MODEL" ]; then
  export LLM_MODEL="$INPUT_LLM_MODEL"
fi
if [ -n "$INPUT_LLM_BASE_URL" ]; then
  export LLM_BASE_URL="$INPUT_LLM_BASE_URL"
fi
if [ -n "$INPUT_GEMINI_API_KEY" ]; then
  export GEMINI_API_KEY="$INPUT_GEMINI_API_KEY"
fi

# Docker actions: user repo is at $GITHUB_WORKSPACE, action code is where this script lives
ACTION_DIR="$(cd "$(dirname "$0")" && pwd)"
WORKSPACE="${GITHUB_WORKSPACE:-}"
if [ -n "$WORKSPACE" ] && [ -d "$WORKSPACE" ]; then
  DEFAULT_REPO="$WORKSPACE"
else
  DEFAULT_REPO="."
fi

REPO_ARG="${INPUT_REPO_PATH:-$DEFAULT_REPO}"
DOCS_ARG="${INPUT_DOCS_PATH:-docs}"
# INPUT paths may be relative to the workspace
case "$REPO_ARG" in
  "."|"./") REPO_ARG="$DEFAULT_REPO" ;;
esac

EXTRA_ARGS=""
if [ "${INPUT_CREATE_PR:-true}" = "true" ]; then
  EXTRA_ARGS="$EXTRA_ARGS --create-pr"
fi
if [ "${INPUT_COMMENT_ON_PR:-true}" = "true" ]; then
  EXTRA_ARGS="$EXTRA_ARGS --comment-on-pr"
fi
if [ -n "$INPUT_PR_BASE" ]; then
  EXTRA_ARGS="$EXTRA_ARGS --pr-base $INPUT_PR_BASE"
fi
if [ -n "$INPUT_PR_BRANCH" ]; then
  EXTRA_ARGS="$EXTRA_ARGS --pr-branch $INPUT_PR_BRANCH"
fi
if [ "${INPUT_AUTO_MERGE_HIGH_CONFIDENCE:-false}" = "true" ]; then
  EXTRA_ARGS="$EXTRA_ARGS --auto-merge"
fi
if [ -n "$INPUT_MERGE_METHOD" ]; then
  EXTRA_ARGS="$EXTRA_ARGS --merge-method $INPUT_MERGE_METHOD"
fi
if [ -n "$INPUT_REQUIRED_CHECKS" ]; then
  EXTRA_ARGS="$EXTRA_ARGS --required-checks $INPUT_REQUIRED_CHECKS"
fi
if [ -n "$INPUT_WAIT_FOR_CHECKS_TIMEOUT" ]; then
  EXTRA_ARGS="$EXTRA_ARGS --wait-for-checks $INPUT_WAIT_FOR_CHECKS_TIMEOUT"
fi
if [ -n "$INPUT_LOG_LEVEL" ]; then
  EXTRA_ARGS="$EXTRA_ARGS --log-level $INPUT_LOG_LEVEL"
fi
# shellcheck disable=SC2086
exec python "$ACTION_DIR/main.py" --repo "$REPO_ARG" --docs "$DOCS_ARG" --apply --json-out /tmp/heal-summary.json $EXTRA_ARGS
