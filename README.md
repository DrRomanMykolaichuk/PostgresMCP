# PostgresMCP

Manage PostgreSQL through a local Model Context Protocol server. Discover a schema, run read-only SQL, apply reviewed transactions, import data, create roles and databases, and back up or restore a lab. A separate terminal client supports Ollama, Groq and deterministic MCP calls.

## Quick start

Use Python 3.12 and a standard user account. Start in a fresh checkout. No Docker, system PostgreSQL, cloud key or model is required for the scripted lab. Run these commands in PowerShell.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py setup
.\.venv\Scripts\python.exe server.py --mode administrator
```

In a second terminal, from the same folder, run the following commands.

```powershell
.\.venv\Scripts\python.exe agent.py --check
.\.venv\Scripts\python.exe agent.py --demo --database practice_lab
.\.venv\Scripts\python.exe manage.py verify --database practice_lab
```

Review each proposed change in the **server** terminal. Type its four-digit code there or press Enter to deny. Only use an isolated lab with synthetic data. On Linux use `python3.12 -m venv .venv` and `.venv/bin/python`. Stop the server with Ctrl+C and run `python manage.py stop` with the same interpreter. Use `manage.py start` on subsequent runs. The scripted demo requires a fresh database and never overwrites an existing one.
