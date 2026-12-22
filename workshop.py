"""Five-task launcher for the short database demonstration."""

import argparse
import json
import shutil
import subprocess
import sys

import httpx

from pgmcp.config import HOME, ROOT, SYSTEM_DBS, Config, ident, private, secret

MODEL = "llama3.2:3b"
FOCUS = "list_databases,create_database,inspect_schema,query,transaction,import_data"


def run_python(*args):
    subprocess.run([sys.executable, *args], cwd=ROOT, check=True)


def selected_database():
    path = HOME / "workshop.json"
    if not path.is_file():
        raise ValueError("Run VS Code task 01 Prepare and rehearse first.")
    database = json.loads(path.read_text(encoding="utf-8"))["database"]
    return Config.load().check(database)


def save_target(database):
    """Replace only the selected name, never data or server credentials."""
    ident(database)
    path = HOME / ("workshop-" + secret() + ".json")
    try:
        private(path, json.dumps({"database": database}, indent=2) + "\n")
        path.replace(HOME / "workshop.json")
    finally:
        path.unlink(missing_ok=True)


def ensure_model():
    """Use the installed local Ollama service; download only a missing model."""
    with httpx.Client(timeout=10, trust_env=False) as http:
        try:
            reply = http.get("http://127.0.0.1:11434/api/tags")
            reply.raise_for_status()
        except httpx.HTTPError as exc:
            raise ValueError("Start Ollama, then run task 01 again.") from exc
        names = {m.get("name", m.get("model")) for m in reply.json().get("models", [])}
        if MODEL not in names:
            executable = shutil.which("ollama")
            if not executable:
                raise ValueError("Install Ollama and restart VS Code so the ollama command is found.")
            print(f"Downloading {MODEL} once. This preparation needs internet.", flush=True)
            subprocess.run([executable, "pull", MODEL], check=True)
            reply = http.get("http://127.0.0.1:11434/api/tags")
            reply.raise_for_status()
            names = {m.get("name", m.get("model")) for m in reply.json().get("models", [])}
            if MODEL not in names:
                raise ValueError(f"Ollama did not report {MODEL} after the download.")
        print(f"Ollama ready | {MODEL}", flush=True)


def prepare_demo(database):
    ident(database)
    if database in SYSTEM_DBS:
        raise ValueError("Choose a new workshop database, not a PostgreSQL system database.")
    ensure_model()
    print(
        "Rehearsing the 10 prompts in a temporary database. Your demo target is untouched.", flush=True
    )
    # A fresh interpreter lets the test set PGMCP_HOME before importing server code.
    run_python("-u", "-m", "tests.simple_live", "--model", MODEL)
    run_python("manage.py", "allow", "--database", database)
    cfg = Config.load()
    cfg.check(database)
    with cfg.connection("postgres") as connection:
        exists = connection.execute(
            "SELECT EXISTS (SELECT 1 FROM pg_database WHERE datname=%s)", (database,)
        ).fetchone()[0]
    # Do not replace the previous selection when preparation or verification fails.
    save_target(database)
    print(f"DEMO READY | target {database} | exists: {str(exists).lower()}", flush=True)
    if exists:
        print("This database already exists. Inspect it before continuing.")
        print("For a new demonstration, run task 01 with a different name. No data are deleted.")
    else:
        print(f"First prompt: Create a new database named {database}.")
    print("Next: task 02 Start MCP server, then task 03 Chat with the database.")


def chat():
    database = selected_database()
    print(f"DEMO CHAT | target {database}", flush=True)
    print("Prompts: docs/DEMO-PROMPTS-EN.md. Type your requests; Ollama chooses the MCP tools.")
    print("Approve changes in the server window. Use /quit to finish.", flush=True)
    run_python("agent.py", "--free", "--model", MODEL, "--database", database, "--focus", FOCUS)


def verify():
    from tests.simple_live import verify_demo

    database = selected_database()
    verify_demo(Config.load(), database)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "chat", "verify"])
    parser.add_argument("--database", default="research_lab", help="Target selected during prepare")
    args = parser.parse_args()
    try:
        if args.action == "prepare":
            prepare_demo(args.database)
        elif args.action == "chat":
            chat()
        else:
            verify()
    except KeyboardInterrupt:
        return
    except Exception as exc:
        print(f"Workshop stopped: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
