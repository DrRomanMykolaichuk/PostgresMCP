"""MCP surface shared by the HTTP and stdio transports."""

import csv
import functools
import hashlib
import io
import json
import os
import re
import subprocess
import threading
import time
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

import psycopg
from mcp.server.fastmcp.exceptions import ToolError
from psycopg import sql

from .config import HOME, MODES, Config, executable, ident, private, secret
from .policy import classify

AUDIT_LOCK = threading.Lock()
MAX_IMPORT = 2_000_000


def normalized(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, bytes):
        return value.hex()
    return str(value)


def result(cur, limit=100):
    if not cur.description:
        return {"status": cur.statusmessage, "affected": max(0, cur.rowcount)}
    rows = cur.fetchmany(limit + 1)
    return {
        "columns": [c.name for c in cur.description],
        "rows": rows[:limit],
        "truncated": len(rows) > limit,
    }


def audit(name, mode, db, state, elapsed):
    event = dict(
        at=datetime.now(UTC).isoformat(),
        tool=name,
        mode=mode,
        database=db if re.fullmatch("[a-z][a-z0-9_]{0,62}", db) else "-",
        status=state,
        ms=round(elapsed * 1000),
    )
    with AUDIT_LOCK, (HOME / "audit.jsonl").open("a", encoding="utf-8") as file:
        file.write(json.dumps(event) + "\n")


def operation(mode="reader"):
    def decorate(fun):
        @functools.wraps(fun)
        def wrapper(self, *args, **kwargs):
            t = time.monotonic()
            db = kwargs.get("database", args[0] if args else "-")
            state = "rejected"
            try:
                self.require(mode)
                if fun.__name__ != "list_databases":
                    self.cfg.check(db)
                value = fun(self, *args, **kwargs)
                output = json.loads(json.dumps(value, default=normalized, allow_nan=False))
                state = "ok"
                if fun.__name__ == "transaction":
                    state = "committed" if output["committed"] else "rolled_back"
                return output
            except psycopg.Error as exc:
                state = "database_error"
                raise ToolError(
                    f"PostgreSQL {exc.sqlstate or 'connection'}: {type(exc).__name__}. "
                    "Check schema, constraints, data types and permissions."
                ) from None
            except (ValueError, PermissionError, csv.Error) as exc:
                raise ToolError(str(exc)[:300]) from None
            except (OSError, subprocess.SubprocessError) as exc:
                state = "operation_error"
                raise ToolError(f"Local operation failed: {type(exc).__name__}") from None
            finally:
                audit(fun.__name__, self.mode, db, state, time.monotonic() - t)

        wrapper.minimum = mode
        return wrapper

    return decorate


def file_path(folder: str, name: str, suffixes: tuple[str, ...]):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,70}\.[a-z]+", name) or not name.endswith(suffixes):
        raise ValueError("Use a simple filename with the expected extension")
    path = HOME / folder / name
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("Symlink rejected")
    return path


def import_rows(filename):
    path = file_path("imports", filename, (".csv", ".json"))
    with path.open("rb") as f:
        raw = f.read(MAX_IMPORT + 1)
    if len(raw) > MAX_IMPORT:
        raise ValueError("Import exceeds 2 MB")
    data = raw.decode("utf-8-sig")
    if filename.endswith(".csv"):
        reader = csv.DictReader(io.StringIO(data, newline=""), strict=True)
        if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError("Expected unique CSV column names")
        rows = list(reader)
        if any(None in row or None in row.values() for row in rows):
            raise ValueError("Inconsistent CSV row width")
    else:
        rows = json.loads(data)
    if not isinstance(rows, list) or not 1 <= len(rows) <= 10000 or not isinstance(rows[0], dict):
        raise ValueError("Expected 1–10000 records")
    columns = list(rows[0])
    if not 1 <= len(columns) <= 100 or any(
        not isinstance(row, dict)
        or row.keys() != rows[0].keys()
        or any(isinstance(v, (dict, list)) for v in row.values())
        for row in rows
    ):
        raise ValueError("Every row must have the same scalar columns")
    return columns, rows, hashlib.sha256(raw).hexdigest()


class Operations:
    def __init__(self, cfg: Config, mode, confirm):
        self.cfg, self.mode, self.confirm = cfg, mode, confirm
        self.lock = threading.Lock()

    def require(self, mode):
        if MODES.index(self.mode) < MODES.index(mode):
            raise PermissionError(f"Requires {mode} mode")

    def approve(self, action, database, **details):
        with self.lock:
            t = time.monotonic()
            accepted = self.confirm(dict(action=action, database=database, **details))
            audit(
                action, self.mode, database, "approved" if accepted else "denied", time.monotonic() - t
            )
            if not accepted:
                raise PermissionError("Operator denied this operation")

    @operation()
    def list_databases(self) -> dict[str, Any]:
        """List configured database names and whether they exist. Only use listed names."""
        return {"mode": self.mode, "databases": self.cfg.database_inventory()}

    @operation()
    def inspect_schema(self, database: str, schema: str | None = "public") -> dict[str, Any]:
        """Discover schemas, tables, views, columns, constraints, foreign keys and indexes."""
        with self.cfg.connection(database) as c:
            c.execute("SET TRANSACTION READ ONLY")
            # Report counts even for inaccessible namespaces, never their object names.
            inventory = [
                dict(
                    name=name,
                    usage=usage,
                    total=total,
                    select_count=readable,
                    readable=readable if usage else 0,
                )
                for name, usage, total, readable in c.execute("""
                    SELECT n.nspname, has_schema_privilege(n.oid,'USAGE'), count(r.oid),
                           count(r.oid) FILTER (WHERE has_any_column_privilege(r.oid,'SELECT'))
                    FROM pg_catalog.pg_namespace n
                    LEFT JOIN pg_catalog.pg_class r ON r.relnamespace=n.oid
                         AND r.relkind IN ('r','p','v','m','f')
                    WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
                    GROUP BY n.oid,n.nspname ORDER BY n.nspname <> 'public',n.nspname
                """)
            ]
            if schema is None:
                schema = next(
                    (item["name"] for item in inventory if item["readable"]),
                    next((item["name"] for item in inventory if item["total"]), "public"),
                )
            db, role, port = c.execute(
                "SELECT current_database(), current_user, inet_server_port()"
            ).fetchone()
            return {
                "connected_database": db,
                "server_port": port,
                "selected_schema": schema,
                "inventory": inventory,
                "current_user": role,
                "schemas": result(
                    c.execute(
                        "SELECT schema_name FROM information_schema.schemata "
                        "WHERE schema_name NOT LIKE 'pg_%' AND schema_name <> 'information_schema'"
                    )
                ),
                "columns": result(
                    c.execute(
                        """SELECT r.relname AS table_name,
                          CASE r.relkind WHEN 'm' THEN 'MATERIALIZED VIEW' WHEN 'v' THEN 'VIEW'
                            WHEN 'f' THEN 'FOREIGN' ELSE 'BASE TABLE' END AS table_type,
                          a.attname AS column_name, pg_catalog.format_type(a.atttypid,a.atttypmod) AS data_type,
                          CASE WHEN a.attnotnull THEN 'NO' ELSE 'YES' END AS is_nullable
                        FROM pg_catalog.pg_class r
                        JOIN pg_catalog.pg_namespace n ON n.oid=r.relnamespace
                        JOIN pg_catalog.pg_attribute a ON a.attrelid=r.oid
                        WHERE n.nspname=%s AND r.relkind IN ('r','p','v','m','f')
                          AND a.attnum>0 AND NOT a.attisdropped
                          AND has_schema_privilege(n.oid,'USAGE')
                          AND has_column_privilege(r.oid,a.attnum,'SELECT')
                        ORDER BY r.relname,a.attnum""",
                        (schema,),
                    ),
                    500,
                ),
                "constraints": result(
                    c.execute(
                        """SELECT r.relname,k.conname,pg_get_constraintdef(k.oid)
                    FROM pg_constraint k JOIN pg_class r ON r.oid=k.conrelid
                    JOIN pg_namespace n ON n.oid=r.relnamespace
                    WHERE n.nspname=%s AND has_schema_privilege(n.oid,'USAGE') AND has_table_privilege(r.oid,'SELECT') ORDER BY 1,2""",
                        (schema,),
                    )
                ),
                "indexes": result(
                    c.execute(
                        """SELECT tablename,indexname,indexdef FROM pg_catalog.pg_indexes i
                    JOIN pg_catalog.pg_namespace n ON n.nspname=i.schemaname
                    JOIN pg_catalog.pg_class r ON r.relnamespace=n.oid AND r.relname=i.tablename
                    WHERE schemaname=%s AND has_schema_privilege(n.oid,'USAGE')
                      AND has_table_privilege(r.oid,'SELECT') ORDER BY 1,2""",
                        (schema,),
                    )
                ),
            }

    def select(self, database, statement, limit, explain=False):
        classify(statement, read_only=True)
        if not 1 <= limit <= 1000:
            raise ValueError("Limit must be between 1 and 1000")
        with self.cfg.connection(database) as c:
            c.execute("SET TRANSACTION READ ONLY")
            if explain:
                return result(c.execute("EXPLAIN (FORMAT JSON) " + statement))
            with c.cursor(name="limited") as cur:
                cur.execute(statement)
                return result(cur, limit)

    @operation()
    def query(self, database: str, statement: str, limit: int = 100) -> dict[str, Any]:
        """Run one read-only SELECT or WITH query. Bind to a configured database. Up to 1000 rows."""
        return self.select(database, statement, limit)

    @operation()
    def explain(self, database: str, statement: str) -> dict[str, Any]:
        """Get a SELECT plan in JSON without ANALYZE."""
        return self.select(database, statement, 100, True)

    @operation("editor")
    def transaction(self, database: str, statements: list[str], commit: bool = False) -> dict[str, Any]:
        """Run 1–20 SQL statements atomically. One per string. INSERT/UPDATE/DELETE/UPSERT or developer DDL.
        Set commit=true to persist after human approval. Default executes then rolls back. No BEGIN/COMMIT SQL."""
        if not 1 <= len(statements) <= 20:
            raise ValueError("Expected 1–20 statements")
        modes = [classify(s) for s in statements]
        level = "developer" if "developer" in modes else "editor"
        self.require(level)
        self.approve(
            "transaction",
            database,
            sql=statements,
            commit=commit,
            as_role=level,
            effect="Persist the batch"
            if commit
            else "Execute and roll back. Sequence counters may advance.",
        )
        with self.cfg.connection(database, level) as c:
            reports = [result(c.execute(s)) for s in statements]
            if not commit:
                c.rollback()
        return {"committed": commit, "results": reports}

    @operation("editor")
    def import_data(
        self, database: str, table: str, filename: str, schema: str = "public"
    ) -> dict[str, Any]:
        """Append a staged CSV (header) or JSON (array of objects) to an existing table, atomically."""
        columns, rows, digest = import_rows(filename)
        stmt = sql.SQL("INSERT INTO {}.{} ({}) VALUES ({})").format(
            ident(schema),
            ident(table),
            sql.SQL(",").join(map(ident, columns)),
            sql.SQL(",").join(sql.Placeholder() for _ in columns),
        )
        self.approve(
            "import", database, sql=stmt.as_string(), file=filename, rows=len(rows), sha256=digest
        )
        with self.cfg.connection(database, "editor") as c, c.cursor() as cur:
            cur.executemany(stmt, ([row[key] for key in columns] for row in rows))
            return {"inserted": cur.rowcount, "file": filename}

    @operation("editor")
    def export_data(self, database: str, statement: str, filename: str) -> dict[str, Any]:
        """Save up to 1000 rows of a SELECT to a new local CSV or JSON file. Never overwrite."""
        path = file_path("exports", filename, (".csv", ".json"))
        self.approve("export", database, sql=statement, file=filename)
        data = self.select(database, statement, 1000)
        if data["truncated"] or len(set(data["columns"])) != len(data["columns"]):
            raise ValueError("Use unique column aliases and limit the export to 1000 rows")
        if filename.endswith(".csv"):
            stream = io.StringIO(newline="")
            writer = csv.writer(stream)
            writer.writerow(data["columns"])
            writer.writerows(data["rows"])
            payload = stream.getvalue()
        else:
            payload = json.dumps(
                [dict(zip(data["columns"], row)) for row in data["rows"]],
                default=normalized,
                ensure_ascii=False,
            )
        private(path, payload)
        return {"exported": len(data["rows"]), "file": filename}

    @operation("administrator")
    def create_database(self, database: str) -> dict[str, Any]:
        """Create an allowlisted empty database with public schema grants for the configured roles."""
        cfg = self.cfg
        with cfg.connection("postgres") as c:
            if c.execute("SELECT 1 FROM pg_database WHERE datname=%s", (database,)).fetchone():
                raise ValueError(
                    "Database already exists. Use inspect_schema or transaction for tables."
                )
        create = sql.SQL("CREATE DATABASE {} OWNER {}").format(ident(database), cfg.role("developer"))
        self.approve(
            "create_database",
            database,
            sql=create.as_string(),
            grants="public: reader SELECT, editor CRUD",
        )
        with cfg.connection("postgres", "administrator", autocommit=True) as c:
            c.execute(create)
        try:
            with cfg.connection(database, "developer") as c:
                c.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(ident(database)))
                c.execute(
                    sql.SQL("GRANT CONNECT ON DATABASE {} TO {}, {}").format(
                        ident(database), cfg.role("reader"), cfg.role("editor")
                    )
                )
                c.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
                for stmt in self.schema_grants("public"):
                    c.execute(stmt)
        except psycopg.Error:
            raise ValueError("Database created, grants failed. Inspect it before continuing.") from None
        return {"created": database}

    def schema_grants(self, schema):
        namespace = ident(schema)
        if schema == "information_schema":
            raise ValueError("System schemas cannot be shared")
        commands = []
        for mode, allowed in (("reader", "SELECT"), ("editor", "SELECT,INSERT,UPDATE,DELETE")):
            role = self.cfg.role(mode)
            commands.extend(
                [
                    sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(namespace, role),
                    sql.SQL("GRANT {} ON ALL TABLES IN SCHEMA {} TO {}").format(
                        sql.SQL(allowed), namespace, role
                    ),
                    sql.SQL("ALTER DEFAULT PRIVILEGES IN SCHEMA {} GRANT {} ON TABLES TO {}").format(
                        namespace, sql.SQL(allowed), role
                    ),
                ]
            )
        commands.extend(
            [
                sql.SQL("GRANT USAGE ON ALL SEQUENCES IN SCHEMA {} TO {}").format(
                    namespace, self.cfg.role("editor")
                ),
                sql.SQL("ALTER DEFAULT PRIVILEGES IN SCHEMA {} GRANT USAGE ON SEQUENCES TO {}").format(
                    namespace, self.cfg.role("editor")
                ),
            ]
        )
        return commands

    @operation("administrator")
    def share_schema(self, database: str, schema: str) -> dict[str, Any]:
        """Grant configured reader SELECT and editor CRUD for an existing developer-owned schema."""
        commands = self.schema_grants(schema)
        self.approve("share_schema", database, sql=[s.as_string() for s in commands])
        with self.cfg.connection(database, "developer") as c:
            for stmt in commands:
                c.execute(stmt)
        return {"shared": schema}

    @operation("administrator")
    def drop_database(self, database: str) -> dict[str, Any]:
        """Permanently remove an allowlisted database. No forced disconnections."""
        stmt = sql.SQL("DROP DATABASE {}").format(ident(database))
        self.approve("PERMANENT DROP", database, sql=stmt.as_string())
        with self.cfg.connection("postgres", "administrator", autocommit=True) as c:
            c.execute(stmt)
        return {"dropped": database}

    @operation("administrator")
    def manage_role(
        self,
        database: str,
        role: str,
        action: Literal["create_login", "create_role", "drop", "grant_reader", "grant_editor", "revoke"],
        schema: str = "public",
    ) -> dict[str, Any]:
        """Manage client_ prefixed roles. Create then grant access separately. Passwords stay local.
        Revoke removes direct grants on the chosen schema and database CONNECT. Roles are cluster-wide."""
        if not role.startswith("client_") or role in [a[0] for a in self.cfg.accounts.values()]:
            raise ValueError("Use a distinct role with the client_ prefix")
        who, db, namespace = ident(role), ident(database), ident(schema)
        cfg = self.cfg
        if action in ("create_role", "create_login", "drop"):
            pw = secret() if action == "create_login" else None
            stmt = sql.SQL("DROP ROLE {}" if action == "drop" else "CREATE ROLE {} NOLOGIN").format(who)
            if pw:
                stmt = sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(who, sql.Literal(pw))
            self.approve(action, database, role=role, scope="cluster")
            name = None
            if pw:
                name = f"{role}_{secret()[:8]}.txt"
                private(HOME / "credentials" / name, pw)
            try:
                with cfg.connection("postgres", "administrator") as c:
                    c.execute(stmt)
            except Exception:
                if name:
                    (HOME / "credentials" / name).unlink(missing_ok=True)
                raise
            return {"action": action, "role": role, "local_credential_file": name}
        if action not in ("grant_reader", "grant_editor", "revoke"):
            raise ValueError("Unknown role operation")
        stmts = [
            sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA {} FROM {}").format(namespace, who),
            sql.SQL("REVOKE ALL ON ALL SEQUENCES IN SCHEMA {} FROM {}").format(namespace, who),
            sql.SQL("ALTER DEFAULT PRIVILEGES IN SCHEMA {} REVOKE ALL ON TABLES FROM {}").format(
                namespace, who
            ),
            sql.SQL("ALTER DEFAULT PRIVILEGES IN SCHEMA {} REVOKE ALL ON SEQUENCES FROM {}").format(
                namespace, who
            ),
            sql.SQL("REVOKE ALL ON SCHEMA {} FROM {}").format(namespace, who),
            sql.SQL("REVOKE CONNECT ON DATABASE {} FROM {}").format(db, who),
        ]
        if action != "revoke":
            priv = sql.SQL("SELECT" if action == "grant_reader" else "SELECT,INSERT,UPDATE,DELETE")
            stmts.extend(
                [
                    sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(db, who),
                    sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(namespace, who),
                    sql.SQL("GRANT {} ON ALL TABLES IN SCHEMA {} TO {}").format(priv, namespace, who),
                    sql.SQL("ALTER DEFAULT PRIVILEGES IN SCHEMA {} GRANT {} ON TABLES TO {}").format(
                        namespace, priv, who
                    ),
                ]
            )
            if action == "grant_editor":
                stmts.extend(
                    [
                        sql.SQL("GRANT USAGE ON ALL SEQUENCES IN SCHEMA {} TO {}").format(
                            namespace, who
                        ),
                        sql.SQL(
                            "ALTER DEFAULT PRIVILEGES IN SCHEMA {} GRANT USAGE ON SEQUENCES TO {}"
                        ).format(namespace, who),
                    ]
                )
        self.approve(action, database, sql=[s.as_string() for s in stmts])
        with cfg.connection(database, "developer") as c:
            for stmt in stmts:
                c.execute(stmt)
        return {"action": action, "role": role, "schema": schema}

    @operation()
    def diagnostics(self, database: str) -> dict[str, Any]:
        """Check DB size, session counts by state and cumulative table activity. No query text."""
        with self.cfg.connection(database) as c:
            return {
                "size_bytes": c.execute("SELECT pg_database_size(current_database())").fetchone()[0],
                "sessions": result(
                    c.execute(
                        "SELECT coalesce(state,'hidden'),count(*) FROM pg_stat_activity "
                        "WHERE datname=current_database() GROUP BY 1"
                    )
                ),
                "tables": result(
                    c.execute(
                        "SELECT schemaname,relname,n_live_tup,seq_scan,idx_scan "
                        "FROM pg_stat_user_tables ORDER BY 1,2"
                    )
                ),
            }

    @operation("developer")
    def maintain(
        self, database: str, table: str, schema: str = "public", vacuum: bool = False
    ) -> dict[str, Any]:
        """ANALYZE a table. Set vacuum=true for VACUUM (ANALYZE)."""
        stmt = sql.SQL("VACUUM (ANALYZE) {}.{}" if vacuum else "ANALYZE {}.{}").format(
            ident(schema), ident(table)
        )
        self.approve("maintenance", database, sql=stmt.as_string())
        with self.cfg.connection(database, "developer", autocommit=True) as c:
            return result(c.execute(stmt))

    def pg_utility(self, name, database, args):
        cfg = self.cfg
        user, pw = cfg.accounts["developer"]
        cmd = [
            executable(name),
            "--no-password",
            "-h",
            cfg.host,
            "-p",
            str(cfg.port),
            "-U",
            user,
            "-d",
            database,
            *args,
        ]
        env = {**os.environ, "PGPASSWORD": pw, "PGSSLMODE": cfg.sslmode, "PGCONNECT_TIMEOUT": "5"}
        subprocess.run(cmd, env=env, check=True, capture_output=True, timeout=120)

    @operation("administrator")
    def backup(self, database: str, filename: str) -> dict[str, Any]:
        """Write a new local custom-format pg_dump archive, without role grants. Use a .dump name."""
        path = file_path("backups", filename, (".dump",))
        self.approve("backup", database, file=filename)
        sidecar = path.with_suffix(".sha256")
        if sidecar.exists():
            raise ValueError("Use a new filename")
        private(path, "")
        try:
            self.pg_utility("pg_dump", database, ["--no-acl", "--format=custom", "--file", str(path)])
            with path.open("rb") as f:
                digest = hashlib.file_digest(f, "sha256").hexdigest()
            private(sidecar, digest)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return {"file": filename, "bytes": path.stat().st_size, "sha256": digest}

    @operation("administrator")
    def restore(self, database: str, filename: str) -> dict[str, Any]:
        """Restore a trusted local PostgresMCP archive into an empty, newly created database only."""
        path = file_path("backups", filename, (".dump",))
        with path.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        if digest != path.with_suffix(".sha256").read_text():
            raise ValueError("Backup integrity check failed")
        with self.cfg.connection(database, "developer") as c:
            if c.execute("""SELECT EXISTS(SELECT 1 FROM pg_class c JOIN pg_namespace n
                ON c.relnamespace=n.oid WHERE n.nspname NOT LIKE 'pg_%'
                AND n.nspname <> 'information_schema')""").fetchone()[0]:
                raise ValueError("Restore requires an empty target")
        self.approve("restore trusted local archive", database, file=filename, sha256=digest)
        self.pg_utility(
            "pg_restore", database, ["--single-transaction", "--no-owner", "--no-acl", str(path)]
        )
        return {"restored": filename, "database": database}
