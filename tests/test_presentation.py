import asyncio
from unittest.mock import AsyncMock

from pgmcp.presentation import recommend, series, views


def test_database_status_counts():
    data = series(
        {
            "databases": [
                {"name": "active"},
                {"name": "other"},
                {"name": "postgres", "reason": "System"},
                {"name": "template0", "reason": "Template"},
                {"name": "template1", "reason": "Template"},
            ]
        },
        "active",
    )
    assert dict(data["rows"]) == {"Active": 1, "Available": 1, "System": 1, "Template": 2}
    assert views(data) == ["table", "bars", "columns"]


def test_restrict_charts():
    for value in (None, True, -2, "NaN", "abc"):
        assert views(dict(columns=["name", "value"], rows=[["A", value]])) == ["table"]
    assert views(dict(columns=["n", "v"], rows=[["A", 5]], truncated=True)) == ["table"]


def test_model_choices_and_fallback():
    data = dict(columns=["group", "mean"], rows=[["A", "22.0"], ["B", "7.8"]])
    chat = AsyncMock()
    chat.generate.return_value = {"view": "columns"}
    assert asyncio.run(recommend(chat, data)) == ("columns", "AI")
    chat.generate.return_value = {"view": "script"}
    assert asyncio.run(recommend(chat, data)) == ("bars", "Automatic fallback")
