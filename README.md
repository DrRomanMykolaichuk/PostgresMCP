# PostgresMCP

**Create a database → create two tables → load data → ask questions.**

A 30-minute demonstration of a local AI agent working with PostgreSQL through MCP. Type ten natural-language requests: create a database, create two related tables, load ten synthetic records, and run four queries with short explanations from the agent.

**[Instructor guide · Українською](docs/DEMO-30-UK.md)** · **[10 prompts · English](docs/DEMO-PROMPTS-EN.md)** · [Test scope and results](docs/TESTING.md)

## Start in VS Code

Install **Python 3.12 x64**, **VS Code** and **[Ollama](https://ollama.com/download)**. Start Ollama, then open the project folder in VS Code. If you already have the repository, update `main` through **Source Control → … → Pull**. Restart VS Code if you installed Ollama while the editor was open.

Docker and a separately installed PostgreSQL service are not required. Initial preparation needs internet access. Use an ordinary user account. On Linux, the bundled PostgreSQL binaries require `libxml2.so.2`; see the [operator guide](docs/OPERATIONS.md) for a compatible PostgreSQL 17 installation.

Choose **Terminal → Run Task…** or **Ctrl+Shift+P → Tasks: Run Task**.

| Task | When | What it does |
|---|---|---|
| **01 Prepare and rehearse** | Before the session | Prepares Python and PostgreSQL, installs `llama3.2:3b` if missing, remembers your database name, and rehearses the ten requests in a disposable database. |
| **02 Start MCP server** | Start the demonstration | Opens the separate MCP server. Keep its terminal visible for write approvals. |
| **03 Chat with the database** | Work with the agent | Opens free chat using the database name saved during preparation. Paste one prompt at a time. |
| **04 Verify demo data** | After the ten prompts | Independently checks the two tables, relationship and all ten synthetic records. |
| **05 Stop PostgreSQL** | Finish | Stops the local PostgreSQL cluster after you have closed the agent and server. |

In task **01**, enter a fresh database name; the default is `research_lab`. Preparation does **not** create the demonstration database. Wait for the isolated rehearsal to finish with **`SIMPLE PASS 10`**. This is the result to obtain on your presentation computer; see [TESTING.md](docs/TESTING.md) for recorded checks and their scope.

During the demonstration, run **02**, then **03**. Put the two terminal panes side by side: agent on the left, server on the right. Open the [English prompt card](docs/DEMO-PROMPTS-EN.md) beside them.

## The ten requests

| Stage | Prompts | Visible result |
|---|---|---|
| Create | 1–4 | An empty database, `cohorts` and `results`, and their foreign-key relationship. |
| Fill | 5–6 | Groups A and B, then ten observations from `scores.csv`. |
| Read and analyse | 7–10 | Original records, group averages, a filtered selection and the three largest gains. |

The agent offers six supported MCP tools: list databases, create a database, inspect a schema, query, change data and import a file. Ollama chooses a tool and supplies its arguments using structured output; the client makes the real MCP call. The prompt card does not automatically execute a lesson. Enter your own questions when you want to explore further, using one action per request.

Five requests write data: **1, 2, 3, 5 and 6**. For each, review the proposed operation in the **server terminal** and enter its displayed four-digit code there to approve it. An empty Enter denies it. Read queries do not require approval.

For a query, compare the actual returned `columns` and `rows` with the agent's explanation. A fluent answer is not an independent check. Task **04** reads PostgreSQL separately and checks the data against the fixture. Its success marker is **`SIMPLE DATA PASS | verified 10 synthetic rows`**.

### Reference values

These values are calculated from the [synthetic CSV](examples/research_lab/scores.csv); they are not results of an educational experiment.

| Group | Records | Mean gain (`post_test - pre_test`) |
|---|---:|---:|
| A | 5 | 22.0 |
| B | 5 | 7.8 |

The filter in prompt 9 returns IDs **1–5**, all in A. The top three in prompt 10 are IDs **1, 2, 3**, with gains **23, 23, 22**. The final dataset contains **10 records**.

## Repeat or finish

To finish, type `/quit` in the agent, stop the server with **Ctrl+C**, then run task **05**. Data remains on disk.

For another demonstration from an empty database, close the agent and server, run **01** with a new name such as `rehearsal_two`, then run **02 → 03**. Change the database name in the first prompt to match. Chat and verification use the remembered name. Existing databases are not deleted.

The free agent keeps confirmed schema metadata, not a complete conversation history. Name the table and fields in follow-up questions. If a write fails or is interrupted, inspect the current data before sending it again.

## Further capabilities

The PostgreSQL MCP server also supports broader administration, data transfer and maintenance. The original extended exercises are available through **File → Open Workspace from File… → [PostgresMCP-Advanced.code-workspace](PostgresMCP-Advanced.code-workspace)**. That workspace retains the old task numbering used in the [extended free-chat guide](docs/DAY5-FREE-UK.md) and [guided lesson](docs/DAY5-UK.md).

For deployment choices and operations, read the [operator guide](docs/OPERATIONS.md). For live-model evidence, simulated-provider checks and limitations, read [TESTING.md](docs/TESTING.md).

## Development

Use Python 3.12 in the project virtual environment:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
ruff check .
ruff format --check .
```
