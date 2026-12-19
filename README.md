# PostgresMCP

Control PostgreSQL through a local MCP server. Inspect schemas, create databases, run SQL, import CSV or JSON, review transactions, manage roles and restore a backup. An independent terminal agent works with Ollama or Groq. The model never needs a database password.

**[Інструкція для VS Code і сценарій Day 5 українською](docs/DAY5-UK.md)** · [Operator guide](docs/OPERATIONS.md) · [Test scope](docs/TESTING.md)

## From a fresh clone to a running lab

Use Python 3.12 x64 and an ordinary user account. Docker and a system PostgreSQL service are optional. First run needs internet to install packages. On Linux the native binaries require libxml2.so.2. On systems without that ABI set PGMCP_BIN to a compatible PostgreSQL 17 bin directory. The lab bundles a third-party distribution of PostgreSQL 17.11 via [postgresql-binaries](https://pypi.org/project/postgresql-binaries/17.11.0/). Keep this isolated cluster for approved test data.

Open the project folder in VS Code. Select **Tasks: Run Task** from the command palette and run **01** to prepare the lab, **02** to start the interactive server, **03** to check it and **04** for rehearsal. Task **05** runs the on-stage script, **06** checks the calculation and **07–08** start Ollama clients. You can also run the commands below.

### PowerShell

In terminal 1 run the following from the project root.

```powershell
py -3.12 prepare.py
.\.venv\Scripts\python.exe server.py --mode administrator
```

In terminal 2 use the same project folder.

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python agent.py --check
& $python agent.py --demo --database practice_lab
& $python manage.py verify --database practice_lab
```

### Linux (Ubuntu 24.04)

```bash
# Terminal 1
python3.12 prepare.py
.venv/bin/python server.py --mode administrator
```

```bash
# Terminal 2
.venv/bin/python agent.py --check
.venv/bin/python agent.py --demo --database practice_lab
.venv/bin/python manage.py verify --database practice_lab
```

Review each change in the **server terminal**. Type its four-digit code there or press Enter to deny. The scripted lab calls real MCP tools without an LLM. It uses ten synthetic scores, checks the A − B gain gap of 14.2, rolls back an update, commits it to obtain 12.2 and restores the original values. Add `--extended` for 20 additional synthetic records, role grants and EXPLAIN. Every run needs a fresh database name. Keep `research_lab` for the live session.

## Connect an AI model

With Ollama running and a tool-capable model installed, run these commands after rehearsal. Here and below `python` is the interpreter in `.venv`.

```bash
ollama pull llama3.2:3b
python agent.py --database practice_lab --focus inspect_schema,query
```

> Use query in practice_lab. Read group_id, n and mean_gain from learning_gains. What is A minus B?

Look for **AI tool request**, **MCP tools/call** and actual returned rows. Compare them with the final answer. Each prompt starts a fresh conversation. The agent caps calls per prompt and stops on errors. Use `/quit` to exit. Omit `--focus` for all tools available in the current server mode. Use `--ask "your question"` for a single turn. For Groq, set a key privately using `.env.example` as a template. Then use `python agent.py --database practice_lab --provider groq --allow-cloud`. Prompts, tool descriptions and results are sent to Groq. Always review data sharing first.

## How the pieces fit

```mermaid
flowchart TD
    User["Operator"] --> Agent["agent.py"]
    Agent <-->|Tool selection and answers| Model["Ollama or Groq"]
    Agent <-->|MCP over loopback HTTP| Server["server.py"]
    Host["Local stdio host"] <-->|Reader only| Server
    Server --> Policy["Role and SQL checks"]
    Policy --> Read["Read request"]
    Policy --> Approval["Change review in server terminal"]
    User --> Approval
    Read --> DB[("PostgreSQL")]
    Approval -->|Approved| DB
```

The service code in [pgmcp](pgmcp) is independent of the teaching dataset. The [research lab](examples/research_lab) contains the fixture and the scripted client scenario. [manage.py](manage.py) handles isolated cluster setup, lifecycle and verification. The MCP server uses 127.0.0.1 port 8765. The lab database uses port 55432. The operator can add target names with `python manage.py allow --database my_lab` followed by a server restart.

### Stop and restart

Exit the agent, decline outstanding requests and stop the server with Ctrl+C. Use `python manage.py stop` or VS Code task **10** to stop PostgreSQL without deleting data. On the next run use `python manage.py start` or task **01**. For normal analysis start `python server.py` in its default reader mode. The administrator profile is intended for the isolated lab.

## Development

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
ruff check .
ruff format --check .
```

The test suite creates its own temporary PostgreSQL cluster. See [test coverage and limitations](docs/TESTING.md) before using the project beyond a workshop. For Docker Compose, existing installations, permissions, backup and restore follow the [operator guide](docs/OPERATIONS.md).
