# streamlit_app.py: Streamlit UI for the DocHealer pipeline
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
st.caption("Self-healing docs — no OpenAI key needed on Copilot (GitHub Models). Switch provider anytime.")

llm = resolve_llm()
if llm["provider"] == "none":
    st.error("No LLM credentials. Locally set GITHUB_TOKEN (Copilot / GitHub Models, default) or OPENAI_API_KEY in .env.")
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
    with st.spinner("Running self-healing docs pipeline..."):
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
