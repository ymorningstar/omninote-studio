"""FastAPI service: PIN auth, ingestion, hybrid search, SQL routing, studio artifacts."""

from __future__ import annotations

import hmac
import json
import os
import secrets
import shutil
import sys
import time
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from .duck import DuckError, TableStore
from .indexer import KnowledgeIndex
from .ingest import ingest_file
from .providers import PROVIDERS, ProviderError, Router, catalog_payload
from .studio import exam, flashcards_csv, mindmap, podcast, slides
from .vault import Vault, VaultError

SESSION_COOKIE = "omninote_session"
SESSION_SECONDS = 12 * 3600


class LoginRequest(BaseModel):
    pin: str = Field(min_length=4, max_length=64)


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    limit: int = Field(default=8, ge=1, le=30)
    source_ids: list[int] | None = None


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=4000)
    source_ids: list[int] | None = None


class StudioRequest(BaseModel):
    kind: str
    source_ids: list[int] | None = None
    persona: str = "curious"
    depth: str = "beginner"


class KeyRequest(BaseModel):
    api_key: str = Field(min_length=4, max_length=4096)


class Settings:
    def __init__(self) -> None:
        self.pin = os.environ.get("OMNINOTE_PIN", "")
        self.secret = os.environ.get("OMNINOTE_SECRET", secrets.token_hex(24))
        self.vault_passphrase = os.environ.get("OMNINOTE_VAULT_PASSPHRASE", "")
        self.database = os.environ.get("OMNINOTE_DB", "omninote.db")
        self.duckdb = os.environ.get("OMNINOTE_DUCKDB", "omninote.duckdb")
        self.uploads = Path(os.environ.get("OMNINOTE_UPLOADS", "uploads"))
        self.ui = Path(os.environ.get("OMNINOTE_UI", "ui/dist"))
        origins = os.environ.get("OMNINOTE_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173")
        self.origins = [item.strip() for item in origins.split(",") if item.strip()]

    def validate(self) -> None:
        if not self.pin or len(self.pin) < 4:
            raise RuntimeError("OMNINOTE_PIN must be set to at least 4 characters before serving")
        if len(self.vault_passphrase) < 8:
            raise RuntimeError("OMNINOTE_VAULT_PASSPHRASE must be at least 8 characters")


def _sign(secret: str, expires: int) -> str:
    return hmac.new(secret.encode(), str(expires).encode(), "sha256").hexdigest() + f".{expires}"


def _verify(secret: str, token: str) -> bool:
    try:
        signature, expires_raw = token.rsplit(".", 1)
        expires = int(expires_raw)
    except ValueError:
        return False
    if expires < time.time():
        return False
    return hmac.compare_digest(signature, hmac.new(secret.encode(), str(expires).encode(), "sha256").hexdigest())


def create_app(
    *,
    settings: Settings | None = None,
    index: KnowledgeIndex | None = None,
    tables: TableStore | None = None,
    vault: Vault | None = None,
    router: Router | None = None,
) -> FastAPI:
    settings = settings or Settings()
    first_run = Path(settings.database).parent / ".first-run.json"
    if not settings.pin:
        if first_run.exists():
            try:
                settings.pin = json.loads(first_run.read_text(encoding="utf-8"))["pin"]
            except Exception:
                settings.pin = ""
        if not settings.pin:
            settings.pin = f"{secrets.randbelow(900000) + 100000:06d}"
            first_run.parent.mkdir(parents=True, exist_ok=True)
            first_run.write_text(json.dumps({"pin": settings.pin}), encoding="utf-8")
            try:
                first_run.chmod(0o600)
            except OSError:
                pass
            print(f"omninote first run: generated PIN {settings.pin} (saved to {first_run})", file=sys.stderr)
    if len(settings.vault_passphrase) < 8:
        pass_path = Path(settings.database).parent / ".vault-passphrase"
        if pass_path.exists():
            settings.vault_passphrase = pass_path.read_text(encoding="utf-8").strip()
        if len(settings.vault_passphrase) < 8:
            settings.vault_passphrase = secrets.token_urlsafe(32)
            pass_path.parent.mkdir(parents=True, exist_ok=True)
            pass_path.write_text(settings.vault_passphrase, encoding="utf-8")
            try:
                pass_path.chmod(0o600)
            except OSError:
                pass
    settings.validate()
    settings.uploads.mkdir(parents=True, exist_ok=True)

    knowledge = index or KnowledgeIndex(settings.database)
    table_store = tables or TableStore(settings.duckdb)
    secret_vault = vault or Vault(str(Path(settings.database).parent / "vault.db"), settings.vault_passphrase)
    provider_router = router or Router(secret_vault, "usage.db")

    app = FastAPI(title="omninote-studio", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def authenticated(request: Request) -> bool:
        token = request.cookies.get(SESSION_COOKIE)
        if token and _verify(settings.secret, token):
            return True
        raise HTTPException(status_code=401, detail="PIN required")

    @app.get("/api/health")
    async def health() -> JSONResponse:
        return JSONResponse({"status": "ok", "version": "0.1.0", "providers": len(PROVIDERS)})

    @app.post("/api/auth/login")
    async def login(body: LoginRequest, request: Request) -> JSONResponse:
        if not hmac.compare_digest(body.pin, settings.pin):
            raise HTTPException(status_code=401, detail="wrong PIN")
        expires = int(time.time()) + SESSION_SECONDS
        response = JSONResponse({"ok": True, "expires": expires})
        response.set_cookie(
            SESSION_COOKIE,
            _sign(settings.secret, expires),
            httponly=True,
            samesite="strict",
            secure=False,
            max_age=SESSION_SECONDS,
            path="/",
        )
        return response

    @app.post("/api/auth/logout")
    async def logout() -> JSONResponse:
        response = JSONResponse({"ok": True})
        response.delete_cookie(SESSION_COOKIE, path="/")
        return response

    @app.get("/api/auth/session")
    async def session(request: Request) -> JSONResponse:
        token = request.cookies.get(SESSION_COOKIE)
        return JSONResponse({"authenticated": bool(token and _verify(settings.secret, token))})

    @app.get("/api/sources", dependencies=[Depends(authenticated)])
    async def sources() -> JSONResponse:
        return JSONResponse(
            {
                "sources": [
                    {
                        "id": source.id,
                        "title": source.title,
                        "kind": source.kind,
                        "chunks": source.chunks,
                        "created_at": source.created_at,
                    }
                    for source in knowledge.sources()
                ],
                "tables": [
                    {
                        "name": table.name,
                        "rows": table.rows,
                        "columns": list(table.columns),
                        "numeric": list(table.numeric_columns),
                    }
                    for table in table_store.tables()
                ],
            }
        )

    @app.post("/api/sources/upload", dependencies=[Depends(authenticated)])
    async def upload(file: UploadFile = File(...)) -> JSONResponse:
        if not file.filename:
            raise HTTPException(status_code=400, detail="missing filename")
        safe = Path(file.filename).name
        destination = settings.uploads / f"{int(time.time())}-{safe}"
        with destination.open("wb") as handle:
            shutil.copyfileobj(file.file, handle)
        try:
            source = await run_in_threadpool(ingest_file, knowledge, table_store, destination, title=Path(safe).stem)
        except (ValueError, DuckError) as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return JSONResponse(
            {
                "id": source.id,
                "title": source.title,
                "kind": source.kind,
                "chunks": source.chunks,
                "table": table_store.tables()[-1].name if source.kind == "table" else None,
            }
        )

    @app.post("/api/sources/delete/{source_id}", dependencies=[Depends(authenticated)])
    async def delete_source(source_id: int) -> JSONResponse:
        return JSONResponse({"deleted": knowledge.delete_source(source_id)})

    @app.post("/api/search", dependencies=[Depends(authenticated)])
    async def search(body: SearchRequest) -> JSONResponse:
        hits = await run_in_threadpool(
            knowledge.search, body.query, limit=body.limit, source_ids=body.source_ids
        )
        return JSONResponse({"query": body.query, "hits": hits})

    @app.post("/api/ask", dependencies=[Depends(authenticated)])
    async def ask(body: AskRequest) -> JSONResponse:
        try:
            sql_result = await run_in_threadpool(table_store.route, body.question)
        except DuckError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        if sql_result is not None:
            return JSONResponse({"kind": "sql", **sql_result})
        hits = await run_in_threadpool(knowledge.search, body.question, limit=5, source_ids=body.source_ids)
        if not hits:
            return JSONResponse({"kind": "answer", "answer": "No indexed source supports an answer yet.", "citations": []})
        answer = "From the selected sources: " + " ".join(
            f"{hit['text'][:240]} {hit['citation']}" for hit in hits[:3]
        )
        return JSONResponse(
            {
                "kind": "answer",
                "answer": answer,
                "citations": [hit["citation"] for hit in hits[:3]],
                "hits": hits,
            }
        )

    @app.post("/api/studio", dependencies=[Depends(authenticated)])
    async def studio(body: StudioRequest) -> JSONResponse:
        try:
            if body.kind == "podcast":
                payload = await run_in_threadpool(podcast, knowledge, body.source_ids, persona=body.persona, depth=body.depth)
            elif body.kind == "exam":
                payload = await run_in_threadpool(exam, knowledge, body.source_ids)
            elif body.kind == "mindmap":
                payload = await run_in_threadpool(mindmap, knowledge, body.source_ids)
            elif body.kind == "slides":
                payload = await run_in_threadpool(slides, knowledge, body.source_ids)
            else:
                raise HTTPException(status_code=400, detail="unknown studio kind")
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return JSONResponse(payload)

    @app.get("/api/studio/cards.csv", dependencies=[Depends(authenticated)])
    async def cards_csv(source_ids: str | None = None) -> JSONResponse:
        ids = [int(item) for item in source_ids.split(",") if item] if source_ids else None
        payload = await run_in_threadpool(exam, knowledge, ids)
        return JSONResponse({"csv": flashcards_csv(payload["flashcards"])})

    @app.get("/api/providers", dependencies=[Depends(authenticated)])
    async def providers() -> JSONResponse:
        configured = set(secret_vault.provider_ids())
        return JSONResponse(
            {
                "providers": [
                    {**item, "configured": item["id"] in configured} for item in catalog_payload()
                ],
                "vault": secret_vault.export_meta(),
                "usage": provider_router.usage(),
            }
        )

    @app.post("/api/providers/{provider_id}/key", dependencies=[Depends(authenticated)])
    async def set_key(provider_id: str, body: KeyRequest) -> JSONResponse:
        if provider_id not in {provider.id for provider in PROVIDERS}:
            raise HTTPException(status_code=404, detail="unknown provider")
        try:
            secret_vault.set_key(provider_id, body.api_key)
        except VaultError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        return JSONResponse({"ok": True, "provider": provider_id, "redacted": Vault.redact(body.api_key)})

    @app.get("/api/providers/{provider_id}/discover", dependencies=[Depends(authenticated)])
    async def discover_provider(provider_id: str, base_url: str | None = None) -> JSONResponse:
        try:
            payload = await provider_router.discover_models(provider_id, base_url=base_url)
        except ProviderError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return JSONResponse(payload)

    @app.get("/api/stats", dependencies=[Depends(authenticated)])
    async def stats() -> JSONResponse:
        return JSONResponse({"index": knowledge.stats(), "tables": len(table_store.tables()), "usage": provider_router.usage()})

    @app.post("/api/demo/load", dependencies=[Depends(authenticated)])
    async def demo_load() -> JSONResponse:
        loaded = []
        for name in ("retail_sales.csv", "cairo_notes.pdf"):
            path = Path("examples") / name
            if path.exists() and not any(source.title == path.stem for source in knowledge.sources()):
                source = await run_in_threadpool(ingest_file, knowledge, table_store, path, title=path.stem)
                loaded.append(source.id)
        return JSONResponse({"loaded": loaded, "sources": len(knowledge.sources())})

    if (settings.ui / "index.html").exists():
        assets = settings.ui / "assets"
        if assets.exists():
            from fastapi.staticfiles import StaticFiles

            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/")
        async def index() -> FileResponse:
            return FileResponse(settings.ui / "index.html")

        @app.get("/{path:path}")
        async def spa(path: str) -> Any:
            if path.startswith("api/"):
                raise HTTPException(status_code=404, detail="not found")
            return FileResponse(settings.ui / "index.html")

    app.state.omninote = {
        "index": knowledge,
        "tables": table_store,
        "vault": secret_vault,
        "router": provider_router,
    }
    return app
