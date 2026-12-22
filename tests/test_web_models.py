import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from day5 import discover, resolve
from pgmcp.chat import Chat


def test_model_routing(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-only")
    monkeypatch.setenv("GROQ_MODEL", "cloud-test")
    monkeypatch.setenv("OLLAMA_MODEL", "second")

    def respond(request):
        if request.method == "GET":
            return httpx.Response(200, json={"models": [{"name": "first"}, {"name": "second"}]})
        payload = json.loads(request.content)
        message = {"content": json.dumps({"tool": "list_databases"})}
        if request.url.host == "api.groq.com":
            assert request.headers["authorization"] == "Bearer test-only"
            assert payload["model"] == "cloud-test"
            assert payload["response_format"] == {"type": "json_object"}
            return httpx.Response(200, json={"choices": [{"message": message}]})
        assert "authorization" not in request.headers
        assert payload["model"] == "second"
        return httpx.Response(200, json={"message": message})

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            models, preferred = await discover(http)
            assert preferred == "Ollama · second"
            assert models == ["Ollama · first", preferred, "Groq · cloud-test"]
            with pytest.raises(ValueError):
                resolve("Groq · unconfigured", models)
            for selection in models[1:]:
                model, groq = resolve(selection, models)
                chat = Chat(SimpleNamespace(tools=["list_databases"]), http, model, "lab", groq=groq)
                assert await chat.choose("List databases") == "list_databases"

    asyncio.run(check())


def test_no_implicit_cloud(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-only")
    monkeypatch.setenv("GROQ_MODEL", "cloud-test")

    async def check():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: httpx.Response(503))
        ) as http:
            assert await discover(http) == (["Groq · cloud-test"], "")
            monkeypatch.delenv("GROQ_API_KEY")
            assert await discover(http) == ([], "")

    asyncio.run(check())


def test_models_while_database_busy(monkeypatch):
    import day5

    monkeypatch.setitem(day5.state, "busy", True)
    monkeypatch.setenv("GROQ_API_KEY", "private-test-key")
    monkeypatch.setenv("GROQ_MODEL", "configured-model")

    async def offline(self, url, **kwargs):
        raise httpx.ConnectError("offline")

    async def check():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=day5.app), base_url=day5.URL
        ) as client:
            headers = {"origin": day5.URL, "x-lab": day5.KEY}
            result = await client.post("/", headers=headers, json={"action": "models"})
            assert result.status_code == 200
            assert result.json()["models"] == ["Groq · configured-model"]
            assert "Start Ollama" in result.json()["ollama"]
            assert "private-test-key" not in result.text
            assert day5.state["busy"]

    monkeypatch.setattr(httpx.AsyncClient, "get", offline)
    asyncio.run(check())


@pytest.mark.parametrize("provider", ["Groq", "Ollama"])
def test_text_only_chat(monkeypatch, provider):
    from day5 import free_reply

    monkeypatch.setenv("GROQ_API_KEY", "test-only")
    monkeypatch.setenv("GROQ_MODEL", "sample")
    history = [
        {"role": "user", "content": "Привіт!"},
        {"role": "assistant", "content": "Вітаю!"},
        {"role": "user", "content": "Що таке MCP?"},
    ]

    def respond(request):
        if request.method == "GET":
            return httpx.Response(200, json={"models": [{"name": "sample"}]})
        payload = json.loads(request.content)
        assert not {"tools", "format", "response_format"} & payload.keys()
        assert payload["messages"][1:] == history
        assert (request.url.host == "api.groq.com") == (provider == "Groq")
        msg = {"content": "Текстова відповідь."}
        return httpx.Response(
            200, json={"choices": [{"message": msg}]} if provider == "Groq" else {"message": msg}
        )

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            reply = await free_reply(http, provider + " · sample", history)
            assert reply == {"answer": "Текстова відповідь.", "truncated": False}
            with pytest.raises(ValueError):
                await free_reply(http, provider + " · sample", [{"role": "system", "content": "test"}])

    asyncio.run(check())
