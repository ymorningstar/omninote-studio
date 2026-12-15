from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import numpy as np
import pytest

from omninote.duck import TableStore
from omninote.indexer import Chunk, KnowledgeIndex
from omninote.providers import PROVIDERS, Router
from omninote.studio import exam, flashcards_csv, podcast
from omninote.vault import Vault, VaultError


class FixedEmbedder:
    name = "fixed"
    dimension = 8
    def embed(self, texts):
        rows=[]
        for text in texts:
            v=np.zeros(8,dtype=np.float32)
            for i,word in enumerate(["revenue","region","bakery","tram","ticket","cairo","boardings","orders"]):
                if word in text.lower(): v[i]+=1
            if not v.any(): v[-1]=0.1
            rows.append(v/np.linalg.norm(v))
        return np.vstack(rows)


def test_catalog_has_63_plus_and_vault_encrypts(tmp_path: Path) -> None:
    assert len(PROVIDERS) >= 63
    vault = Vault(tmp_path/"vault.db", "correct-horse-battery")
    vault.set_key("openai", "sk-super-secret-value")
    assert vault.get_key("openai") == "sk-super-secret-value"
    raw = (tmp_path/"vault.db").read_bytes()
    assert b"sk-super-secret-value" not in raw
    assert "..." in Vault.redact("abcdefgh")
    vault.close()
    with pytest.raises(VaultError):
        Vault(tmp_path/"vault.db", "wrong-passphrase")


def test_router_falls_back_and_opens_breaker(tmp_path: Path) -> None:
    vault = Vault(tmp_path/"vault.db", "correct-horse-battery")
    for pid in ("anthropic","openai"):
        vault.set_key(pid, "key-value-123")
    calls=[]
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if "anthropic" in str(request.url) or "api.anthropic.com" in str(request.url):
            return httpx.Response(503, text="down")
        return httpx.Response(200, json={"choices":[{"message":{"content":"ok"}}],"usage":{"prompt_tokens":10,"completion_tokens":2}})
    router = Router(vault, tmp_path/"usage.db", clock=lambda: 1000.0, sleep=lambda _: asyncio.sleep(0))
    result = asyncio.run(router.complete("synthesis", [{"role":"user","content":"hi"}], transport=httpx.MockTransport(handler)))
    assert result["content"] == "ok"
    assert result["attempts"] == 2
    assert calls
    assert router.breaker("anthropic").failures >= 1
    assert router.usage()["successful"] == 1


def test_index_and_sql_routing(tmp_path: Path) -> None:
    index = KnowledgeIndex(tmp_path/"i.db", FixedEmbedder())
    index.add_source("notes","pdf",[Chunk("The bakery sells flatbreads. The tram ticket costs six pounds.", page=4)])
    hits=index.search("bakery ticket")
    assert hits and hits[0]["citation"] == "[notes · p.4]"
    assert "bakery" in hits[0]["text"].lower()
    store = TableStore(tmp_path/"d.duckdb")
    info=store.load("examples/retail_sales.csv")
    assert info.rows == 9
    result=store.route("total revenue by region")
    assert result and "SUM" in result["sql"]
    assert result["rows"][0][0] == "Cairo"
    assert store.route("How many boardings at the bakery?") is None
    store.close()


def test_studio_artifacts_cite_sources(tmp_path: Path) -> None:
    index=KnowledgeIndex(tmp_path/"i.db", FixedEmbedder())
    index.add_source("notes","pdf",[Chunk("The tram costs 6 pounds. The bakery sells 120 flatbreads.", page=2)])
    pod=podcast(index, None)
    assert pod["lines"] and "[notes · p.2]" in pod["markdown"]
    exam_payload=exam(index,None)
    assert exam_payload["questions"]
    assert "front" in exam_payload["flashcards"][0]
    assert "front" in flashcards_csv(exam_payload["flashcards"])


def test_api_auth_and_workflow(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(Path.cwd())
    from fastapi.testclient import TestClient
    from omninote.app import Settings, create_app
    from omninote.providers import Router
    settings=Settings(); settings.pin="2468"; settings.secret="test-secret"; settings.vault_passphrase="test-vault-pass"
    settings.database=str(tmp_path/"api.db"); settings.duckdb=str(tmp_path/"api.duckdb"); settings.uploads=tmp_path/"uploads"
    settings.ui=Path("ui/dist")
    from omninote.vault import Vault
    app=create_app(settings=settings, index=KnowledgeIndex(settings.database, FixedEmbedder()), vault=Vault(tmp_path/"api-vault.db", "test-vault-pass"))
    with TestClient(app) as client:
        assert client.get("/api/sources").status_code == 401
        assert client.post("/api/auth/login",json={"pin":"0000"}).status_code == 401
        assert client.post("/api/auth/login",json={"pin":"2468"}).status_code == 200
        assert client.get("/api/sources").status_code == 200
        assert client.post("/api/demo/load",json={}).status_code == 200
        answer=client.post("/api/ask",json={"question":"total revenue by region"}).json()
        assert answer["kind"] == "sql"
        semantic=client.post("/api/ask",json={"question":"How many boardings at the bakery?"}).json()
        assert semantic["kind"] == "answer"
        assert client.post("/api/studio",json={"kind":"mindmap"}).json()["kind"] == "mindmap"
        assert client.get("/api/providers").json()["vault"]["cipher"] == "AES-256-GCM"

def test_live_model_discovery_and_fallback(tmp_path: Path) -> None:
    vault=Vault(tmp_path/"disc.db","correct-horse-battery"); vault.set_key("openai","key-value-123")
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200,json={"data":[{"id":"gpt-live-a"},{"id":"gpt-live-b"}]})
        return httpx.Response(404)
    router=Router(vault,tmp_path/"usage.db",clock=lambda: 1000.0,sleep=lambda _: asyncio.sleep(0))
    result=asyncio.run(router.discover_models("openai",transport=httpx.MockTransport(handler)))
    assert result["source"]=="live"
    assert "gpt-live-a" in result["models"]

    def failing(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)
    fallback=asyncio.run(router.discover_models("openai",transport=httpx.MockTransport(failing)))
    assert fallback["source"]=="curated"
    assert fallback["manual_entry"] is True
