"""Ten real Ollama turns through MCP, starting from an empty disposable database.

The verifier also serves the independent VS Code data check. Its reference data
and SQL are never passed to Chat or the model.
"""

import argparse
import asyncio
import csv
import json
import os
import re
import time
from decimal import Decimal
from pathlib import Path

import httpx

from tests.day5_live import DB, MODEL, lab
from tests.simple_prompts import prompts

ROOT = Path(__file__).resolve().parents[1]
FOCUS = "list_databases,create_database,inspect_schema,query,transaction,import_data"
KEYS = "create cohorts results inspect groups load rows compare filter rank".split()
SELECTS = {
    "rows": "SELECT id,group_id,pre_test,post_test FROM results ORDER BY id",
    "compare": "SELECT group_id,count(*),avg(post_test-pre_test) FROM results GROUP BY group_id ORDER BY group_id",
    "filter": "SELECT id,group_id,post_test-pre_test AS gain FROM results WHERE post_test-pre_test >= 20 ORDER BY id",
    "rank": "SELECT id,group_id,post_test-pre_test AS gain FROM results ORDER BY gain DESC,id LIMIT 3",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def expected_selections():
    """Compute the oracle from the CSV, without asking the model to compute it."""
    with (ROOT / "examples/research_lab/scores.csv").open(encoding="utf-8") as source:
        rows = [
            (int(r["id"]), r["group_id"], int(r["pre_test"]), int(r["post_test"]))
            for r in csv.DictReader(source)
        ]
    rows.sort()
    gains = [(i, group, post - pre) for i, group, pre, post in rows]
    grouped = []
    for group in sorted({r[1] for r in rows}):
        values = [gain for _, name, gain in gains if name == group]
        grouped.append((group, len(values), Decimal(sum(values)) / len(values)))
    return {
        "rows": rows,
        "compare": grouped,
        "filter": [row for row in gains if row[2] >= 20],
        "rank": sorted(gains, key=lambda r: (-r[2], r[0]))[:3],
    }


def check_selection(key, data, expected=None):
    """Validate complete ordered rows; a plausible mean alone cannot pass."""
    reference = (expected or expected_selections())[key]
    require(not data.get("truncated", False), f"{key}: truncated result")
    actual = [tuple(row) for row in data["rows"]]
    require(len(data["columns"]) == len(reference[0]), f"{key}: wrong column count")
    if key == "compare":
        require(all(len(row) == 3 for row in actual), "compare: wrong row shape")
        actual = [(g, n, Decimal(str(mean))) for g, n, mean in actual]
    require(actual == reference, f"{key}: returned rows differ from the CSV calculation")


def check_schema(connection, tables=("cohorts", "results")):
    relations = connection.execute(
        "SELECT table_name,table_type FROM information_schema.tables "
        "WHERE table_schema='public' ORDER BY table_name"
    ).fetchall()
    require(relations == [(name, "BASE TABLE") for name in tables], "Unexpected public relations")
    columns = connection.execute(
        "SELECT table_name,column_name,data_type,is_nullable FROM information_schema.columns "
        "WHERE table_schema='public' ORDER BY table_name,ordinal_position"
    ).fetchall()
    expected = [("cohorts", "group_id", "text", "NO")]
    if "results" in tables:
        expected.extend(
            [
                ("results", "id", "integer", "NO"),
                ("results", "group_id", "text", "NO"),
                ("results", "pre_test", "integer", "NO"),
                ("results", "post_test", "integer", "NO"),
            ]
        )
    require(columns == expected, "Unexpected column names, types or nullability")
    constraints = connection.execute(
        """SELECT rel.relname,con.contype::text,
        ARRAY(SELECT att.attname::text FROM unnest(con.conkey) WITH ORDINALITY AS k(num,ord)
          JOIN pg_attribute att ON att.attrelid=con.conrelid AND att.attnum=k.num ORDER BY k.ord),
        ref.relname,
        ARRAY(SELECT att.attname::text FROM unnest(con.confkey) WITH ORDINALITY AS k(num,ord)
          JOIN pg_attribute att ON att.attrelid=con.confrelid AND att.attnum=k.num ORDER BY k.ord)
        FROM pg_constraint con JOIN pg_class rel ON rel.oid=con.conrelid
        JOIN pg_namespace ns ON ns.oid=rel.relnamespace
        LEFT JOIN pg_class ref ON ref.oid=con.confrelid
        WHERE ns.nspname='public' AND con.contype IN ('p','f')"""
    ).fetchall()
    actual = {
        (name, kind, tuple(cols), ref, tuple(refcols)) for name, kind, cols, ref, refcols in constraints
    }
    expected_keys = {("cohorts", "p", ("group_id",), None, ())}
    if "results" in tables:
        expected_keys |= {
            ("results", "p", ("id",), None, ()),
            ("results", "f", ("group_id",), "cohorts", ("group_id",)),
        }
    require(actual == expected_keys, "Primary or foreign keys do not match the demo schema")


def verify_demo(cfg, database):
    """Check the persisted two-table/ten-row lab using an independent reader."""
    cfg.check(database)
    expected = expected_selections()
    with cfg.connection("postgres") as control:
        exists = control.execute(
            "SELECT EXISTS(SELECT 1 FROM pg_database WHERE datname=%s)", (database,)
        ).fetchone()[0]
        require(exists, "Demo database does not exist")
    with cfg.connection(database) as connection:
        connection.execute("SET TRANSACTION READ ONLY")
        check_schema(connection)
        groups = connection.execute("SELECT group_id FROM cohorts ORDER BY group_id").fetchall()
        require(groups == [(row[0],) for row in expected["compare"]], "Unexpected cohort rows")
        for key, statement in SELECTS.items():
            cursor = connection.execute(statement)
            data = {"columns": [column.name for column in cursor.description], "rows": cursor.fetchall()}
            check_selection(key, data, expected)
    summary = {"database": database, "rows": len(expected["rows"]), "groups": expected["compare"]}
    print(f"SIMPLE DATA PASS | verified {summary['rows']} synthetic rows", flush=True)
    print("INDEPENDENT GROUPS", json.dumps(summary["groups"], default=str), flush=True)
    return summary


def check_step(cfg, key, tool, args, data, expected):
    if key in SELECTS:
        require(tool == "query", f"{key}: no query tool result")
        require(re.search(r"\bresults\b", args["statement"], re.I), "Query did not name results")
        check_selection(key, data, expected)
        verify_demo(cfg, DB)
        return
    if key == "create":
        require(tool == "create_database" and data.get("created") == DB, "No database created")
        with cfg.connection(DB) as connection:
            relations = connection.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema='public'"
            ).fetchall()
            require(not relations, "Database was not created empty")
        return
    if key == "load":
        require(tool == "import_data" and data.get("inserted") == len(expected["rows"]), "Wrong import")
        verify_demo(cfg, DB)
        return
    if key == "inspect":
        require(tool == "inspect_schema", "No schema inspection")
        require(
            any(
                "FOREIGN KEY (group_id) REFERENCES cohorts(group_id)" in row[-1]
                for row in data["constraints"]["rows"]
            ),
            "MCP did not return the foreign key",
        )
    else:
        require(tool == "transaction" and data.get("committed") is True, "Change was not saved")
    with cfg.connection(DB) as connection:
        connection.execute("SET TRANSACTION READ ONLY")
        check_schema(connection, ("cohorts",) if key == "cohorts" else ("cohorts", "results"))
        groups = connection.execute("SELECT group_id FROM cohorts ORDER BY group_id").fetchall()
        require(groups == ([("A",), ("B",)] if key == "groups" else []), "Unexpected cohort contents")
        if key != "cohorts":
            require(
                connection.execute("SELECT count(*) FROM results").fetchone() == (0,),
                "Early data insertion",
            )


class ScopedClient:
    """Test-only execution bounds. No prompt text, SQL or expected tool is supplied to Chat."""

    def __init__(self, client):
        self.client = client
        self.tools = client.tools
        self.calls = []

    async def call(self, tool, args):
        from pglast import ast, parse_sql

        require(tool in FOCUS.split(","), "Outside short-test capabilities")
        require(args.get("database", DB) == DB, "Outside disposable database")
        if tool == "import_data":
            require(
                args.get("filename") == "scores.csv" and args.get("table") == "results",
                "Outside test import",
            )
        if tool == "transaction":
            statements = args.get("statements", [])
            require(len(statements) == 1 and args.get("commit") is True, "Outside test write scope")
            nodes = parse_sql(statements[0])
            require(len(nodes) == 1, "Expected one test statement")
            node = nodes[0].stmt
            require(
                isinstance(node, (ast.CreateStmt, ast.InsertStmt)),
                "Only table creation and insertion are rehearsed",
            )
            require(node.relation.schemaname in (None, "public"), "Outside public schema")
            allowed = {"cohorts", "results"} if isinstance(node, ast.CreateStmt) else {"cohorts"}
            require(node.relation.relname in allowed, "Outside test tables")
        result = await self.client.call(tool, args)
        self.calls.append((tool, args))
        return result


async def run(cfg, port, model=MODEL):
    import agent
    from pgmcp.chat import Chat

    expected = expected_selections()
    async with agent.connect(port) as session, httpx.AsyncClient(timeout=180, trust_env=False) as http:
        tags = await http.get("http://127.0.0.1:11434/api/tags")
        tags.raise_for_status()
        installed = next((item for item in tags.json()["models"] if item.get("name") == model), None)
        require(installed is not None, f"Ollama model {model} is not installed")
        print(
            "MODEL",
            json.dumps({key: installed.get(key) for key in ("name", "digest", "modified_at")}),
            flush=True,
        )
        client = ScopedClient(agent.Client(session, (await session.list_tools()).tools))
        chat = Chat(client, http, model, DB, FOCUS)
        print("SIMPLE TOOLS", ", ".join(chat.tools), flush=True)
        explanations = {}
        started = time.perf_counter()
        for number, (key, prompt) in enumerate(zip(KEYS, prompts(DB), strict=True), 1):
            print(f"[{number}] {prompt}", flush=True)
            try:
                tool, args, data = await chat.turn(prompt)
                check_step(cfg, key, tool, args, data, expected)
                if key in SELECTS:
                    require(bool(chat.last_answer), f"{key}: missing model explanation")
                    explanations[key] = chat.last_answer
                    if key == "compare":
                        require(
                            all(
                                re.search(pattern, chat.last_answer)
                                for pattern in (r"\bA\b", r"\bB\b", r"\b22(?:\.0+)?\b", r"\b7[.,]8\b")
                            ),
                            "Compare explanation omitted observed groups or means",
                        )
                print("PASS", number, key, tool, flush=True)
            except Exception as exc:
                print("SIMPLE FAIL", number, key, repr(exc), flush=True)
                raise
        require(len(client.calls) == 10 and len(explanations) == 4, "Incomplete simple session")
        changes = sum(
            tool in {"create_database", "transaction", "import_data"} for tool, _ in client.calls
        )
        require(changes == 5, "Unexpected number of changes")
        elapsed = time.perf_counter() - started
        print("EXPLANATIONS", json.dumps(explanations, ensure_ascii=False), flush=True)
        print(f"SIMPLE PASS 10 | {elapsed:.1f}s | 10 MCP calls | 5 reviewed changes", flush=True)
        print("Review wording against the rows; this run is not a reliability estimate.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=os.getenv("OLLAMA_MODEL", MODEL))
    arguments = parser.parse_args()
    with lab() as (config, mcp_port):
        asyncio.run(run(config, mcp_port, arguments.model))
