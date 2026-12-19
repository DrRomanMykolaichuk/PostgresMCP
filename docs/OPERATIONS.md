# Operator guide

## Scope and connections

PostgresMCP is a local, single-operator tool for an isolated PostgreSQL installation. Start the server separately from the terminal agent. The server binds to 127.0.0.1, checks a random bearer token from `.local/token`, rejects browser origins and permits 180 authenticated HTTP requests per minute. Do not forward the port. Local processes running as your OS account can read local files. Keep your user profile private. On Windows, restrict directory access with your account ACLs.

The default PostgreSQL endpoint is 127.0.0.1 port 55432. The MCP endpoint is `http://127.0.0.1:8765/mcp`. Python commands here assume the project venv. Run `python server.py` for reader or select one of the following modes with `--mode`. Modes are cumulative. Change mode by restarting the server.

| Minimum mode | Tools | Behavior |
|---|---|---|
| reader | list_databases, inspect_schema, query, explain, diagnostics | Discover allowed targets, read a SELECT, get a JSON plan or inspect aggregate activity |
| editor | transaction, import_data, export_data | Submit DML, stage a CSV or JSON import, write an export |
| developer | transaction with DDL, maintain | Create, alter, rename or drop supported objects and run ANALYZE or VACUUM |
| administrator | create_database, drop_database, manage_role, share_schema, backup, restore | Database lifecycle, client roles, access to custom schemas, logical dump and restore |

For another MCP host use local stdio with command `<project>/.venv/bin/python` and arguments `<project>/server.py --transport stdio`. On Windows use the corresponding `.venv\Scripts\python.exe` path. Set absolute paths. Stdio supports reader mode only. Changes require the separate interactive HTTP server terminal. Avoid exposing other write-capable tools or local secrets to the AI host.

## Permissions and data

The setup utility creates a separate PostgreSQL cluster with four service logins. `pm_administrator` can create databases and roles and is a member of `pm_developer`. The developer owns newly created databases. Reader and editor have separate grants on public. The bootstrap superuser is used only for setup. The server refuses superuser profiles at startup. Use only trusted databases, schemas, functions and archives. SQL parsing and the four profiles do not provide a sandbox for adversarial SQL or malicious database objects.

The allowlist starts with three empty **names**. Use `python manage.py allow --database my_lab` to add a name locally. Restart the server after changes. Use simple lowercase identifiers with underscores. The server does not expose system databases. `list_databases` includes allowed names that do not exist yet. After creating a custom schema, use `share_schema` to grant the two service profiles access to existing objects and future objects created by the developer. Review those grants before approval.

`manage_role` accepts names beginning with `client_`. The actions are `create_role` (NOLOGIN), `create_login`, `grant_reader`, `grant_editor`, `revoke` and `drop`. Login passwords are created locally and written once under `.local/credentials`. Protect or remove the local secret file after secure transfer. The model receives only its filename. Roles are cluster-wide. Review each database and schema separately. Changing the access level replaces direct table and sequence grants and changes database CONNECT. Inherited and PUBLIC privileges may still apply. Revoke grants and handle dependencies before dropping a role. Review existing connections separately.

The audit log at `.local/audit.jsonl` contains UTC timestamps, mode, database, operation, elapsed time and decisions. The log omits raw SQL and record values. Keep PostgreSQL logs, approval screens, exports, backups and agent transcripts private. Approval happens in the server terminal for each change, including an executed rollback. Denial stops the call. If the connection is lost, check committed state and reject any stale request in the terminal before retrying.

## SQL and transactions

The agent can generate SQL dynamically. PostgreSQL parses the executed command and pglast first checks a subset of statement types. Each array item in `transaction` is a single command. Use one batch for related changes. The entire batch executes on one connection. A failed statement rolls back the batch. `commit` defaults to false. A rollback still executes statements and can advance sequence counters. Use a disposable database to test changes. Database creation and deletion run outside the transaction tool. Creation and subsequent grants are separate operations. Inspect the target if the second phase fails.

Accepted SQL includes SELECT, joins, CTEs, common analytical functions, INSERT with ON CONFLICT, UPDATE, DELETE, MERGE, CREATE TABLE/SCHEMA/INDEX/VIEW, ALTER TABLE, rename, TRUNCATE and selected DROP targets. Stored program definitions, arbitrary session commands, COPY and role management via free SQL are outside this interface. See [policy.py](../pgmcp/policy.py) for the full function allowlist. There is a 15 second statement timeout, 3 second lock timeout and 20 statement batch limit. Query returns at most 1000 rows, default 100. Use small projections since row width is not capped. Decimal results are encoded as strings to preserve precision.

### Example calls

In the following Bash examples the selected database must exist. These direct calls are useful when checking model behavior. On Windows invoke the same tools through the agent or use the walkthrough.

```bash
python agent.py --call inspect_schema --params '{"database":"research_lab"}'
python agent.py --call query --params '{"database":"research_lab","statement":"SELECT * FROM learning_gains"}'
python agent.py --call transaction --params '{"database":"research_lab","statements":["UPDATE results SET post_test=68 WHERE id=10 RETURNING id,post_test"],"commit":false}'
python agent.py --call export_data --params '{"database":"research_lab","statement":"SELECT * FROM learning_gains","filename":"results.json"}'
python agent.py --call backup --params '{"database":"research_lab","filename":"day5.dump"}'
python agent.py --call create_database --params '{"database":"restore_lab"}'
python agent.py --call restore --params '{"database":"restore_lab","filename":"day5.dump"}'
python manage.py verify --database restore_lab
```

Stage imports under `.local/imports`. CSV uses UTF-8 with a header. A JSON file must contain a non-empty array of objects with identical keys and scalar values. Imports append within one transaction and allow up to 2 MB and 10,000 rows. Export uses fresh filenames in `.local/exports` and refuses truncated results. For untrusted text prefer JSON. CSV is raw data and spreadsheet software may interpret formula-like strings.

Backups use local pg_dump custom archives in `.local/backups` and omit ownership at restore and access grants. The service developer must be able to read all data. Restore only your own trusted archives to a new empty database. The checksum detects accidental changes and cannot establish trust. Reapply grants, check results and review sequences. Role definitions and cluster settings require separate administration. The maintenance utility timeout is 120 seconds. This is a logical lab backup facility.

## Optional Compose setup

Compose runs PostgreSQL only. MCP and the agent stay on the host for terminal approvals and local model access. In a fresh checkout with the venv dependencies installed and Docker Compose v2 running, use the following commands.

```bash
python manage.py setup --docker
python server.py --mode administrator
```

Use the same `agent.py` commands, `manage.py stop` and `manage.py start`. Keep the volume and the corresponding private `.local` directory together. Do not reuse existing cluster credentials or a volume from another checkout.

## Existing PostgreSQL installation

To use an existing lab, select a separate private `PGMCP_HOME` directory for every process. Run `python manage.py init-files` to create local directories and a new bearer token. Write `db.json` there using the following structure, replacing all placeholders outside version control.

```json
{
  "backend": "external",
  "host": "db.example.invalid",
  "port": 5432,
  "sslmode": "verify-full",
  "databases": ["approved_lab"],
  "accounts": {
    "reader": ["pm_reader", "<local-secret>"],
    "editor": ["pm_editor", "<local-secret>"],
    "developer": ["pm_developer", "<local-secret>"],
    "administrator": ["pm_administrator", "<local-secret>"]
  }
}
```

Use your PostgreSQL CA configuration and review all role grants independently. Each supplied account needs access to the postgres maintenance database for checks. Existing labs must grant explicit access to the required data. Start in reader mode. For a reader-only setup supply only the reader entry and launch `server.py` directly. The full `manage.py status` checks all four accounts. The setup and lifecycle commands are for the managed lab only. Set `PGMCP_BIN` to the directory of compatible PostgreSQL utilities to override bundled binaries, especially for newer external servers. Keep `PGMCP_HOME` outside Git or use the ignored `.local` path.
