# Offline tests for PR manager: git ops use a local temp repo, GitHub API calls are NOT hit
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from pr_manager import (
    build_summary_body,
    create_branch_commit_push,
    get_github_context,
    resolve_diff_refs,
    should_auto_merge,
    summarize_check_runs,
)


def _git(repo: str, *args: str):
    r = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    assert r.returncode == 0, f"git {' '.join(args)} failed: {r.stderr}"
    return r


def test_build_summary_body_offline():
    results = {
        "chunks": [1, 2],
        "sections": [1],
        "links": [1],
        "changes": [{"file_path": "a.py", "change_type": "modified"}],
        "corrections": [{"doc_section_id": "docs/api.md::X", "correction_mode": "auto_fix", "confidence": 0.9}],
        "flags": [{"doc_section_id": "docs/api.md::Y", "correction_mode": "human_review", "confidence": 0.5}],
    }
    body = build_summary_body(results, updated_files=["docs/api.md"])
    assert "Auto-fix corrections: **1**" in body
    assert "docs/api.md::X" in body
    assert "human review" in body.lower()


def test_branch_commit_push_local_repo():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        _git(tmp, "init")
        _git(tmp, "config", "user.email", "t@t.t")
        _git(tmp, "config", "user.name", "t")
        f = Path(tmp) / "docs.md"
        f.write_text("hello\n", encoding="utf-8")
        _git(tmp, "add", ".")
        _git(tmp, "commit", "-m", "init")
        f.write_text("hello world\n", encoding="utf-8")
        ok, msg = create_branch_commit_push(tmp, "docs/auto-fix-test", [str(f)], "docs fix")
        # no token -> commits locally, push skipped -> returns False with local message
        assert ok is False
        assert "locally" in msg
        # branch exists and contains the change
        r = _git(tmp, "branch", "--show-current")
        assert r.stdout.strip() == "docs/auto-fix-test"


def test_github_context_and_diff_refs_offline():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        _git(tmp, "init")
        _git(tmp, "config", "user.email", "t@t.t")
        _git(tmp, "config", "user.name", "t")
        (Path(tmp) / "f.txt").write_text("x", encoding="utf-8")
        _git(tmp, "add", ".")
        _git(tmp, "commit", "-m", "init")
        # no GITHUB_* set -> context all None, refs fall back to defaults
        for k in ("GITHUB_EVENT_PATH", "GITHUB_BASE_REF", "GITHUB_SHA"):
            os.environ.pop(k, None)
        ctx = get_github_context()
        assert ctx["pr_number"] is None
        base, target = resolve_diff_refs(tmp, "HEAD", "HEAD")
        assert base == "HEAD" and target == "HEAD"


def test_should_auto_merge_gate():
    high = [
        {"doc_section_id": "a", "correction_mode": "auto_fix_high", "confidence": 0.95},
        {"doc_section_id": "b", "correction_mode": "auto_fix_high", "confidence": 0.9},
    ]
    mixed = [
        {"doc_section_id": "a", "correction_mode": "auto_fix_high", "confidence": 0.95},
        {"doc_section_id": "b", "correction_mode": "auto_fix", "confidence": 0.8},
    ]
    flags = [{"doc_section_id": "c", "correction_mode": "human_review", "confidence": 0.5}]
    assert should_auto_merge(high, [], True) is True
    assert should_auto_merge(high, [], False) is False
    assert should_auto_merge(mixed, [], True) is False
    assert should_auto_merge(high, flags, True) is False
    assert should_auto_merge([], [], True) is False


def test_summarize_check_runs_green_pending_failing():
    runs = [
        {"name": "tests", "status": "completed", "conclusion": "success"},
        {"name": "heal-docs", "status": "in_progress", "conclusion": None},
    ]
    s = summarize_check_runs(runs, [])
    assert s["total"] == 2
    assert s["succeeded"] == 1
    assert s["pending"] == ["heal-docs"]
    assert s["failed"] == []

    runs_fail = [
        {"name": "tests", "status": "completed", "conclusion": "failure"},
    ]
    s = summarize_check_runs(runs_fail, [])
    assert s["failed"] == ["tests"]

    # required_checks filter: only tests matters
    runs_mixed = [
        {"name": "tests", "status": "completed", "conclusion": "success"},
        {"name": "flaky", "status": "completed", "conclusion": "failure"},
    ]
    s = summarize_check_runs(runs_mixed, [], required_checks=["tests"])
    assert s["failed"] == []
    assert s["succeeded"] == 1

    # legacy commit statuses
    s = summarize_check_runs([], [{"context": "tests", "state": "success"}])
    assert s["succeeded"] == 1
    s = summarize_check_runs([], [{"context": "tests", "state": "failure"}])
    assert s["failed"] == ["tests"]
