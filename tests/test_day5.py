"""No real LLM needed for these local policy and failure checks."""

import asyncio
from decimal import Decimal

import pytest

from examples.research_lab.live import check_gap, run_lesson, to_call, verify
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
        assert args == {"database": DB, "commit": key == "save", "statements": [sql]}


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
