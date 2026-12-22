import httpx
import pytest

from agents_mentor.config import Settings
from agents_mentor.domain.models import Message
from agents_mentor.llm.clients import LLMError, OllamaClient, OpenAICompatClient


def _client(handler, retries=2):
    s = Settings(llm_max_retries=retries, _env_file=None)
    return OllamaClient(s, http=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def test_ollama_parses_response_and_tokens():
    def h(req):
        return httpx.Response(200, json={"message": {"content": " hola "}, "prompt_eval_count": 12, "eval_count": 3})

    res = await _client(h).chat([Message(role="user", content="hi")])
    assert (res.text, res.prompt_tokens, res.completion_tokens) == ("hola", 12, 3)


async def test_retries_on_429_then_succeeds(monkeypatch):
    delays = []

    async def fake_sleep(d):
        delays.append(d)

    monkeypatch.setattr("agents_mentor.llm.clients.asyncio.sleep", fake_sleep)
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "4"})
        return httpx.Response(429) if calls["n"] < 3 else httpx.Response(200, json={"message": {"content": "ok"}})

    res = await _client(h).chat([Message(role="user", content="hi")])
    assert res.text == "ok" and calls["n"] == 3
    assert delays[0] >= 4.0


async def test_gives_up_after_retries_and_does_not_retry_4xx(monkeypatch):
    async def nosleep(_):
        return None

    monkeypatch.setattr("agents_mentor.llm.clients.asyncio.sleep", nosleep)
    calls = {"n": 0}

    def h500(req):
        calls["n"] += 1
        return httpx.Response(500)

    with pytest.raises(LLMError):
        await _client(h500, retries=2).chat([Message(role="user", content="hi")])
    assert calls["n"] == 3

    calls["n"] = 0

    def h400(req):
        calls["n"] += 1
        return httpx.Response(400)

    with pytest.raises(LLMError):
        await _client(h400).chat([Message(role="user", content="hi")])
    assert calls["n"] == 1


async def test_openai_compat_sends_bearer_and_parses_usage():
    captured = {}

    def h(req):
        captured["auth"] = req.headers.get("Authorization")
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": " respuesta cloud "}}],
                "usage": {"prompt_tokens": 42, "completion_tokens": 11},
            },
        )

    s = Settings(
        llm_provider="openai_compat",
        llm_model="llama-3.1-8b-instant",
        openai_compat_api_key="test-key-123",
        _env_file=None,
    )
    client = OpenAICompatClient(s, http=httpx.AsyncClient(transport=httpx.MockTransport(h)))
    res = await client.chat([Message(role="user", content="hola")])
    assert captured["auth"] == "Bearer test-key-123"
    assert (res.text, res.prompt_tokens, res.completion_tokens) == ("respuesta cloud", 42, 11)


async def test_openai_compat_requires_api_key():
    s = Settings(llm_provider="openai_compat", openai_compat_api_key="", _env_file=None)
    client = OpenAICompatClient(s)
    with pytest.raises(LLMError, match="OPENAI_COMPAT_API_KEY"):
        await client.chat([Message(role="user", content="hola")])
