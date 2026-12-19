"""Real CPU Ollama -> HTTP MCP -> a disposable PostgreSQL lab. No pre-created database or SQL seed. Tests also request a final interpretation."""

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


async def rehearse(cfg, port):
    import agent
    from examples.research_lab.live import run_lesson

    async with agent.connect(port) as session, httpx.AsyncClient(timeout=180, trust_env=False) as http:
        client = agent.Client(session, (await session.list_tools()).tools)
        await run_lesson(
            client, http, MODEL, DB, pause=False, observer=lambda *args: verify_database(cfg, *args)
        )


if __name__ == "__main__":
    with lab() as (cfg, port):
        asyncio.run(rehearse(cfg, port))
