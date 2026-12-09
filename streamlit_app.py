# streamlit_app.py: Streamlit UI for the DocHealer pipeline + one-click installer
import shutil
import tempfile
import streamlit as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from main import run_pipeline
from config import resolve_llm

st.set_page_config(page_title="DocHealer", page_icon="📄", layout="wide")

st.title("📄 DocHealer")
st.caption("Self-healing docs — OpenAI by default, Gemini free tier supported. Switch provider anytime.")

page = st.sidebar.radio("Page", ["Run pipeline", "Install to repos"], index=0)

if page == "Run pipeline":
    llm = resolve_llm()
    if llm["provider"] == "none":
        st.error("No LLM credentials. Set OPENAI_API_KEY (provider=openai) or GEMINI_API_KEY (provider=gemini, free) in .env.")
        st.stop()
    st.sidebar.success(f"LLM: {llm['provider']} · {llm['model']}")

    col1, col2 = st.columns([3, 1])

    with col1:
        repo_path = st.text_input("Repository path", value=".", help="Path to the codebase to analyze")
        docs_path = st.text_input("Docs path", value="docs", help="Path to the documentation directory")

    with col2:
        st.write("")
        st.write("")
        run_button = st.button("Run Pipeline", type="primary")

    if run_button:
        with st.spinner("Running DocHealer pipeline..."):
            tmp_chroma = tempfile.mkdtemp(prefix="chroma-")
            try:
                results = run_pipeline(repo_path=repo_path, docs_path=docs_path, persist_dir=tmp_chroma)
                st.success("Pipeline completed!")

                st.subheader("Summary")
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Code Chunks", len(results["chunks"]))
                c2.metric("Doc Sections", len(results["sections"]))
                c3.metric("Links", len(results["links"]))
                c4.metric("Corrections", len(results["corrections"]))

                st.subheader("Changes Detected")
                if not results["changes"]:
                    st.info("No meaningful code changes found in git diff (HEAD~1..HEAD).")
                for i, change in enumerate(results["changes"]):
                    with st.expander(f"Change {i+1}: {change.file_path}"):
                        st.write(f"**Type:** {change.change_type}")
                        st.write(f"**Affected chunks:** {', '.join(change.affected_chunks) or 'none'}")
                        if change.old_code:
                            st.code(change.old_code[:1000])
                        if change.new_code:
                            st.code(change.new_code[:1000])

                st.subheader("Corrections Generated")
                if not results["corrections"] and not results.get("flags"):
                    st.info("No stale sections found (or changes did not map to docs).")
                for i, correction in enumerate(results["corrections"]):
                    with st.expander(f"Correction {i+1}: {correction.doc_section_id}"):
                        st.write(f"**Mode:** {correction.correction_mode}")
                        st.write(f"**Confidence:** {correction.confidence:.2f}")
                        st.write("**Original:**")
                        st.code(correction.original_content[:2000])
                        st.write("**Corrected:**")
                        st.code(correction.corrected_content[:2000])

                if results.get("flags"):
                    st.subheader("Needs human review")
                    for flag in results["flags"]:
                        with st.expander(f"Review: {flag.doc_section_id}"):
                            st.write(f"**Confidence:** {flag.confidence:.2f}")
                            st.code(flag.corrected_content[:2000])

            except Exception as e:
                st.error(f"Pipeline failed: {str(e)}")
            finally:
                shutil.rmtree(tmp_chroma, ignore_errors=True)

else:
    st.header("Install DocHealer to your repos")
    st.caption("Picks repos, clicks install — the workflow file is committed for you. Add an LLM key for auto-fixes (OpenAI, or free Gemini).")

    token = st.text_input("GitHub token (classic PAT, scopes: repo, workflow)",
                          type="password",
                          help="Create at github.com/settings/tokens. Needed to list repos and commit the workflow file.")
    owner = st.text_input("Owner (leave blank for your own repos, or type a user/org login)")
    col_a, col_b, col_c = st.columns(3)
    with col_a:
        auto_merge = st.checkbox("Auto-merge when green", value=False)
    with col_b:
        provider = st.selectbox("LLM provider", ["openai", "gemini", "custom"], index=0,
                                      help="gemini = free tier (GEMINI_API_KEY secret); custom = gateways like OpenRouter")
    with col_c:
        action_ref = st.text_input("Action version", value="patilakshay111/dochealer@v0.2")

    if st.button("Load repos"):
        if not token:
            st.error("Paste a GitHub token first.")
            st.stop()
        try:
            from github import Github
            g = Github(token)
            repos = []
            if owner.strip():
                try:
                    org = g.get_organization(owner.strip())
                    repos = [r.full_name for r in org.get_repos(type="all")][:100]
                except Exception:
                    user = g.get_user(owner.strip())
                    repos = [r.full_name for r in user.get_repos(type="all")][:100]
            else:
                repos = [r.full_name for r in g.get_user().get_repos(type="owner")][:100]
            st.session_state["installer_repos"] = repos
            if not repos:
                st.warning("No repos found for that owner/token.")
        except Exception as e:
            st.error(f"Could not list repos: {e}")

    candidates = st.session_state.get("installer_repos", [])
    if candidates:
        selected = st.multiselect("Select repos to install into", candidates, default=[])
        if st.button(f"Install DocHealer into {len(selected)} repo(s)", type="primary"):
            if not selected:
                st.warning("Select at least one repo.")
                st.stop()
            yaml_text = _installer_workflow_yaml(
                action_ref=action_ref, provider=provider, auto_merge=auto_merge)
            try:
                from github import Github
                g = Github(token)
            except Exception as e:
                st.error(f"Bad token: {e}")
                st.stop()
            results = []
            progress = st.progress(0)
            for i, full_name in enumerate(selected):
                try:
                    repo = g.get_repo(full_name)
                    path = ".github/workflows/doc-healer.yml"
                    msg = "Add DocHealer: self-healing docs (Copilot, no OpenAI key needed)"
                    try:
                        existing = repo.get_contents(path, ref=repo.default_branch)
                        repo.update_file(path, msg, yaml_text, existing.sha, branch=repo.default_branch)
                        results.append((full_name, "updated"))
                    except Exception:
                        repo.create_file(path, msg, yaml_text, branch=repo.default_branch)
                        results.append((full_name, "created"))
                except Exception as e:
                    results.append((full_name, f"failed: {e}"))
                progress.progress((i + 1) / len(selected))
            for name, status in results:
                if status in ("created", "updated"):
                    st.success(f"{name}: {status}")
                else:
                    st.error(f"{name}: {status}")
    else:
        st.info("Click **Load repos**, then select and install.")


def _installer_workflow_yaml(action_ref: str, provider: str, auto_merge: bool) -> str:
    # Generated workflow committed by the installer page
    auto = "true" if auto_merge else "false"
    extra = ""
    if provider == "openai":
        extra = "          openai_api_key: ${{ secrets.OPENAI_API_KEY }}\n"
    elif provider == "gemini":
        extra = "          gemini_api_key: ${{ secrets.GEMINI_API_KEY }}\n"
    return f"""name: DocHealer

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
    if: github.head_ref == '' || !startsWith(github.head_ref, 'docs/auto-fix-')
    runs-on: ubuntu-latest
    permissions:
      contents: write
      pull-requests: write
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: {action_ref}
        with:
          llm_provider: '{provider}'
{extra}          confidence_threshold: '0.75'
          create_pr: 'true'
          comment_on_pr: 'true'
          auto_merge_high_confidence: '{auto}'
          merge_method: 'squash'
          required_checks: 'tests'
          wait_for_checks_timeout: '300'
"""
