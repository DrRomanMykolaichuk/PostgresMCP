"""Instructor-guided Ollama client. Every proposal is generated live, never loaded from the scripted demo."""

import json
import time
from decimal import Decimal, InvalidOperation

from pglast import ast, parse_sql
from pglast.visitors import Visitor
from psycopg import sql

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
        self.functions = set()

    def visit_FuncCall(self, ancestors, node):
        self.functions.add(node.funcname[-1].sval)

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
    if step.key in {"view", "compare"}:
        check(
            {"avg", "count"} <= tables.functions and "results" in tables.names,
            "Use AVG on the paired score difference and COUNT in the same grouped query on results.",
        )
    if step.key in {"all", "plan"}:
        check(
            not tables.functions
            and len(root.fromClause or ()) == 1
            and isinstance(root.fromClause[0], ast.RangeVar)
            and root.sortClause,
            "Read the view directly in group_id order. Do not use functions or subqueries.",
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
    if step.key in ("groups", "group_c"):
        values = root.selectStmt.valuesLists if root.selectStmt else None
        expected = ["A", "B"] if step.key == "groups" else ["C"]
        check(
            values
            and len(values) == len(expected)
            and all(
                len(row) == 1
                and isinstance(row[0], ast.A_Const)
                and getattr(row[0].val, "sval", None) == key
                for row, key in zip(values, expected)
            )
            and not root.onConflictClause,
            "Insert exactly the requested group identifiers in order: " + str(expected),
        )
    if step.key == "twenty":
        query = root.selectStmt
        sources = query.fromClause if query else None
        check(
            sources
            and len(sources) == 1
            and isinstance(sources[0], ast.RangeFunction)
            and len(sources[0].functions) == 1
            and sources[0].alias,
            "Use generate_series only as a table source in FROM with an alias for the integer column.",
        )
        func = sources[0].functions[0][0]
        check(
            isinstance(func, ast.FuncCall)
            and func.funcname[-1].sval == "generate_series"
            and [getattr(getattr(a, "val", None), "ival", None) for a in func.args or ()] == [11, 30]
            and not (
                query.whereClause
                or query.withClause
                or query.limitCount
                or query.larg
                or root.onConflictClause
            ),
            "Generate exactly the integers from 11 through 30 once.",
        )
        items = [t.val for t in query.targetList or ()]
        check(
            [c.name for c in root.cols or ()] == ["id", "group_id", "pre_test", "post_test"]
            and len(items) == 4
            and isinstance(items[0], ast.ColumnRef)
            and getattr(getattr(items[1], "val", None), "sval", None) == "C"
            and all(
                isinstance(expr, ast.A_Expr)
                and expr.name[0].sval == "+"
                and expr.lexpr == items[0]
                and getattr(getattr(expr.rexpr, "val", None), "ival", None) == offset
                for expr, offset in zip(items[2:], (30, 40))
            ),
            "In order, insert the series column, literal C, that column plus 30 and that column plus 40.",
        )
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
            and not root.fromClause,
            "Update only post_test to the numeric value requested",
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
    if step.key == "twenty":
        return (
            {
                "group_id": list("ABCDEFGHIJKLMNOPQRSTUVWXYZ"),
                "first_id": int,
                "last_id": int,
                "pre_offset": int,
                "post_offset": int,
            },
            "Extract the group letter, the inclusive first and last IDs, and the two amounts added to each ID for pre and post scores. Write the numbers as digits only.",
        )
    hint = {
        "CreateStmt": "Write a single CREATE TABLE statement. Use the exact column names and order requested.",
        "InsertStmt": "Use one PostgreSQL INSERT statement with an explicit column list. For series use an INSERT with SELECT and a named generate_series column.",
        "ViewStmt": "Write one CREATE VIEW statement. Name the two aggregates using AS.",
        "UpdateStmt": "Write a single PostgreSQL UPDATE with a WHERE clause matching the single integer id. Do not include RETURNING.",
        "SelectStmt": "Return one PostgreSQL SELECT with exactly the columns requested.",
        "Explain": "Return only a SELECT. The server adds EXPLAIN.",
    }[step.kind]
    if step.key in {"view", "compare"}:
        hint += " Use COUNT for sample size and AVG applied to the subtraction of the two score columns. Group by group_id. Return plain columns, no JSON functions."
    if step.key == "group_c":
        hint = "Add exactly ONE new row using a single VALUES tuple. The existing rows must not be inserted again."
    if step.key in {"all", "plan"}:
        hint = "Write a simple PostgreSQL SELECT of the requested columns directly from the view with ORDER BY. Return plain columns. No JSON functions, no aggregation, no subqueries, no EXPLAIN. The server handles the output format."
    if step.key == "gap":
        hint += (
            " Subtract two parenthesized scalar subqueries. Do not use joins, CTEs or JSON functions."
        )
    if step.kind == "CreateStmt":
        context = "The parent table is cohorts with text key group_id." if step.key == "results" else ""
    else:
        context = "Current table definitions: " + (VIEW if step.target == "learning_gains" else SCHEMA)
    return {
        "statement": None
    }, f"{hint} {context} Use plain SQL, no comments, no Markdown, no transaction commands."


async def generate(http, model, system, prompt, fields):
    props = {
        k: {"type": "integer"}
        if v is int
        else {"type": "number"}
        if v is float
        else {"type": "string", **({"enum": v} if v else {})}
        for k, v in fields.items()
    }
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
        isinstance(proposal, dict) and proposal.keys() == fields.keys(),
        "Missing or extra fields in Ollama response",
    )
    for key, rule in fields.items():
        value = proposal[key]
        if rule is int:
            check(type(value) is int, f"Expected an integer for {key}")
        elif rule is float:
            check(
                type(value) in (int, float) and Decimal(str(value)).is_finite(),
                f"Expected a number for {key}",
            )
        else:
            check(
                isinstance(value, str) and value.strip() and (not rule or value in rule),
                f"Expected valid nonempty text for {key}",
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
    if step.key == "twenty":
        # The model extracts the batch parameters. The client builds one bounded INSERT.
        group = proposal["group_id"]
        params = tuple(int(proposal[k]) for k in ("first_id", "last_id", "pre_offset", "post_offset"))
        check(
            group == "C" and params == (11, 30, 30, 40),
            "Check group, first and last IDs and both offsets",
        )
        first, last, pre, post = params
        statement = (
            sql.SQL(
                "INSERT INTO results(id, group_id, pre_test, post_test) "
                "SELECT i, {}, i + {}, i + {} FROM generate_series({}, {}) AS s(i)"
            )
            .format(*(sql.Literal(v) for v in (group, pre, post, first, last)))
            .as_string()
        )
        print("CLIENT | Generated batch SQL from validated Ollama parameters")
    else:
        statement = proposal["statement"]
    statement = validate_sql(step, statement)
    if step.kind in {"SelectStmt", "Explain"}:
        return ("query" if step.kind == "SelectStmt" else "explain"), {**base, "statement": statement}
    statements = [statement]
    if step.kind == "UpdateStmt":
        # A separate read in the same transaction shows the value even in rollback mode.
        statements.append("SELECT id, post_test FROM results WHERE id = 10")
    return "transaction", {**base, "statements": statements, "commit": step.key != "preview"}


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
            check(
                data["results"][-1].get("rows") == [[10, 58 if key == "restore" else 68]],
                "Unexpected changed row",
            )


def check_gap(data, expected):
    rows = data["rows"]
    check(
        len(rows) == 1 and len(rows[0]) == 1 and Decimal(str(rows[0][0])) == Decimal(expected),
        "Expected the signed A minus B difference",
    )


def ranked_gains(rows):
    # Keep n out of the ranking. The most numerous group can have a lower gain.
    gains = [(g, Decimal(str(gain))) for g, _, gain in rows]
    return sorted(gains, key=lambda item: item[1], reverse=True)


async def interpret(http, model, prompt, evidence):
    gains = ranked_gains(evidence["group_id, n, mean_gain"])
    difference = Decimal(str(evidence["A minus B"]))
    facts = "Mean gain in descending order: " + ", ".join(
        f"group {g} = {v.normalize():f}" for g, v in gains
    )
    facts += f". The measured difference A minus B is {difference.normalize():f} points."
    facts += " Recorded difference: " + json.dumps({"difference": float(difference)})
    print("MCP evidence for interpretation |", facts)
    system = (
        "Explain the verified measurements. "
        + facts
        + " The first group in this ranking has the highest mean gain. Copy its letter into leader. Copy the given difference as digits with a decimal point. Use one short sentence about this sample."
    )
    for attempt in range(2):
        try:
            report = await generate(
                http,
                model,
                system,
                prompt,
                {"leader": [g for g, _ in gains], "difference": float, "sentence": None},
            )
            print("OLLAMA interpretation", json.dumps(report, ensure_ascii=True))
            check(
                report["leader"] == gains[0][0] and Decimal(str(report["difference"])) == difference,
                "Unverified interpretation. Check model wording against the rows.",
            )
            return
        except (ValueError, InvalidOperation):
            if attempt:
                raise
            print("Rejected interpretation. Retrying only the explanation.")
            direction = "positive" if difference > 0 else "negative" if difference < 0 else "zero"
            system += (
                f" Copy the {direction} number in the recorded JSON field without recalculating it."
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
    evidence = {}
    interpretation = "Which of A, B and C had the largest mean gain? Report the measured gap in score points for A relative to B. Describe this sample only."
    for number, step in enumerate(steps, 1):
        prompt = step.prompt
        print(f"\n[{number}/{len(steps)}] {step.key} | {prompt}", flush=True)
        if step.kind == "UpdateStmt":
            print(
                "Operator policy:",
                "ROLLBACK" if step.key == "preview" else "COMMIT",
                "| client will read the row before finishing the transaction.",
            )
        if pause:
            user = input("Enter to send, type your own wording or /quit > ").strip()
            if user == "/quit":
                return
            prompt = user or prompt
        t = time.monotonic()
        fields, system = request_spec(step, db)
        for attempt in range(1, 3):
            read = step.kind in ("SelectStmt", "Explain")
            try:
                proposal = await generate(http, model, system, prompt, fields)
                print("OLLAMA", json.dumps(proposal, ensure_ascii=True), flush=True)
                tool, args = to_call(step, db, proposal)
                if read:
                    data = await client.call(tool, args)
                    verify(step, db, data)
                break
            except (ValueError, InvalidOperation) as exc:
                if attempt == 2:
                    raise
                print("Retrying proposal. No write executed:", str(exc))
                system += " Fix this error: " + str(exc)[:160]
        if not read:
            # Never retry a write, especially after rejection, timeout or a lost response.
            data = await client.call(tool, args)
            verify(step, db, data)
        if step.key == "all":
            evidence["group_id, n, mean_gain"] = data["rows"]
        if step.key == "gap":
            evidence["A minus B"] = data["rows"][0][0]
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
    print("\n[Interpretation]", interpretation)
    await interpret(http, model, interpretation, evidence)
    print(
        f"DAY 5 PASS | {len(steps)} database prompts + interpretation | {time.monotonic() - started:.1f}s | descriptive results only"
    )
