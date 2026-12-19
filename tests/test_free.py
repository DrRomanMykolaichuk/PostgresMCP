"""Regressions for the unsequenced client. No model service needed here."""

import asyncio
import json

import httpx
import pytest

from pgmcp.chat import CAPABILITIES, Chat


class Server:
    def __init__(self, names=CAPABILITIES):
        self.tools = dict.fromkeys(names)
        self.calls = []

    async def call(self, tool, args):
        self.calls.append((tool, args))
        if tool == "query":
            return {"rows": [[2]], "columns": ["total"], "truncated": False}
        if tool == "transaction":
            raise ValueError("Operator denied")
        return {}


def conversation(replies, *, names=CAPABILITIES):
    server = Server(names)
    queue = iter(replies)
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": json.dumps(next(queue))}})

    async def run(*prompts):
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            chat = Chat(server, http, "model", "sandbox")
            for prompt in prompts:
                await chat.turn(prompt)
            return chat

    return server, requests, run


def test_ollama_chooses_tool_not_step_number_or_keywords():
    # Same input, different Ollama decisions. No hidden discovery or scenario calls.
    text = "Can I see this database?"
    server, requests, run = conversation([{"tool": "diagnostics"}, {"tool": "list_databases"}])
    asyncio.run(run(text, text))
    assert server.calls == [("diagnostics", {"database": "sandbox"}), ("list_databases", {})]
    assert requests[0] == requests[1]
    assert set(requests[0]["format"]["properties"]["tool"]["enum"]) == set(server.tools) | {"clarify"}
    assert requests[0]["messages"][-1]["content"] == text


@pytest.mark.parametrize("reply", ["create_table", "transaction", "clarify", "drop_database"])
def test_unavailable_or_ambiguous_tool_does_nothing(reply):
    server, requests, run = conversation([{"tool": reply}], names=["query", "inspect_schema"])
    with pytest.raises(ValueError):
        asyncio.run(run("Change this"))
    assert not server.calls
    assert set(requests[0]["format"]["properties"]["tool"]["enum"]) == {
        "query",
        "inspect_schema",
        "clarify",
    }


def test_cannot_redirect_to_another_database():
    server, _, run = conversation([{"tool": "create_database"}, {"database": "other_db"}])
    with pytest.raises(ValueError):
        asyncio.run(run("Create another database"))
    assert not server.calls


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM t",
        "UPDATE t SET k=5",
        "TRUNCATE t",
        "DROP TABLE t",
        "UPDATE t SET k = 2 WHERE id=3; UPDATE t SET k=4",
        "SELECT 1",
    ],
)
def test_unexpected_or_unbounded_changes_fail_before_call(sql):
    server, _, run = conversation(
        [{"tool": "transaction"}, {"action": "update", "persistence": "commit"}, {"statement": sql}]
    )
    with pytest.raises(ValueError):
        asyncio.run(run("Set one key"))
    assert not server.calls


def test_denied_change_is_never_retried():
    server, _, run = conversation(
        [
            {"tool": "transaction"},
            {"action": "update", "persistence": "rollback"},
            {"statement": "UPDATE t SET k=2 WHERE id=3 RETURNING *"},
        ]
    )
    with pytest.raises(ValueError, match="denied"):
        asyncio.run(run("Test a change and undo"))
    assert len(server.calls) == 1 and server.calls[0][1]["commit"] is False


def test_query_results_go_to_model_but_cannot_invoke_another_tool():
    server, requests, run = conversation(
        [{"tool": "query"}, {"statement": "SELECT count(*) FROM t"}, {"answer": "There are 2 rows."}]
    )
    chat = asyncio.run(run("How many entries in t?"))
    assert len(server.calls) == 1 and server.calls[0][0] == "query"
    assert "total" in requests[-1]["messages"][0]["content"]
    assert chat.last_answer == "There are 2 rows."


def test_explanation_failure_does_not_replay_read():
    server, _, run = conversation(
        [{"tool": "query"}, {"statement": "SELECT count(*) FROM t"}, {"tool": "transaction"}]
    )
    chat = asyncio.run(run("How many entries in t?"))
    assert len(server.calls) == 1 and chat.last_answer is None
