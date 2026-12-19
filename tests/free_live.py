"""Measure the existing unrestricted chat on an empty lab."""

import asyncio

import httpx

from tests.day5_live import DB, MODEL, lab
from tests.free_prompts import PROMPTS


async def run(cfg, port):
    import agent

    async with agent.connect(port) as session, httpx.AsyncClient(timeout=180, trust_env=False) as http:
        client = agent.Client(session, (await session.list_tools()).tools)
        print("TOOLS", list(client.tools))
        for i, prompt in enumerate(PROMPTS, 1):
            print(f"[{i}] {prompt}")
            try:
                calls = await agent.ask(client, http, "ollama", MODEL, DB, prompt)
                if not calls:
                    raise ValueError("No model tool call")
                with cfg.connection("postgres") as c:
                    found = c.execute(
                        "SELECT EXISTS(SELECT FROM pg_database WHERE datname=%s)", (DB,)
                    ).fetchone()[0]
                    if found != (i != 1):
                        raise ValueError("Database state differs from request")
                if i >= 3:
                    with cfg.connection(DB) as c:
                        if not c.execute("SELECT to_regclass('cohorts')").fetchone()[0]:
                            raise ValueError("Table missing")
                        if i >= 4 and not c.execute("SELECT to_regclass('results')").fetchone()[0]:
                            raise ValueError("Table missing")
            except Exception as exc:
                print("BASELINE STOP", i, repr(exc))
                return
            print("BASELINE CALL", i)


if __name__ == "__main__":
    with lab() as (cfg, port):
        asyncio.run(run(cfg, port))
