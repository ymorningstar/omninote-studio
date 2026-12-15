"""Deterministic ingestion for text, PDF, CSV, XLSX, and simple article URLs."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

import httpx

from .duck import TableStore
from .indexer import Chunk, KnowledgeIndex, Source

MAX_CHUNK = 900


class _ArticleText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "nav", "footer", "header"}:
            self.skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "nav", "footer", "header"} and self.skip:
            self.skip -= 1
        if tag in {"p", "div", "li", "h1", "h2", "h3", "br"} and not self.skip:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skip:
            text = data.strip()
            if text:
                self.parts.append(text + " ")


def split_text(text: str, *, page: int | None = None) -> list[Chunk]:
    text = re.sub(r"[ \t]+", " ", text.replace("\r\n", "\n")).strip()
    if not text:
        return []
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n|\n(?=[A-Z0-9#])", text) if part.strip()]
    chunks: list[Chunk] = []
    for paragraph in paragraphs:
        if len(paragraph) <= MAX_CHUNK:
            chunks.append(Chunk(paragraph, page=page))
            continue
        sentences = re.split(r"(?<=[.!?])\s+", paragraph)
        buffer = ""
        for sentence in sentences:
            if len(buffer) + len(sentence) + 1 <= MAX_CHUNK:
                buffer = f"{buffer} {sentence}".strip()
            else:
                if buffer:
                    chunks.append(Chunk(buffer, page=page))
                buffer = sentence
        if buffer:
            chunks.append(Chunk(buffer, page=page))
    return chunks


def extract_pdf(path: Path) -> list[Chunk]:
    import pymupdf

    document = pymupdf.open(str(path))  # type: ignore[no-untyped-call]
    chunks: list[Chunk] = []
    try:
        for number, page in enumerate(document, start=1):
            text = page.get_text("text")
            chunks.extend(split_text(text, page=number))
    finally:
        document.close()
    return chunks


def ingest_file(
    index: KnowledgeIndex,
    tables: TableStore,
    path: str | Path,
    *,
    title: str | None = None,
) -> Source:
    path = Path(path)
    title = title or path.stem
    suffix = path.suffix.lower()
    meta: dict = {}
    kind = "text"
    if suffix in {".csv", ".xlsx", ".xlsm"}:
        table = tables.load(path, title)
        kind = "table"
        meta = {"table": table.name, "rows": table.rows, "columns": list(table.columns)}
        preview = f"Table {title} with columns {', '.join(table.columns)}. {table.rows} rows."
        rows = tables._conn.execute(f'SELECT * FROM "{table.name}" LIMIT 5').fetchall()  # noqa: SLF001
        preview += " Sample: " + "; ".join(str(row) for row in rows)
        chunks = [Chunk(preview)]
    elif suffix == ".pdf":
        kind = "pdf"
        chunks = extract_pdf(path)
    elif suffix in {".txt", ".md", ".markdown", ".html", ".htm"}:
        text = path.read_text(encoding="utf-8", errors="replace")
        if suffix in {".html", ".htm"}:
            parser = _ArticleText()
            parser.feed(text)
            text = "".join(parser.parts)
        chunks = split_text(text)
    elif suffix == ".docx":
        try:
            import docx
        except ImportError as error:
            raise ValueError("DOCX ingestion needs python-docx") from error
        document = docx.Document(str(path))  # type: ignore[no-untyped-call]
        chunks = split_text("\n\n".join(paragraph.text for paragraph in document.paragraphs))
        kind = "docx"
    else:
        raise ValueError(f"unsupported source type: {suffix}")
    if not chunks:
        raise ValueError(f"no readable text in {path.name}")
    return index.add_source(title, kind, chunks, path=str(path), meta=meta)


def ingest_url(index: KnowledgeIndex, url: str) -> Source:
    if not url.startswith(("http://", "https://")):
        raise ValueError("URL must be absolute http(s)")
    response = httpx.get(url, timeout=20, follow_redirects=True)
    response.raise_for_status()
    parser = _ArticleText()
    parser.feed(response.text)
    text = "".join(parser.parts)
    chunks = split_text(text)
    if not chunks:
        raise ValueError("no readable article text found")
    title = url.rstrip("/").split("/")[-1] or url
    return index.add_source(title[:120], "url", chunks, path=url, meta={"url": url})
