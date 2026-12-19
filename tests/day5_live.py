"""Real CPU Ollama -> HTTP MCP -> a disposable PostgreSQL lab. No pre-created database or SQL seed. Tests also request a final interpretation."""

import argparse
import asyncio
import os
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import uvicorn

from tests.live_model import available_port

DB = "research_lab"
MODEL = "llama3.2:3b"


@contextmanager
def lab():
    # Never replace the user's cluster, MCP port, credentials or approval mechanism.
    if "pgmcp.config" in sys.modules:
        raise RuntimeError("Start this test in a new interpreter")
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / "isolated"
        os.environ["PGMCP_HOME"] = str(home)
        import server
        from pgmcp.config import HOME, Config

        if HOME.resolve() != home.resolve():
            raise RuntimeError("Expected an isolated workspace")

        def manage(*args):
            subprocess.run([sys.executable, "manage.py", *args], check=True)

        manage("setup", "--port", str(available_port()))
        try:
            cfg = Config.load()
            cfg.databases[:] = [DB]
            port = available_port()

            def approve(request):
                accepted = request["database"] == DB and request["action"] in {
                    "create_database",
                    "transaction",
                    "import",
                    "create_role",
                    "grant_reader",
                }
                print("TEST OPERATOR", request["action"], accepted, flush=True)
                return accepted

            mcp = server.build(cfg, "administrator", approve)
            app = server.http_app(mcp, (home / "token").read_text())
            http = uvicorn.Server(
                uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", access_log=False)
            )
            thread = threading.Thread(target=http.run, daemon=True)
            thread.start()
            try:
                for _ in range(200):
                    if http.started:
                        break
                    time.sleep(0.05)
                if not http.started:
                    raise RuntimeError("MCP did not start")
                yield cfg, port
            finally:
                http.should_exit = True
                thread.join(10)
        finally:
            manage("stop")


def verify_database(cfg, step, proposal, data):
    """Independent observer, with fresh read-only connections after every prompt."""
    key = step.key
    with cfg.connection("postgres") as control:
        exists = control.execute(
            "SELECT EXISTS(SELECT 1 FROM pg_database WHERE datname=%s)", (DB,)
        ).fetchone()[0]
        assert exists == (key != "discover")
        if not exists:
            return
    with cfg.connection(DB) as c:
        c.execute("SET TRANSACTION READ ONLY")
        if key == "create":
            assert not c.execute(
                "SELECT * FROM information_schema.tables WHERE table_schema='public'"
            ).fetchall()
        elif key in ("cohorts", "results", "inspect"):
            assert c.execute("SELECT count(*) FROM cohorts").fetchone() == (0,)
            if key != "cohorts":
                assert c.execute("SELECT count(*) FROM results").fetchone() == (0,)
                assert c.execute(
                    "SELECT count(*) FROM pg_constraint WHERE conrelid='results'::regclass AND contype='f'"
                ).fetchone() == (1,)
        elif key in ("groups", "group_c"):
            groups = [x[0] for x in c.execute("SELECT group_id FROM cohorts ORDER BY group_id")]
            assert groups == list("AB" if key == "groups" else "ABC")
        else:
            import csv

            with Path("examples/research_lab/scores.csv").open() as f:
                expected = [
                    (int(row["id"]), row["group_id"], int(row["pre_test"]), int(row["post_test"]))
                    for row in csv.DictReader(f)
                ]
            if key == "save":
                expected[-1] = (10, "B", 52, 68)
            if key in {"twenty", "all", "role", "grant", "plan"}:
                expected.extend((i, "C", i + 30, i + 40) for i in range(11, 31))
            actual = c.execute(
                "SELECT id, group_id, pre_test, post_test FROM results ORDER BY id"
            ).fetchall()
            assert actual == expected, (actual, expected)
            if key not in {"load", "compare"}:
                groups = c.execute(
                    "SELECT group_id,n,mean_gain FROM learning_gains ORDER BY group_id"
                ).fetchall()
                truth = c.execute(
                    "SELECT group_id,count(*),avg(post_test-pre_test) FROM results GROUP BY group_id ORDER BY group_id"
                ).fetchall()
                assert groups == truth, (groups, truth)
                print("INDEPENDENT CHECK", groups)
            if key in {"role", "grant", "plan"}:
                role = f"client_{DB}_reviewer"
                assert c.execute(
                    "SELECT rolcanlogin,rolsuper FROM pg_roles WHERE rolname=%s", (role,)
                ).fetchone() == (False, False)
                if key != "role":
                    for name in ("results", "cohorts", "learning_gains"):
                        assert c.execute(
                            "SELECT has_table_privilege(%s,%s,'SELECT'),has_table_privilege(%s,%s,'INSERT,UPDATE,DELETE,TRUNCATE')",
                            (role, name, role, name),
                        ).fetchone() == (True, False)


async def audience_questions(client, http):
    """Also exercise task 07, where the model chooses tools natively."""
    from decimal import Decimal

    import agent

    class Recorder:
        tools = client.tools

        def __init__(self):
            self.queries = []

        async def call(self, name, args):
            if name not in {"inspect_schema", "query"} or args.get("database") != DB:
                raise ValueError("Expected a read on the lab database")
            result = await client.call(name, args)
            if name == "query":
                self.queries.append((args["statement"], result["rows"]))
            return result

    prompts = [
        (
            "Use the query tool once. The database is research_lab. Read all three rows of the learning_gains view. Show only group_id and n, ordered by group_id. No grouping or aggregation. Report the three rows and stop.",
            "learning_gains",
            [("A", 5), ("B", 5), ("C", 20)],
        ),
        (
            "Use the query tool once. The database is research_lab. The table name is results. The columns in results are id, group_id, pre_test and post_test. Show group_id and the average of post_test minus pre_test from the results table. Group by group_id and order by group_id. Report the three rows and stop.",
            "results",
            [("A", Decimal("22")), ("B", Decimal("7.8")), ("C", Decimal("10"))],
        ),
    ]

    async def check_one(number, prompt, relation, expected):
        print(f"[Audience {number}] {prompt}", flush=True)
        recorder = Recorder()
        await agent.ask(recorder, http, "ollama", MODEL, DB, prompt, "inspect_schema,query")
        if not recorder.queries:
            raise ValueError("The free agent did not run a query")
        statement, rows = recorder.queries[-1]
        if relation not in statement.lower() or [(g, Decimal(str(v))) for g, v in rows] != expected:
            raise ValueError("Unexpected free-agent query result")
        print(f"PASS audience {number} | verified returned rows | review prose separately")

    failures = []
    for number, args in enumerate(prompts, 1):
        try:
            await check_one(number, *args)
        except (ValueError, TypeError, KeyError, httpx.HTTPError) as error:
            print(f"FAIL audience {number} | {error!r}")
            failures.append(error)
    if failures:
        raise ExceptionGroup("Audience query checks", failures)


async def rehearse(cfg, port, questions=False):
    import agent
    from examples.research_lab.live import run_lesson

    async with agent.connect(port) as session, httpx.AsyncClient(timeout=180, trust_env=False) as http:
        client = agent.Client(session, (await session.list_tools()).tools)
        from manage import verify

        complete = False

        def observe(step, proposal, data):
            nonlocal complete
            verify_database(cfg, step, proposal, data)
            complete = step.key == "plan"

        try:
            await run_lesson(client, http, MODEL, DB, pause=False, observer=observe)
        finally:
            # Even if the explanation is rejected, verify completed data and exercise the read-only client.
            # The original failure still fails the workflow.
            if complete:
                verify(cfg, DB)
                if questions:
                    await audience_questions(client, http)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--questions", action="store_true", help="Also check two questions with the free agent"
    )
    args = parser.parse_args()
    with lab() as (cfg, port):
        asyncio.run(rehearse(cfg, port, args.questions))
