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
            return {"rows": [["n", 2]], "columns": ["name", "total"], "truncated": False}
        if tool == "transaction":
            raise ValueError("Operator denied")
        return {}


def conversation(replies, *, names=CAPABILITIES):
    server = Server(names)
    queue = iter(replies)
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": json.dumps(next(queue, {}))}})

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
    assert "total" in requests[-1]["messages"][-1]["content"]
    assert chat.last_answer == "There are 2 rows."


def test_explanation_failure_does_not_replay_read():
    server, _, run = conversation(
        [{"tool": "query"}, {"statement": "SELECT count(*) FROM t"}, {"tool": "transaction"}]
    )
    chat = asyncio.run(run("How many entries in t?"))
    assert len(server.calls) == 1 and chat.last_answer is None


@pytest.mark.parametrize("filename", ["made_up.csv", "cohorts.sql", "other.json"])
def test_no_implicit_import(filename):
    server, _, run = conversation([{"tool": "import_data"}, {"table": "cohorts", "filename": filename}])
    with pytest.raises(ValueError, match="explicitly"):
        asyncio.run(run("Load scores.csv into cohorts"))
    assert not server.calls


def test_rollback_request_cannot_silently_commit():
    server, _, run = conversation(
        [
            {"tool": "transaction"},
            {"action": "update", "persistence": "commit"},
            {"statement": "UPDATE t SET k=3 WHERE id=1"},
        ]
    )
    with pytest.raises(ValueError, match="Conflicting persistence"):
        asyncio.run(run("Preview only. Set k to 3 on row 1."))
    assert not server.calls


def test_bare_update_has_checkable_result():
    server, _, run = conversation(
        [
            {"tool": "transaction"},
            {"action": "update", "persistence": "rollback"},
            {"statement": "UPDATE t SET k=3 WHERE id=1;"},
        ]
    )
    with pytest.raises(ValueError, match="denied"):
        asyncio.run(run("Preview changing k in t at id 1"))
    assert server.calls[0][1]["statements"] == ["UPDATE t SET k=3 WHERE id=1 RETURNING *"]


def test_confirmed_metadata_only_and_new_target_is_no_longer_offered():
    chat = Chat(Server(), None, "demo", "sandbox")
    chat.observe("list_databases", {}, {"databases": [{"name": "sandbox", "exists": False}]})
    assert "create_database" in chat.tools
    chat.observe("create_database", {}, {"created": "sandbox"})
    assert "create_database" not in chat.tools
    statement = {"statements": ["CREATE TABLE measurements (item int, score numeric)"]}
    chat.observe("transaction", statement, {"committed": False})
    assert not chat.schema
    chat.observe("transaction", statement, {"committed": True})
    assert chat.schema == {"measurements": ["item", "score"]}
    chat.observe(
        "transaction",
        {
            "statements": [
                "CREATE VIEW stats AS SELECT item, avg(score) AS score_mean FROM measurements GROUP BY item"
            ]
        },
        {"committed": True},
    )
    assert chat.schema["stats"] == ["item", "score_mean"]


def test_invalid_batch_stops_before_a_write():
    values = ",".join(f"({n})" for n in range(11))
    server, _, run = conversation(
        [
            {"tool": "transaction"},
            {"action": "insert", "persistence": "commit"},
            {"statement": "INSERT INTO t(id) VALUES " + values},
        ]
    )
    with pytest.raises(ValueError, match="series"):
        asyncio.run(run("Generate 11 consecutive numbers"))
    assert not server.calls


def test_only_model_can_correct_a_mismatched_tool_before_execution():
    sql = "CREATE VIEW report AS SELECT 1 AS n"
    server, requests, run = conversation(
        [
            {"tool": "query"},
            {"statement": sql},
            {"tool": "transaction"},
            {"action": "create_view", "persistence": "commit"},
        ]
    )
    with pytest.raises(ValueError, match="denied"):
        asyncio.run(run("Save a view named report with one column n"))
    assert server.calls == [
        ("transaction", {"database": "sandbox", "statements": [sql], "commit": True})
    ]
    assert "query" not in requests[2]["format"]["properties"]["tool"]["enum"]
    assert requests[2]["messages"][-1]["content"].endswith(sql)


def test_insufficient_evidence_stops_reselection_before_any_call():
    server, _, run = conversation(
        [
            {"tool": "query"},
            {"statement": "CREATE VIEW report AS SELECT 1 AS n"},
            {"tool": "clarify"},
        ]
    )
    with pytest.raises(ValueError):
        asyncio.run(run("What is this?"))
    assert not server.calls


def test_free_keyboard_session_accepts_user_input(monkeypatch, capsys):
    from types import SimpleNamespace

    import agent

    server = Server(["query", "list_databases"])
    inputs = iter(["/tools", "Can I see my databases?", "/reset", "/quit"])
    captured = []

    def ollama(request):
        captured.append(json.loads(request.content)["messages"][-1]["content"])
        return httpx.Response(200, json={"message": {"content": json.dumps({"tool": "list_databases"})}})

    transport = httpx.MockTransport(ollama)
    http_client = httpx.AsyncClient
    monkeypatch.setattr(
        agent.httpx, "AsyncClient", lambda **kwargs: http_client(transport=transport, **kwargs)
    )
    monkeypatch.setattr("builtins.input", lambda p: next(inputs))
    args = SimpleNamespace(provider="ollama", model="fake", database="sample", focus=None, ask=None)
    asyncio.run(agent.free_chat(server, args))
    assert captured == ["Can I see my databases?"]
    assert server.calls == [("list_databases", {})]
    assert "Local metadata cleared" in capsys.readouterr().out


@pytest.mark.parametrize("start,end", [(8, 10), (12, 10), (1, 1001)])
def test_series_uses_discovered_columns_and_requested_range(start, end):
    # A different table name, shape and range from the workshop.
    server = Server()
    responses = iter(
        [
            {"tool": "transaction"},
            {"action": "insert", "persistence": "commit"},
            {"source": "consecutive_ids"},
            {"first_id": start, "last_id": end, "tag": "winter", "value_offset": 7},
        ]
    )

    def respond(request):
        return httpx.Response(200, json={"message": {"content": json.dumps(next(responses))}})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            chat = Chat(server, http, "local", "sample")
            chat.observe(
                "inspect_schema",
                {},
                {
                    "columns": {
                        "rows": [
                            ["measurements", "BASE TABLE", "seq", "integer", "NO"],
                            ["measurements", "BASE TABLE", "tag", "text", "NO"],
                            ["measurements", "BASE TABLE", "value", "integer", "NO"],
                        ]
                    }
                },
            )
            await chat.turn(f"Generate measurements for winter from {start} to {end} with offset 7")

    if start > end or end - start + 1 > 1000:
        with pytest.raises(ValueError, match="Range"):
            asyncio.run(run())
        assert not server.calls
    else:
        with pytest.raises(ValueError, match="denied"):
            asyncio.run(run())
        sql = server.calls[0][1]["statements"][0]
        assert 'INSERT INTO "measurements" ("seq", "tag", "value")' in sql
        assert "SELECT i, 'winter', i + 7 FROM generate_series(8, 10)" in sql


def test_unobserved_numeric_claim_not_shown(capsys):
    server, _, run = conversation(
        [
            {"tool": "query"},
            {"statement": "SELECT name,total FROM t"},
            {"answer": "There are 192 records"},
        ]
    )
    chat = asyncio.run(run("Read the total from t."))
    assert chat.last_answer is None
    out = capsys.readouterr().out
    assert "UNVERIFIED COMMENT" in out and "192" not in out
    assert len(server.calls) == 1


def test_single_value_uses_no_paraphrase(capsys):
    chat = Chat(Server(), None, "local", "sandbox")
    asyncio.run(chat.summarize("What is the gap?", {"columns": ["gap"], "rows": [["14.200000"]]}))
    assert 'POSTGRES VALUE "14.2"' in capsys.readouterr().out


@pytest.mark.parametrize("offset, reason", [(41, "Unmentioned"), (11, "Offset mismatch")])
def test_block_invented_or_misbound_offsets_before_mcp(offset, reason):
    server = Server()

    async def run():
        chat = Chat(server, None, "local", "sample")
        chat.schema = {"data": ["number integer", "score integer"]}

        async def proposal(*args):
            return {"first_id": 11, "last_id": 30, "score_offset": offset}

        chat.generate = proposal
        await chat.range_insert("In data use numbers 11 through 30. The score offset is 20.", "data")

    with pytest.raises(ValueError, match=reason):
        asyncio.run(run())
    assert not server.calls


def test_invalid_prose_degrades_to_readable_database_rows(capsys):
    server, _, run = conversation(
        [{"tool": "query"}, {"statement": "SELECT name,total FROM t"}, {"answer": "[{"}]
    )
    chat = asyncio.run(run("What does the report say?"))
    out = capsys.readouterr().out
    assert "total = 2" in out and "UNVERIFIED COMMENT" in out
    assert "OLLAMA ANSWER" not in out and chat.last_answer is None
    assert len(server.calls) == 1


def test_incomplete_sentence_retries_prose_without_model_tools_or_mcp():
    server = Server()
    messages = iter(
        [
            '{"tool":"query"}',
            '{"statement":"SELECT name,total FROM t"}',
            '{"answer":"The total is"}',
            "The total is 2.",
        ]
    )
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": next(messages)}})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            chat = Chat(server, http, "local", "sandbox")
            await chat.turn("What is the total?")
            return chat.last_answer

    assert asyncio.run(run()) == "The total is 2."
    assert len(server.calls) == 1 and len(requests) == 4
    assert "tools" not in requests[-1] and "format" not in requests[-1]
    assert "total = 2" in requests[-1]["messages"][-1]["content"]


def test_explicit_save_reconsiders_model_persistence_before_one_mcp_call():
    statement = "CREATE TABLE measurements (id integer PRIMARY KEY)"
    prompt = "Create a table named measurements with id as an integer primary key. Save it."
    server, requests, run = conversation(
        [
            {"tool": "transaction"},
            {"action": "create_table", "persistence": "rollback"},
            {"persistence": "commit"},
            {"statement": statement},
        ]
    )

    async def approved(tool, args):
        # The server receives one proposal only after the model revises it.
        assert len(requests) == 4
        server.calls.append((tool, args))
        return {"committed": True}

    server.call = approved
    chat = asyncio.run(run(prompt))
    assert server.calls == [
        ("transaction", {"database": "sandbox", "statements": [statement], "commit": True})
    ]
    assert set(requests[2]["format"]["properties"]["persistence"]["enum"]) == {
        "commit",
        "rollback",
    }
    assert requests[2]["messages"][-1]["content"] == prompt
    assert "tools" not in requests[2]
    assert chat.schema == {"measurements": ["id"]}


def test_repeated_rollback_for_requested_save_stops_before_sql_or_mcp():
    server, requests, run = conversation(
        [
            {"tool": "transaction"},
            {"action": "create_table", "persistence": "rollback"},
            {"persistence": "rollback"},
        ]
    )
    with pytest.raises(ValueError, match="did not propose the requested save"):
        asyncio.run(run("Create measurements with an integer id. Save it."))
    assert len(requests) == 3
    assert not server.calls


@pytest.mark.parametrize(
    "negation",
    [
        "Do not save.",
        "Don't save.",
        "Don’t commit.",
        "Never persist.",
        "Without saving.",
        "Do not persist.",
        "Не збережи.",
        "Без збереження.",
    ],
)
@pytest.mark.parametrize("persistence", ["rollback", "commit"])
def test_no_save_intent_cannot_trigger_commit_or_persistence_retry(negation, persistence):
    statement = "CREATE TABLE measurements (id integer PRIMARY KEY)"
    server, requests, run = conversation(
        [
            {"tool": "transaction"},
            {"action": "create_table", "persistence": persistence},
            {"statement": statement},
        ]
    )

    async def rolled_back(tool, args):
        server.calls.append((tool, args))
        return {"committed": False}

    server.call = rolled_back
    prompt = "Create measurements with an integer primary key id. " + negation
    if persistence == "commit":
        with pytest.raises(ValueError, match="Conflicting persistence"):
            asyncio.run(run(prompt))
        assert len(requests) == 3
        assert not server.calls
        return
    chat = asyncio.run(run(prompt))
    assert len(requests) == 3
    assert server.calls == [
        ("transaction", {"database": "sandbox", "statements": [statement], "commit": False})
    ]
    assert not chat.schema
