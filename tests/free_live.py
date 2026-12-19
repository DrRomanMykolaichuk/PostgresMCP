"""Real Ollama -> agent -> real Streamable HTTP MCP -> empty PostgreSQL cluster."""

import asyncio
import re
from decimal import Decimal
from types import SimpleNamespace

import httpx

from tests.day5_live import DB, MODEL, lab, verify_database
from tests.free_prompts import PROMPTS


def check_result(cfg, key, tool, args, data):
    if key.startswith("uk_"):
        if key == "uk_schema":
            assert any("FOREIGN KEY" in item[-1] for item in data["constraints"]["rows"])
        elif key == "uk_count":
            assert data["rows"] == [[30]]
        else:
            assert [(g, n, Decimal(str(v))) for g, n, v in data["rows"]] == [
                ("A", 5, Decimal("22")),
                ("B", 5, Decimal("7.8")),
                ("C", 20, Decimal("10")),
            ]
        verify_database(cfg, SimpleNamespace(key="plan"), None, data)
        return
    if key == "discover":
        assert {"name": DB, "exists": False} in data["databases"]
    elif key == "create":
        assert data["created"] == DB
    elif key == "inspect":
        assert any("FOREIGN KEY" in item[-1] for item in data["constraints"]["rows"])
    elif key == "load":
        assert data["inserted"] == 10
    elif key in {"role", "grant"}:
        assert data["action"] == ("create_role" if key == "role" else "grant_reader")
    elif key == "plan":
        assert "Plan" in str(data["rows"])
    elif key in {"compare", "all"}:
        expected = [("A", 5, Decimal("22")), ("B", 5, Decimal("7.8"))]
        if key == "all":
            expected.append(("C", 20, Decimal("10")))
        assert [(g, n, Decimal(str(a))) for g, n, a in data["rows"]] == expected
    elif key.startswith("gap"):
        expected = Decimal("12.2" if key == "gap_save" else "14.2")
        assert (
            len(data["rows"]) == 1
            and len(data["rows"][0]) == 1
            and Decimal(str(data["rows"][0][0])) == expected
        )
    elif key == "counts":
        assert data["rows"] == [["A", 5], ["B", 5], ["C", 20]]
    elif key == "recompute":
        assert (
            "results" in args["statement"].lower() and "learning_gains" not in args["statement"].lower()
        )
        assert [(g, Decimal(str(v))) for g, v in data["rows"]] == [
            ("A", Decimal("22")),
            ("B", Decimal("7.8")),
            ("C", Decimal("10")),
        ]
    elif key == "rank":
        assert [(g, Decimal(str(a))) for g, a in data["rows"]] == [
            ("A", Decimal("22")),
            ("C", Decimal("10")),
            ("B", Decimal("7.8")),
        ]
    else:
        assert data["committed"] == (key != "preview")
        if key in {"preview", "save", "restore"}:
            changed = data["results"][0]
            assert len(changed["rows"]) == 1
            row = dict(zip(changed["columns"], changed["rows"][0], strict=True))
            assert row["id"] == 10 and row["post_test"] == (58 if key == "restore" else 68)
            print("WITHIN TRANSACTION", row["id"], row["post_test"], data["committed"])
    observe = {"rank": "plan", "counts": "plan", "recompute": "plan", "gap_save": "save"}.get(key, key)
    verify_database(cfg, SimpleNamespace(key=observe), None, data)


async def run(cfg, port):
    import agent
    from manage import verify
    from pgmcp.chat import Chat

    keys = "discover create cohorts results inspect groups load compare view gap preview save restore group_c twenty all role grant plan counts recompute rank".split()
    requests = []
    for key, prompt in zip(keys, PROMPTS, strict=True):
        requests.append((key, prompt))
        if key in {"preview", "save", "restore"}:
            requests.append(("gap_" + key, PROMPTS[9]))
    requests.extend(
        [
            ("uk_schema", "Покажи таблиці, стовпці та зовнішні ключі в схемі public."),
            (
                "uk_all",
                "Покажи стовпці group_id, n і mean_gain з представлення learning_gains. Відсортуй за group_id.",
            ),
            ("uk_count", "Скільки всього записів у таблиці results?"),
        ]
    )
    async with agent.connect(port) as session, httpx.AsyncClient(timeout=180, trust_env=False) as http:
        client = agent.Client(session, (await session.list_tools()).tools)
        chat = Chat(client, http, MODEL, DB)
        print("FREE TOOLS", chat.tools, flush=True)
        failures = []
        explanations = {}
        for i, (key, prompt) in enumerate(requests, 1):
            print(f"[{i}] {prompt}", flush=True)
            try:
                if failures:
                    tool = await chat.choose(prompt)
                    print("DRAFT ONLY", await chat.arguments(tool, prompt))
                    continue
                tool, args, data = await chat.turn(prompt)
                check_result(cfg, key, tool, args, data)
                if key in {"compare", "all", "rank", "counts", "recompute", "uk_all"}:
                    explanations[key] = chat.last_answer or ""
                print("PASS", i, key, tool, flush=True)
            except Exception as exc:
                print("FAIL", i, key, repr(exc), flush=True)
                failures.append(exc)
        if failures:
            raise ExceptionGroup("Free chat failed. Later drafts were not executed.", failures)
        verify(cfg, DB)
        if len(explanations) != 6 or not all(explanations.values()):
            raise ValueError("Missing plain-language explanation. Inspect the MCP rows.")
        if not re.search(r"\bA\b", explanations["rank"]):
            raise ValueError("Inspect ranking explanation against the top row")
        print("FREE PASS", len(requests))


if __name__ == "__main__":
    with lab() as (cfg, port):
        asyncio.run(run(cfg, port))
