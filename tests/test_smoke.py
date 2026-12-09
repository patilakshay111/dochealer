# Offline smoke tests: no OpenAI key, no network required
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from parser import CodeParser
from doc_parser import DocParser
from link_graph import LinkGraph


def test_parsers_and_link_graph():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        src_file = tmp / "sample.py"
        src_file.write_text('def hello(name):\n    """Say hello."""\n    return f"hi {name}"\n', encoding="utf-8")
        docs_dir = tmp / "docs"
        docs_dir.mkdir()
        (docs_dir / "api.md").write_text('# API\n\n## hello\n\nUse `hello` to greet.\n', encoding="utf-8")

        chunks = CodeParser(str(tmp)).parse_codebase()
        assert len(chunks) >= 1, f"expected chunks, got {chunks}"
        assert chunks[0].content, "chunk content empty"

        sections = DocParser(str(docs_dir)).parse_docs()
        assert len(sections) >= 1, "expected doc sections"

        persist = str(tmp / ".chroma-test")
        graph = LinkGraph(persist_dir=persist)
        links = graph.build(chunks, sections)
        # heuristic link on `hello` should exist
        assert len(links) >= 1, "expected at least 1 heuristic link"

        # file-path lookup must work (this was the main.py bug)
        affected = graph.find_affected_docs([chunks[0].file_path])
        assert len(affected) >= 1, "find_affected_docs(file_path) returned nothing"

        # rebuild must not crash on duplicates
        links2 = graph.build(chunks, sections)
        assert len(links2) >= 1


def test_heading_hierarchy():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        (tmp / "a.md").write_text("# T\n\n## A\n\nx\n\n### B\n\ny\n\n## C\n\nz\n", encoding="utf-8")
        sections = DocParser(str(tmp)).parse_docs()
        paths = [s.heading_path for s in sections]
        assert "T > C" in paths, f"sibling H2 polluted path: {paths}"
        assert "T > A > B" in paths, f"nested path missing: {paths}"
