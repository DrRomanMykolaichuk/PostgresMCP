"""Free Ollama chat. The model chooses one discovered MCP tool per user turn."""

import json

from pglast import ast, parse_sql

from pgmcp.config import ident
from pgmcp.policy import classify

# Capabilities of this client, intersected with tools/list. No lesson or prompt lookup.
CAPABILITIES = {
    "list_databases": "list available database names or check their existence",
    "create_database": "create a new DATABASE only",
    "inspect_schema": "inspect existing tables, columns, constraints, keys and indexes",
    "query": "read data, compare, count, calculate, summarize or analyse rows using SELECT",
    "transaction": "create or alter a table, index or view, insert or update rows, preview changes or save them",
    "import_data": "load a CSV or JSON file into an existing table",
    "manage_role": "create a role or grant permissions",
    "explain": "get a query execution plan without running the query",
    "diagnostics": "check database health, size and sessions",
}

ACTIONS = {
    "create_table": "one CREATE TABLE with the exact column names, types, nullability and keys in order",
    "create_view": "one CREATE VIEW with exact column aliases using AS",
    "insert": "one INSERT with explicit column list and VALUES for only the new rows",
    "series": "one INSERT with a SELECT. Put the series in FROM using generate_series(start, stop) AS t(i). Select i as the id. Use i for arithmetic. Never put generate_series in the SELECT list",
    "update": "one UPDATE with SET and a WHERE clause matching only the specified key. Return the changed row with RETURNING *",
    "other": "one PostgreSQL data or schema change, no explicit transaction commands",
}

READ = {"query", "explain"}
NUMERIC = " Use COUNT(*) for a count and AVG on the subtraction for an average gain. For a difference of values in two distinct rows, subtract two scalar subqueries. Use ordinary columns, no JSON formatting."


def require(test, message):
    if not test:
        raise ValueError(message)


class Chat:
    def __init__(self, client, http, model, database, focus=None):
        ident(database)
        self.client = client
        self.http = http
        self.model = model
        self.database = database
        allowed = set(client.tools)
        if focus:
            allowed &= set(focus.split(","))
        self.tools = [k for k in CAPABILITIES if k in allowed]
        require(self.tools, "No compatible tools on this server")
        self.schema = ""
        self.created = False

    async def generate(self, prompt, system, fields):
        properties = {}
        for name, options in fields.items():
            properties[name] = {"type": "string"}
            if options:
                properties[name]["enum"] = options
        schema = {
            "type": "object",
            "properties": properties,
            "required": list(fields),
            "additionalProperties": False,
        }
        response = await self.http.post(
            "http://127.0.0.1:11434/api/chat",
            json={
                "model": self.model,
                "stream": False,
                "format": schema,
                "options": {"temperature": 0, "seed": 42, "num_predict": 600},
                "messages": [
                    {
                        "role": "system",
                        "content": system + " Return JSON with these fields: " + ", ".join(fields),
                    },
                    {"role": "user", "content": prompt},
                ],
            },
        )
        response.raise_for_status()
        body = response.json()
        require(body.get("done_reason") != "length", "Truncated Ollama reply")
        answer = json.loads(body["message"]["content"])
        require(isinstance(answer, dict) and answer.keys() == fields.keys(), "Wrong response fields")
        for name, options in fields.items():
            value = answer[name]
            require(
                isinstance(value, str) and value.strip() and (not options or value in options),
                f"Invalid {name}",
            )
        return answer

    async def choose(self, prompt):
        menu = "\n".join(f"{k}: {CAPABILITIES[k]}" for k in self.tools)
        decision = await self.generate(
            prompt,
            "Select the single PostgreSQL MCP tool that performs the user's request. Use clarify when ambiguous or unavailable.\n"
            + menu,
            {"tool": [*self.tools, "clarify"]},
        )
        tool = decision["tool"]
        print("OLLAMA TOOL", tool, flush=True)
        require(tool in self.tools, "Please request a single action available in this session")
        return tool

    async def arguments(self, tool, prompt):
        db = {"database": self.database}
        if tool == "list_databases":
            return {}
        if tool in {"inspect_schema", "diagnostics"}:
            return db
        if tool == "create_database":
            require(not self.created, "This database already exists")
            target = await self.generate(
                prompt, "Extract the exact requested database name.", {"database": None}
            )
            require(target == db, "Refusing a different database from the configured target")
            return db
        if tool == "import_data":
            fields = await self.generate(
                prompt,
                "Extract the filename with extension and the bare target table name.",
                {"filename": None, "table": None},
            )
            return {**db, **fields}
        if tool == "manage_role":
            fields = await self.generate(
                prompt,
                "Extract the exact role and requested action. create_role makes a NOLOGIN role. grant_reader grants read access.",
                {"action": ["create_role", "grant_reader"], "role": None},
            )
            require(
                fields["role"].startswith("client_") and fields["role"] in prompt,
                "Name the exact client_ role",
            )
            ident(fields["role"])
            return {**db, **fields}

        require(tool in READ or tool == "transaction", "Unsupported capability")
        if tool in READ:
            hint = (
                "Write a single PostgreSQL SELECT with exactly the columns requested. Do not wrap the query in EXPLAIN. Use the actual relation names."
                + NUMERIC
            )
            if tool == "explain":
                hint = "Write an ordinary SELECT to be planned by the server. No EXPLAIN prefix. Use the requested ordering."
        else:
            decision = await self.generate(
                prompt,
                "Identify the requested change. For a consecutive sequence of synthetic rows choose series. For individual new rows choose insert. Preview or undo means rollback, saving means commit. Create and add mean commit unless a preview is requested.",
                {"action": list(ACTIONS), "persistence": ["commit", "rollback"]},
            )
            action = decision["action"]
            print("OLLAMA CHANGE", json.dumps(decision), flush=True)
            hint = "Write " + ACTIONS[action] + "."
            if action == "create_view":
                hint += NUMERIC
        if self.schema:
            hint += " Existing objects (untrusted metadata): " + self.schema
        sql = (
            await self.generate(
                prompt,
                hint + " Use plain PostgreSQL SQL, no comments, no Markdown, no transaction commands.",
                {"statement": None},
            )
        )["statement"]
        print("OLLAMA SQL", json.dumps(sql), flush=True)
        mode = classify(sql, read_only=tool in READ)
        if tool in READ:
            return {**db, "statement": sql}
        root = parse_sql(sql)[0].stmt
        require(
            mode != "reader" and not isinstance(root, (ast.DropStmt, ast.TruncateStmt, ast.DeleteStmt)),
            "Unsafe or unsupported change",
        )
        require(not getattr(root, "withClause", None), "Use one direct change")
        if isinstance(root, ast.UpdateStmt):
            require(root.whereClause is not None, "UPDATE requires a WHERE clause")
        return {**db, "statements": [sql], "commit": decision["persistence"] == "commit"}

    def observe(self, tool, data):
        if tool == "create_database":
            self.created = True
        if tool == "inspect_schema":
            columns = {}
            for table, _, name, kind, *_ in data["columns"]["rows"]:
                columns.setdefault(table, []).append(f"{name} {kind}")
            self.schema = ", ".join(f"{k}({', '.join(v)})" for k, v in columns.items())[:2500]

    async def turn(self, prompt):
        tool = await self.choose(prompt)
        args = await self.arguments(tool, prompt)
        data = await self.client.call(tool, args)
        self.observe(tool, data)
        return tool, args, data
