# omninote-studio

**Ask your sources. See the SQL. Keep the citation.** A LAN-accessible notebook studio where numeric questions run real DuckDB SQL, text questions return quoted passages with page citations, and study artifacts are deterministic drafts instead of opaque generation.

![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)
[![CI](https://github.com/ymorningstar/omninote-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/ymorningstar/omninote-studio/actions/workflows/ci.yml)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB.svg)
![FastAPI](https://img.shields.io/badge/api-FastAPI-009688.svg)
![React](https://img.shields.io/badge/ui-React%2019-61DAFB.svg)
![DuckDB](https://img.shields.io/badge/SQL-DuckDB-FFF000.svg)
![BYOK](https://img.shields.io/badge/BYOK-65%20providers-success.svg)
![RTL](https://img.shields.io/badge/UI-English%20%2F%20Arabic-brightgreen.svg)

![Live Demo](docs/demo.gif)

*Real capture: PIN gate, demo ingestion, DuckDB answer with its SQL, cited semantic fallback, podcast/exam/mind-map drafts, and the Arabic RTL toggle.*

---

## What is actually deterministic

- **CSV/XLSX → DuckDB.** Files are loaded as real tables. “Total revenue by region” becomes `SELECT region, SUM(revenue) ... GROUP BY region`, executes in DuckDB, and returns the SQL with the rows. No language model performs arithmetic.
- **Hybrid retrieval.** SQLite FTS5 BM25 is fused 55/45 with local ONNX MiniLM cosine over chunk embeddings. Every hit carries `[source · p.N]` provenance.
- **Studio drafts.** Podcast, exam, mind-map, and slide decks are extractive: each line or question is tied to a selected chunk and citation. There is no hidden “AI wrote this” claim; provider keys enable richer synthesis later, not in the shipped draft path.
- **Encrypted BYOK vault.** 65 providers are catalogued. Keys are encrypted with AES-256-GCM under a scrypt-derived key and never stored in SQLite plaintext, logs, or API responses. The router has fallback chains with jittered backoff, per-provider circuit breakers, usage metering, and OpenAI/Anthropic call adapters (tested against mocked transports).
- **PIN session auth + strict CORS.** Loopback and configured dev origins only; the session cookie is HMAC-signed and HttpOnly.

```mermaid
flowchart LR
    upload["PDF · CSV · XLSX · text"] --> parse["deterministic parsers"]
    parse --> fts[("SQLite FTS5<br/>BM25")]
    parse --> emb["ONNX MiniLM<br/>384-d vectors"]
    parse --> duck[("DuckDB tables")]
    q["question"] --> route{"numeric / aggregate?"}
    route -->|yes| sql["generated SQL + rows"]
    route -->|no| hybrid["FTS + cosine fusion"]
    fts --> hybrid
    emb --> hybrid
    hybrid --> cite["answer + [source · p.N]"]
    cite --> studio["podcast · exam · mind map · slides"]
    sql --> ui["React 19 · EN/AR RTL"]
    studio --> ui
    vault["AES-GCM BYOK vault<br/>65 providers"] --> router["fallback + breaker"]
```

## Windows download

**[Download OmniNote Studio v0.2.0](https://github.com/ymorningstar/omninote-studio/releases/latest)** — `OmniNoteStudio-windows-x64.zip` is a PyInstaller desktop launcher: first-run PIN/vault setup, local server, and the React studio in your browser. No terminal needed.

## Quickstart

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cd ui && npm ci && npm run build && cd ..

export OMNINOTE_PIN=2468
export OMNINOTE_VAULT_PASSPHRASE=change-this-vault-pass
export OMNINOTE_SECRET=change-this-session-secret
omninote serve --host 127.0.0.1 --port 8080
# http://127.0.0.1:8080
```

Click **Load demo sources**, then ask “total revenue by region” or “How many boardings at the bakery stop in March 2026?”. For LAN/mobile access bind `0.0.0.0` and set all three secrets; never ship the demo defaults.

First semantic search downloads the quantized MiniLM model (~23 MB) from the Hugging Face cache. FTS5 and DuckDB SQL work without it.

## API

| Endpoint | Purpose |
|---|---|
| `POST /api/auth/login` | PIN → HttpOnly signed session |
| `POST /api/sources/upload` | PDF, CSV, XLSX, Markdown, text, DOCX |
| `GET /api/sources` | Sources and DuckDB tables |
| `POST /api/search` | Hybrid hits with citations and score components |
| `POST /api/ask` | SQL route first, then cited extractive answer |
| `POST /api/studio` | `podcast \| exam \| mindmap \| slides` |
| `GET /api/providers` | 65-provider catalog, configured IDs, usage/breakers |
| `POST /api/providers/{id}/key` | Encrypt a BYOK key |
| `GET /api/stats` | Index, table, and usage counters |

## Testing

```bash
pytest -q   # 5 tests
```

Covers the 63+ provider catalog, AES-GCM vault round-trip and wrong-passphrase rejection, encrypted-at-rest bytes, router fallback/breaker/usage, hybrid FTS+cosine citations, DuckDB routing (SQL text and computed Cairo total), extractive studio artifacts, and the authenticated FastAPI workflow (401 → login → ingest → SQL → semantic answer → studio → provider vault).

## Limitations, stated plainly

- **Five tests, one sample corpus.** This is a working core, not the full NotebookLM-class surface: YouTube captions, OCR/vision, TTS podcast audio, APKG export, and provider-backed synthesis are catalogued in the roadmap but not implemented here. The UI labels artifacts as extractive drafts.
- **The SQL router handles aggregation questions** (sum/avg/count/max/min, group by, limit 20) and maps words to real columns. It is not a general text-to-SQL model; unusual phrasing falls back to retrieval.
- **DuckDB tables are loaded once per upload** and persisted in `omninote.duckdb`; tables are not deleted when a source row is deleted.
- **PIN auth is single-user.** The cookie is not `Secure` because the default is plain HTTP on a trusted LAN; put it behind HTTPS before exposing it.
- **Provider adapters are tested with mocked transports**, not live paid APIs. Cohere and several catalogs are listed but not wired; unsupported providers fail over.
- **Arabic UI is translated chrome**, not an Arabic ingestion model. The RTL layout is real; PDF/Arabic OCR is out of scope.
- **No measured throughput benchmark is claimed.** Correctness and route behavior are tested; speed depends on corpus size and ONNX runtime.

## License

MIT © 2026 Youssif Abdelfattah.
