import asyncio

import httpx
import pytest

import day5


def test_catalog_and_scope(monkeypatch):
    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, statement):
            assert "pg_database" in statement
            return self

        def fetchall(self):
            return [
                ("postgres", False, True, True),
                ("template1", True, True, True),
                ("blocked", False, True, False),
                ("offline", False, False, True),
                ("Lab A", False, True, True),
                ("other", False, True, True),
            ]

    monkeypatch.setattr(day5.WebConfig, "connection", lambda self, db: Connection())
    monkeypatch.setattr(day5, "state", {})
    day5.fresh()
    cfg = day5.WebConfig("127.0.0.1", 55432, ["Lab A"], {})
    catalog = cfg.database_inventory()
    assert [x["name"] for x in catalog if x["selectable"]] == ["Lab A", "other"]
    for db in ("postgres", "blocked", "offline", "template1", "missing"):
        with pytest.raises(ValueError):
            day5.select_target(catalog, db)
    day5.state.update(result={"rows": [[1]]}, answer="previous", tables={"old": []})
    day5.select_target(catalog, "Lab A")
    assert day5.state["db"] == "Lab A"
    assert not any(day5.state[k] for k in ("result", "answer", "tables", "guided"))
    assert cfg.check("Lab A") == "Lab A"
    with pytest.raises(ValueError):
        cfg.check("other")


def test_stale_tab_cannot_submit(monkeypatch):
    monkeypatch.setattr(day5, "state", dict(day5.state, db="second", busy=False))

    async def check():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=day5.app), base_url=day5.URL
        ) as client:
            result = await client.post(
                "/",
                headers={"origin": day5.URL, "x-lab": day5.KEY},
                json={"action": "ask", "active": "first", "prompt": "Create a table"},
            )
            assert "Active database changed" in result.json()["error"]
            assert not day5.state["busy"]

    asyncio.run(check())
