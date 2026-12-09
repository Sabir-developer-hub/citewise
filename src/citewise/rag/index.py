"""A persistent, incrementally updated hybrid (BM25 + embeddings) index over a document folder.

Layout, inside the document folder:
    .citewise/manifest.json   embedder name, chunk settings, sha256 of every indexed file
    .citewise/chunks.jsonl    one chunk per line
    .citewise/vectors.npy     float32 matrix, one row per chunk (absent for keyword-only)
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from citewise.loaders import is_pdf, load_pdf_pages, load_text
from citewise.rag.bm25 import BM25
from citewise.rag.chunker import CHUNKER_VERSION, Chunk, chunk_document, chunk_pdf
from citewise.rag.embeddings import Embedder, get_embedder
from citewise.tools.builtin import iter_documents

INDEX_DIR = ".citewise"
FORMAT_VERSION = 1
RRF_K = 60  # standard reciprocal-rank-fusion constant
DEFAULT_FUSION_WEIGHTS = (1.0, 1.0)  # (keyword, vector); tuned with `citewise eval-retrieval`


@dataclass
class Hit:
    chunk: Chunk
    score: float
    keyword_rank: int | None
    vector_rank: int | None


@dataclass
class BuildStats:
    files: int
    chunks: int
    reused_files: int
    embedded_chunks: int
    removed_files: int


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Index:
    def __init__(self, root: Path, chunks: list[Chunk], vectors: np.ndarray | None,
                 embedder: Embedder | None, files: dict[str, str], max_chars: int,
                 chunker_version: int = CHUNKER_VERSION) -> None:
        self.root = root
        self.chunks = chunks
        self.vectors = vectors
        self.embedder = embedder
        self.files = files
        self.max_chars = max_chars
        self.chunker_version = chunker_version
        self.fusion_weights = DEFAULT_FUSION_WEIGHTS
        self._bm25: BM25 | None = None
        self._qcache: dict[str, np.ndarray] = {}

    # ---------- build / persist ----------

    @classmethod
    def build(cls, root: str | Path, embedder: Embedder | None, max_chars: int = 1200,
              progress=None) -> tuple[Index, BuildStats]:
        """Index `root`, reusing chunks and vectors for files that did not change."""
        root = Path(root).resolve()
        old = cls.load(root, embedder=embedder) if cls.exists(root) else None
        if old and ((old.embedder.name if old.embedder else "none")
                    != (embedder.name if embedder else "none") or old.max_chars != max_chars
                    or old.chunker_version != CHUNKER_VERSION):
            old = None  # settings changed: rebuild everything

        old_by_doc: dict[str, list[int]] = {}
        if old:
            for i, c in enumerate(old.chunks):
                old_by_doc.setdefault(c.doc, []).append(i)

        chunks: list[Chunk] = []
        vec_rows: list[np.ndarray] = []
        files: dict[str, str] = {}
        to_embed: list[int] = []  # positions in `chunks` that need new vectors
        reused = 0
        for path in iter_documents(root):
            rel = path.relative_to(root).as_posix()
            digest = _sha256(path)
            files[rel] = digest
            if old and old.files.get(rel) == digest:
                for i in old_by_doc.get(rel, []):
                    chunks.append(old.chunks[i])
                    if embedder is not None:
                        vec_rows.append(old.vectors[i])
                reused += 1
                continue
            try:
                new_chunks = (chunk_pdf(rel, load_pdf_pages(path), max_chars) if is_pdf(path)
                              else chunk_document(rel, load_text(path), max_chars))
            except Exception as e:  # one unreadable file must not break the whole index
                if progress:
                    progress(f"skipped {rel}: {e}")
                continue  # hash stays recorded, so it is retried only when the file changes
            for c in new_chunks:
                to_embed.append(len(chunks))
                chunks.append(c)
                if embedder is not None:
                    vec_rows.append(None)  # filled below

        vectors = None
        if embedder is not None:
            if to_embed:
                if progress:
                    progress(f"embedding {len(to_embed)} chunks with {embedder.name}")
                new = embedder.embed([chunks[i].for_embedding() for i in to_embed], "document")
                for row, pos in enumerate(to_embed):
                    vec_rows[pos] = new[row]
            vectors = (np.vstack(vec_rows).astype(np.float32) if vec_rows
                       else np.zeros((0, embedder.dim), dtype=np.float32))

        removed = len(set(old.files) - set(files)) if old else 0
        index = cls(root, chunks, vectors, embedder, files, max_chars)
        index.save()
        stats = BuildStats(len(files), len(chunks), reused,
                           len(to_embed) if embedder else 0, removed)
        return index, stats

    def save(self) -> None:
        d = self.root / INDEX_DIR
        d.mkdir(exist_ok=True)
        with open(d / "chunks.jsonl", "w", encoding="utf-8") as f:
            for c in self.chunks:
                f.write(json.dumps(asdict(c), ensure_ascii=False) + "\n")
        if self.vectors is not None:
            np.save(d / "vectors.npy", self.vectors)
        elif (d / "vectors.npy").exists():
            (d / "vectors.npy").unlink()
        manifest = {
            "format": FORMAT_VERSION,
            "embedder": self.embedder.name if self.embedder else "none",
            "max_chars": self.max_chars,
            "chunker": self.chunker_version,
            "files": self.files,
        }
        (d / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
        (d / ".gitignore").write_text("*\n", encoding="utf-8")  # never commit the index

    @staticmethod
    def exists(root: str | Path) -> bool:
        return (Path(root) / INDEX_DIR / "manifest.json").is_file()

    @classmethod
    def load(cls, root: str | Path, embedder: Embedder | None = None) -> Index:
        """Load a saved index. The embedder is recreated from the manifest unless given."""
        root = Path(root).resolve()
        d = root / INDEX_DIR
        manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        if manifest.get("format") != FORMAT_VERSION:
            raise ValueError("index format changed: run `citewise index` again")
        with open(d / "chunks.jsonl", encoding="utf-8") as f:
            chunks = [Chunk(**json.loads(line)) for line in f if line.strip()]
        name = manifest["embedder"]
        if embedder is None or embedder.name != name:
            embedder = get_embedder(name) if name != "none" else None
        vectors = np.load(d / "vectors.npy") if (d / "vectors.npy").exists() else None
        if embedder is not None and (vectors is None or len(vectors) != len(chunks)):
            raise ValueError("index vectors are missing or out of date: rebuild the index")
        return cls(root, chunks, vectors, embedder, manifest["files"], manifest["max_chars"],
                   manifest.get("chunker", 1))

    def is_stale(self) -> bool:
        current = {p.relative_to(self.root).as_posix(): p for p in iter_documents(self.root)}
        if set(current) != set(self.files):
            return True
        return any(_sha256(p) != self.files[rel] for rel, p in current.items())

    # ---------- search ----------

    def _query_vector(self, query: str) -> np.ndarray:
        if query not in self._qcache:
            if len(self._qcache) > 256:
                self._qcache.clear()
            self._qcache[query] = self.embedder.embed([query], "query")[0]
        return self._qcache[query]

    def search(self, query: str, k: int = 5, mode: str = "auto",
               weights: tuple[float, float] | None = None) -> list[Hit]:
        """mode: 'auto' (default), 'vector', 'keyword' or 'hybrid'.

        'auto' uses vector search when the index has embeddings, else keyword search.
        In our retrieval eval (evals/retrieval_handbook.jsonl) vector search alone beat
        every hybrid weighting, so hybrid is opt-in.

        Hybrid merges the two rankings with weighted reciprocal rank fusion:
        score = w_kw / (60 + keyword_rank) + w_vec / (60 + vector_rank).
        """
        w_kw, w_vec = weights or self.fusion_weights
        if mode == "auto":
            mode = "vector" if self.vectors is not None and self.embedder is not None else "keyword"
        if not self.chunks:
            return []
        pool = max(k * 4, 20)
        kw_rank: dict[int, int] = {}
        vec_rank: dict[int, int] = {}

        if mode in ("hybrid", "keyword"):
            if self._bm25 is None:
                self._bm25 = BM25([c.for_embedding() for c in self.chunks])
            scores = np.asarray(self._bm25.scores(query))
            order = [i for i in np.argsort(-scores, kind="stable")[:pool] if scores[i] > 0]
            kw_rank = {int(i): r for r, i in enumerate(order, 1)}

        if mode in ("hybrid", "vector") and self.embedder is not None and self.vectors is not None:
            sims = self.vectors @ self._query_vector(query)
            order = np.argsort(-sims, kind="stable")[:pool]
            vec_rank = {int(i): r for r, i in enumerate(order, 1)}
        elif mode == "vector":
            raise ValueError("this index has no embeddings: use keyword or hybrid search")

        fused: dict[int, float] = {}
        for ranks, w in ((kw_rank, w_kw), (vec_rank, w_vec)):
            for i, r in ranks.items():
                fused[i] = fused.get(i, 0.0) + w / (RRF_K + r)
        best = sorted(fused, key=lambda i: (-fused[i], i))[:k]
        return [Hit(self.chunks[i], fused[i], kw_rank.get(i), vec_rank.get(i)) for i in best]
