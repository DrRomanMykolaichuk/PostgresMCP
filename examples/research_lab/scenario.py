"""A repeatable Day 5 script using only public MCP tools and synthetic data."""

SCHEMA = [
    "CREATE TABLE cohorts (group_id text PRIMARY KEY, label text NOT NULL)",
    "CREATE TABLE results (id integer PRIMARY KEY, group_id text NOT NULL REFERENCES cohorts(group_id), "
    "pre_test integer NOT NULL CHECK(pre_test BETWEEN 0 AND 100), "
    "post_test integer NOT NULL CHECK(post_test BETWEEN 0 AND 100))",
    "INSERT INTO cohorts VALUES ('A','Group A'),('B','Group B')",
    "CREATE INDEX results_cohort_idx ON results(group_id)",
]
SUMMARY = """CREATE VIEW learning_gains AS
SELECT group_id, count(*) AS n, round(avg(post_test-pre_test),1) AS mean_gain
FROM results GROUP BY group_id"""
READ = "SELECT group_id,n,mean_gain FROM learning_gains ORDER BY group_id"
COMPARE = """SELECT a.mean_gain - b.mean_gain AS difference_ab
FROM learning_gains a CROSS JOIN learning_gains b
WHERE a.group_id='A' AND b.group_id='B'"""
ADD_C = [
    "INSERT INTO cohorts VALUES ('C','Synthetic group C')",
    "INSERT INTO results SELECT 10+i,'C',40+i,50+i FROM generate_series(1,20) AS t(i)",
]


async def demo(call, db, extended=False, step=False):
    async def do(label, tool, **params):
        print("\n>>", label, flush=True)
        if step:
            input("Enter to call the tool > ")
        return await call(tool, {"database": db, **params})

    print("SCRIPTED MCP DEMO | synthetic data | no model")
    info = await call("list_databases", {})
    if info["mode"] != "administrator":
        raise ValueError("Start the HTTP server with --mode administrator")
    if not any(x["name"] == db and not x["exists"] for x in info["databases"]):
        raise ValueError("Select an unused allowlisted database. No data will be overwritten.")
    await do("Create an empty database", "create_database")
    await do(
        "Build two related tables, constraints and an index",
        "transaction",
        statements=SCHEMA,
        commit=True,
    )
    await do("Inspect the foreign key", "inspect_schema")
    imported = await do(
        "Load ten synthetic measurements", "import_data", table="results", filename="scores.csv"
    )
    if imported["inserted"] != 10:
        raise ValueError("Unexpected fixture size. Inspect the staged file.")
    await do("Publish a view", "transaction", statements=[SUMMARY], commit=True)
    before = await do("Predict A and B", "query", statement=READ)
    gap = await do("Check A minus B", "query", statement=COMPARE)
    if before["rows"] != [["A", 5, "22.0"], ["B", 5, "7.8"]] or gap["rows"] != [["14.2"]]:
        raise ValueError("Unexpected baseline. Inspect data and view.")
    update = "UPDATE results SET post_test=68 WHERE id=10 AND post_test=58 RETURNING id,post_test"
    for persist, expected in [(False, "14.2"), (True, "12.2")]:
        await do(
            "Change one result | " + ("COMMIT" if persist else "ROLLBACK"),
            "transaction",
            statements=[update],
            commit=persist,
        )
        check = await do("Read committed values again", "query", statement=COMPARE)
        if check["rows"] != [[expected]]:
            raise ValueError("Unexpected difference after update")
    await do(
        "Return the teaching fixture to baseline",
        "transaction",
        statements=["UPDATE results SET post_test=58 WHERE id=10 AND post_test=68"],
        commit=True,
    )
    final = await do("Verify the original rows", "query", statement=READ)
    if final["rows"] != before["rows"]:
        raise ValueError("Baseline was not restored")
    if extended:
        await do("Add 20 synthetic records for C", "transaction", statements=ADD_C, commit=True)
        groups = await do("Query the unchanged view", "query", statement=READ)
        if groups["rows"] != before["rows"] + [["C", 20, "10.0"]]:
            raise ValueError("Group C check failed")
        role = "client_" + db + "_reviewer"
        await do("Create a non-login group role", "manage_role", action="create_role", role=role)
        await do("Grant read access", "manage_role", action="grant_reader", role=role)
        await do("Review the plan", "explain", statement=READ)
    print("\nPASS | A - B: 14.2 -> 14.2 -> 12.2 -> 14.2 | descriptive only")
