"""The lecturer's prompts. There are no SQL answers in this lesson plan."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Step:
    key: str
    prompt: str
    kind: str
    target: str = ""


def lesson(database):
    role = "client_" + database + "_reviewer"
    return [
        Step(
            "discover",
            "List the databases I can use and show which already exist.",
            "catalog",
            "list_databases",
        ),
        Step("create", f"Create a new database named {database}.", "catalog", "create_database"),
        Step(
            "cohorts",
            "Create a table named cohorts with just one column, group_id. It is a text primary key.",
            "CreateStmt",
            "cohorts",
        ),
        Step(
            "results",
            "Create the results table. Use id as an integer primary key, group_id as a required text foreign key referencing cohorts(group_id), and pre_test and post_test as required integer scores.",
            "CreateStmt",
            "results",
        ),
        Step(
            "inspect",
            "Inspect the public schema. Show the columns and the foreign key linking the two tables.",
            "catalog",
            "inspect_schema",
        ),
        Step(
            "groups",
            "Add the two group identifiers A and B to cohorts. Save both together.",
            "InsertStmt",
            "cohorts",
        ),
        Step("load", "Import scores.csv into the results table.", "import"),
        Step(
            "compare",
            "For each group in results, show group_id, number of participants and average learning gain, in that order. Gain is post_test minus pre_test. Sort by group_id.",
            "SelectStmt",
            "results",
        ),
        Step(
            "view",
            "Create a view called learning_gains from results. Group by group_id. Give it three columns in order: group_id, the row count named n, and the average of post_test minus pre_test named mean_gain.",
            "ViewStmt",
            "learning_gains",
        ),
        Step(
            "gap",
            "Using the learning_gains view, calculate a single number: mean_gain for A minus mean_gain for B. Use a separate scalar subquery for each group.",
            "SelectStmt",
            "learning_gains",
        ),
        Step(
            "preview",
            "In results, set post_test to 68 only for the row with id 10.",
            "UpdateStmt",
            "results",
        ),
        Step(
            "save",
            "In results, set post_test to 68 only for the row with id 10.",
            "UpdateStmt",
            "results",
        ),
        Step(
            "restore",
            "In results, set post_test to 58 only for the row with id 10.",
            "UpdateStmt",
            "results",
        ),
        Step("group_c", "Insert one new row into cohorts. Its group_id is C.", "InsertStmt", "cohorts"),
        Step(
            "twenty",
            "Add twenty synthetic rows to results for group C only. Use generate_series for integers from 11 through 30 with the column alias i. Set id to i, group_id to the text C, pre_test to i plus 30 and post_test to i plus 40.",
            "InsertStmt",
            "results",
        ),
        Step(
            "all",
            "Read group_id, n and mean_gain in that order for every group from learning_gains, sorted by group_id.",
            "SelectStmt",
            "learning_gains",
        ),
        Step(
            "role", f"Create the non-login role {role}. Do not grant access yet.", "role", "create_role"
        ),
        Step(
            "grant",
            f"Give the existing role {role} read-only access to tables in the public schema.",
            "role",
            "grant_reader",
        ),
        Step(
            "plan",
            "Show the execution plan for reading all rows from learning_gains in group_id order, without executing the query.",
            "Explain",
            "learning_gains",
        ),
    ]
