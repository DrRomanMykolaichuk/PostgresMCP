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

## GitHub-hosted verification

At [2e4876f](https://github.com/DrRomanMykolaichuk/PostgresMCP/commit/2e4876f9d6f8e3ea7c2fa0df6510b9ebd6596d54) the following checks ran on disposable hosts.

| Evidence | Observed result |
|---|---|
| [Native Windows](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50464896226/job/155712602187) | 40 tests passed on the windows-2025-vs2026 image without Docker. |
| [Native Ubuntu](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50464896226/job/155712602070) | 40 tests passed on Ubuntu 24.04 without Docker. |
| [Compose](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50464896226/job/155712602277) | PostgreSQL 17.11 started. All four service accounts connected and the cluster stopped. |
| [Live Ollama](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50464896106/job/155712601622) | Llama 3.2 3B (model ID a80c4f17acd5) requested query. The reader MCP server returned A, 5, 22.0 and B, 5, 7.8. The model repeated both correctly. |

The separate Ollama check exposes one read tool and supplies a specific SQL statement. It verifies the tool request, real MCP call and returned values. It does not measure independent SQL generation or model reliability across prompts. The standard tests simulate provider responses, including Groq. A real Groq call, an interactive VS Code GUI rehearsal and model-generated administrative changes were not tested. Automated tests and the two-process terminal rehearsal exercised the database changes separately.

To repeat the live check, start Ollama, pull llama3.2:3b, install the project requirements and run the following from the project root. The check starts its own temporary cluster, seeds only synthetic data and shuts the cluster down at the end. The standard 40 tests do not require the model.

```bash
python -m tests.live_model
```

The [live workflow](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/workflows/ollama.yml) can also be run manually. For a presentation, run the preflight in [the Day 5 guide](DAY5-UK.md) on the actual laptop. No security certification, production workload test or backup recovery guarantee is implied.
