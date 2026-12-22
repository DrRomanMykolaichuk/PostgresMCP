"""Local operator configuration. Only the server reads database credentials."""

from __future__ import annotations

import json
import os
import re
import secrets
from dataclasses import asdict, dataclass, field
from pathlib import Path

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(os.environ.get("PGMCP_HOME", ROOT / ".local")).resolve()
MODES = ("reader", "editor", "developer", "administrator")
SYSTEM_DBS = {"postgres", "template0", "template1"}


def secret():
    return secrets.token_urlsafe(32)


def private(path: Path, value: str):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        file.write(value)


def ident(value: str):
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", value) or value.startswith("pg_"):
        raise ValueError("Expected a simple lowercase identifier, up to 63 characters")
    return sql.Identifier(value)


def executable(name: str):
    from postgresql_binaries import bin as pg_bin

    folder = Path(os.environ["PGMCP_BIN"]) if "PGMCP_BIN" in os.environ else pg_bin()
    return str(folder / (name + (".exe" if os.name == "nt" else "")))


@dataclass(frozen=True)
class Config:
    host: str
    port: int
    databases: list[str]
    accounts: dict[str, list[str]] = field(repr=False)
    backend: str = "external"
    sslmode: str = "prefer"

    @classmethod
    def load(cls):
        path = HOME / "db.json"
        if not path.is_file():
            raise ValueError("Run python manage.py setup first")
        return cls(**json.loads(path.read_text(encoding="utf-8")))

    def save(self):
        private(HOME / "db.json", json.dumps(asdict(self), indent=2))

    def database_inventory(self):
        with self.connection("postgres") as c:
            names = {row[0] for row in c.execute("SELECT datname FROM pg_database WHERE datallowconn")}
        return [{"name": self.check(n), "exists": n in names} for n in self.databases]

    def check(self, database):
        ident(database)
        if database in SYSTEM_DBS or database not in self.databases:
            raise ValueError("Database is not in the operator allowlist")
        return database

    def connection(self, database, mode="reader", *, autocommit=False):
        user, password = self.accounts[mode]
        return psycopg.connect(
            host=self.host,
            port=self.port,
            dbname=database,
            user=user,
            password=password,
            sslmode=self.sslmode,
            connect_timeout=5,
            autocommit=autocommit,
            application_name=f"PostgresMCP/{mode}",
            options="-c statement_timeout=15000 -c lock_timeout=3000 "
            "-c idle_in_transaction_session_timeout=30000 -c search_path=public",
        )

    def role(self, mode):
        return ident(self.accounts[mode][0])
