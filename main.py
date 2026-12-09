# main.py: core orchestration for the DocHealer pipeline
import argparse
import json
import logging
import os
import sys
from pathlib import Path
from typing import List, Dict, Optional
from dotenv import load_dotenv

# Add src to path
sys.path.insert(0, str(Path(__file__).parent / "src"))

from config import GITHUB_TOKEN, SLACK_WEBHOOK_URL, AUTO_MERGE_HIGH_CONFIDENCE, CONFIDENCE_THRESHOLD, MERGE_METHOD, REQUIRED_CHECKS, WAIT_FOR_CHECKS_TIMEOUT, LOG_LEVEL, LOG_FILE, resolve_llm
from logutil import setup_logging, get_logger, gha_group

log = get_logger("pipeline")
from parser import CodeParser, CodeChunk
from doc_parser import DocParser, DocSection
from link_graph import LinkGraph
from change_detector import ChangeDetector, CodeChange
from repair_engine import RepairEngine, Correction
from pr_manager import (
    get_github_context,
    resolve_diff_refs,
    build_summary_body,
    create_branch_commit_push,
    create_or_update_fix_pr,
    post_comment_on_pr,
    should_auto_merge,
    try_auto_merge,
)


def resolve_docs_path(repo_path: str, docs_path: str) -> str:
    # Allow docs_path to be relative to either CWD or repo_path
    if Path(docs_path).exists():
        return docs_path
    candidate = str(Path(repo_path) / docs_path)
    if Path(candidate).exists():
        return candidate
    return docs_path


def run_pipeline(repo_path: str = ".", docs_path: str = "docs",
                 base_ref: str = "HEAD~1", target_ref: str = "HEAD",
                 persist_dir: str = ".chroma") -> Dict:
    # Run the full self-healing docs pipeline: parse, link, detect, repair
    docs_path = resolve_docs_path(repo_path, docs_path)
    with gha_group("[1/5] Parse codebase into semantic chunks"):
        code_parser = CodeParser(repo_path)
        chunks = code_parser.parse_codebase()
        log.info("Found %d code chunks", len(chunks))

    with gha_group("[2/5] Parse documentation into sections"):
        doc_parser = DocParser(docs_path)
        sections = doc_parser.parse_docs()
        log.info("Found %d doc sections", len(sections))

    with gha_group("[3/5] Build code-to-docs link graph"):
        link_graph = LinkGraph(persist_dir=persist_dir)
        links = link_graph.build(chunks, sections)
        log.info("Created %d links", len(links))

    with gha_group("[4/5] Detect code changes from git diff"):
        detector = ChangeDetector(repo_path)
        changes = detector.detect_changes(base_ref=base_ref, target_ref=target_ref, chunks=chunks)
        log.info("Found %d meaningful changes", len(changes))

    log.info("[5/5] Checking staleness and generating corrections...")
    all_corrections: List[Correction] = []
    all_flags: List[Correction] = []

    if not changes:
        log.info("No meaningful changes, skipping LLM checks.")
    elif not any(link_graph.find_affected_docs(c.affected_chunks or [c.file_path]) for c in changes):
        log.info("Changes do not map to any documented code, skipping LLM checks.")
    else:
        try:
            repair_engine = RepairEngine()
            log.info("Repair engine ready (provider=%s model=%s)", repair_engine.provider, repair_engine.model)
        except Exception as e:
            log.warning("Repair engine unavailable: %s", e)
            repair_engine = None
        if repair_engine is not None:
            for change in changes:
                chunk_ids = change.affected_chunks or [change.file_path]
                affected_doc_ids = link_graph.find_affected_docs(chunk_ids)
                # fallback: also try raw file path
                if not affected_doc_ids:
                    affected_doc_ids = link_graph.find_affected_docs_by_file(change.file_path)
                suspects = [s for s in sections if s.id in affected_doc_ids]
                log.info("Change %s maps to %d suspect doc sections", change.file_path, len(suspects))
                if not suspects:
                    continue
                try:
                    corrections = repair_engine.process_suspects(
                        suspects,
                        change.old_code or "",
                        change.new_code or "",
                    )
                except RuntimeError as e:
                    log.warning("Skipping LLM repair: %s", e)
                    break
                except Exception as e:
                    log.warning("Repair failed for %s: %s", change.file_path, e)
                    continue
                for c in corrections:
                    if c.correction_mode == "human_review":
                        all_flags.append(c)
                    else:
                        all_corrections.append(c)

    return {
        "chunks": chunks,
        "sections": sections,
        "links": links,
        "changes": changes,
        "corrections": all_corrections,
        "flags": all_flags,
    }


def apply_corrections(repo_path: str, docs_path: str, corrections: List[Correction]) -> List[str]:
    # Write auto_fix corrections back into the markdown files, returns updated files
    docs_base = Path(resolve_docs_path(repo_path, docs_path))
    repo_base = Path(repo_path)
    updated: List[str] = []
    for correction in corrections:
        if correction.correction_mode == "human_review":
            continue
        # doc_section_id is "<relative_file>::<heading path>"
        if "::" not in correction.doc_section_id:
            continue
        rel_file, _ = correction.doc_section_id.split("::", 1)
        target = docs_base / rel_file if not (docs_base / rel_file).exists() else (docs_base / rel_file)
        candidates = [target, repo_base / rel_file, repo_base / docs_base.name / rel_file, Path(rel_file)]
        written = False
        for path in candidates:
            try:
                if path.exists() and path.is_file():
                    original = path.read_text(encoding="utf-8")
                    # Replace the original section body with corrected body
                    if correction.original_content and correction.original_content.strip() in original:
                        new_text = original.replace(
                            correction.original_content.strip(),
                            correction.corrected_content.strip(),
                            1,
                        )
                    else:
                        # Fallback: append a clearly-marked auto-fix block
                        new_text = original.rstrip() + f"\n\n<!-- auto-fix:{correction.doc_section_id} -->\n{correction.corrected_content.strip()}\n"
                    path.write_text(new_text, encoding="utf-8")
                    updated.append(str(path))
                    written = True
                    break
            except Exception:
                continue
        if not written:
            log.warning("Could not apply %s (file not found)", correction.doc_section_id)
    return updated


def write_github_outputs(corrections: List[Correction], flags: List[Correction], pr_created: bool,
                         pr_number: Optional[int] = None, pr_url: Optional[str] = None,
                         pr_merged: bool = False) -> None:
    # Expose action.yml outputs via $GITHUB_OUTPUT
    output_file = os.getenv("GITHUB_OUTPUT")
    if not output_file:
        return
    try:
        with open(output_file, "a", encoding="utf-8") as f:
            f.write(f"stale_sections_found={len(corrections) + len(flags)}\n")
            f.write(f"corrections_generated={len(corrections)}\n")
            f.write(f"pr_created={'true' if pr_created else 'false'}\n")
            if pr_number is not None:
                f.write(f"pr_number={pr_number}\n")
            if pr_url:
                # GITHUB_OUTPUT multiline-safe (URL has no newlines)
                f.write(f"pr_url={pr_url}\n")
            f.write(f"pr_merged={'true' if pr_merged else 'false'}\n")
    except Exception as e:
        log.warning("Could not write GITHUB_OUTPUT: %s", e)


def notify_slack(summary: str) -> None:
    if not SLACK_WEBHOOK_URL:
        return
    try:
        import requests
        requests.post(SLACK_WEBHOOK_URL, json={"text": summary}, timeout=10)
    except Exception as e:
        log.warning("Slack notify failed: %s", e)


def print_results(results: Dict) -> None:
    # Summary of the pipeline results (always INFO so it lands in the log file too)
    log.info("=== DocHealer Results ===")
    log.info("Code chunks: %d | Doc sections: %d | Links: %d | Changes: %d | Corrections: %d | Review flags: %d",
             len(results['chunks']), len(results['sections']), len(results['links']),
             len(results['changes']), len(results['corrections']), len(results.get('flags', [])))

    for correction in results["corrections"]:
        log.info("Correction: %s | mode=%s confidence=%.2f",
                 correction.doc_section_id, correction.correction_mode, correction.confidence)
    for flag in results.get("flags", []):
        log.info("Needs review: %s (confidence %.2f)", flag.doc_section_id, flag.confidence)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Self-healing docs pipeline")
    p.add_argument("--repo", default=os.getenv("REPO_PATH", "."), help="Path to codebase")
    p.add_argument("--docs", default=os.getenv("DOCS_PATH", "docs"), help="Path to docs")
    p.add_argument("--base", default=os.getenv("BASE_REF", "HEAD~1"))
    p.add_argument("--target", default=os.getenv("TARGET_REF", "HEAD"))
    p.add_argument("--persist-dir", default=os.getenv("CHROMA_PERSIST_DIR", ".chroma"))
    p.add_argument("--apply", action="store_true", help="Write auto-fix corrections to docs files")
    p.add_argument("--json-out", default="", help="Write results summary JSON to this file")
    p.add_argument("--create-pr", action="store_true", help="Commit applied fixes to a branch and open/update a fix PR")
    p.add_argument("--comment-on-pr", action="store_true", help="Post summary comment on the current PR (detect-only mode)")
    p.add_argument("--pr-base", default=os.getenv("PR_BASE", ""), help="Base branch for fix PR (default: current base or main)")
    p.add_argument("--pr-branch", default=os.getenv("PR_BRANCH", ""), help="Head branch for fix PR (default: auto-generated)")
    p.add_argument("--pr-title", default=os.getenv("PR_TITLE", "docs: auto-heal stale documentation"))
    p.add_argument("--pr-draft", action="store_true", help="Open fix PR as draft")
    p.add_argument("--auto-merge", action="store_true", help="Force auto-merge high-confidence fix PR (overrides env)")
    p.add_argument("--merge-method", default=os.getenv("MERGE_METHOD", "squash"),
                   choices=["squash", "merge", "rebase"], help="Merge method for auto-merge")
    p.add_argument("--required-checks", default=os.getenv("REQUIRED_CHECKS", ""),
                   help="Comma-separated check names that must be green (default: all checks)")
    p.add_argument("--wait-for-checks", type=int, default=int(os.getenv("WAIT_FOR_CHECKS_TIMEOUT", "0") or "0"),
                   help="Seconds to wait for pending checks before auto-merge fallback (default: 0)")
    p.add_argument("--log-level", default=os.getenv("LOG_LEVEL", "INFO"),
                   choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
                   help="Log verbosity (default: INFO, env LOG_LEVEL)")
    p.add_argument("--log-file", default=os.getenv("LOG_FILE", ""),
                   help="Also write logs to this file (env LOG_FILE)")
    return p.parse_args()


if __name__ == "__main__":
    load_dotenv()
    args = parse_args()
    setup_logging(args.log_level or LOG_LEVEL, args.log_file or LOG_FILE)

    llm = resolve_llm()
    if llm["provider"] == "none":
        # Still allow parse/link/detect smoke runs; LLM step will be skipped
        log.warning("No LLM credentials (OPENAI_API_KEY or GEMINI_API_KEY). LLM repair step will be skipped.")
    else:
        log.info("LLM provider: %s (model=%s, via %s)", llm["provider"], llm["model"], llm["source"])

    # In CI, prefer PR-aware diff refs when they exist
    base_ref, target_ref = args.base, args.target
    try:
        auto_base, auto_target = resolve_diff_refs(args.repo, args.base, args.target)
        if auto_base != args.base or auto_target != args.target:
            log.info("Using CI diff refs: base=%s target=%s", auto_base, auto_target)
        base_ref, target_ref = auto_base, auto_target
    except Exception as e:
        log.warning("Diff-ref auto-detect failed, using --base/--target: %s", e)

    results = run_pipeline(
        repo_path=args.repo,
        docs_path=args.docs,
        base_ref=base_ref,
        target_ref=target_ref,
        persist_dir=args.persist_dir,
    )
    print_results(results)

    pr_created = False
    pr_number: Optional[int] = None
    pr_url: Optional[str] = None
    pr_merged = False
    merge_method = args.merge_method or MERGE_METHOD
    auto_merge_enabled = bool(AUTO_MERGE_HIGH_CONFIDENCE or args.auto_merge)
    required_checks = [c.strip() for c in (args.required_checks or "").split(",") if c.strip()] or REQUIRED_CHECKS
    wait_seconds = int(args.wait_for_checks or 0)
    updated: List[str] = []
    ctx = get_github_context()

    if args.apply and results["corrections"]:
        with gha_group("Apply corrections to docs files"):
            updated = apply_corrections(args.repo, args.docs, results["corrections"])
            log.info("Applied %d file updates: %s", len(updated), updated)
            notify_slack(f"DocHealer: applied {len(updated)} corrections ({len(results['corrections'])} auto-fix, {len(results.get('flags', []))} need review).")

    # Fix-PR flow: commit pushed files and open/update a PR
    if args.create_pr and updated:
        with gha_group("Publish fix PR"):
            repository = ctx.get("repository") or os.getenv("INPUT_REPOSITORY", "")
            token = GITHUB_TOKEN
            if not repository:
                log.warning("--create-pr skipped: GITHUB_REPOSITORY not set.")
            elif not token:
                log.warning("--create-pr skipped: GITHUB_TOKEN not set (committed locally only).")
            else:
                base_branch = args.pr_base or ctx.get("base_ref") or "main"
                short_sha = (ctx.get("sha") or "local")[:7]
                head_branch = args.pr_branch or f"docs/auto-fix-{short_sha}"
                ok, msg = create_branch_commit_push(
                    args.repo, head_branch, updated,
                    f"{args.pr_title} ({len(updated)} files)", token, repository,
                )
                log.info("Git publish: %s (branch=%s)", msg, head_branch)
                if ok or "nothing to commit" not in msg:
                    try:
                        body = build_summary_body(results, updated_files=updated)
                        pr_number, pr_url, is_new = create_or_update_fix_pr(
                            repository, token, head_branch, base_branch,
                            args.pr_title, body, draft=args.pr_draft,
                        )
                        pr_created = True
                        log.info("Fix PR %s: %s", 'created' if is_new else 'updated', pr_url)
                        notify_slack(f"DocHealer fix PR: {pr_url}")
                        # Auto-merge gate: only pure auto_fix_high batches, never drafts, only when CI green
                        if args.pr_draft:
                            log.info("Auto-merge skipped: PR is draft.")
                        elif should_auto_merge(results["corrections"], results.get("flags", []), auto_merge_enabled):
                            if required_checks:
                                log.info("Required checks: %s (wait %ss)", ', '.join(required_checks), wait_seconds)
                            merged, merge_msg = try_auto_merge(repository, token, pr_number, merge_method,
                                                               required_checks=required_checks,
                                                               wait_seconds=wait_seconds)
                            pr_merged = bool(merged)
                            log.info("Auto-merge: %s", merge_msg)
                            if pr_merged:
                                notify_slack(f"DocHealer auto-merged: {pr_url} ({merge_msg})")
                        elif auto_merge_enabled:
                            log.info("Auto-merge skipped: batch is not pure auto_fix_high (has human_review/low-confidence items).")
                    except Exception as e:
                        log.warning("Fix PR creation failed: %s", e)

    # Comment flow: post summary on the triggering PR when no fix PR was created
    # (in --create-pr mode the report lives in the fix PR body instead)
    if args.comment_on_pr and not pr_created:
        with gha_group("Post summary comment"):
            repository = ctx.get("repository")
            token = GITHUB_TOKEN
            pr_no = ctx.get("pr_number")
            if not repository or not token or not pr_no:
                log.warning("--comment-on-pr skipped: need GITHUB_REPOSITORY + GITHUB_TOKEN + PR event.")
            else:
                try:
                    body = build_summary_body(results, updated_files=updated or None)
                    post_comment_on_pr(repository, token, int(pr_no), body)
                    log.info("Posted summary comment on PR #%s", pr_no)
                except Exception as e:
                    log.warning("PR comment failed: %s", e)

    write_github_outputs(results["corrections"], results.get("flags", []), pr_created,
                         pr_number=pr_number, pr_url=pr_url, pr_merged=pr_merged)

    if args.json_out:
        try:
            summary = {
                "chunks": len(results["chunks"]),
                "sections": len(results["sections"]),
                "links": len(results["links"]),
                "changes": len(results["changes"]),
                "corrections": [
                    {"id": c.doc_section_id, "mode": c.correction_mode, "confidence": c.confidence}
                    for c in results["corrections"]
                ],
                "flags": [
                    {"id": c.doc_section_id, "mode": c.correction_mode, "confidence": c.confidence}
                    for c in results.get("flags", [])
                ],
                "updated_files": updated,
                "pr_created": pr_created,
                "pr_number": pr_number,
                "pr_url": pr_url,
                "pr_merged": pr_merged,
                "auto_merge_enabled": auto_merge_enabled,
                "merge_method": merge_method,
                "required_checks": required_checks,
            }
            Path(args.json_out).write_text(json.dumps(summary, indent=2), encoding="utf-8")
            log.info("Wrote summary JSON to %s", args.json_out)
        except Exception as e:
            log.warning("Could not write json-out: %s", e)
