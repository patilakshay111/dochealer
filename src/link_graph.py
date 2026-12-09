# link_graph.py: builds and persists the code-to-docs link graph using embeddings and heuristics
import json
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from pydantic import BaseModel
import chromadb
from config import SIMILARITY_THRESHOLD, CHROMA_PERSIST_DIR
from parser import CodeChunk
from doc_parser import DocSection


class Link(BaseModel):
    # A link between a doc section and a code chunk
    doc_section_id: str
    code_chunk_id: str
    link_type: str
    score: float


class LinkGraph:
    # Manages the bipartite graph connecting documentation sections to code chunks

    def __init__(self, persist_dir: str = CHROMA_PERSIST_DIR):
        self.persist_dir = persist_dir
        Path(persist_dir).mkdir(parents=True, exist_ok=True)
        try:
            from chromadb.config import Settings
            self.client = chromadb.PersistentClient(
                path=persist_dir, settings=Settings(anonymized_telemetry=False))
        except Exception:
            self.client = chromadb.PersistentClient(path=persist_dir)
        self.doc_collection = self.client.get_or_create_collection(name="doc_sections")
        self.code_collection = self.client.get_or_create_collection(name="code_chunks")
        self.links_file = Path(persist_dir) / "links.json"
        self.links: List[Link] = self._load_links()
        self._chunks: List[CodeChunk] = []
        self._chunk_by_id: Dict[str, CodeChunk] = {}

    def _load_links(self) -> List[Link]:
        # Load previously saved links from disk
        if self.links_file.exists():
            try:
                with open(self.links_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                return [Link(**item) for item in data]
            except Exception:
                return []
        return []

    def _save_links(self) -> None:
        # Persist the current links to disk
        with open(self.links_file, "w", encoding="utf-8") as f:
            try:
                payload = [link.model_dump() for link in self.links]
            except AttributeError:
                payload = [link.dict() for link in self.links]
            json.dump(payload, f, indent=2)

    def _reset_collections(self) -> None:
        # Clear stale embeddings so rebuilds never hit duplicate-ID errors
        for name in ("code_chunks", "doc_sections"):
            try:
                self.client.delete_collection(name)
            except Exception:
                pass
        self.code_collection = self.client.get_or_create_collection(name="code_chunks")
        self.doc_collection = self.client.get_or_create_collection(name="doc_sections")

    def index_code_chunks(self, chunks: List[CodeChunk]) -> None:
        # Store code chunks in ChromaDB with their embeddings (upsert-safe)
        if not chunks:
            return
        ids = [chunk.id for chunk in chunks]
        documents = [chunk.content[:4000] if chunk.content else " " for chunk in chunks]
        metadatas = [
            {
                "file_path": chunk.file_path,
                "element_type": chunk.element_type,
                "name": chunk.name,
                "docstring": (chunk.docstring or "")[:1000],
            }
            for chunk in chunks
        ]
        try:
            try:
                self.code_collection.upsert(ids=ids, documents=documents, metadatas=metadatas)
            except Exception:
                try:
                    self.code_collection.delete(ids=ids)
                except Exception:
                    pass
                self.code_collection.add(ids=ids, documents=documents, metadatas=metadatas)
        except Exception:
            pass

    def index_doc_sections(self, sections: List[DocSection]) -> None:
        # Store doc sections in ChromaDB with their embeddings (upsert-safe)
        if not sections:
            return
        ids = [section.id for section in sections]
        documents = [(section.content[:4000] if section.content else section.heading_path) or " " for section in sections]
        metadatas = [
            {
                "file_path": section.file_path,
                "heading_path": section.heading_path,
            }
            for section in sections
        ]
        try:
            try:
                self.doc_collection.upsert(ids=ids, documents=documents, metadatas=metadatas)
            except Exception:
                try:
                    self.doc_collection.delete(ids=ids)
                except Exception:
                    pass
                self.doc_collection.add(ids=ids, documents=documents, metadatas=metadatas)
        except Exception:
            pass

    def build_heuristic_links(self, chunks: List[CodeChunk], sections: List[DocSection]) -> List[Link]:
        # Link doc sections to code chunks using simple name-matching heuristics
        links: List[Link] = []
        chunk_by_name: Dict[str, CodeChunk] = {}
        chunks_by_file: Dict[str, List[CodeChunk]] = {}
        for chunk in chunks:
            # file basename (e.g. api routes) often appears in docs
            chunk_by_name.setdefault(chunk.name.lower(), chunk)
            chunks_by_file.setdefault(chunk.file_path.lower(), []).append(chunk)

        for section in sections:
            for ref in section.code_references:
                ref_lower = ref.strip().lower()
                if not ref_lower:
                    continue
                if ref_lower in chunk_by_name:
                    chunk = chunk_by_name[ref_lower]
                    links.append(Link(
                        doc_section_id=section.id,
                        code_chunk_id=chunk.id,
                        link_type="heuristic",
                        score=1.0,
                    ))
                # match filename mentions like `parser.py` or `src/parser.py`
                for file_path, file_chunks in chunks_by_file.items():
                    if ref_lower == file_path or ref_lower == Path(file_path).name.lower():
                        for chunk in file_chunks:
                            links.append(Link(
                                doc_section_id=section.id,
                                code_chunk_id=chunk.id,
                                link_type="heuristic_file",
                                score=0.9,
                            ))
        return links

    def build_embedding_links(self, chunks: List[CodeChunk], sections: List[DocSection]) -> List[Link]:
        # Link doc sections to code chunks using embedding similarity
        links: List[Link] = []
        if not chunks or not sections:
            return links

        # Query each doc section against the code chunk collection
        for section in sections:
            query_text = (section.content or section.heading_path or "").strip()
            if len(query_text) < 10:
                continue
            try:
                results = self.code_collection.query(
                    query_texts=[query_text[:2000]],
                    n_results=min(5, len(chunks)),
                )
            except Exception:
                continue
            if not results.get("ids") or not results["ids"][0]:
                continue
            distances = results.get("distances", [[0.0]])[0]
            for i, chunk_id in enumerate(results["ids"][0]):
                distance = distances[i] if i < len(distances) else 0.0
                try:
                    distance = float(distance)
                except Exception:
                    distance = 0.0
                # 1/(1+d) works for both cosine and L2 distances, always in (0, 1]
                score = 1.0 / (1.0 + max(0.0, distance))
                if score >= SIMILARITY_THRESHOLD:
                    links.append(Link(
                        doc_section_id=section.id,
                        code_chunk_id=chunk_id,
                        link_type="embedding",
                        score=score,
                    ))

        return links

    def build(self, chunks: List[CodeChunk], sections: List[DocSection]) -> List[Link]:
        # Build the complete link graph using both heuristics and embeddings
        self._chunks = chunks
        self._chunk_by_id = {c.id: c for c in chunks}
        self._reset_collections()
        self.index_code_chunks(chunks)
        self.index_doc_sections(sections)

        heuristic_links = self.build_heuristic_links(chunks, sections)
        embedding_links = self.build_embedding_links(chunks, sections)

        # Merge links, preferring higher scores
        seen: Dict[Tuple[str, str], Link] = {}
        for link in heuristic_links + embedding_links:
            key = (link.doc_section_id, link.code_chunk_id)
            if key not in seen or link.score > seen[key].score:
                seen[key] = link

        self.links = list(seen.values())
        self._save_links()
        return self.links

    def find_affected_docs(self, code_chunk_ids: List[str]) -> List[str]:
        # Given changed code chunk IDs, return the doc section IDs that might be affected
        # Also accepts raw file paths (e.g. "src/parser.py") for convenience
        affected: set = set()
        id_set = set(code_chunk_ids)
        for link in self.links:
            if link.code_chunk_id in id_set:
                affected.add(link.doc_section_id)
        # file-path fallback: match chunks belonging to these files
        file_inputs = [c for c in code_chunk_ids if "::" not in c]
        if file_inputs:
            affected.update(self.find_affected_docs_by_file(file_inputs))
        return list(affected)

    def find_affected_docs_by_file(self, file_paths) -> List[str]:
        # Given changed file paths, return doc section IDs linked to chunks in those files
        if isinstance(file_paths, str):
            file_paths = [file_paths]
        affected: set = set()
        chunk_ids: set = set()
        for chunk in self._chunks:
            for fp in file_paths:
                if chunk.file_path == fp or chunk.file_path.endswith(fp) or fp.endswith(chunk.file_path):
                    chunk_ids.add(chunk.id)
                    break
        for link in self.links:
            if link.code_chunk_id in chunk_ids:
                affected.add(link.doc_section_id)
        return list(affected)
