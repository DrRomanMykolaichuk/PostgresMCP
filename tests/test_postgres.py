"""Disposable PostgreSQL, real MCP transports, no model or outside services required."""

import asyncio
import json
import os
import socket
import subprocess
import sys
import threading
import time

import httpx
import psycopg
import pytest
import uvicorn
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp.exceptions import ToolError

import agent
import pgmcp.config
import pgmcp.operations
import server
from examples.research_lab.scenario import COMPARE, demo
from pgmcp.config import ROOT, Config
from pgmcp.operations import Operations


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def manage(*args):
    subprocess.run([sys.executable, str(ROOT / "manage.py"), *args], check=True)


@pytest.fixture(scope="module")
def cluster(tmp_path_factory):
    home = tmp_path_factory.mktemp("postgres") / "lab"
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PGMCP_HOME", str(home))
        for module in (pgmcp.config, pgmcp.operations, agent, server):
            patch.setattr(module, "HOME", home)
        try:
            manage("setup", "--port", str(free_port()))
            manage("stop")
            manage("start")
            yield Config.load(), home
        finally:
            if (home / "data/postmaster.pid").exists():
                manage("stop")


@pytest.fixture()
def live(cluster):
    cfg, home = cluster
    port = free_port()
    pending = []

    def approve(request):
        pending.append(request)
        return True

    app = server.http_app(server.build(cfg, "administrator", approve), (home / "token").read_text())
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
        assert http.started
        yield port, pending
    finally:
        http.should_exit = True
        thread.join(10)


def test_http_demo_and_backup(live, cluster):
    cfg, home = cluster
    port, pending = live
    base = f"http://127.0.0.1:{port}/mcp"
    with httpx.Client(trust_env=False) as http:
        assert http.post(base).status_code == 401
        assert (
            http.post(
                base,
                headers={
                    "Authorization": "Bearer " + (home / "token").read_text(),
                    "Origin": "https://untrusted.invalid",
                },
            ).status_code
            == 401
        )

    async def run():
        async with agent.connect(port) as session:
            client = agent.Client(session, (await session.list_tools()).tools)
            assert len(client.tools) == 15
            await demo(client.call, "research_lab", extended=True)
            with pytest.raises(ValueError, match="unused"):
                await demo(client.call, "research_lab")

            def call(name, **params):
                return client.call(name, {"database": "research_lab", **params})

            assert (await call("diagnostics"))["size_bytes"] > 0
            assert (await call("maintain", table="results", vacuum=True))["status"] == "VACUUM"
            await call("backup", filename="copy.dump")
            await client.call("create_database", {"database": "restore_lab"})
            await client.call("restore", {"database": "restore_lab", "filename": "copy.dump"})
            v = await client.call("query", {"database": "restore_lab", "statement": COMPARE})
            assert v["rows"] == [["14.2"]]
            with pytest.raises(ValueError, match="empty target"):
                await call("restore", filename="copy.dump")
            await client.call("drop_database", {"database": "restore_lab"})
            await call("manage_role", role="client_research_lab_reviewer", action="revoke")
            await call("manage_role", role="client_research_lab_reviewer", action="drop")

    asyncio.run(run())
    assert sum(d["action"] == "transaction" for d in pending) == 6
    manage("verify")
    with cfg.connection("research_lab") as c, pytest.raises(psycopg.Error):
        c.execute("DELETE FROM results")


def test_modes_and_denial(cluster):
    cfg, home = cluster
    for mode, expected in [("reader", 5), ("editor", 8), ("developer", 9), ("administrator", 15)]:
        tools = asyncio.run(server.build(cfg, mode).list_tools())
        assert len(tools) == expected
    admin = Operations(cfg, "administrator", lambda _: False)
    with pytest.raises(ToolError, match="denied"):
        admin.create_database("practice_lab")
    with pytest.raises(ToolError, match="allowlist"):
        admin.drop_database("postgres")
    with pytest.raises(ToolError, match="developer"):
        Operations(cfg, "editor", lambda _: True).transaction(
            "practice_lab", ["create table x(id int)"], True
        )
    with pytest.raises(ToolError, match="editor"):
        Operations(cfg, "reader", lambda _: True).transaction("practice_lab", ["DELETE FROM x"], True)
    assert not next(x for x in admin.list_databases()["databases"] if x["name"] == "practice_lab")[
        "exists"
    ]
    log = (home / "audit.jsonl").read_text()
    assert '"rejected"' in log and "DELETE FROM" not in log and cfg.accounts["reader"][1] not in log


def test_ddl_dml_files_and_roles(cluster):
    cfg, home = cluster
    ops = Operations(cfg, "administrator", lambda _: True)
    d = "practice_lab"
    ops.create_database(d)
    try:
        ops.transaction(
            d,
            [
                "CREATE TABLE item (id int primary key, title text)",
                "ALTER TABLE item ADD COLUMN cost int DEFAULT 1",
            ],
            True,
        )
        (home / "imports/items.json").write_text(
            json.dumps([{"id": 1, "title": "alpha"}, {"id": 2, "title": "beta"}])
        )
        assert ops.import_data(d, "item", "items.json")["inserted"] == 2
        ops.transaction(
            d,
            [
                "INSERT INTO item VALUES (1,'updated',4) ON CONFLICT(id) "
                "DO UPDATE SET cost=excluded.cost",
                "DELETE FROM item WHERE id=2",
            ],
            True,
        )
        with pytest.raises(ToolError, match="23505"):
            ops.transaction(d, ["UPDATE item SET cost=5", "INSERT INTO item(id) VALUES(1)"], True)
        assert ops.query(d, "SELECT cost FROM item")["rows"] == [[4]]
        assert ops.query(d, "SELECT generate_series(1,10)", limit=2)["truncated"]
        ops.export_data(d, "SELECT * FROM item", "item.csv")
        ops.export_data(d, "SELECT * FROM item", "item.json")
        assert json.loads((home / "exports/item.json").read_text())[0]["cost"] == 4
        with pytest.raises(ToolError):
            ops.export_data(d, "SELECT * FROM item", "item.csv")
        role = "client_guest"
        created = ops.manage_role(d, role, "create_login")
        pw = (home / "credentials" / created["local_credential_file"]).read_text()

        def login():
            return psycopg.connect(host=cfg.host, port=cfg.port, dbname=d, user=role, password=pw)

        ops.manage_role(d, role, "grant_editor")
        with login() as c:
            c.execute("INSERT INTO item VALUES(2,'guest')")
        ops.manage_role(d, role, "grant_reader")
        with login() as c:
            assert c.execute("SELECT count(*) FROM item").fetchone()[0] == 2
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute("DELETE FROM item")
        ops.manage_role(d, role, "revoke")
        with pytest.raises(psycopg.OperationalError):
            login()
        ops.manage_role(d, role, "drop")
    finally:
        ops.drop_database(d)


def test_stdio_reader(cluster):
    cfg, home = cluster

    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(ROOT / "server.py"), "--transport", "stdio"],
            env={**os.environ, "PGMCP_HOME": str(home)},
        )
        async with stdio_client(params) as (rx, tx), ClientSession(rx, tx) as session:
            await session.initialize()
            assert "transaction" not in [t.name for t in (await session.list_tools()).tools]
            data = await session.call_tool("list_databases", {})
            assert data.structuredContent["mode"] == "reader"

    asyncio.run(run())


def test_custom_schema_and_access(cluster):
    cfg, home = cluster
    manage("allow", "--database", "team_lab")
    ops = Operations(Config.load(), "administrator", lambda _: True)
    ops.create_database("team_lab")
    try:
        ops.transaction(
            "team_lab", ["CREATE SCHEMA app", "CREATE TABLE app.books (id serial, title text)"], True
        )
        with pytest.raises(ToolError):
            ops.query("team_lab", "SELECT * FROM app.books")
        ops.share_schema("team_lab", "app")
        ops.transaction("team_lab", ["INSERT INTO app.books (title) VALUES ('test')"], True)
        assert ops.query("team_lab", "SELECT * FROM app.books")["rows"] == [[1, "test"]]
        assert ops.inspect_schema("team_lab", "app")["columns"]["rows"]
    finally:
        ops.drop_database("team_lab")


def test_agent_to_postgres(live, cluster):
    """Only the model is simulated. Its tool requests traverse HTTP MCP to real PostgreSQL."""
    port, pending = live
    db = "agent_lab"
    cfg, home = cluster
    # Give only the test server a disposable extra target.
    cfg.databases.append(db)

    def response(req):
        body = json.loads(req.content)
        returned = [json.loads(m["content"]) for m in body["messages"] if m["role"] == "tool"]
        steps = [
            ("create_database", {"database": db}),
            (
                "transaction",
                {
                    "database": db,
                    "commit": True,
                    "statements": [
                        "CREATE TABLE answers (id integer primary key)",
                        "INSERT INTO answers VALUES (42)",
                    ],
                },
            ),
            ("query", {"database": db, "statement": "SELECT id FROM answers"}),
        ]
        if len(returned) < 3:
            name, params = steps[len(returned)]
            message = {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": "req" + str(len(returned)),
                        "type": "function",
                        "function": {"name": name, "arguments": json.dumps(params)},
                    }
                ],
            }
        else:
            assert returned[-1]["rows"] == [[42]]
            message = {"role": "assistant", "content": "42"}
        return httpx.Response(200, json={"choices": [{"message": message}]})

    async def run():
        async with (
            agent.connect(port) as session,
            httpx.AsyncClient(transport=httpx.MockTransport(response)) as http,
        ):
            client = agent.Client(session, (await session.list_tools()).tools)
            assert await agent.ask(client, http, "ollama", "mock", db, "Store then read 42") == 3
            assert len(pending) == 2
            await client.call("drop_database", {"database": db})

    try:
        asyncio.run(run())
    finally:
        cfg.databases.remove(db)
