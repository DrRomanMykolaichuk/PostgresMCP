import asyncio
from types import SimpleNamespace

import pytest

import day5
from pgmcp.chat import Chat


@pytest.mark.parametrize("selected", ["public", "archive"])
def test_reader_snapshot_pins_schema(monkeypatch, selected):
    monkeypatch.setattr(day5, "state", {})
    day5.fresh()
    day5.state.update(db="practice2", guided=False, namespace=selected)
    client = SimpleNamespace(tools=["list_databases", "inspect_schema"])
    chat = Chat(client, None, "test", "practice2")

    async def call(self, tool, args):
        if tool == "list_databases":
            return {"databases": [{"name": "practice2", "exists": True}]}
        assert tool == "inspect_schema"
        assert args == {"database": "practice2", "schema": selected}
        return dict(
            selected_schema=selected,
            connected_database="practice2",
            server_port=5434,
            current_user="practice2_reader",
            inventory=[],
            columns={"rows": [["training_personnel", "BASE TABLE", "id", "integer", "YES"]]},
        )

    monkeypatch.setattr(day5.Client, "call", call)

    async def check():
        await day5.snapshot(client, chat)
        assert day5.state["dbUser"] == "practice2_reader"
        assert day5.state["tables"] == {"training_personnel": ["id integer"]}
        assert (await chat.arguments("inspect_schema", "Show tables"))["schema"] == selected

    asyncio.run(check())
