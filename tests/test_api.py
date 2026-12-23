import pytest
from fastapi.testclient import TestClient

from agents_mentor.api.main import build_service, create_app
from agents_mentor.config import Settings
from agents_mentor.llm.clients import LLMError
from agents_mentor.services.chat import FALLBACK_SYSTEM_PROMPT


@pytest.fixture
def settings(tmp_path):
    return Settings(chroma_dir=tmp_path / "c", min_relevance=0.2, _env_file=None)


@pytest.fixture
def service(settings, fake_llm, embedder, chroma_client):
    col = chroma_client.get_or_create_collection("agent_docs", metadata={"hnsw:space": "cosine"})
    docs = [
        ("MCP Model Context Protocol conecta host cliente servidor herramientas y recursos", "MCP_ArchitectureAndSecurity", 2),
        ("Context engineering evita la degradacion de contexto mediante compactacion y notas", "Anthropic_ContextEngineering", 4),
    ]
    col.add(
        ids=[str(i) for i in range(len(docs))],
        documents=[d[0] for d in docs],
        embeddings=embedder.embed([d[0] for d in docs]),
        metadatas=[{"source": d[1], "page": d[2]} for d in docs],
    )
    return build_service(settings, llm=fake_llm, embedder=embedder, client=chroma_client)


def test_chat_returns_answer_with_sources_and_uses_context(service, fake_llm, settings):
    with TestClient(create_app(settings, service)) as c:
        r = c.post("/chat", json={"session_id": "s1", "message": "¿Qué es MCP Model Context Protocol herramientas?"})
    assert r.status_code == 200
    body = r.json()
    assert body["answer"] == "Respuesta simulada"
    assert body["sources"][0]["document"] == "MCP_ArchitectureAndSecurity"
    assert "CONTEXTO" in fake_llm.calls[0][-1].content


def test_memory_is_sent_on_second_turn(service, fake_llm, settings):
    with TestClient(create_app(settings, service)) as c:
        c.post("/chat", json={"session_id": "s2", "message": "context engineering compactacion degradacion"})
        c.post("/chat", json={"session_id": "s2", "message": "context engineering notas"})
    second = fake_llm.calls[1]
    assert any(m.role == "assistant" and m.content == "Respuesta simulada" for m in second)


def test_no_hits_uses_strict_conversational_fallback_prompt(service, fake_llm, settings):
    with TestClient(create_app(settings, service)) as c:
        r_hi = c.post("/chat", json={"session_id": "s-fb", "message": "hola como estas?"})
        r_off = c.post("/chat", json={"session_id": "s-fb", "message": "cuantos goles hizo messi?"})
    assert r_hi.status_code == 200 and r_hi.json()["sources"] == []
    assert r_off.status_code == 200 and r_off.json()["sources"] == []
    assert fake_llm.calls[0][0].content == FALLBACK_SYSTEM_PROMPT
    assert fake_llm.calls[1][0].content == FALLBACK_SYSTEM_PROMPT
    assert "CONTEXTO:" not in fake_llm.calls[1][-1].content


def test_validation_rejects_bad_input(service, settings):
    with TestClient(create_app(settings, service)) as c:
        assert c.post("/chat", json={"session_id": "../x", "message": "hola"}).status_code == 422
        assert c.post("/chat", json={"session_id": "ok", "message": ""}).status_code == 422
        assert c.post("/chat", json={"session_id": "ok", "message": "a" * 2001}).status_code == 422


def test_llm_failure_returns_502_without_leaking(service, settings):
    async def boom(*a, **k):
        raise LLMError("detalle interno secreto")

    service.llm.chat = boom
    with TestClient(create_app(settings, service)) as c:
        r = c.post("/chat", json={"session_id": "s4", "message": "MCP Model Context Protocol herramientas"})
    assert r.status_code == 502
    assert "secreto" not in r.text


def test_health_and_reset(service, settings):
    with TestClient(create_app(settings, service)) as c:
        assert c.get("/health").json()["status"] == "ok"
        assert c.delete("/sessions/abc").status_code == 204


def test_session_info_lifecycle_and_strategy_override(service, settings):
    with TestClient(create_app(settings, service)) as c:
        assert c.get("/sessions/s-info").json() == {
            "session_id": "s-info",
            "memory_strategy": "buffer",
            "turns": 0,
        }
        r = c.post(
            "/chat",
            json={
                "session_id": "s-info",
                "message": "MCP Model Context Protocol herramientas",
                "memory_strategy": "vector",
            },
        )
        assert r.status_code == 200
        assert r.json()["memory_strategy"] == "vector"
        assert c.get("/sessions/s-info").json() == {
            "session_id": "s-info",
            "memory_strategy": "vector",
            "turns": 1,
        }
        assert c.delete("/sessions/s-info").status_code == 204
        assert c.get("/sessions/s-info").json() == {
            "session_id": "s-info",
            "memory_strategy": "buffer",
            "turns": 0,
        }


async def test_followup_query_is_enriched_with_previous_user_turn(service):
    from agents_mentor.domain.models import Message

    history = [
        Message(role="user", content="¿Qué es context engineering?"),
        Message(role="assistant", content="La disciplina de curar la ventana de contexto."),
    ]
    rewritten = await service._retrieval_query("¿Y por qué ocurre eso?", history)
    assert "¿Qué es context engineering?" in rewritten
    assert "¿Y por qué ocurre eso?" in rewritten


def test_ui_serves_index_html(service, settings):
    with TestClient(create_app(settings, service)) as c:
        r = c.get("/")
        assert r.status_code == 200
        assert "AI Agents Mentor" in r.text
        assert 'property="og:title"' in r.text
        assert c.get("/favicon.svg").status_code == 200
        robots = c.get("/robots.txt")
        assert robots.status_code == 200
        assert "Disallow: /chat" in robots.text


def test_rate_limit_blocks_excessive_requests(service, tmp_path):
    rl_settings = Settings(chroma_dir=tmp_path / "rl", min_relevance=0.2, rate_limit_rpm=2, _env_file=None)
    with TestClient(create_app(rl_settings, service)) as c:
        # Spoofear el primer valor de X-Forwarded-For no puede evadir el límite por IP real
        assert c.post("/chat", json={"session_id": "rl1", "message": "MCP herramientas"}, headers={"X-Forwarded-For": "9.9.9.1, 203.0.113.5"}).status_code == 200
        assert c.post("/chat", json={"session_id": "rl1", "message": "MCP herramientas"}, headers={"X-Forwarded-For": "9.9.9.2, 203.0.113.5"}).status_code == 200
        r3 = c.post("/chat", json={"session_id": "rl1", "message": "MCP herramientas"}, headers={"X-Forwarded-For": "9.9.9.3, 203.0.113.5"})
        assert r3.status_code == 429
        # CloudFront-Viewer-Address tiene prioridad y también aplica en /sessions/{id}
        assert c.get("/sessions/rl1", headers={"CloudFront-Viewer-Address": "198.51.100.10:44321"}).status_code == 200
        assert c.get("/sessions/rl1", headers={"CloudFront-Viewer-Address": "198.51.100.10:55110"}).status_code == 200
        assert c.get("/sessions/rl1", headers={"CloudFront-Viewer-Address": "198.51.100.10:60001"}).status_code == 429


def test_global_rate_limit_blocks_across_ips(service, tmp_path):
    s = Settings(chroma_dir=tmp_path / "grl", min_relevance=0.2, rate_limit_rpm=10, global_rate_limit_rpm=2, _env_file=None)
    with TestClient(create_app(s, service)) as c:
        assert c.post("/chat", json={"session_id": "g1", "message": "MCP"}, headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 200
        assert c.post("/chat", json={"session_id": "g2", "message": "MCP"}, headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 200
        r3 = c.post("/chat", json={"session_id": "g3", "message": "MCP"}, headers={"X-Forwarded-For": "3.3.3.3"})
        assert r3.status_code == 429


def test_security_headers_and_oversized_payload(service, tmp_path):
    s = Settings(chroma_dir=tmp_path / "sec", min_relevance=0.2, max_body_bytes=128, disable_docs=True, _env_file=None)
    with TestClient(create_app(s, service)) as c:
        r = c.get("/health")
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["x-frame-options"] == "DENY"
        assert "default-src 'self'" in r.headers["content-security-policy"]
        assert c.get("/docs").status_code == 404
        r_big = c.post("/chat", json={"session_id": "big", "message": "x" * 300})
        assert r_big.status_code == 413


def test_origin_verify_blocks_direct_bypass_except_health(service, tmp_path):
    s = Settings(chroma_dir=tmp_path / "ov", min_relevance=0.2, origin_verify_secret="top-secret-token", _env_file=None)
    with TestClient(create_app(s, service)) as c:
        assert c.get("/health").status_code == 200
        assert c.get("/").status_code == 403
        assert c.post("/chat", json={"session_id": "ov1", "message": "MCP"}).status_code == 403
        assert c.get("/", headers={"X-Origin-Verify": "wrong"}).status_code == 403
        assert c.get("/", headers={"X-Origin-Verify": "top-secret-token"}).status_code == 200
        assert c.post("/chat", json={"session_id": "ov1", "message": "MCP"}, headers={"X-Origin-Verify": "top-secret-token"}).status_code == 200
