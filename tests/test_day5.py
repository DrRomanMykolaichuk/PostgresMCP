"""No real LLM needed for these local policy and failure checks."""

import asyncio
from decimal import Decimal

import pytest

from examples.research_lab.live import check_gap, run_lesson, to_call, validate_sql, verify
from examples.research_lab.prompts import lesson

DB = "research_lab"
STEPS = {s.key: s for s in lesson(DB)}


@pytest.mark.parametrize(
    ("key", "bad"),
    [
        ("cohorts", {"statement": "CREATE DATABASE research_lab"}),
        (
            "results",
            {
                "statement": "CREATE TABLE results(id int primary key,group_id text,pre_test int,post_test int)"
            },
        ),
        ("cohorts", {"statement": "CREATE TABLE other(group_id text primary key)"}),
        ("role", {"action": "grant_reader", "role": "client_research_lab_reviewer"}),
        ("grant", {"action": "grant_editor", "role": "client_research_lab_reviewer"}),
        ("grant", {"action": "grant_reader", "role": "client_unrelated"}),
        ("load", {"filename": "scores.csv", "table": "other"}),
        ("load", {"filename": "other.csv", "table": "results"}),
        ("discover", {"tool": "create_database"}),
        ("preview", {"statement": "UPDATE results SET post_test=68 RETURNING id,post_test"}),
        ("save", {"statement": "UPDATE results SET post_test=68 WHERE id=11 RETURNING id, post_test"}),
        (
            "save",
            {"statement": "UPDATE results SET post_test=68 WHERE id=10 OR true RETURNING id,post_test"},
        ),
        ("restore", {"statement": "UPDATE results SET post_test=68 WHERE id=10 RETURNING id,post_test"}),
        ("restore", {"statement": "DELETE FROM results WHERE id=10"}),
        ("all", {"statement": "SELECT 1"}),
        ("groups", {"statement": "INSERT INTO cohorts VALUES ('X'); TRUNCATE results"}),
    ],
)
def test_unexpected_proposal_stops_before_call(key, bad):
    with pytest.raises(ValueError):
        to_call(STEPS[key], DB, bad)


def test_only_session_controls_target_and_commit():
    sql = "UPDATE results SET post_test=68 WHERE id=10 RETURNING id,post_test"
    for key in ("preview", "save"):
        tool, args = to_call(STEPS[key], DB, {"statement": sql})
        assert tool == "transaction"
        assert args == {
            "database": DB,
            "commit": key == "save",
            "statements": [sql, "SELECT id, post_test FROM results WHERE id = 10"],
        }


def test_verification_rejects_wrong_sign_or_count():
    with pytest.raises(ValueError):
        check_gap({"rows": [["-14.2"]]}, "14.2")
    with pytest.raises(ValueError):
        verify(STEPS["load"], DB, {"inserted": 9})
    verify(STEPS["compare"], DB, {"rows": [["A", 5, Decimal("22.00")], ["B", 5, 7.8]]})


def test_fresh_target_required_before_model():
    class Client:
        async def call(self, tool, args):
            assert tool == "list_databases"
            return {"mode": "administrator", "databases": [{"name": DB, "exists": True}]}

    with pytest.raises(ValueError, match="fresh"):
        asyncio.run(run_lesson(Client(), None, "unused", DB, pause=False))


def test_bad_original_aggregate_is_rejected():
    with pytest.raises(ValueError, match="AVG"):
        to_call(
            STEPS["compare"],
            DB,
            {
                "statement": "SELECT group_id,COUNT(id),(post_test-pre_test)/COUNT(id) FROM results GROUP BY group_id"
            },
        )


def test_permission_denied_does_not_retry(monkeypatch):
    from examples.research_lab import live

    asked = []

    class Client:
        async def call(self, tool, args):
            if tool == "list_databases":
                return {"mode": "administrator", "databases": [{"name": DB, "exists": False}]}
            asked.append(tool)
            raise ValueError("Operator denied this operation")

    decisions = iter(["list_databases", "create_database"])

    async def propose(*args):
        return {"tool": next(decisions)}

    monkeypatch.setattr(live, "generate", propose)
    with pytest.raises(ValueError, match="denied"):
        asyncio.run(run_lesson(Client(), None, "test", DB, pause=False))
    assert asked == ["create_database"]


def test_existing_database_removed_from_model_choices():
    import json

    import httpx
    from mcp.types import Tool

    from agent import ask

    class Client:
        tools = {
            name: Tool(name=name, inputSchema={"type": "object"})
            for name in ("list_databases", "create_database", "transaction")
        }

        async def call(self, tool, args):
            assert tool == "list_databases"
            return {"databases": [{"name": DB, "exists": True}]}

    def reply(request):
        choices = json.loads(request.content)["tools"]
        assert {t["function"]["name"] for t in choices} == {"list_databases", "transaction"}
        return httpx.Response(200, json={"choices": [{"message": {"content": "Already exists"}}]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as http:
            assert await ask(Client(), http, "ollama", "fake", DB, "Make two tables") == 0

    asyncio.run(run())


def test_dialogue_cannot_replay_same_change():
    import httpx
    from mcp.types import Tool

    from agent import ask

    writes = []

    class Client:
        tools = {"transaction": Tool(name="transaction", inputSchema={"type": "object"})}

        async def call(self, tool, args):
            writes.append(tool)
            return {"committed": True}

    def reply(req):
        message = {
            "tool_calls": [
                {
                    "id": "one",
                    "type": "function",
                    "function": {
                        "name": "transaction",
                        "arguments": {
                            "database": DB,
                            "statements": ["INSERT INTO cohorts VALUES ('B')"],
                            "commit": True,
                        },
                    },
                }
            ]
        }
        return httpx.Response(200, json={"choices": [{"message": message}]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as http:
            with pytest.raises(ValueError, match="Duplicate"):
                await ask(Client(), http, "ollama", "fake", DB, "Save B")

    asyncio.run(run())
    assert writes == ["transaction"]


def test_group_c_cannot_duplicate_previous_groups():
    with pytest.raises(ValueError, match="exactly"):
        to_call(
            STEPS["group_c"], DB, {"statement": "INSERT INTO cohorts(group_id) VALUES ('A'),('B'),('C')"}
        )
    tool, params = to_call(
        STEPS["group_c"], DB, {"statement": "INSERT INTO cohorts(group_id) VALUES ('C')"}
    )
    assert tool == "transaction" and params["commit"]


def test_series_source_and_limits_before_call():
    insert = "INSERT INTO results(id,group_id,pre_test,post_test) SELECT "
    ok = "i, 'C', i + 30, i + 40 FROM generate_series(11, 30) AS s(i)"
    for bad in (
        "generate_series(11, 30) AS i, 'C', i + 30, i + 40",
        ok.replace("11, 30", "1, 30"),
        ok.replace("'C'", "'A'"),
        ok.replace("+ 40", "+ 42"),
    ):
        with pytest.raises(ValueError):
            validate_sql(STEPS["twenty"], insert + bad)
    assert validate_sql(STEPS["twenty"], insert + ok) == insert + ok


def test_series_parameters_are_bounded():
    proposal = dict(group_id="C", first_id=11, last_id=30, pre_offset=30, post_offset=40)
    for key in proposal:
        with pytest.raises(ValueError):
            to_call(STEPS["twenty"], DB, {**proposal, key: "9999"})
    tool, args = to_call(STEPS["twenty"], DB, proposal)
    assert tool == "transaction" and args["commit"]
    assert "SELECT i, 'C', i + 30, i + 40 FROM generate_series(11, 30)" in args["statements"][0]


@pytest.mark.parametrize("step", ["all", "plan"])
def test_plain_view_read(step):
    with pytest.raises(ValueError):
        validate_sql(STEPS[step], "SELECT json_agg(group_id) FROM learning_gains")
    query = "SELECT group_id,n,mean_gain FROM learning_gains ORDER BY group_id"
    assert validate_sql(STEPS[step], query) == query


def test_model_cannot_confuse_group_size_with_gain_or_reverse_sign(monkeypatch):
    from examples.research_lab import live

    evidence = {
        "group_id, n, mean_gain": [["A", 5, "22.000"], ["B", 5, "7.8000"], ["C", 20, "10.000"]],
        "A minus B": "14.2000",
    }
    assert [group for group, _ in live.ranked_gains(evidence["group_id, n, mean_gain"])] == [
        "A",
        "C",
        "B",
    ]
    replies = iter([("C", "-14.2"), ("A", "-14.2"), ("A", "14.2")])

    async def model_reply(http, model, system, prompt, fields):
        assert "group A = 22, group C = 10, group B = 7.8" in system
        assert "A minus B is 14.2" in system
        leader, gap = next(replies)
        return dict(leader=leader, difference=gap, sentence="Interpretation")

    monkeypatch.setattr(live, "generate", model_reply)
    with pytest.raises(ValueError, match="Unverified"):
        asyncio.run(live.interpret(None, "test", "summarize", evidence))
    asyncio.run(live.interpret(None, "test", "summarize", evidence))
