"""The independent demo check must reject plausible but incorrect results."""

import copy

import pytest

from pgmcp.operations import Operations
from tests import test_postgres
from tests.simple_live import check_selection, expected_selections, verify_demo

cluster = test_postgres.cluster


@pytest.fixture
def demo_data(cluster):
    cfg, _ = cluster
    database = "simple_lab"
    cfg.databases.append(database)
    operations = Operations(cfg, "administrator", lambda _: True)
    operations.create_database(database)
    try:
        operations.transaction(
            database,
            [
                "CREATE TABLE cohorts(group_id text PRIMARY KEY)",
                "CREATE TABLE results(id integer PRIMARY KEY,group_id text NOT NULL "
                "REFERENCES cohorts(group_id),pre_test integer NOT NULL,post_test integer NOT NULL)",
                "INSERT INTO cohorts VALUES ('A'),('B')",
            ],
            True,
        )
        operations.import_data(database, "results", "scores.csv")
        yield cfg, database, operations
    finally:
        operations.drop_database(database)
        cfg.databases.remove(database)


def test_short_data_check_accepts_only_complete_lab(demo_data):
    cfg, database, _ = demo_data
    summary = verify_demo(cfg, database)
    assert summary["rows"] == 10 and summary["database"] == database


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE results SET pre_test=pre_test+1,post_test=post_test+1 WHERE id=1",
        "ALTER TABLE results DROP CONSTRAINT results_group_id_fkey",
        "ALTER TABLE results ALTER COLUMN pre_test DROP NOT NULL",
        "INSERT INTO cohorts VALUES ('C')",
    ],
)
def test_verifier_rejects_wrong_rows_or_schema_even_with_same_means(demo_data, change):
    cfg, database, operations = demo_data
    operations.transaction(database, [change], True)
    with pytest.raises(ValueError):
        verify_demo(cfg, database)


def test_query_check_rejects_wrong_filter_order_and_truncation():
    expected = expected_selections()
    correct = {"columns": ["id", "group_id", "gain"], "rows": expected["rank"]}
    check_selection("rank", correct, expected)
    wrong_order = copy.deepcopy(correct)
    wrong_order["rows"][0], wrong_order["rows"][1] = wrong_order["rows"][1], wrong_order["rows"][0]
    with pytest.raises(ValueError, match="returned rows"):
        check_selection("rank", wrong_order, expected)
    with pytest.raises(ValueError, match="truncated"):
        check_selection("rank", {**correct, "truncated": True}, expected)
    incomplete = {"columns": ["id", "group_id", "gain"], "rows": expected["filter"][:-1]}
    with pytest.raises(ValueError, match="returned rows"):
        check_selection("filter", incomplete, expected)
