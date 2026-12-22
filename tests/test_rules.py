import asyncio
import json

import httpx
import pytest
from mcp.types import Tool

from agent import ask
from pgmcp.operations import file_path
from pgmcp.policy import classify


@pytest.mark.parametrize(
    "sql",
    [
        "",
        "SELECT 1; SELECT 2",
        "COMMIT",
        "DROP DATABASE x",
        "SET ROLE super",
        "COPY tab FROM STDIN",
        "SELECT 1 INTO new_table",
        "SELECT * FROM t FOR UPDATE",
        "WITH x AS (DELETE FROM t RETURNING *) SELECT * FROM x",
        "SELECT pg_sleep(1)",
        "SELECT * FROM pg_catalog.pg_roles",
        "DELETE FROM t",
        "CREATE TABLE demo (a integer)",
        "SELECT ; bad",
        "SELECT 1\x00",
    ],
)
def test_not_read_only(sql):
    with pytest.raises(ValueError):
        classify(sql, read_only=True)


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        ("WITH x AS (SELECT 2 AS id) SELECT id FROM x", "reader"),
        ("SELECT 'a;b' FROM tab", "reader"),
        ("UPDATE tab SET id=1", "editor"),
        ("INSERT INTO tab VALUES (2) ON CONFLICT DO NOTHING", "editor"),
        ("CREATE SCHEMA education", "developer"),
        ("ALTER TABLE tab ADD COLUMN name text", "developer"),
        ("CREATE INDEX ix ON tab(id)", "developer"),
        ("DROP VIEW v", "developer"),
    ],
)
def test_classification(statement, expected):
    assert classify(statement) == expected


@pytest.mark.parametrize(
    "name", ["../foo.csv", "/tmp/data.csv", "a.csv.exe", ".env", "a\\b.csv", "C:tmp.csv"]
)
def test_paths(name):
    with pytest.raises(ValueError):
        file_path("imports", name, (".csv",))


@pytest.mark.parametrize("provider", ["ollama", "groq"])
def test_model_protocol(provider, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-key")

    class Fake:
        tools = {"query": Tool(name="query", inputSchema={"type": "object"}, description="Read")}

        async def call(self, name, args):
            assert name == "query" and args == {"database": "practice_lab", "statement": "SELECT 42"}
            return {"rows": [[42]]}

    seen = []

    def respond(req):
        body = json.loads(req.content)
        seen.append(body)
        assert body["tools"][0]["function"]["name"] == "query"
        if provider == "groq":
            assert req.headers["Authorization"] == "Bearer synthetic-key"
            assert req.url.host == "api.groq.com"
        else:
            assert req.url.host == "127.0.0.1" and "authorization" not in req.headers
        if len(seen) == 1:
            msg = {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": "first",
                        "type": "function",
                        "function": {
                            "name": "query",
                            "arguments": json.dumps(
                                {"database": "practice_lab", "statement": "SELECT 42"}
                            ),
                        },
                    }
                ],
            }
        else:
            assert json.loads(body["messages"][-1]["content"]) == {"rows": [[42]]}
            msg = {"role": "assistant", "content": "42"}
        return httpx.Response(200, json={"choices": [{"message": msg}]})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            assert await ask(Fake(), http, provider, "test", "practice_lab", "compute") == 1

    asyncio.run(scenario())
    assert len(seen) == 2


def test_no_silent_model_target_change():
    class Fake:
        tools = {"drop_database": Tool(name="drop_database", inputSchema={"type": "object"})}

        async def call(self, name, args):
            pytest.fail("Must not call MCP for the wrong database")

    def respond(req):
        msg = {
            "role": "assistant",
            "tool_calls": [
                {
                    "id": "q",
                    "type": "function",
                    "function": {"name": "drop_database", "arguments": '{"database":"other_lab"}'},
                }
            ],
        }
        return httpx.Response(200, json={"choices": [{"message": msg}]})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            with pytest.raises(ValueError, match="change of database"):
                await ask(Fake(), http, "ollama", "test", "practice_lab", "check")

    asyncio.run(scenario())


def test_confirm_needs_interactive_operator(monkeypatch):
    import server

    monkeypatch.setattr(server.sys.stdin, "isatty", lambda: False)
    assert not server.confirm({"action": "test"})


def test_vscode_task_targets():
    from pgmcp.config import ROOT

    main = json.loads((ROOT / ".vscode/tasks.json").read_text())["tasks"]
    assert [t["label"][:2] for t in main] == [f"{i:02}" for i in range(1, 6)]
    assert main[0]["args"] == ["prepare.py", "--workshop", "--database", "${input:demoDatabase}"]
    assert main[1]["args"] == ["server.py", "--mode", "administrator"]
    assert main[2]["args"] == ["workshop.py", "chat"]
    assert main[3]["args"] == ["workshop.py", "verify"]
    assert main[4]["args"] == ["manage.py", "stop"]
    tasks = json.loads((ROOT / "PostgresMCP-Advanced.code-workspace").read_text())["tasks"]["tasks"]
    assert [t["label"][:2] for t in tasks] == [f"{i:02}" for i in range(1, 21)]
    for i in (16, 18):
        assert tasks[i]["args"][:2] == ["agent.py", "--free"]
        assert "--focus" not in tasks[i]["args"]
    assert tasks[17]["args"] == ["-u", "-m", "tests.free_live"]
    assert tasks[18]["args"][-1] == tasks[19]["args"][-1] == "${input:labName}"
    for task in main + tasks:
        if task["command"] == "ollama":
            assert task["args"] == ["pull", "llama3.2:3b"]
            continue
        if "-m" in task["args"]:
            assert (
                ROOT / (task["args"][task["args"].index("-m") + 1].replace(".", "/") + ".py")
            ).is_file()
        else:
            assert (ROOT / task["args"][0]).is_file()
        assert task["type"] == "process"
        assert "windows" in task
