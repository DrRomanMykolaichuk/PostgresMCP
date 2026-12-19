# Verification and sprint coverage

## Reproduction

Run the following commands with Python 3.12 in a fresh virtual environment from the repository root. Use an unprivileged account that can start local PostgreSQL processes. External services and real datasets are unnecessary.

```bash
python -m pip install -r requirements-dev.txt
python -m pip check
python -m pytest -q
ruff check .
ruff format --check .
```

## Coverage

| Sprint | Delivered behavior | How to check |
|---|---|---|
| S1 | Native PostgreSQL setup, optional Compose and discovery | Start, stop, restart a temporary cluster. Check metadata and both MCP transports. Compose has a separate CI job. |
| S2 | Database, schema, DDL, indexes, constraints and role grants | Exercise a new database, custom schema, service grants and a separate login. |
| S3 | Queries, data changes and file transfer | Insert and update, UPSERT, DELETE, CSV and JSON, capped results, refused overwrite. |
| S4 | Modes, approval, audit and atomicity | Deny operations, check reader privileges, reject invalid SQL, compare rollback with commit and force a unique-key failure. |
| S5 | Ollama and Groq client | Mock both HTTP responses. Run a simulated model turn through a real HTTP MCP session to PostgreSQL. Reject a model changing database. |
| S6 | End-to-end workshop | Run the extended scenario, validate A, B and C, and independently recompute the means. |
| S7 | Diagnostics, maintenance, backup and restore | Read activity, run EXPLAIN and VACUUM, dump and restore, check returned data and reject a non-empty target. |

## Local validation

On 19 December 2026 the Linux x86-64 run with Python 3.12 and PostgreSQL 17.11 passed **40 tests**. The package consistency and Ruff checks also passed. A separate terminal rehearsal started the server and agent as separate processes. A test harness entered the ten approval codes for a disposable extended lab. The observed A − B sequence was **14.2 → 14.2 → 12.2 → 14.2**. The independent check read A = 22.0, B = 7.8 and C = 10.0 from 5, 5 and 20 synthetic records.

The provider tests simulate model replies. They do not establish live tool selection quality, provider availability or inference time. Windows x64 wheel availability was checked separately. Windows execution, the VS Code GUI, Docker Compose and live model inference were outside the local Linux run. Check [GitHub Actions](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions) for independent CI results. Run the live provider check in [the Day 5 guide](DAY5-UK.md) before teaching.

No security certification, production workload test or backup recovery guarantee is implied.
