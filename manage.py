"""Operator-only commands for the isolated workshop cluster."""

import argparse
import csv
import json
import os
import re
import shutil
import socket
import subprocess
import time
from decimal import Decimal

import psycopg
from psycopg import sql

from pgmcp.config import HOME, MODES, ROOT, SYSTEM_DBS, Config, executable, ident, private, secret

DATA = HOME / "data"


def initialize_files():
    new_home = not HOME.exists()
    HOME.mkdir(exist_ok=True, mode=0o700, parents=True)
    if os.name == "nt" and new_home:
        # initdb drops the Administrators group. Use the current user's SID for
        # this new private directory, even on an elevated Windows CI runner.
        who = subprocess.check_output(["whoami.exe", "/user", "/fo", "csv", "/nh"])
        match = re.search(rb"S-1-[0-9-]+", who)
        if not match:
            raise ValueError("Cannot determine the current Windows account")
        sid = match.group().decode("ascii")
        subprocess.run(
            ["icacls.exe", str(HOME), "/inheritance:r", "/grant:r", f"*{sid}:(OI)(CI)F"],
            check=True,
            stdout=subprocess.DEVNULL,
        )
    for name in ("imports", "exports", "backups", "credentials"):
        (HOME / name).mkdir(mode=0o700, exist_ok=True)
    if not (HOME / "token").exists():
        private(HOME / "token", secret())
    fixture = HOME / "imports/scores.csv"
    if not fixture.exists():
        shutil.copyfile(ROOT / "examples/research_lab/scores.csv", fixture)


def configure(port, docker):
    if (HOME / "db.json").exists():
        raise ValueError("Configuration already exists. Use start or a new PGMCP_HOME.")
    with socket.socket() as s:
        s.bind(("127.0.0.1", port))
    initialize_files()
    cfg = Config(
        "127.0.0.1",
        port,
        ["research_lab", "practice_lab", "restore_lab"],
        {m: ["pm_" + m, secret()] for m in MODES},
        "docker" if docker else "local",
        "disable",
    )
    pw = secret()
    private(HOME / "bootstrap", pw + "\n")
    if docker:
        private(HOME / "compose.env", f"BOOTSTRAP_PASSWORD={pw}\nDB_PORT={port}\n")
    cfg.save()
    return cfg


def compose(*args):
    subprocess.run(
        [
            "docker",
            "compose",
            "--env-file",
            str(HOME / "compose.env"),
            "-f",
            str(ROOT / "compose.yaml"),
            *args,
        ],
        check=True,
    )


def start(cfg):
    if cfg.backend == "docker":
        compose("up", "-d", "--wait")
    elif cfg.backend == "local":
        if not (DATA / "PG_VERSION").exists():
            # Give initdb an existing empty leaf. Its restricted Windows process
            # need not create or inspect any ancestors owned by the test runner.
            DATA.mkdir(exist_ok=True)
            subprocess.run(
                [
                    executable("initdb"),
                    "-D",
                    str(DATA),
                    "-U",
                    "bootstrap",
                    "--pwfile=" + str(HOME / "bootstrap"),
                    "--auth=scram-sha-256",
                    "--encoding=UTF8",
                    "--locale=C",
                ],
                check=True,
            )
            with (DATA / "postgresql.conf").open("a", encoding="utf-8") as file:
                file.write(
                    f"\nlisten_addresses='127.0.0.1'\nport={cfg.port}\nunix_socket_directories=''\n"
                )
        ctl = [executable("pg_ctl"), "-D", str(DATA)]
        if subprocess.run([*ctl, "status"], capture_output=True).returncode:
            subprocess.run([*ctl, "-l", str(HOME / "postgres.log"), "-w", "start"], check=True)
    else:
        raise ValueError("External PostgreSQL lifecycle is managed by its operator")
    bootstrap(cfg)


def bootstrap(cfg):
    if (HOME / "initialized").exists():
        return
    if cfg.backend not in ("local", "docker") or cfg.host != "127.0.0.1":
        raise ValueError("Refusing to bootstrap an external installation")
    for attempt in range(20):
        try:
            conn = psycopg.connect(
                host=cfg.host,
                port=cfg.port,
                dbname="postgres",
                user="bootstrap",
                password=(HOME / "bootstrap").read_text().strip(),
                connect_timeout=3,
            )
            break
        except psycopg.OperationalError:
            if attempt == 19:
                raise
            time.sleep(0.5)
    with conn:
        for mode in MODES:
            extra = sql.SQL("CREATEDB CREATEROLE") if mode == "administrator" else sql.SQL("")
            conn.execute(
                sql.SQL("CREATE ROLE {} LOGIN {} PASSWORD {}").format(
                    cfg.role(mode), extra, sql.Literal(cfg.accounts[mode][1])
                )
            )
        conn.execute(sql.SQL("GRANT {} TO {}").format(cfg.role("developer"), cfg.role("administrator")))
        conn.execute(
            sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(cfg.role("reader"))
        )
        conn.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
    private(HOME / "initialized", "ok\n")


def status(cfg):
    for mode in MODES:
        with cfg.connection("postgres", mode) as c:
            row = c.execute(
                "SELECT current_user, current_setting('server_version'), rolsuper "
                "FROM pg_roles WHERE rolname=current_user"
            ).fetchone()
            if row[2]:
                raise ValueError("Refusing a superuser profile")
            print(mode, row[0], "PostgreSQL", row[1], "OK")
    print(f"{cfg.backend} {cfg.host}:{cfg.port} | allowed:", ", ".join(cfg.databases))


def verify(cfg, name):
    with cfg.connection(cfg.check(name)) as c:
        rows = c.execute(
            "SELECT group_id, count(*), avg(post_test-pre_test) "
            "FROM results GROUP BY group_id ORDER BY group_id"
        ).fetchall()
        print("Independent reader query:", rows)
        with (ROOT / "examples/research_lab/scores.csv").open(encoding="utf-8") as fixture:
            expected = [
                (int(r["id"]), r["group_id"], int(r["pre_test"]), int(r["post_test"]))
                for r in csv.DictReader(fixture)
            ]
        groups = [g for (g,) in c.execute("SELECT group_id FROM cohorts ORDER BY group_id")]
        if groups == ["A", "B", "C"]:
            expected.extend((i, "C", i + 30, i + 40) for i in range(11, 31))
        elif groups != ["A", "B"]:
            raise ValueError("Unexpected cohort identifiers")
        actual = c.execute(
            "SELECT id, group_id, pre_test, post_test FROM results ORDER BY id"
        ).fetchall()
        if actual != expected:
            raise ValueError("Participant data differ from the workshop fixture")
        gap = rows[0][2] - rows[1][2]
        if gap != Decimal("14.2"):
            raise ValueError("Unexpected A/B results")
        print(f"PASS | A - B = {gap:.1f} score points | verified {len(actual)} synthetic rows")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "action", choices=["setup", "start", "stop", "status", "verify", "init-files", "allow"]
    )
    p.add_argument("--port", type=int, default=55432)
    p.add_argument("--docker", action="store_true")
    p.add_argument("--database", default="research_lab")
    args = p.parse_args()
    if args.action == "init-files":
        initialize_files()
        return
    if args.action == "setup":
        cfg = configure(args.port, args.docker)
    else:
        cfg = Config.load()
    if args.action == "allow":
        ident(args.database)
        if args.database in SYSTEM_DBS:
            raise ValueError("System databases cannot be exposed")
        if args.database not in cfg.databases:
            cfg.databases.append(args.database)
            path = HOME / ("db-" + secret() + ".json")
            private(path, json.dumps(vars(cfg), indent=2))
            path.replace(HOME / "db.json")
        print("Allowed:", args.database, "| Restart the MCP server to reload")
        return
    if args.action in ("setup", "start"):
        start(cfg)
    if args.action == "stop":
        if cfg.backend == "docker":
            compose("stop")
        elif cfg.backend == "local":
            subprocess.run(
                [executable("pg_ctl"), "-D", str(DATA), "-m", "fast", "-w", "stop"], check=True
            )
        else:
            raise ValueError("External PostgreSQL lifecycle is managed by its operator")
    elif args.action == "verify":
        verify(cfg, args.database)
    else:
        status(cfg)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, psycopg.Error, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Setup error: {exc}") from None
