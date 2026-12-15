# omninote-studio — Engineering Specification

Status: working core, v0.1.0.

## Scope
LAN notebook studio: PIN auth, encrypted BYOK vault, 65-provider catalog/router, hybrid FTS5+MiniLM search, DuckDB SQL routing, extractive studio artifacts, React EN/AR UI.

## Vault
SQLite `vault_meta` + `secrets`. scrypt(n=2^14,r=8,p=1) derives a 32-byte key; AES-256-GCM with random 12-byte nonce and provider id as AAD. A verifier blob detects wrong passphrases. Plaintext keys never enter SQLite, logs, or responses; `redact` returns first 3 + last 2 characters.

## Providers/router
65 providers from four groups plus local/custom. Router stage order synthesis/tagging/embedding. Only providers with a vault key or local category are candidates. Retry on any exception up to `max_attempts`, jittered exponential delay capped at 8 s. Breaker permits after 30 s cooldown, opens after 3 failures, half-opens. Usage ledger records tokens and configured price; mocked transports test fallback without network.

## Index
Sources/chunks tables; FTS5 external-content table. Search: FTS `bm25` top 100 normalized by max, fused `0.55*lexical + 0.45*cosine` over MiniLM embeddings; hits include source, page/timestamp citation and score components. MiniLM: quantized ONNX, masked mean pooling, 384-d, local-first model resolution.

## DuckDB routing
Load CSV via `read_csv_auto`, XLSX via openpyxl into a table then `TRY_CAST` numeric columns. A question routes only when (a) aggregate words are present and (b) a table is named or a column word matches. Aggregate map sum/avg/count; group from `by|per|for each`; identifiers quoted; LIMIT 20. Returns SQL, columns, rows. No model arithmetic.

## Studio
Selected chunks feed deterministic extractive podcast, exam/flashcards, mind map, and slides. Every artifact carries citations. Missing opinionated LLM/TTS is a documented limitation.

## API/security
PIN compared with `hmac.compare_digest`; HMAC-SHA256 session token with 12 h expiry, HttpOnly, SameSite=strict. CORS origins from env (default Vite dev only). Uploads sanitized to basename and stored under uploads/. Unknown API paths 404. UI static served only when built.

## Tests
Vault/ciphertext; catalog count; router fallback/breaker/usage; FTS/cosine citation; DuckDB sum; studio citations; API 401/login/ingest/SQL/semantic/studio/providers.

## Limits
Single-user PIN, HTTP default, no OCR/YouTube/TTS/APKG/live provider calls, SQL router narrow by design, source deletion does not drop DuckDB tables.
