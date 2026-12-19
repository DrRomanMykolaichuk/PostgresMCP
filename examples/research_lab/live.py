"""Instructor-guided Ollama client. Every proposal is generated live, never loaded from the scripted demo."""

import json
import time
from decimal import Decimal

from pglast import ast, parse_sql
from pglast.visitors import Visitor

from pgmcp.config import ident
from pgmcp.policy import classify

from .prompts import lesson

CATALOG = ["list_databases", "create_database", "inspect_schema"]
SCHEMA = "cohorts(group_id text primary key), results(id integer primary key, group_id text, pre_test integer, post_test integer)."
VIEW = "learning_gains(group_id text, n bigint, mean_gain numeric)."


def check(ok, message):
    if not ok:
        raise ValueError(message)


class Relations(Visitor):
    def __init__(self):
        self.names = set()

    def visit_RangeVar(self, ancestors, node):
        check(node.schemaname in (None, "public"), "Use public only")
        self.names.add(node.relname)


def validate_sql(step, statement):
    """Constrain the classroom operation, separately from server-side policy and confirmation."""
    read = step.kind in {"SelectStmt", "Explain"}
    classify(statement, read_only=read)
    root = parse_sql(statement)[0].stmt
    check(type(root).__name__ == ("SelectStmt" if read else step.kind), f"Expected {step.kind}")
    tables = Relations()
    tables(root)
    check(
        step.target in tables.names and tables.names <= {"cohorts", "results", "learning_gains"},
        f"Use the intended relation {step.target}",
    )
    if not read:
        rel = root.view if step.kind == "ViewStmt" else root.relation
        check(rel.relname == step.target, "Unexpected target")
        check(not getattr(root, "withClause", None), "Use one direct write")
    if step.kind == "CreateStmt":
        expected = ["group_id"] if step.key == "cohorts" else ["id", "group_id", "pre_test", "post_test"]
        check(
            [c.colname for c in root.tableElts if isinstance(c, ast.ColumnDef)] == expected,
            f"Expected columns in order {expected}",
        )
        check("PRIMARY KEY" in statement.upper(), "Missing primary key")
        if step.key == "results":
            check("cohorts" in tables.names, "Missing reference to cohorts")
    if step.kind == "UpdateStmt":
        w = root.whereClause
        check(
            isinstance(w, ast.A_Expr)
            and w.name[0].sval == "="
            and isinstance(w.lexpr, ast.ColumnRef)
            and w.lexpr.fields[-1].sval == "id"
            and isinstance(w.rexpr, ast.A_Const)
            and getattr(w.rexpr.val, "ival", None) == 10,
            "Filter only by numeric id 10",
        )
        check(
            len(root.targetList) == 1
            and root.targetList[0].name == "post_test"
            and getattr(getattr(root.targetList[0].val, "val", None), "ival", None)
            == (58 if step.key == "restore" else 68)
            and root.returningClause
            and not root.fromClause,
            "Update only post_test and return id, post_test",
        )
    return statement


def request_spec(step, db):
    if step.kind == "catalog":
        return (
            {"tool": CATALOG},
            f"Choose the correct tool for database {db}. Listing shows existence. Creating provisions a new database. Inspection shows tables and keys.",
        )
    if step.kind == "role":
        return (
            {"action": ["create_role", "grant_reader"], "role": None},
            "Extract the exact role and requested action. create_role makes a NOLOGIN role. grant_reader grants read access.",
        )
    if step.kind == "import":
        return {
            "filename": None,
            "table": None,
        }, "Extract the filename with extension and the bare target table name."
    hint = {
        "CreateStmt": "Write a single CREATE TABLE statement. Use the exact column names and order requested.",
        "InsertStmt": "Use one PostgreSQL INSERT statement with an explicit column list. For series use an INSERT with SELECT and a named generate_series column.",
        "ViewStmt": "Write one CREATE VIEW statement. Name the two aggregates using AS.",
        "UpdateStmt": "Return only a single UPDATE statement with RETURNING id, post_test. Transaction control is external.",
        "SelectStmt": "Return one PostgreSQL SELECT with exactly the columns requested.",
        "Explain": "Return only a SELECT. The server adds EXPLAIN.",
    }[step.kind]
    if step.kind == "CreateStmt":
        context = "The parent table is cohorts with text key group_id." if step.key == "results" else ""
    else:
        context = "Current table definitions: " + (VIEW if step.target == "learning_gains" else SCHEMA)
    return {
        "statement": None
    }, f"{hint} {context} Use plain SQL, no comments, no Markdown, no transaction commands."


async def generate(http, model, system, prompt, fields):
    props = {k: {"type": "string", **({"enum": v} if v else {})} for k, v in fields.items()}
    schema = {
        "type": "object",
        "properties": props,
        "required": list(props),
        "additionalProperties": False,
    }
    reply = await http.post(
        "http://127.0.0.1:11434/api/chat",
        json={
            "model": model,
            "stream": False,
            "format": schema,
            "options": {"temperature": 0, "seed": 42, "num_predict": 420},
            "messages": [
                {
                    "role": "system",
                    "content": system + " Return JSON with these fields: " + ", ".join(fields),
                },
                {"role": "user", "content": prompt},
            ],
        },
    )
    reply.raise_for_status()
    response = reply.json()
    check(response.get("done_reason") != "length", "Ollama truncated the response")
    proposal = json.loads(response["message"]["content"])
    check(
        isinstance(proposal, dict)
        and proposal.keys() == fields.keys()
        and all(
            isinstance(v, str) and v.strip() and (not fields[k] or v in fields[k])
            for k, v in proposal.items()
        ),
        "Unexpected model response",
    )
    return proposal


def to_call(step, db, proposal):
    base = {"database": db}
    if step.kind == "catalog":
        check(proposal["tool"] == step.target, "Wrong catalog operation")
        return step.target, {} if step.target == "list_databases" else base
    if step.kind == "role":
        check(
            proposal == {"action": step.target, "role": "client_" + db + "_reviewer"},
            "Unexpected permission change",
        )
        return "manage_role", {**base, **proposal}
    if step.kind == "import":
        check(
            proposal == {"filename": "scores.csv", "table": "results"}, "Unexpected file or target table"
        )
        return "import_data", {**base, **proposal}
    statement = validate_sql(step, proposal["statement"])
    if step.kind in {"SelectStmt", "Explain"}:
        return ("query" if step.kind == "SelectStmt" else "explain"), {**base, "statement": statement}
    return "transaction", {**base, "statements": [statement], "commit": step.key != "preview"}


def verify(step, db, data):
    key = step.key
    if key == "discover":
        check(
            data["mode"] == "administrator" and {"name": db, "exists": False} in data["databases"],
            "Start an administrator server with a fresh allowed database name.",
        )
    elif key == "create":
        check(data.get("created") == db, "The database was not created")
    elif key == "inspect":
        check(
            any(
                r[0] == "results" and "FOREIGN KEY (group_id)" in r[2] and "cohorts" in r[2]
                for r in data["constraints"]["rows"]
            ),
            "Missing foreign key",
        )
    elif key == "load":
        check(data["inserted"] == 10, "Expected 10 synthetic records")
    elif key in {"compare", "all"}:
        expected = [("A", 5, Decimal("22")), ("B", 5, Decimal("7.8"))]
        if key == "all":
            expected.append(("C", 20, Decimal("10")))
        check(
            [(g, n, Decimal(str(v))) for g, n, v in data["rows"]] == expected,
            "Group aggregates do not match",
        )
    elif key == "gap":
        check_gap(data, "14.2")
    elif key in ("role", "grant"):
        check(data.get("action") == step.target, "Unexpected role result")
    elif key == "plan":
        check(data["rows"] and "Plan" in str(data["rows"]), "Expected a query plan")
    else:
        check(data["committed"] == (key != "preview"), "Incorrect commit state")
        row = data["results"][0]
        if key in {"groups", "group_c", "twenty"}:
            check(
                row.get("affected") == {"groups": 2, "group_c": 1, "twenty": 20}[key],
                "Unexpected insert count",
            )
        if step.kind == "UpdateStmt":
            check(row.get("rows") == [[10, 58 if key == "restore" else 68]], "Unexpected changed row")


def check_gap(data, expected):
    rows = data["rows"]
    check(
        len(rows) == 1 and len(rows[0]) == 1 and Decimal(str(rows[0][0])) == Decimal(expected),
        "Expected the signed A minus B difference",
    )


async def run_lesson(client, http, model, db, *, pause=True, observer=None):
    ident(db)
    check(len(db) <= 47, "Use a shorter lab name")
    started = time.monotonic()
    steps = lesson(db)
    print(f"DAY 5 | live Ollama {model} | {db} | synthetic data | guided mode")
    print("The model proposes parameters or SQL. The lesson fixes the target and the commit policy.")
    info = await client.call("list_databases", {})
    verify(steps[0], db, info)
    gap_args = None
    for number, step in enumerate(steps, 1):
        prompt = step.prompt
        print(f"\n[{number}/{len(steps)}] {step.key} | {prompt}", flush=True)
        if pause:
            user = input("Enter to send, type your own wording or /quit > ").strip()
            if user == "/quit":
                return
            prompt = user or prompt
        t = time.monotonic()
        fields, system = request_spec(step, db)
        for attempt in range(1, 3):
            try:
                proposal = await generate(http, model, system, prompt, fields)
                print("OLLAMA", json.dumps(proposal, ensure_ascii=True), flush=True)
                tool, args = to_call(step, db, proposal)
                break
            except ValueError as exc:
                if attempt == 2:
                    raise
                print("Rejected before execution:", str(exc))
                system += " Correct the prior format error: " + str(exc)[:160]
        data = await client.call(tool, args)
        verify(step, db, data)
        if step.key == "gap":
            gap_args = args
        if step.kind == "UpdateStmt":
            print("Recheck the earlier model query in a fresh transaction")
            check_gap(await client.call("query", gap_args), "12.2" if step.key == "save" else "14.2")
        if observer:
            observer(step, proposal, data)
        print(
            f"PASS {number:02d} {step.key} | {time.monotonic() - t:.1f}s | proposal {attempt}",
            flush=True,
        )
    print(
        f"DAY 5 PASS | {len(steps)} prompts | {time.monotonic() - started:.1f}s | descriptive results only"
    )
