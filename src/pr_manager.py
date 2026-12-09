# pr_manager.py: branch, push, open/update PRs and post summary comments
import json
import os
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from config import GITHUB_TOKEN


def get_github_context() -> Dict[str, Optional[str]]:
    # Read standard GitHub Actions env + event payload (safe offline: all optional)
    ctx: Dict[str, Optional[str]] = {
        "repository": os.getenv("GITHUB_REPOSITORY"),
        "ref": os.getenv("GITHUB_REF"),
        "sha": os.getenv("GITHUB_SHA"),
        "head_ref": os.getenv("GITHUB_HEAD_REF"),
        "base_ref": os.getenv("GITHUB_BASE_REF"),
        "workspace": os.getenv("GITHUB_WORKSPACE"),
        "event_name": os.getenv("GITHUB_EVENT_NAME"),
        "run_id": os.getenv("GITHUB_RUN_ID"),
        "server_url": os.getenv("GITHUB_SERVER_URL", "https://github.com"),
        "pr_number": None,
        "event_base_sha": None,
        "event_head_sha": None,
    }
    event_path = os.getenv("GITHUB_EVENT_PATH")
    if event_path and Path(event_path).exists():
        try:
            event = json.loads(Path(event_path).read_text(encoding="utf-8"))
            pr = event.get("pull_request") or {}
            if pr.get("number") is not None:
                ctx["pr_number"] = str(pr["number"])
            base = pr.get("base") or {}
            head = pr.get("head") or {}
            if base.get("sha"):
                ctx["event_base_sha"] = base["sha"]
            if head.get("sha"):
                ctx["event_head_sha"] = head["sha"]
            # workflow_dispatch / push fallback
            if event.get("number") is not None and ctx["pr_number"] is None:
                ctx["pr_number"] = str(event["number"])
        except Exception:
            pass
    return ctx


def resolve_diff_refs(repo_path: str, default_base: str, default_target: str) -> Tuple[str, str]:
    # Prefer PR base/head SHAs when running in GitHub Actions; verify refs exist
    ctx = get_github_context()

    def _exists(ref: str) -> bool:
        try:
            r = subprocess.run(
                ["git", "rev-parse", "--verify", "--quiet", ref],
                cwd=repo_path, capture_output=True, text=True,
                encoding="utf-8", errors="replace",
            )
            return r.returncode == 0
        except Exception:
            return False

    candidates_base = [x for x in [
        ctx.get("event_base_sha"),
        (f"origin/{ctx['base_ref']}" if ctx.get("base_ref") else None),
        default_base,
    ] if x]
    candidates_target = [x for x in [
        ctx.get("event_head_sha"),
        ctx.get("sha"),
        default_target,
    ] if x]

    base = next((c for c in candidates_base if _exists(c)), default_base)
    target = next((c for c in candidates_target if _exists(c)), default_target)
    return base, target


def build_summary_body(results: Dict, updated_files: Optional[List[str]] = None,
                       pr_url: Optional[str] = None) -> str:
    # Markdown body used for PR comments and fix-PR descriptions
    corrections = results.get("corrections", [])
    flags = results.get("flags", []) or []
    changes = results.get("changes", [])
    lines = [
        "## Self-Healing Docs report",
        "",
        f"- Code chunks: **{len(results.get('chunks', []))}**",
        f"- Doc sections: **{len(results.get('sections', []))}**",
        f"- Links: **{len(results.get('links', []))}**",
        f"- Meaningful changes: **{len(changes)}**",
        f"- Auto-fix corrections: **{len(corrections)}**",
        f"- Needs human review: **{len(flags)}**",
        "",
    ]
    if changes:
        lines.append("<details><summary>Changes detected</summary>")
        lines.append("")
        for ch in changes[:20]:
            try:
                fp = ch.file_path
                ct = ch.change_type
            except AttributeError:
                fp = ch.get("file_path", "?") if isinstance(ch, dict) else "?"
                ct = ch.get("change_type", "?") if isinstance(ch, dict) else "?"
            lines.append(f"- `{fp}` ({ct})")
        lines.append("")
        lines.append("</details>")
        lines.append("")
    if corrections:
        lines.append("| Doc section | Mode | Confidence |")
        lines.append("|---|---|---|")
        for c in corrections[:30]:
            try:
                sid, mode, conf = c.doc_section_id, c.correction_mode, c.confidence
            except AttributeError:
                sid = c.get("doc_section_id", "?") if isinstance(c, dict) else "?"
                mode = c.get("correction_mode", "?") if isinstance(c, dict) else "?"
                conf = c.get("confidence", 0) if isinstance(c, dict) else 0
            lines.append(f"| `{sid}` | {mode} | {conf:.2f} |")
        lines.append("")
    if flags:
        lines.append("### Needs human review")
        lines.append("")
        for f in flags[:20]:
            try:
                sid, conf = f.doc_section_id, f.confidence
            except AttributeError:
                sid = f.get("doc_section_id", "?") if isinstance(f, dict) else "?"
                conf = f.get("confidence", 0) if isinstance(f, dict) else 0
            lines.append(f"- `{sid}` (confidence {conf:.2f})")
        lines.append("")
    if updated_files:
        lines.append("**Updated files in fix PR:**")
        lines.append("")
        for fp in updated_files[:20]:
            lines.append(f"- `{fp}`")
        lines.append("")
    if pr_url:
        lines.append(f"Fix PR: {pr_url}")
        lines.append("")
    lines.append("_Generated by self-healing-docs._")
    return "\n".join(lines)


def _run_git(repo_path: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=repo_path, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )


def ensure_git_identity(repo_path: str) -> None:
    _run_git(repo_path, "config", "user.name", "github-actions[bot]")
    _run_git(repo_path, "config", "user.email", "github-actions[bot]@users.noreply.github.com")
    # Docker containers often fail ownership checks
    try:
        subprocess.run(
            ["git", "config", "--global", "--add", "safe.directory", str(Path(repo_path).resolve())],
            capture_output=True,
        )
    except Exception:
        pass


def _authenticated_remote(token: str, repository: str) -> str:
    return f"https://x-access-token:{token}@github.com/{repository}.git"


def create_branch_commit_push(repo_path: str, branch: str, files: List[str],
                              commit_msg: str, token: Optional[str] = None,
                              repository: Optional[str] = None) -> Tuple[bool, str]:
    # Returns (pushed_something, message). Offline-safe: commits locally even without token.
    ensure_git_identity(repo_path)
    # create or reuse branch
    r = _run_git(repo_path, "checkout", "-B", branch)
    if r.returncode != 0:
        return False, f"checkout -B failed: {r.stderr.strip()}"
    # stage only files inside the repo
    rel_files = []
    for f in files:
        try:
            rel = str(Path(f).resolve().relative_to(Path(repo_path).resolve()))
            rel_files.append(rel)
        except Exception:
            # already relative or outside repo; try as-is
            rel_files.append(f)
    r = _run_git(repo_path, "add", "--", *rel_files)
    if r.returncode != 0:
        return False, f"git add failed: {r.stderr.strip()}"
    status = _run_git(repo_path, "status", "--porcelain")
    if not status.stdout.strip():
        return False, "nothing to commit"
    r = _run_git(repo_path, "commit", "-m", commit_msg)
    if r.returncode != 0:
        return False, f"git commit failed: {r.stderr.strip()}"
    if not token or not repository:
        return False, "committed locally (no token/repository, push skipped)"
    push_url = _authenticated_remote(token, repository)
    r = _run_git(repo_path, "push", "--set-upstream", push_url, f"{branch}:{branch}", "--force-with-lease")
    if r.returncode != 0:
        # fallback: try plain origin push (gh credential helper may already handle auth)
        r2 = _run_git(repo_path, "push", "-u", "origin", branch)
        if r2.returncode != 0:
            return False, f"git push failed: {r.stderr.strip()}"
    return True, "pushed"


def _github_client(token: str):
    from github import Github
    return Github(token)


def find_existing_pr(repository: str, token: str, head_branch: str,
                     base_branch: str):
    g = _github_client(token)
    repo = g.get_repo(repository)
    short_head = head_branch.split(":")[-1]
    for pr in repo.get_pulls(state="open", head=f"{repository.split('/')[0]}:{short_head}", base=base_branch):
        return pr
    # fallback scan (handles forks / odd head formats)
    for pr in repo.get_pulls(state="open", base=base_branch):
        if pr.head.ref == short_head:
            return pr
    return None


def create_or_update_fix_pr(repository: str, token: str, head_branch: str, base_branch: str,
                            title: str, body: str, draft: bool = False):
    # Returns (pr_number, pr_url, created_new)
    g = _github_client(token)
    repo = g.get_repo(repository)
    existing = None
    try:
        existing = find_existing_pr(repository, token, head_branch, base_branch)
    except Exception:
        existing = None
    if existing is not None:
        try:
            existing.edit(title=title, body=body)
        except Exception:
            pass
        return existing.number, existing.html_url, False
    pr = repo.create_pull(
        title=title, body=body,
        head=head_branch.split(":")[-1], base=base_branch, draft=draft,
    )
    try:
        pr.add_to_labels("documentation", "automated-pr")
    except Exception:
        pass
    return pr.number, pr.html_url, True


def post_comment_on_pr(repository: str, token: str, pr_number: int, body: str) -> bool:
    g = _github_client(token)
    repo = g.get_repo(repository)
    pr = repo.get_pull(int(pr_number))
    pr.create_issue_comment(body)
    return True


def _correction_mode_of(c) -> str:
    try:
        return c.correction_mode
    except AttributeError:
        if isinstance(c, dict):
            return c.get("correction_mode", "")
        return ""


def should_auto_merge(corrections, flags, auto_merge_enabled: bool) -> bool:
    # Gate: only pure high-confidence batches auto-merge. Any human_review flag blocks it.
    # Batches larger than 10 are never auto-merged (needs a human to split the review).
    if not auto_merge_enabled:
        return False
    if not corrections:
        return False
    if flags:
        return False
    if len(corrections) > 10:
        return False
    return all(_correction_mode_of(c) == "auto_fix_high" for c in corrections)


def try_auto_merge(repository: str, token: str, pr_number: int,
                   merge_method: str = "squash",
                   required_checks: Optional[List[str]] = None,
                   wait_seconds: int = 0) -> Tuple[bool, str]:
    # Merge only when CI is green. Immediate merge if clean+green, else enable
    # GitHub auto-merge so it merges once required checks pass. Never raises.
    # Returns (merged_or_enabled, message).
    import time

    method = (merge_method or "squash").strip().lower()
    if method not in ("squash", "merge", "rebase"):
        method = "squash"
    try:
        g = _github_client(token)
        repo = g.get_repo(repository)
        pr = repo.get_pull(int(pr_number))
        if getattr(pr, "merged", False):
            return True, "already merged"
        if getattr(pr, "draft", False):
            return False, "skipped: PR is draft"
        head_sha = getattr(getattr(pr, "head", None), "sha", "") or ""

        # Poll checks if caller wants to wait (e.g. wait 300s for CI)
        deadline = time.time() + max(0, int(wait_seconds or 0))
        checks = fetch_commit_checks(repository, token, head_sha, required_checks) if head_sha else {
            "total": 0, "succeeded": 0, "failed": [], "pending": [], "skipped": [],
        }
        while checks["pending"] and time.time() < deadline:
            time.sleep(10)
            try:
                pr = repo.get_pull(int(pr_number))
            except Exception:
                break
            checks = fetch_commit_checks(repository, token, head_sha, required_checks)

        if checks["failed"]:
            return False, f"blocked: failing checks: {', '.join(checks['failed'][:5])}"
        if checks["total"] == 0:
            note = "no check runs yet for head sha"
        elif checks["pending"]:
            note = f"waiting on checks: {', '.join(checks['pending'][:5])}"
        else:
            note = f"all {checks['succeeded']}/{checks['total']} checks green"

        # Refresh mergeable state (GitHub computes it async)
        mergeable_state = getattr(pr, "mergeable_state", None)
        for _ in range(3):
            if mergeable_state not in (None, "unknown"):
                break
            time.sleep(2)
            try:
                pr = repo.get_pull(int(pr_number))
                mergeable_state = getattr(pr, "mergeable_state", None)
            except Exception:
                break
        if mergeable_state == "clean" and not checks["failed"] and not checks["pending"] and checks["total"] > 0:
            try:
                pr.merge(merge_method=method, commit_title=f"docs: auto-merge high-confidence fixes (#{pr_number})")
                return True, f"merged via {method} ({note})"
            except Exception as e:
                last_err = str(e)
            else:
                last_err = ""
        else:
            last_err = f"mergeable_state={mergeable_state}, {note}"
        # Fallback: enable auto-merge so GitHub merges once required checks pass
        node_id = None
        try:
            node_id = pr.raw_data.get("node_id")
        except Exception:
            node_id = None
        if not node_id:
            return False, f"not mergeable yet ({last_err}), node_id unavailable"
        import requests
        gql_method = {"squash": "SQUASH", "merge": "MERGE", "rebase": "REBASE"}[method]
        query = (
            "mutation($prId:ID!, $method:PullRequestMergeMethod!) {"
            " enablePullRequestAutoMerge(input:{pullRequestId:$prId, mergeMethod:$method}) {"
            " pullRequest { number autoMergeRequest { enabledAt } } } }"
        )
        resp = requests.post(
            "https://api.github.com/graphql",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
            json={"query": query, "variables": {"prId": node_id, "method": gql_method}},
            timeout=15,
        )
        data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        if resp.status_code == 200 and data.get("data", {}).get("enablePullRequestAutoMerge"):
            return True, f"auto-merge enabled ({method}, {note}, state={mergeable_state})"
        err = (data.get("errors") or [{}])[0].get("message", resp.text[:300])
        return False, f"auto-merge not enabled ({mergeable_state}, {note}): {err}"
    except Exception as e:
        return False, f"auto-merge failed: {e}"


def _normalize_check_name(name: str) -> str:
    return (name or "").strip().lower()


def summarize_check_runs(check_runs: List[Dict], statuses: List[Dict],
                         required_checks: Optional[List[str]] = None) -> Dict:
    # Pure helper: decide green/pending/failing from raw API payloads. Fully testable offline.
    wanted = [_normalize_check_name(c) for c in (required_checks or []) if c and c.strip()]

    def _wanted(name: str) -> bool:
        if not wanted:
            return True
        n = _normalize_check_name(name)
        return any(w in n or n in w for w in wanted)

    failed: List[str] = []
    pending: List[str] = []
    succeeded = 0
    skipped = 0
    total = 0
    for run in check_runs or []:
        name = str(run.get("name", "check"))
        if not _wanted(name):
            continue
        total += 1
        status = str(run.get("status", "")).lower()
        conclusion = str(run.get("conclusion") or "").lower()
        if status in ("queued", "in_progress", "waiting", "requested", "pending"):
            pending.append(name)
        elif conclusion in ("success", "skipped", "neutral"):
            if conclusion == "skipped":
                skipped += 1
            else:
                succeeded += 1
        elif conclusion in ("", "null", "none"):
            pending.append(name)
        else:
            failed.append(name)
    for st in statuses or []:
        context = str(st.get("context", "status"))
        if not _wanted(context):
            continue
        total += 1
        state = str(st.get("state", "")).lower()
        if state == "success":
            succeeded += 1
        elif state in ("pending", ""):
            pending.append(context)
        else:
            failed.append(context)
    # dedupe preserving order
    failed = list(dict.fromkeys(failed))
    pending = list(dict.fromkeys(p for p in pending if p not in failed))
    return {"total": total, "succeeded": succeeded, "failed": failed, "pending": pending, "skipped": skipped}


def fetch_commit_checks(repository: str, token: str, sha: str,
                        required_checks: Optional[List[str]] = None) -> Dict:
    # Query Checks + Commit Status APIs for a head SHA. Returns summarize_check_runs dict.
    import requests
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    check_runs: List[Dict] = []
    statuses: List[Dict] = []
    try:
        r = requests.get(
            f"https://api.github.com/repos/{repository}/commits/{sha}/check-runs",
            headers=headers, params={"per_page": "100"}, timeout=15,
        )
        if r.status_code == 200:
            check_runs = (r.json().get("check_runs") or [])
    except Exception:
        pass
    try:
        r = requests.get(
            f"https://api.github.com/repos/{repository}/commits/{sha}/status",
            headers=headers, timeout=15,
        )
        if r.status_code == 200:
            statuses = (r.json().get("statuses") or [])
    except Exception:
        pass
    return summarize_check_runs(check_runs, statuses, required_checks)
