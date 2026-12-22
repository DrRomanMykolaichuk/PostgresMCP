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
