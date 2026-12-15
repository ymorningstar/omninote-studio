"""Deterministic, extractive studio artifacts.

Every line is grounded in a selected chunk and carries its citation. These are
drafts, not an LLM call: the BYOK router can enrich them later, but the shipped
outputs never invent a fact.
"""

from __future__ import annotations

import csv
import io
import re
from typing import Sequence

from .indexer import KnowledgeIndex

PERSONAS = {
    "curious": ("Maya", "Omar"),
    "engineer": ("Ada", "Karim"),
    "exam": ("Examiner", "Student"),
}


def _chunks(index: KnowledgeIndex, source_ids: Sequence[int] | None) -> list[dict]:
    chunks = index.source_chunks(source_ids)
    if not chunks:
        raise ValueError("select at least one source with text")
    return chunks


def podcast(index: KnowledgeIndex, source_ids: Sequence[int] | None, *, persona: str = "curious", depth: str = "beginner") -> dict:
    chunks = _chunks(index, source_ids)
    host, guest = PERSONAS.get(persona, PERSONAS["curious"])
    lines = [
        {"speaker": host, "text": f"Welcome back. Today we are working through {len(chunks)} passages, at {depth} depth.", "citation": None}
    ]
    for number, chunk in enumerate(chunks[:12], start=1):
        text = re.sub(r"\s+", " ", chunk["text"]).strip()
        excerpt = text[:240].rsplit(" ", 1)[0]
        lines.append({"speaker": host, "text": f"Passage {number}: {excerpt}.", "citation": chunk["citation"]})
        lines.append(
            {
                "speaker": guest,
                "text": f"The key claim to hold onto is in that passage. I would test it against the next source before treating it as settled.",
                "citation": chunk["citation"],
            }
        )
    lines.append({"speaker": host, "text": "That is the draft. Pause anywhere and ask a source-grounded question.", "citation": None})
    return {
        "kind": "podcast",
        "persona": persona,
        "depth": depth,
        "speakers": [host, guest],
        "lines": lines,
        "markdown": "\n\n".join(
            f"**{line['speaker']}:** {line['text']}" + (f" {line['citation']}" if line["citation"] else "")
            for line in lines
        ),
        "note": "Extractive draft with citations. Add a provider key to synthesize spoken audio.",
    }


def exam(index: KnowledgeIndex, source_ids: Sequence[int] | None, *, count: int = 6) -> dict:
    chunks = _chunks(index, source_ids)
    questions = []
    for chunk in chunks:
        sentences = [sentence.strip() for sentence in re.split(r"(?<=[.!?])\s+", chunk["text"]) if len(sentence.strip()) > 40]
        for sentence in sentences:
            numbers = re.findall(r"\b\d[\d,.]*\b", sentence)
            if not numbers:
                continue
            answer = numbers[0]
            question = sentence.replace(answer, "_____", 1)
            distractors = sorted({value for text in chunks for value in re.findall(r"\b\d[\d,.]*\b", text["text"]) if value != answer})[:3]
            if len(distractors) < 2:
                continue
            questions.append(
                {
                    "type": "mcq",
                    "question": question,
                    "options": [answer, *distractors],
                    "answer": answer,
                    "citation": chunk["citation"],
                    "rubric": "Award the point only for the exact sourced value; cite the passage.",
                }
            )
            break
        if len(questions) >= count:
            break
    if not questions:
        questions = [
            {
                "type": "short",
                "question": f"Summarize the main claim in one sentence: {chunk['text'][:140]}",
                "answer": chunk["text"][:240],
                "citation": chunk["citation"],
                "rubric": "Must name the claim, the evidence, and one limitation.",
            }
            for chunk in chunks[:count]
        ]
    cards = [
        {"front": item["question"], "back": item["answer"], "citation": item["citation"]}
        for item in questions
    ]
    return {
        "kind": "exam",
        "questions": questions,
        "flashcards": cards,
        "markdown": "\n\n".join(
            f"### Q{number}\n{item['question']}\n\n- " + "\n- ".join(item.get("options", [])) + f"\n\n**Answer:** {item['answer']} {item['citation']}"
            for number, item in enumerate(questions, start=1)
        ),
    }


def flashcards_csv(cards: Sequence[dict]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["front", "back", "citation"])
    for card in cards:
        writer.writerow([card["front"], card["back"], card["citation"]])
    return buffer.getvalue()


def mindmap(index: KnowledgeIndex, source_ids: Sequence[int] | None) -> dict:
    chunks = _chunks(index, source_ids)
    nodes = [{"id": "root", "label": "Source map", "kind": "root"}]
    edges = []
    seen: set[str] = set()
    for chunk in chunks[:10]:
        source_id = f"src-{len(nodes)}"
        if chunk["title"] not in seen:
            seen.add(chunk["title"])
            nodes.append({"id": source_id, "label": chunk["title"], "kind": "source"})
            edges.append({"from": "root", "to": source_id})
        words = [word for word in re.findall(r"[A-Za-z]{5,}", chunk["text"]) if word.lower() not in {"which", "their", "there", "these", "would", "could", "about", "after", "before", "other"}]
        leaf = words[0] if words else "passage"
        leaf_id = f"leaf-{len(nodes)}"
        nodes.append({"id": leaf_id, "label": leaf.lower(), "kind": "leaf", "citation": chunk["citation"]})
        edges.append({"from": source_id, "to": leaf_id})
    return {"kind": "mindmap", "nodes": nodes, "edges": edges}


def slides(index: KnowledgeIndex, source_ids: Sequence[int] | None) -> dict:
    chunks = _chunks(index, source_ids)
    decks = []
    for chunk in chunks[:8]:
        title = f"{chunk['title']}"
        decks.append(
            {
                "title": title,
                "bullets": [chunk["text"][:220]],
                "citation": chunk["citation"],
            }
        )
    reveal = """<!doctype html><html><head><meta charset="utf-8"><title>OmniNote deck</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/reveal.js@5/dist/reveal.css">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/reveal.js@5/dist/theme/white.css"></head>
<body><div class="reveal"><div class="slides">
""" + "".join(
        f"<section><h2>{slide['title']}</h2><p>{slide['bullets'][0]}</p><small>{slide['citation']}</small></section>"
        for slide in decks
    ) + "</div></div><script src=\"https://cdn.jsdelivr.net/npm/reveal.js@5/dist/reveal.js\"></script><script>Reveal.initialize()</script></body></html>"
    return {"kind": "slides", "slides": decks, "reveal_html": reveal}
