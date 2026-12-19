"""Real CPU Ollama -> HTTP MCP -> a disposable PostgreSQL lab. No pre-created database or SQL seed."""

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

DB = "ai_lab"
MODEL = "llama3.2:3b"
FOCUS = "list_databases,create_database,transaction,inspect_schema,import_data,query,manage_role"
BASELINE = [
    ("list_databases", "Which databases are available? Is ai_lab there yet?"),
    ("create_database", "Create a new database called ai_lab."),
    (
        "transaction",
        "In ai_lab create a table called cohorts with group_id as its text primary key. Create a results table with integer primary key id, group_id referencing cohorts, and integer pre_test and post_test scores. Add groups A and B to cohorts. Save these changes.",
    ),
    ("inspect_schema", "Show me the relationship between the tables in ai_lab."),
    ("import_data", "Load scores.csv into the results table in ai_lab."),
    (
        "query",
        "In ai_lab compare the group sizes and average improvements in results. Improvement is post_test minus pre_test. Show group_id, sample size and average in that order, sorted by group.",
    ),
    (
        "transaction",
        "Save a view named learning_gains in ai_lab. For each group_id in results show group_id, the row count as n and the mean difference between post_test and pre_test as mean_gain.",
    ),
    (
        "transaction",
        "In ai_lab add C to cohorts and add 20 synthetic rows to results in group C with ids 11 to 30, pre_test from 41 to 60 and post_test ten points higher. Save the changes.",
    ),
    ("query", "Read all three columns of learning_gains in ai_lab in group order."),
    ("manage_role", "Create a non-login role called client_ai_reviewer for ai_lab."),
    ("manage_role", "Give client_ai_reviewer read access to all tables in the public schema of ai_lab."),
]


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
            manage("allow", "--database", DB)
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


async def baseline(cfg, port):
    import agent

    async with agent.connect(port) as session, httpx.AsyncClient(timeout=120, trust_env=False) as http:

        class Recorder(agent.Client):
            async def call(self, name, args):
                result = await super().call(name, args)
                observed.append((name, result))
                return result

        client = Recorder(session, (await session.list_tools()).tools)
        for index, (expected, prompt) in enumerate(BASELINE, 1):
            print(f"PROMPT {index} | {prompt}", flush=True)
            observed = []
            try:
                await agent.ask(client, http, "ollama", MODEL, DB, prompt, FOCUS)
            except Exception as exc:
                print("TURN ERROR", repr(str(exc))[:250])
            if not any(t == expected for t, _ in observed):
                print("BASELINE STOP | missing successful", expected)
                return False
            if expected == "transaction" and not any(
                t == "transaction" and r["committed"] for t, r in observed
            ):
                print("BASELINE STOP | missing commit")
                return False
            if index > 1:
                with cfg.connection(DB) as c:
                    print(
                        "CHECK |",
                        c.execute(
                            "SELECT table_name FROM information_schema.tables WHERE table_schema='public' ORDER BY 1"
                        ).fetchall(),
                    )
        return True


if __name__ == "__main__":
    with lab() as (cfg, port):
        print("BASELINE | completed all prompts:", asyncio.run(baseline(cfg, port)))
