"""SQLite FTS5 BM25 fused with local ONNX MiniLM cosine similarity."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, Sequence

import numpy as np

from .providers import PROVIDERS


class Embedder(Protocol):
    name: str
    dimension: int

    def embed(self, texts: Sequence[str]) -> np.ndarray: ...


class MiniLmEmbedder:
    name = "minilm-l6-v2-q8"
    dimension = 384

    def __init__(self) -> None:
        self._session = None
        self._tokenizer = None
        self._inputs: list[str] = []

    def _ensure(self) -> None:
        if self._session is not None:
            return
        from huggingface_hub import hf_hub_download
        import onnxruntime as ort
        from tokenizers import Tokenizer

        def local(filename: str) -> str:
            kwargs = {"repo_id": "Xenova/all-MiniLM-L6-v2", "filename": filename}
            try:
                return str(hf_hub_download(**kwargs, local_files_only=True))
            except Exception:
                return str(hf_hub_download(**kwargs))

        self._session = ort.InferenceSession(local("onnx/model_quantized.onnx"), providers=["CPUExecutionProvider"])
        self._inputs = [item.name for item in self._session.get_inputs()]
        tokenizer = Tokenizer.from_file(local("tokenizer.json"))
        tokenizer.enable_truncation(max_length=256)
        tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        self._tokenizer = tokenizer

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)
        self._ensure()
        assert self._session is not None and self._tokenizer is not None
        encodings = self._tokenizer.encode_batch(list(texts))
        ids = np.asarray([encoding.ids for encoding in encodings], dtype=np.int64)
        mask = np.asarray([encoding.attention_mask for encoding in encodings], dtype=np.int64)
        feeds = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
        feeds = {key: value for key, value in feeds.items() if key in self._inputs}
        hidden = self._session.run(None, feeds)[0]
        weights = mask[..., None].astype(np.float32)
        pooled = (hidden * weights).sum(axis=1) / np.maximum(weights.sum(axis=1), 1e-9)
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        return (pooled / np.maximum(norms, 1e-12)).astype(np.float32)


@dataclass(frozen=True)
class Chunk:
    text: str
    page: int | None = None
    timestamp: float | None = None


@dataclass(frozen=True)
class Source:
    id: int
    title: str
    kind: str
    path: str | None
    chunks: int
    created_at: float


class KnowledgeIndex:
    def __init__(self, path: str | Path, embedder: Embedder | None = None):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                kind TEXT NOT NULL,
                path TEXT,
                meta TEXT NOT NULL DEFAULT '{}',
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
                ordinal INTEGER NOT NULL,
                text TEXT NOT NULL,
                page INTEGER,
                timestamp REAL,
                embedding BLOB
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                text, content='chunks', content_rowid='id', tokenize='unicode61'
            );
            """
        )
        self._conn.commit()
        self.embedder = embedder
        if self.embedder is None:
            try:
                self.embedder = MiniLmEmbedder()
            except Exception:
                self.embedder = None

    def add_source(
        self,
        title: str,
        kind: str,
        chunks: Sequence[Chunk],
        *,
        path: str | None = None,
        meta: dict | None = None,
    ) -> Source:
        if not chunks:
            raise ValueError("a source needs at least one chunk")
        vectors = self.embedder.embed([chunk.text for chunk in chunks]) if self.embedder else None
        now = time.time()
        with self._lock:
            cursor = self._conn.execute(
                "INSERT INTO sources(title, kind, path, meta, created_at) VALUES(?,?,?,?,?)",
                (title, kind, path, json.dumps(meta or {}, ensure_ascii=False), now),
            )
            source_id = int(cursor.lastrowid or 0)
            for ordinal, chunk in enumerate(chunks):
                embedding = vectors[ordinal].tobytes() if vectors is not None else None
                row = self._conn.execute(
                    "INSERT INTO chunks(source_id, ordinal, text, page, timestamp, embedding)"
                    " VALUES(?,?,?,?,?,?)",
                    (source_id, ordinal, chunk.text, chunk.page, chunk.timestamp, embedding),
                )
                self._conn.execute(
                    "INSERT INTO chunks_fts(rowid, text) VALUES(?,?)", (row.lastrowid, chunk.text)
                )
            self._conn.commit()
        return Source(source_id, title, kind, path, len(chunks), now)

    def sources(self) -> list[Source]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT s.*, COUNT(c.id) AS chunks FROM sources s"
                " LEFT JOIN chunks c ON c.source_id=s.id GROUP BY s.id ORDER BY s.id DESC"
            ).fetchall()
        return [
            Source(row["id"], row["title"], row["kind"], row["path"], row["chunks"], row["created_at"])
            for row in rows
        ]

    def source(self, source_id: int) -> Source | None:
        return next((source for source in self.sources() if source.id == source_id), None)

    def source_chunks(self, source_ids: Sequence[int] | None = None, limit: int = 40) -> list[dict]:
        sql = (
            "SELECT c.text, c.page, c.timestamp, s.title FROM chunks c"
            " JOIN sources s ON s.id=c.source_id"
        )
        args: list[object] = []
        if source_ids:
            placeholders = ",".join("?" for _ in source_ids)
            sql += f" WHERE c.source_id IN ({placeholders})"
            args.extend(source_ids)
        sql += " ORDER BY c.source_id, c.ordinal LIMIT ?"
        args.append(limit)
        with self._lock:
            rows = self._conn.execute(sql, args).fetchall()
        return [
            {
                "text": row["text"],
                "page": row["page"],
                "timestamp": row["timestamp"],
                "title": row["title"],
                "citation": citation(row["title"], row["page"], row["timestamp"]),
            }
            for row in rows
        ]

    def delete_source(self, source_id: int) -> bool:
        with self._lock:
            ids = [row[0] for row in self._conn.execute("SELECT id FROM chunks WHERE source_id=?", (source_id,))]
            for chunk_id in ids:
                self._conn.execute("DELETE FROM chunks_fts WHERE rowid=?", (chunk_id,))
            self._conn.execute("DELETE FROM chunks WHERE source_id=?", (source_id,))
            cursor = self._conn.execute("DELETE FROM sources WHERE id=?", (source_id,))
            self._conn.commit()
            return cursor.rowcount > 0

    def search(self, query: str, *, limit: int = 8, source_ids: Sequence[int] | None = None) -> list[dict]:
        query = query.strip()
        if not query:
            return []
        with self._lock:
            fts_rows = self._conn.execute(
                "SELECT rowid, bm25(chunks_fts) AS score FROM chunks_fts WHERE chunks_fts MATCH ?"
                " ORDER BY score LIMIT 100",
                (self._fts_query(query),),
            ).fetchall()
            lexical = {int(row["rowid"]): -float(row["score"]) for row in fts_rows}
            sql = (
                "SELECT c.id, c.text, c.page, c.timestamp, s.title, s.kind, c.source_id, c.embedding"
                " FROM chunks c JOIN sources s ON s.id=c.source_id"
            )
            args: list[object] = []
            if source_ids:
                placeholders = ",".join("?" for _ in source_ids)
                sql += f" WHERE c.source_id IN ({placeholders})"
                args.extend(source_ids)
            rows = self._conn.execute(sql, args).fetchall()
        if not rows:
            return []
        query_vector = self.embedder.embed([query])[0] if self.embedder else None
        max_lexical = max(lexical.values(), default=0.0) or 1.0
        scored = []
        for row in rows:
            lex = lexical.get(int(row["id"]), 0.0) / max_lexical
            cosine = 0.0
            if self.embedder is not None and row["embedding"] is not None and query_vector is not None:
                stored = np.frombuffer(row["embedding"], dtype=np.float32)
                cosine = max(0.0, float(np.dot(query_vector, stored)))
            score = 0.55 * lex + 0.45 * cosine
            if score <= 0:
                continue
            scored.append(
                {
                    "chunk_id": int(row["id"]),
                    "source_id": int(row["source_id"]),
                    "title": row["title"],
                    "kind": row["kind"],
                    "text": row["text"],
                    "page": row["page"],
                    "timestamp": row["timestamp"],
                    "citation": citation(row["title"], row["page"], row["timestamp"]),
                    "score": round(score, 4),
                    "lexical": round(lex, 4),
                    "semantic": round(cosine, 4),
                }
            )
        scored.sort(key=lambda item: item["score"], reverse=True)
        return scored[:limit]

    def stats(self) -> dict:
        with self._lock:
            chunks = self._conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            sources = self._conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
        return {
            "sources": int(sources),
            "chunks": int(chunks),
            "embedder": self.embedder.name if self.embedder else "none (BM25 only)",
            "providers": len(PROVIDERS),
        }

    def _fts_query(self, query: str) -> str:
        terms = [term for term in "".join(c if c.isalnum() else " " for c in query).split() if len(term) > 1]
        return " OR ".join(f'"{term}"' for term in terms) or '""'


def citation(title: str, page: int | None, timestamp: float | None) -> str:
    location = ""
    if page is not None:
        location = f" · p.{page}"
    elif timestamp is not None:
        minutes, seconds = divmod(int(timestamp), 60)
        location = f" · {minutes}:{seconds:02d}"
    return f"[{title}{location}]"


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
