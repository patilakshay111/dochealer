# Branch protection for safe auto-merge

Auto-merge only fires when CI is green. Set this up once per repo.

## 1. Allow auto-merge (repo level)

Settings → General → Pull Requests → check **Allow auto-merge**.

Or via CLI:

```bash
gh api repos/patilakshay111/Project-self-healing-docs-with-PR -f allow_auto_merge=true
```

## 2. Require the `tests` check before merging into `main`

This makes GitHub block the merge button (and our bot's immediate merge)
until CI passes. Our bot falls back to `enablePullRequestAutoMerge`,
which then merges automatically once the required check goes green.

```bash
# Replace OWNER/REPO. Requires admin.
gh api repos/OWNER/REPO/branches/main/protection -X PUT \
  -f required_status_checks[strict]=true \
  -f required_status_checks[contexts][]=tests \
  -f enforce_admins=true \
  -f required_pull_request_reviews[required_approving_review_count]=0 \
  -f restrictions=null \
  -f required_linear_history=false \
  -f allow_force_pushes=false \
  -f allow_deletions=false
```

Check it:

```bash
gh api repos/OWNER/REPO/branches/main/protection --jq .required_status_checks
```

Expected: `contexts` contains `tests` (the job name in `.github/workflows/ci.yml`).

## 3. How the bot respects it

- `main.py --auto-merge` calls `should_auto_merge()` first: only pure
  `auto_fix_high` batches with zero `human_review` flags proceed.
- `try_auto_merge()` then:
  1. Fetches Checks + Commit Status for the fix-PR head SHA
  2. If any required check failed → **blocked, no merge**
  3. If checks pending → **no immediate merge**; enables GitHub auto-merge
     (optionally waits `--wait-for-checks N` seconds first)
  4. If `mergeable_state == clean` AND all checks green → immediate
     `squash`/`merge`/`rebase`
- Fix branches (`docs/auto-fix-*`) are skipped by `doc-healer.yml`
  (`if: !startsWith(github.head_ref, 'docs/auto-fix-')`) so bots don't
  loop on their own PRs.

## 4. Recommended Action inputs

```yaml
- uses: patilakshay111/Project-self-healing-docs-with-PR@v0.1
  with:
    openai_api_key: ${{ secrets.OPENAI_API_KEY }}
    auto_merge_high_confidence: 'true'
    merge_method: 'squash'
    required_checks: 'tests'
    wait_for_checks_timeout: '300'
```

- `required_checks: 'tests'` — only wait on the offline CI job (no secrets needed, fork-safe).
- Leave empty (`''`) to require **all** checks on the head SHA.
- `wait_for_checks_timeout: '300'` — poll pending checks up to 5 min before
  falling back to auto-merge request. `0` = request auto-merge immediately.
