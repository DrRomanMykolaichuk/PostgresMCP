"""Single operator, loopback only. Run from the project venv."""

import asyncio
import os
import secrets
import socket
import subprocess
import sys
import threading
import webbrowser
from dataclasses import dataclass, field, replace
from datetime import timedelta
from http.client import HTTPConnection
from time import sleep

import httpx
import psycopg
import uvicorn
from dotenv import load_dotenv
from mcp.shared.memory import create_connected_server_and_client_session
from starlette.applications import Starlette
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from agent import Client, provider_config
from examples.research_lab.scenario import SCHEMA
from pgmcp.chat import Chat, model_completion
from pgmcp.config import HOME, MODES, ROOT, SYSTEM_DBS, Config
from pgmcp.presentation import attach_trace, recommend, series, views
from pgmcp.profiles import Profile, profiles, store_profile
from server import build

URL = "http://127.0.0.1:8787"
load_dotenv(ROOT / ".env")
KEY = secrets.token_urlsafe()
STEPS = [
    ("create_database", {}),
    ("transaction", dict(statements=SCHEMA, commit=True)),
    ("import_data", dict(filename="scores.csv", table="results")),
    (
        "query",
        dict(
            statement="SELECT id, group_id, pre_test, post_test, post_test-pre_test AS gain FROM results ORDER BY id"
        ),
    ),
    (
        "query",
        dict(
            statement="SELECT group_id, round(avg(post_test-pre_test),1) AS mean_gain FROM results GROUP BY group_id ORDER BY group_id"
        ),
    ),
    (
        "query",
        dict(
            statement="SELECT group_id, sum(CASE WHEN post_test-pre_test >= 10 THEN 1 ELSE 0 END) AS gained_10_or_more FROM results GROUP BY group_id ORDER BY group_id"
        ),
    ),
]
state = {}
external = None
workshop_db = None


def fresh():
    state.clear()
    state.update(
        db="day5_" + secrets.token_hex(4),
        busy=False,
        session=secrets.token_hex(12),
        profile="Workshop",
        mode="workshop",
        access="administrator",
        catalog=[],
        guided=True,
        serverAddress="",
        review=None,
        log=[],
        inventory=[],
        tables={},
        namespace=None,
        namespaces=[],
        dbUser="",
        dbIdentity="",
        exists=None,
        rows=None,
        mcp="Idle",
        pg="Unchecked",
        agent="Idle",
        error="",
        answer="",
        result={},
        done=[],
        details={},
        sql=[],
        protocol=None,
        chartData={},
        view="table",
        source="",
        analyst="",
    )


fresh()
decision = threading.Event()
accepted = False


def approve(details):
    global accepted
    accepted = False
    decision.clear()
    state["review"] = dict(id=secrets.token_hex(8), details=details)
    ok = decision.wait(120) and accepted
    state["review"] = None
    return ok


class Visible(Client):
    async def call(self, name, args):
        if args.get("database", state["db"]) != state["db"]:
            raise ValueError("Wrong target")
        self.trace.clear()
        self.last_reply = None
        state.update(mcp=name, details=dict(method="tools/call", params=dict(name=name, arguments=args)))
        state["log"].insert(0, name + " · running")
        try:
            data = await super().call(name, args)
        except Exception:
            state["log"][0] = name + " · failed"
            raise
        finally:
            state.update(
                sql=list(self.trace),
                protocol=self.last_reply.model_dump(mode="json", by_alias=True, exclude_none=True)
                if self.last_reply is not None
                else None,
            )
        state["log"][0] = name + " · OK"
        chart = series(data, state["db"])
        state.update(
            result=data,
            mcp="Connected",
            chartData=chart,
            canPlot="bars" in views(chart),
            view="bars" if "bars" in views(chart) else "table",
            source="Automatic",
        )
        return data


@dataclass(frozen=True)
class WebConfig(Config):
    """Catalog visibility is separate from the single operator-selected target."""

    trace: list = field(default_factory=list, compare=False, repr=False)

    def connection(self, *args, **kwargs):
        return attach_trace(super().connection(*args, **kwargs), self.trace)

    maintenance: str = "postgres"
    access: str = "administrator"

    def database_inventory(self):
        with self.connection(self.maintenance) as conn:
            rows = conn.execute("""
                SELECT datname, datistemplate, datallowconn,
                       has_database_privilege(current_user, oid, 'CONNECT')
                FROM pg_catalog.pg_database ORDER BY datname
            """).fetchall()
        result = []
        for name, template, online, access in rows:
            reason = (
                "Template"
                if template
                else "System"
                if name in SYSTEM_DBS
                else "Connections disabled"
                if not online
                else "No CONNECT privilege"
                if not access
                else ""
            )
            result.append(dict(name=name, exists=True, selectable=not reason, reason=reason))
        return result

    def check(self, database):
        # Existing names are exact pg_database values passed as psycopg dbname parameters.
        # SQL identifiers for creation still go through the normal ident() check.
        if database in SYSTEM_DBS or self.databases != [database]:
            raise ValueError("Database is outside the active web session")
        return database


def probe(profile, password, writes):
    if not isinstance(password, str) or not password or "\x00" in password:
        raise ValueError("Enter the PostgreSQL password.")
    access = "developer" if writes else "reader"
    cfg = WebConfig(
        host=profile.host,
        port=profile.port,
        databases=[],
        accounts={mode: [profile.user, password] for mode in MODES[: MODES.index(access) + 1]},
        backend="external",
        sslmode=profile.sslmode,
        maintenance=profile.maintenance,
        access=access,
    )
    with cfg.connection(cfg.maintenance) as conn:
        if conn.execute("SELECT rolsuper FROM pg_roles WHERE rolname=current_user").fetchone()[0]:
            raise ValueError("Use a dedicated non-superuser role.")
        encrypted = conn.execute(
            "SELECT ssl FROM pg_catalog.pg_stat_ssl WHERE pid=pg_backend_pid()"
        ).fetchone()[0]
        if profile.mode == "remote" and not encrypted:
            raise ValueError("TLS is required for a remote server.")
    return cfg, cfg.database_inventory(), encrypted


def config(target=None):
    if external is not None:
        scoped = replace(external, trace=[], databases=[target if target is not None else state["db"]])
        return scoped, scoped.database_inventory()
    if state["mode"] == "offline":
        raise ValueError("Connect a profile first.")
    cfg = Config.load()
    if cfg.backend != "local" or cfg.host != "127.0.0.1":
        raise ValueError("Use local workshop PostgreSQL")
    for role in MODES:
        with cfg.connection("postgres", role) as conn:
            if conn.execute("SELECT rolsuper FROM pg_roles WHERE rolname=current_user").fetchone()[0]:
                raise ValueError("Superuser refused")
    db = target if target is not None else state["db"]
    scoped = WebConfig(**{**vars(cfg), "databases": [db]})
    catalog = scoped.database_inventory()
    return scoped, catalog


def select_target(catalog, target):
    item = next((x for x in catalog if x["name"] == target), None)
    if not item or not item["selectable"]:
        raise ValueError("Database unavailable. Refresh the list and select an accessible database.")
    identity = {k: state[k] for k in ("mode", "profile", "access")}
    fresh()
    state.update(identity)
    state.update(db=target, guided=False, busy=True, catalog=catalog)


async def snapshot(client, chat, display=False):
    db = state["db"]
    state.update(pg="Checking", exists=None, tables={}, rows=None)
    data = await Client.call(client, "list_databases", {})
    state["catalog"] = data["databases"]
    exists = any(x["name"] == db and x["exists"] for x in state["catalog"])
    state.update(exists=exists, pg="Online")
    chat.observe("list_databases", {}, data)
    if exists:
        args = dict(database=db, schema=state["namespace"])
        if state["guided"]:
            args["schema"] = "public"
        schema = await (
            client.call("inspect_schema", args)
            if display
            else Client.call(client, "inspect_schema", args)
        )
        state.update(
            namespace=schema["selected_schema"],
            namespaces=schema["inventory"],
            dbUser=schema["current_user"],
            dbIdentity=f"{schema['connected_database']} · port {schema['server_port']}",
        )
        chat.namespace = state["namespace"]
        chat.observe("inspect_schema", {}, schema)
        state["tables"] = chat.schema
        if state["guided"] and "results" in chat.schema:
            count = await Client.call(
                client, "query", dict(database=db, statement="SELECT count(*) AS n FROM results")
            )
            state["rows"] = count["rows"][0][0]


async def discover(http, diagnostics=None, *, local=True):
    if diagnostics is None:
        diagnostics = {}
    choices = []
    if local:
        try:
            tags = await http.get("http://127.0.0.1:11434/api/tags", timeout=5)
            tags.raise_for_status()
            choices = sorted({"Ollama · " + x["name"] for x in tags.json()["models"] if x["name"]})
            diagnostics["ollama"] = (
                f"Ollama · {len(choices)} installed"
                if choices
                else "Ollama online · install a model with task 11"
            )
        except httpx.TimeoutException:
            diagnostics["ollama"] = "Ollama timed out · retry in a few seconds"
        except httpx.ConnectError:
            diagnostics["ollama"] = "Start Ollama on 127.0.0.1:11434 and refresh"
        except httpx.HTTPStatusError as exc:
            diagnostics["ollama"] = f"Ollama HTTP {exc.response.status_code}"
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            diagnostics["ollama"] = "Invalid Ollama response · check /api/tags"
    diagnostics["groq"] = "Groq · set GROQ_API_KEY in .env and restart task 21"
    preferred = "Ollama · " + os.getenv("OLLAMA_MODEL", "llama3.2:3b")
    if preferred not in choices:
        preferred = choices[0] if choices else ""
    if os.getenv("GROQ_API_KEY", "").strip():
        diagnostics["groq"] = "Groq · configured"
        choices.append("Groq · " + provider_config("groq", None)[1])
    return choices, preferred


def resolve(selection, choices):
    if not selection or selection not in choices:
        raise ValueError("Model unavailable. Check services and select a model.")
    provider, model = selection.split(" · ", 1)
    if provider == "Groq":
        url, configured, headers = provider_config("groq", None)
        if model != configured:
            raise ValueError("Groq configuration changed. Check services.")
        return model, (url, headers)
    return model, None


async def run(action, prompt, selection="", target=None):
    try:
        if action in ("ask", "inspect") or type(action) is int:
            state.update(
                result={},
                details={},
                sql=[],
                protocol=None,
                chartData={},
                answer="",
                analyst="",
                source="",
                view="table",
            )
        state.update(error="", agent="Idle", mcp="Starting", pg="Checking")
        if action == "check" and state["mode"] == "workshop":
            command = "start" if (HOME / "db.json").exists() else "setup"
            if command == "start" and Config.load().backend != "local":
                raise ValueError("Use local workshop PostgreSQL")
            state["pg"] = "Starting PostgreSQL"
            # PostgreSQL can outlive manage.py and inherit a pipe on Windows.
            # Wait only for the launcher process, never for EOF from PostgreSQL.
            result = await asyncio.to_thread(
                subprocess.run,
                [sys.executable, "manage.py", command],
                cwd=ROOT,
                stdin=subprocess.DEVNULL,
                timeout=120,
            )
            if result.returncode:
                raise ValueError("PostgreSQL startup failed. See task 21 and retry Check services.")
            state["pg"] = "Checking"
        async with httpx.AsyncClient(timeout=150, trust_env=False) as http:
            model, groq = "", None
            if action in ("ask", "analyse"):
                models, _ = await discover(http, local=not selection.startswith("Groq · "))
                model, groq = resolve(selection, models)
            if action == "inspect":
                if state["guided"] or target not in [item["name"] for item in state["namespaces"]]:
                    raise ValueError("Refresh the schema list first.")
                if state["namespace"] != target:
                    state.update(namespace=target, session=secrets.token_hex(12))
            if action == "switch" and not isinstance(target, str):
                raise ValueError("Choose a database")
            cfg, catalog = await asyncio.to_thread(config, target if action == "switch" else None)
            state["catalog"] = catalog
            if action == "switch":
                select_target(catalog, target)
            state.update(catalog=catalog, serverAddress=f"{cfg.host}:{cfg.port}")
            if external is not None and not state["db"]:
                state.update(pg="Online", mcp="Choose database")
                return
            current = next((x for x in catalog if x["name"] == state["db"]), None)
            if (current and not current["selectable"]) or (not current and not state["guided"]):
                state.update(exists=None, tables={}, result={}, details={}, rows=None)
                raise ValueError("Active database unavailable. Select another database.")
            if not state["guided"] and type(action) is int:
                raise ValueError("Start a new run for guided steps.")
            state["pg"] = "Online"
            server = build(cfg, cfg.access, approve)
            async with create_connected_server_and_client_session(
                server, read_timeout_seconds=timedelta(seconds=180)
            ) as session:
                try:
                    client = Visible(session, (await session.list_tools()).tools)
                    client.trace = cfg.trace
                    chat = Chat(
                        client,
                        http,
                        model,
                        state["db"],
                        "query,inspect_schema,list_databases,transaction,create_database,import_data",
                        groq=groq,
                        validate_database=cfg.check,
                    )
                    state.update(
                        mcp="Connected",
                        inventory=[
                            dict(
                                name=t.name,
                                description=t.description or "",
                                schema=t.inputSchema,
                                enabled=t.name in chat.tools,
                            )
                            for t in client.tools.values()
                        ],
                    )
                    await snapshot(client, chat, display=action in ("switch", "inspect"))
                    if action in ("check", "switch", "refresh", "inspect"):
                        return
                    try:
                        if action == "ask":
                            state.update(agent="Choosing tool")
                            await chat.turn(prompt)
                        if action in ("analyse", "ask"):
                            data = state["chartData"]
                            if data.get("rows"):
                                state.update(agent="Interpreting", analyst=selection, answer="")
                                state["view"], state["source"] = await recommend(chat, data)
                                if (
                                    action == "analyse"
                                    or state["details"].get("params", {}).get("name") != "query"
                                    or (len(data["rows"]) == 1 and len(data["columns"]) == 1)
                                ):
                                    sample = data
                                    if len(data["rows"]) == 1 and len(data["columns"]) == 1:
                                        sample = dict(
                                            columns=["Metric", "Value"],
                                            rows=[[data["columns"][0], data["rows"][0][0]]],
                                        )
                                    try:
                                        await chat.summarize(
                                            prompt
                                            if action == "ask"
                                            else "Explain the observed values briefly without inferring causes.",
                                            sample,
                                        )
                                    except (
                                        ValueError,
                                        KeyError,
                                        TypeError,
                                        IndexError,
                                        httpx.HTTPError,
                                    ):
                                        chat.last_answer = None
                                state["answer"] = (
                                    chat.last_answer
                                    or "No verified explanation returned. Check the values in Visualization."
                                )
                        else:
                            state.update(agent="Guided · no AI")
                            name, args = STEPS[action]
                            await client.call(name, dict(database=state["db"], **args))
                            if action not in state["done"]:
                                state["done"].append(action)
                    finally:
                        await snapshot(client, chat)
                except Exception as exc:
                    state["error"] = str(exc)
    except Exception as exc:
        state.update(
            error="PostgreSQL connection failed. Check the profile and database permissions."
            if isinstance(exc, psycopg.Error)
            else str(exc),
            mcp="Unavailable",
            pg="Check failed" if state["pg"] in ("Checking", "Starting PostgreSQL") else state["pg"],
        )
    finally:
        if state["mcp"] != "Unavailable":
            state["mcp"] = "Idle"
        state.update(busy=False, agent="Idle")


async def free_reply(http, selection, messages):
    """Text conversation only. No MCP session, database or tool execution."""
    if not isinstance(selection, str) or not isinstance(messages, list) or not messages:
        raise ValueError("Choose a model and enter a prompt.")
    turns = []
    for item in messages[-13:]:
        if (
            not isinstance(item, dict)
            or item.get("role") not in ("user", "assistant")
            or not isinstance(item.get("content"), str)
        ):
            raise ValueError("Invalid message.")
        turns.append(dict(role=item["role"], content=item["content"]))
    if turns[-1]["role"] != "user" or not turns[-1]["content"].strip():
        raise ValueError("Enter a prompt.")
    choices, _ = await discover(http, local=not selection.startswith("Groq · "))
    model, groq = resolve(selection, choices)
    payload = dict(
        model=model,
        stream=False,
        options={"num_predict": 2048},
        messages=[
            {
                "role": "system",
                "content": "Answer in the user's language unless requested otherwise. This is a text-only conversation. You have no access to the live database or tools. Never claim to have executed commands.",
            },
            *turns,
        ],
    )
    result = await model_completion(http, groq, payload)
    answer = result["message"]["content"]
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("The model returned no text. Try another model.")
    return dict(answer=answer, truncated=result.get("done_reason") == "length")


async def connection_action(a, body):
    global external, workshop_db
    if a == "profiles":
        return {"profiles": profiles()}
    if state["busy"] or body.get("session") != state["session"]:
        raise ValueError("Session changed or busy. Refresh and retry.")
    if a in ("disconnect", "workshop"):
        if state["mode"] == "workshop":
            workshop_db = (state["db"], state["guided"])
        external = None
        fresh()
        if a == "disconnect":
            state.update(
                mode="offline",
                profile="Disconnected",
                db="",
                guided=False,
                pg="Disconnected",
                access="none",
            )
        elif workshop_db:
            state.update(db=workshop_db[0], guided=workshop_db[1])
        return {"state": state}
    profile = Profile.parse(body.get("profile"))
    if a in ("saveProfile", "deleteProfile"):
        return {"profiles": store_profile(profile, a == "deleteProfile")}
    state["busy"] = True
    try:
        cfg, catalog, tls = await asyncio.to_thread(
            probe, profile, body.get("password"), body.get("writes") is True
        )
        message = f"Connected · {len(catalog)} databases · " + ("TLS" if tls else "No TLS")
        if a == "testProfile":
            return {"message": message}
        if state["mode"] == "workshop":
            workshop_db = (state["db"], state["guided"])
        external = cfg
        fresh()
        state.update(
            mode=profile.mode,
            profile=profile.name,
            access=cfg.access,
            db="",
            guided=False,
            pg="Online",
            catalog=catalog,
            serverAddress=f"{cfg.host}:{cfg.port}",
            mcp="Choose database",
        )
        return {"state": state, "message": message}
    finally:
        state["busy"] = False


async def page(request):
    if request.headers.get("host") != URL[7:]:
        return Response(status_code=403)
    headers = {
        "Cache-Control": "no-store",
        "X-Frame-Options": "DENY",
        "Content-Security-Policy": "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
    }
    if request.method == "GET":
        return HTMLResponse(
            (ROOT / "day5.html").read_text(encoding="utf8").replace("__KEY__", KEY), headers=headers
        )
    if request.headers.get("origin") != URL or request.headers.get("x-lab") != KEY:
        return Response(status_code=403)
    body = await request.json()
    a = body["action"]
    if a in (
        "profiles",
        "testProfile",
        "connectProfile",
        "saveProfile",
        "deleteProfile",
        "disconnect",
        "workshop",
    ):
        try:
            payload = await connection_action(a, body)
        except ValueError as exc:
            payload = {"error": str(exc)}
        except psycopg.Error:
            payload = {
                "error": "Connection failed. Check host, port, credentials, maintenance database and TLS trust."
            }
        except OSError:
            payload = {"error": "Cannot read or write the local profile file."}
        return JSONResponse(payload, headers=headers)
    if a == "chat":
        try:
            async with httpx.AsyncClient(timeout=180, trust_env=False) as http:
                reply = await free_reply(http, body.get("selection"), body.get("messages"))
            return JSONResponse(reply, headers=headers)
        except (ValueError, httpx.HTTPError, KeyError, TypeError, IndexError) as exc:
            message = (
                str(exc)
                if type(exc) is ValueError
                else "Model request failed. Check provider and model settings."
            )
            return JSONResponse({"error": message}, status_code=400, headers=headers)
    if a == "models":
        info = {}
        async with httpx.AsyncClient(trust_env=False) as http:
            info["models"], info["preferred"] = await discover(http, info)
        return JSONResponse(info, headers=headers)
    global accepted, job
    if (
        a in ("approve", "deny")
        and state["review"]
        and body.get("id") == state["review"]["id"]
        and not decision.is_set()
    ):
        accepted = a == "approve"
        decision.set()
    elif not state["busy"] and a in [
        "check",
        "new",
        "switch",
        "inspect",
        "refresh",
        "ask",
        "analyse",
        *range(len(STEPS)),
    ]:
        if a not in ("check", "refresh") and (
            body.get("active") != state["db"] or body.get("session") != state["session"]
        ):
            return JSONResponse(
                {**state, "error": "Active database changed. Review it and retry."}, headers=headers
            )
        if state["mode"] == "offline" or (
            state["mode"] != "workshop" and (a == "new" or type(a) is int)
        ):
            return JSONResponse(state, headers=headers)
        if a == "new":
            fresh()
            a = "check"
        state["busy"] = True
        job = asyncio.create_task(
            run(a, body.get("prompt", "")[:1500], body.get("selection", ""), body.get("target"))
        )
    return JSONResponse(state, headers=headers)


app = Starlette(routes=[Route("/", page, methods=["GET", "POST"])])


def open_when_ready(port):
    for _ in range(100):
        conn = HTTPConnection("127.0.0.1", port, timeout=1)
        try:
            conn.request("GET", "/")
            response = conn.getresponse()
            if response.status == 200 and KEY.encode() in response.read():
                break
        except OSError:
            pass
        finally:
            conn.close()
        sleep(0.1)
    else:
        print("Web server did not respond. Check the startup messages above.")
        return
    print(f"Day 5 ready. Open this link in your browser: {URL}", flush=True)
    try:
        if sys.platform == "win32":
            os.startfile(URL)
        elif not webbrowser.open(URL):
            print("Automatic browser launch unavailable. Use the link above.")
    except OSError as exc:
        print(f"Browser launch failed ({exc}). Open {URL} manually.")


def main():
    global URL
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", 8787))
        except OSError:
            sock.bind(("127.0.0.1", 0))
            print("Port 8787 unavailable. Using another local port.")
        port = sock.getsockname()[1]
        URL = f"http://127.0.0.1:{port}"
        server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=port, access_log=False, proxy_headers=False)
        )
        threading.Thread(target=open_when_ready, args=(port,), daemon=True).start()
        server.run(sockets=[sock])


if __name__ == "__main__":
    main()
