# Verification and sprint coverage

## Free chat verification

[Live chat run on 19 December 2026](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50474263310/job/155742014628) · [Session trace](DAY5-FREE-TRACE.md) · [VS Code guide](DAY5-FREE-UK.md)

The complete test passed 25 English requests and three Ukrainian follow-ups with Ollama Llama 3.2 3B and PostgreSQL 17.11 on Ubuntu 24.04. The model chose 8 distinct tools for 28 calls. There were 13 test-operator approvals. The session took approximately 191 seconds from the first prompt until the independent verification. This excludes downloads, setup and human pauses. GitHub Actions ran Ollama locally on CPU in a container. On a workstation tasks 17–20 use native Python, local Ollama and PostgreSQL without Docker.

Use VS Code task 18 or run `python -u -m tests.free_live` with the project virtual environment and a running local Ollama. Task 17 runs the same [Chat.turn](../pgmcp/chat.py) for keyboard input. The test calls it with plain strings in one continuous session. The test's expected results and step labels stay outside the client and model. The free chat implementation in `pgmcp/chat.py` has no import of the prompts, fixture, answer key or scripted demo. The model sees neither an expected tool nor a tool restriction selected by the test for a particular turn.

The server publishes its tools through the MCP Python SDK. The free client intersects them with the nine operations it supports. For each turn, the local Ollama chat endpoint receives the user text and a menu. Structured output selects a tool name or requests clarification. Further calls extract the file, role action, transaction decision, SQL or other arguments. No prewritten SQL answer is sent with the user input. If a proposed SQL statement and tool disagree, a model can reconsider before invocation. Each turn makes at most one MCP call. A tool error, human refusal, timeout or missing result never triggers an automatic write replay. Approval on the administrator terminal is still required for changes.

The verified numbers come from actual MCP responses and an observer with a second PostgreSQL connection. It checks database existence, relations, the foreign key, the CSV source, changes to participant 10, the persisted value after each transaction, the contents of the added group and privileges. It also compares the aggregated view with an independent calculation from the underlying records. The last verification uses the same reader as task 06. Test-only automatic approval is scoped to the disposable cluster. If a step fails, later model proposals are labelled `DRAFT ONLY` and never counted as executed steps.

### Findings from the iterations

| Run | Observed failure | Resulting change |
|---|---|---|
| [Original native tool calling](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50470552510/job/155730411924) | The first two turns worked. The model then printed an invented create_table call as ordinary text. It never contacted MCP for the table. | Give Ollama an explicit choice from the live client/server capability intersection. The original diagnostic records a stop even though its workflow completed. |
| [First structured choice](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50470744960/job/155731039191) | The first table was created. The next table prompted a second attempt at provisioning the database. | Exclude creation once existence has been established. Retain metadata from confirmed operations. |
| [Import and synthetic rows](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50471143279/job/155732302737) | The model invented a file name for an ordinary insertion. A later unexecuted batch proposal had wrong scores even though its gains looked plausible. | Require an explicit CSV or JSON filename and bound literal batches. Check individual rows as well as averages. |
| [SQL and tool mismatch](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50471576762/job/155733638225) | The SQL for a two-row insert disagreed with the proposed operation. A later draft supplied CREATE VIEW to a read tool. | Allow a second model choice before execution and validate the proposed SQL against PostgreSQL syntax. |
| [After 17 successful requests](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50472191461/job/155735575454) | The database returned 22 and 7.8 but the model repeated 14.2 in its explanation. It then proposed a long literal list with arithmetic errors. | Return a scalar verbatim. Send labelled result records to Ollama and suppress prose containing unfamiliar numbers or SQL. Use schema-based range parameters instead of asking the model to enumerate a long batch. |
| [Incorrect offsets](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50472779976/job/155737430259) | The disposable DB received offsets 41 and 42 instead of 30 and 40. Row-by-row verification caught the mismatch. | Reject invented integer inputs and disagreement with explicitly labelled offsets before invoking MCP. |
| [First complete free conversation](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50473244290/job/155738872446) | All 28 tool calls passed in about 122 seconds. One of the optional explanations contained an unfinished JSON fragment despite correct rows. | Show a compact labelled table before asking for prose. Discard fragments and provide the original rows if the explanation is unavailable. |
| [Repeated full run](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50473726918/job/155740367588) | All 28 database requests and independent checks passed again. Two explanations stopped in the middle of a sentence. | Request one fresh sentence from the measured rows without supplying tools or repeating the database operation. Require six nonempty explanations and the leading group in the ranking answer. |

### Text quality on the final run

The model answered the small tabular queries with six explanations. For turns 23 and 25 the agent obtained a complete sentence on the second attempt without making another database call. All reported scores and sample sizes matched the returned rows. The wording still needs instructor review. In turn 23 the model called a view a table. The Ukrainian answer in turn 27 used Cyrillic group labels. See the original wording in the trace.

### Additional checks

- The same code path in free chat was checked in a local Linux terminal with an interactive administrator process and a separate `agent.py --free` client. The harness entered the 28 prompts on stdin, replayed recorded Ollama replies and entered 13 confirmation codes in a pseudo-terminal. The real PostgreSQL verifier matched 30 stored rows. The live model workflows did not use replayed replies. No GUI automation of the VS Code application was performed.
- [Guided regression](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50473727029/job/155740367649) passed the original 19 prompts, interpretation and both follow-ups. [Standard checks](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50474263351) cover Windows, Ubuntu and the separate Compose lifecycle.
- [Isolated wording check](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50473290503/job/155739015353) measured proposals for seven range phrasings. Four produced the intended bounded insert and three were rejected. The probe had no MCP execution. This is why task 18 tests specific language and the instructor still approves the final operation.

### Scope and limitations

In this chat the model selects a supported tool with Ollama structured output. This differs from the native multi-call interface in tasks 07 and 08 and the guided sequence in task 13. The conversational code has no workshop step numbers or answer key. It uses a fixed database target, confirmed schema metadata, a client capability list, one tool invocation per request and human review. For an update without a returning clause it adds `RETURNING *` so a preview can be inspected. For consecutive ID ranges the agent asks Ollama to select the source and supply the endpoints, constants and offsets. The client uses psycopg to render these proposals as one SQL statement for the existing transaction tool. The capability covers simple tables with a leading integer, constant text fields and integer offsets from that key. It requires previously inspected column types and supports at most 1,000 rows. Literal VALUES lists are limited to ten rows. Larger ordinary datasets can be loaded from staged files.

Query results remain authoritative. The explanation check is a heuristic. An answer can assign an observed value to the wrong group or misstate a relationship. The live test verifies tool results and persisted data. The accompanying trace permits a separate human review of the model's wording. General paraphrases can change the model decision. One passing conversation is not an estimate of reliability.

## Guided lesson · Observed result on 19 December 2026

[Full live workflow](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50469261112/job/155726300849) · [Tested revision](https://github.com/DrRomanMykolaichuk/PostgresMCP/tree/e3933ba927e3bc65450221711ae7d698d9633e77) · [Prompt and response record in Ukrainian](DAY5-TRACE.md) · [Cross-platform checks](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50469261128)

Llama 3.2 3B passed all **19 database prompts**, the **interpretation** and **two free-agent requests** against a new cluster. There were 25 MCP tool calls, including the preflight and persistence checks, and 13 approvals by the disposable test operator. The guided run took 71.2s on this CPU excluding startup, model download, human pauses and the two free questions. The final verification matched all 30 synthetic observations. Group sizes were 5, 5 and 20. Mean gains were 22.0, 7.8 and 10.0. The observed signed A minus B differences were 14.2, 14.2, 12.2 and 14.2 across the original state, rollback, commit and restore.

The Windows and Ubuntu jobs each passed 69 tests. The separate Compose lifecycle check passed. The model identifier was `a80c4f17acd5`. The CI Ollama image digest was `sha256:f9a92abdf334d4b28a0f4549ba42b155382ed8cfb154e9a88411daa61fad8c60`. The workflow pulls the current model tag so later downloads may differ.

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

## Live Day 5 rehearsal

To run the complete exercise using your local Ollama, install the requirements and run the following from the repository root in the virtual environment. VS Code tasks 11 and 12 do the same thing after task 01.

```bash
ollama pull llama3.2:3b
python -m tests.day5_live
```

The test starts PostgreSQL 17.11 and an administrator HTTP MCP server in a new temporary workspace on loopback. Its test-only approver accepts a small set of actions in that cluster. The named database does not exist at the start. The only input dataset is [scores.csv](../examples/research_lab/scores.csv). The test does not seed tables, replay SQL answers or call the scripted demo. It uses the same prompt generation and invocation code as the interactive client. It bypasses the keyboard pauses and substitutes the test approver for the instructor.

After each database prompt, an observer opens a new read-only connection to verify the effect. Checks include the foreign key, every original CSV row, before/after values for participant 10, the 20 additional records, aggregate view against recomputation, role flags, SELECT and absence of INSERT, UPDATE, DELETE and TRUNCATE privileges. The final model explanation is checked for the leading group and signed difference. The sentence still requires human review. Task 06 compares each stored row with the CSV and the arithmetic rule for C, when present, then calculates the gap directly from the observed means.

To add the two task 07 audience questions, run `python -m tests.day5_live --questions`. This is the version used by the [live workflow](../.github/workflows/day5.yml). It exercises the free agent using Ollama's OpenAI-compatible tool calling API on the completed database. The test inspects actual MCP query results. Review any English explanation against the returned numbers.

### How the test changed the client

| Evidence | Observation | Change |
|---|---|---|
| [Free agent with seven tools](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50465646600/job/155715072886) | The seven-tool agent listed and created the database, then called create_database again for a table request. PostgreSQL rejected it with 42P04. The diagnostic job recorded False and stopped at prompt 3. | Remove create_database from the free agent choices when the target exists, reject duplicates before approval and use one purpose per guided prompt. |
| [First guided run](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50465956507/job/155716046446) | The two tables and ten records were created. At prompt 8 the model divided an unaggregated score difference by the count. PostgreSQL rejected the grouping with 42803. | Explain the intended aggregate functions in the SQL instructions, check for both functions and verify the actual numeric results. |
| [Transaction check](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50466226729/job/155716885516) | Prompts 1–10 passed. At prompt 11 the model bundled three updates, including a change to the other participants. The client rejected that proposal before any write. Its retry omitted RETURNING. | Keep the model responsible for one update. Match the single id and score before execution. Put a separate verification read inside the same transaction and let the lesson control rollback or commit. |
| [Extension to C](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50466477934/job/155717658559) | The model passed steps 1–13, including rollback and commit, then proposed inserting A, B and C together. A and B already existed. PostgreSQL rejected the duplicate with 23505. | Ask for one new row, check literal group identifiers before execution, and reject attempts to replay the initial import. |
| [Generating 20 rows](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50466787152/job/155718618316) | Prompt 14 passed. At prompt 15 the model tried to reuse a column alias within the same SELECT list. PostgreSQL returned 42703. | Ask for the series in FROM and reject a missing source, a wrong interval, an incorrect cohort or unexpected arithmetic before approval. |
| [Second attempt](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50467103344/job/155719602817) and [repeat](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50467222239/job/155719983420) | Rephrasing did not fix the alias. The model produced the same invalid SQL twice. The client rejected both proposals before calling MCP. | For the bulk insert only, extract the group, inclusive ID interval and score offsets through structured output. Validate all five values. The client builds one SQL statement with psycopg literals and shows it for approval. |
| [Parameter extraction](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50467368159/job/155720434908) | A text-only response failed validation twice at step 15 before any batch write. | Use an integer JSON schema for the endpoints and offsets, require a letter for the group and report the invalid field. |
| [View with C](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50467660100/job/155721339404) | The model extracted all five parameters correctly and all 30 records matched. On step 16 it attempted nested JSON aggregation instead of reading the view columns. | Separate the transport format from the SQL output. Request ordinary columns from the view and validate direct reads for the report and plan. |
| [First complete database path](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50467943043/job/155722224946) | All 19 database actions passed. The model then claimed that C led and A minus B was −14.2. The verifier rejected that interpretation. | Rank the measured means numerically, omit sample sizes from this explanation and preserve the measured sign. Check the proposed leader and difference against the data. Allow one more explanation with no additional database writes. |
| [Interpretation format](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50468305937/job/155723328015) | The leader was correct. The text field contained > 14.2, then −14.2, instead of the exact observed value. Neither answer passed. | Pass the measurement as a JSON number and require a numeric response. Run both read-only questions independently of the explanation when all 19 database checks have passed. |
| [First full lesson and audience test](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50468558797/job/155724113274) | All 19 checks and the interpretation passed in 61.0 seconds. The agent wrote an invalid grouped query for an additional free question. PostgreSQL rejected it with 42803, making the overall job fail. | Ask for all three rows from the existing view. Let participants identify the largest group. Test both audience questions even if one fails. |
| [Audience counts](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50468888714/job/155725139396) | The 19 prompts and interpretation passed again in 89.8 seconds. The first free request retrieved the three correct counts. In the second the model used a placeholder table_name. PostgreSQL returned 42P01. | Give the table name and the column names explicitly in the question, leaving query construction to the model. |

The following comparison describes the original Day 5 routes. In tasks 07 and 08, the model requests MCP tools through the provider's native tool calling API. Task 17 uses the structured selection described above. In guided mode, Ollama returns a typed proposal for each natural-language prompt. The client constrains the action family and database, validates proposed SQL, and calls MCP. The teaching plan never supplies a completed SQL answer to the model. It adds a fixed diagnostic read for the changed row and reuses the earlier model-generated gap query to verify persistence. The scripted demo is a fallback with no model inference.

### Boundaries of these checks

The local launch uses native Ollama and the bundled PostgreSQL binaries. The live CI job runs Ollama in a container bound to the loopback interface of an Ubuntu 24.04 runner. The agent, PostgreSQL and HTTP MCP run on the runner itself. No cloud model key is used. The standard Windows and Linux jobs use simulated providers for their model tests. They do not open VS Code.

In a separate Linux terminal check, the administrator process and the interactive client ran with actual PostgreSQL, simulated model responses and a simulated operator entering the displayed review codes. A repeat used the recorded proposals from the first complete live lesson, replayed locally only to test the prompts and keyboard interaction. All 13 approvals went through and the verifier saw 30 rows. A separate rehearsal using another database name left both standard targets available. Repeating that name was refused. This terminal check and the real-model workflow test different parts of the demonstration.

The exact wording and environment affect small models. The live workflow tests the supplied English requests with temperature zero and seed 42 in guided mode. It does not establish a success rate across machines, languages, model versions or paraphrases. Run task 12 on the presentation computer before relying on the live exercise. Use local disposable data only.
