"""The model can fix a SQL output envelope before any database call."""

import asyncio

import pytest

from tests.test_free import conversation


def test_model_rewrites_json_wrapping_before_one_mcp_query():
    original = "SELECT json_agg(row_to_json(r)) FROM (SELECT name,total FROM t) AS r"
    corrected = "SELECT name,total FROM t"
    server, requests, run = conversation(
        [
            {"tool": "query"},
            {"statement": original},
            {"statement": corrected},
            {"answer": "The total is 2."},
        ]
    )
    chat = asyncio.run(run("Show name and total from t."))
    assert server.calls == [("query", {"database": "sandbox", "statement": corrected})]
    assert chat.last_answer == "The total is 2."
    assert original in requests[2]["messages"][-1]["content"]


def test_repeated_json_wrapping_stops_without_mcp():
    server, _, run = conversation(
        [
            {"tool": "query"},
            {"statement": "SELECT json_agg(name) FROM t"},
            {"statement": "SELECT jsonb_agg(name) FROM t"},
        ]
    )
    with pytest.raises(ValueError, match="ordinary result columns"):
        asyncio.run(run("Show name from t."))
    assert not server.calls


def test_revised_query_still_passes_the_existing_sql_policy():
    server, _, run = conversation(
        [
            {"tool": "query"},
            {"statement": "SELECT row_to_json(t) FROM t"},
            {"statement": "SELECT pg_read_file('private')"},
        ]
    )
    with pytest.raises(ValueError, match="approved SQL subset"):
        asyncio.run(run("Show rows from t."))
    assert not server.calls


def test_output_repair_cannot_turn_a_read_into_a_write():
    server, _, run = conversation(
        [
            {"tool": "query"},
            {"statement": "SELECT row_to_json(t) FROM t"},
            {"statement": "CREATE TABLE another_table (id integer)"},
        ]
    )
    with pytest.raises(ValueError, match="read-only SELECT"):
        asyncio.run(run("Show rows from t."))
    assert not server.calls
