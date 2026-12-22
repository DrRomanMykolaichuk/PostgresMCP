# PostgresMCP

## Day 5 · вебдемонстрація за 30 хвилин

У Windows двічі клацніть **Start-Day5.cmd** у корені проєкту або скористайтеся VS Code. Потрібен Python 3.12. Залиште вікно запуску відкритим.

 **Terminal → Run Task… → 21 | Day 5 - Open web lab** готує середовище й відкриває [локальну сторінку](http://127.0.0.1:8787). Якщо браузер не відкрився, натисніть Ctrl і клацніть адресу поруч із Day 5 ready. Коли порт 8787 зайнятий, використовуйте саме адресу з вікна запуску. Сторінка запускає локальний PostgreSQL під час першої перевірки. Після виправлення помилки натисніть Check services. Для роботи з моделлю заздалегідь запустіть Ollama та завантажте llama3.2:3b через завдання 11. Окремо запускати 02 і 17 не потрібно. Після запуску Ollama натисніть **Check services**.

### Від запиту до результату

Введіть **List all databases** у **Ask the agent**. Покажіть результат у чотирьох вкладках.

- **Visualization** показує назви баз та статуси. Для графіка застосунок підраховує кількість баз кожного статусу. Для структури схеми він рахує видимі стовпці таблиць. Модель обирає таблицю, горизонтальні або вертикальні стовпчики серед сумісних варіантів. Вибір можна змінити вручну. Для неповних вибірок або несумісних даних залишається таблиця.
- **AI Analysis** показує коментар вибраної моделі. У керованих вправах натисніть **Explain** для отримання коментаря і вибору графіка. Без моделі візуалізація використовує локальні правила. Великі або неповні вибірки варто спочатку агрегувати. Перевіряйте висновок за таблицею.
- **MCP Protocol** показує метод tools/call, параметри та результат SDK для останнього виклику користувача. Це прикладний рівень без транспортних заголовків.
- **SQL** показує команди, передані драйверу під час цього виклику, базу, стан виконання та ознаку пакетної операції. Значення прив’язаних параметрів не підставляються. Текст SQL і відповідь MCP можуть містити дані, тому для показу аудиторії використовуйте синтетичні приклади.

### Підключення іншого сервера

Відкрийте **PostgreSQL → Connections**. **Workshop** використовує окремий навчальний кластер на порту 55432. **Local** підключається до вже запущеного сервера на цьому комп’ютері. **Remote** підключається до сервера за IP або DNS-іменем з TLS і перевіркою імені хоста.

1. Виберіть тип сервера. Для Local або Remote задайте ім’я профілю, адресу, порт (зазвичай 5432), службову базу (типово postgres), виділену роль без SUPERUSER, SSL та пароль. Для віддаленого сервера вкажіть ім’я із сертифіката. Довірений сертифікат центру сертифікації можна вказати через `PGSSLROOTCERT` у локальному `.env` перед перезапуском завдання 21.
2. **Test connection** перевіряє вхід та каталог, зберігаючи активне підключення. **Save profile** записує параметри у `.local/profiles.json` (або каталог `PGMCP_HOME`). Пароль і дозвіл на зміни не зберігаються у профілі. Для редагування виберіть запис у Saved profiles і збережіть під тим самим ім’ям. **Delete profile** видаляє тільки запис.
3. **Connect** перемикає сервер після перевірки. Виберіть базу у списку PostgreSQL. За замовчуванням доступне лише читання. Для запису перед підключенням увімкніть **Allow changes**. Роль повинна мати потрібні права. Зміни підтверджуються у браузері. Автоматичне створення та зупинка зовнішніх серверів не виконуються.
4. **Disconnect** прибирає активні реквізити з вебсеансу. Повторне підключення потребує введення пароля. **Workshop → Connect** повертає попередню навчальну базу в межах того самого запуску вебсервера. Після перезапуску завдання 21 він знову стартує у режимі Workshop.

Сторінка призначена для одного оператора. Усі вкладки використовують спільне активне підключення. Для конфіденційних даних вибирайте локальну модель і перевіряйте права доступу до схеми public. Groq отримує контекст запиту, який може включати схему та вибірку.

### Як повернутися до наявної бази

1. У блоці **PostgreSQL** перевірте адресу сервера. Список показує фактичний каталог підключеного сервера, включно з базами попередніх запусків. **Refresh databases** оновлює його. Окремий системний екземпляр PostgreSQL на іншому порту має власний каталог.
2. Виберіть доступну базу. Вебінтерфейс показує активну назву, очищує попередні результати й читає структуру доступних таблиць. У **Database Snapshot** перевірте фактичну роль, базу й порт. Виберіть схему та натисніть **Show tables** для прямого виклику MCP без моделі. USAGE показує доступ до схеми, SELECT — кількість таблиць і представлень із правом читання хоча б одного стовпця. Спочатку вибирається public, якщо там є доступні таблиці, інакше перша доступна схема. Для вибірок поза public явно вказуйте схему в запиті. Системні, шаблонні, закриті для підключень бази та бази без права CONNECT видно з позначками. Доступ до таблиць залежить від прав ролей PostgreSQL.
3. Виберіть модель і в **Ask the agent** введіть “List databases”, “Show tables in the current database” або запит про конкретну таблицю. Для змін перевіряйте назву бази та SQL перед підтвердженням. Під час операції перемикання заблоковано.
4. Для керованої вправи натисніть **New run**. Попередні бази зберігаються. Вибір у браузері діє лише для поточного вебсеансу й не змінює постійний список доступу окремого MCP-сервера.

### Інструменти та розмова з моделлю

- **MCP Server → View tools** відкриває перелік із MCP `tools/list`. Розгорніть назву для перегляду опису та JSON-схеми параметрів. **Agent enabled** позначає набір інструментів навчального агента. Решта доступні лише на сервері.
- **Agent → Free chat** відповідає на довільні текстові запити без доступу до бази. Наприклад, «Поясни на прикладі двох груп, чим середній бал відрізняється від середнього приросту». Надсилання через кнопку або Ctrl+Enter. Історія окрема для кожної моделі у вкладці. У запит потрапляють останні шість пар реплік і поточне повідомлення. Для Groq вони передаються хмарному сервісу. **Clear chat** очищає локальну розмову вибраної моделі.
- **Ask the agent** виконує запит до поточної бази через MCP. Наприклад, «Покажи середній приріст post_test мінус pre_test для кожної group_id з таблиці results». Запити до бази й результати не додаються автоматично до Free chat.

### Вибір моделі

У полі **Agent** виберіть модель зі списку Ollama або налаштовану Groq. Можна перемикатися між запитами без втрати бази. **Refresh models** оновлює перелік незалежно від запуску PostgreSQL. Якщо Ollama не відповідає, запустіть її і перевірте [локальний список моделей](http://127.0.0.1:11434/api/tags). Якщо список порожній, завантажте модель через завдання 11. Для локальної моделі за замовчуванням задайте `OLLAMA_MODEL` у файлі `.env`. Сумісність окремих моделей зі структурованими відповідями може відрізнятися.

Для Groq задайте `GROQ_API_KEY` і `GROQ_MODEL` у локальному `.env` та перезапустіть завдання 21. Ключ залишається на сервері. Поява Groq у списку означає, що ключ задано. Авторизація перевіряється під час запиту. Обравши Groq і натиснувши **Send to Groq** або **Explain with Groq**, ви передаєте хмарному сервісу запит, потрібні відомості про схему або результати. Використовуйте дозволені синтетичні дані. Шість керованих кроків працюють без звернень до хмарної моделі.

| Час | Дії викладача |
|---|---|
| 0–5 хв | Поясніть три індикатори. MCP працює в цьому ж процесі через транспорт у пам’яті. Idle між запитами є нормальним станом. |
| 5–12 хв | Create database → Build two tables → Import 10 scores. Перед кожною зміною перегляньте дію та натисніть Approve change протягом 120 с. Покажіть кількість записів до та після імпорту. |
| 12–20 хв | Inspect scores. Запитайте, яка група покращила результат більше. Compare gains дає 22,0 і 7,8 бала. Count gains ≥ 10 дає 5 і 1 учасника відповідно. Дані синтетичні. |
| 20–28 хв | Explain with Ollama або Explain with Groq коментує поточну вибірку. У полі Ask the agent надішліть готове запитання про середній підсумковий бал. Відкрийте MCP Protocol для перевірки інструмента й SQL для команд сервера. |
| 28–30 хв | Обговоріть різницю між підсумковим балом і приростом. За відсутності моделі всі шість керованих кроків працюють через MCP. |

Сторінка розрахована на одного оператора та локальний навчальний кластер. Стан оновлюється після запиту або Check services. New run обирає нове ім’я, попередні бази залишаються на диску. Для завершення зупиніть завдання 21, потім виконайте 10 для PostgreSQL. Для окремої перевірки на одноразовому кластері запустіть tests/web_smoke.py з Playwright та Chromium при відкритій сторінці. Тест автоматично підтверджує три навчальні зміни.

Control PostgreSQL through a local MCP server. Inspect schemas, create databases, run SQL, import CSV or JSON, review transactions, manage roles and restore a backup. An independent terminal agent works with Ollama or Groq. The model never needs a database password.

**[Day 5 у вільному чаті](docs/DAY5-FREE-UK.md)** · [Керована демонстрація](docs/DAY5-UK.md) · [Протокол вільного чату](docs/DAY5-FREE-TRACE.md) · [Operator guide](docs/OPERATIONS.md) · [Test scope](docs/TESTING.md)

## From a fresh clone to a running lab

Use Python 3.12 x64 and an ordinary user account. Docker and a system PostgreSQL service are optional. First run needs internet to install packages. On Linux the native binaries require libxml2.so.2. On systems without that ABI set PGMCP_BIN to a compatible PostgreSQL 17 bin directory. The lab bundles a third-party distribution of PostgreSQL 17.11 via [postgresql-binaries](https://pypi.org/project/postgresql-binaries/17.11.0/). Keep this isolated cluster for approved test data.

## Day 5 with real Ollama

Open the project folder in VS Code. Choose **Terminal → Run Task…** for each number. Install [Ollama](https://ollama.com/download) first and make sure its local service is running.

| Goal | VS Code tasks |
|---|---|
| Free chat with a fresh target | **01** prepare → **11** pull Llama 3.2 3B → **18** test on a disposable cluster → **02** administrator → **03** check targets → **17** type requests → **06** verify |
| Repeat free chat | **15** allow a new name, restart **02**, choose the name in **19** and verify it in **20**. |
| Guided preflight with a disposable database | **01** prepare Python and PostgreSQL → **11** pull Llama 3.2 3B → **12** run the live test |
| Teach from an empty database | **02** keep the administrator server open → **03** check targets → **13** live guided session → **06** verify |
| Rehearse with operator approval | Use **14** in place of 13 for a fresh practice_lab. |
| Repeat using another name | **15** allow a name, restart 02, then **16** choose that name. |
| Ask independent questions | **07** offers read tools. **08** exposes all tools in the active server mode. |
| Fallback without a model | **04** and **05** run the scripted exercise only. |

For **free chat** start task **17** and type one request per turn. For example, ask “Which databases are available to me, and which already exist?” followed by “Create a new database named research_lab.” The client asks Ollama to choose a supported tool from the live MCP inventory and then to supply its arguments. The database is pinned to the launch target. Ollama proposes SQL and transaction decisions. For integer ranges, the client compiles a bounded insert from model-provided parameters. For previews, it can append a returning clause. Confirm each write separately on the server. There is no lesson state machine or automatic write replay. Your existing database is accessible in this mode, so always check the target before approving changes.

Run `python -m tests.free_live` to reproduce the isolated test. For the actual conversation, start `python server.py --mode administrator` in one terminal and `python agent.py --free --model llama3.2:3b` in another, using the project virtual environment. Add `--database my_lab` to the agent for another allowlisted database. Use `/tools`, `/reset` or `/quit`. See the [free chat guide](docs/DAY5-FREE-UK.md) and [observed prompts and SQL](docs/DAY5-FREE-TRACE.md).

The **guided** client puts a natural-language prompt on screen. Press Enter to send it or rephrase the same task. Ollama generates SQL and arguments using structured output. The lesson constrains operations and selects the transaction policy. For the 20-row batch, the model extracts five parameters and the client builds the INSERT. The operator approves writes at the server. Tasks **07–08** use the provider's native tool calling interface. The **scripted** fallback has no inference. See [observed behavior, failures and limitations](docs/TESTING.md).

Task 12 starts a fresh temporary cluster, a real MCP HTTP service and a live model client. A test operator approves only lab operations inside that process. It never grants automated approval to the interactive server. To repeat from the project venv, run `python -m tests.day5_live`. Append `--questions` to test two audience questions in free mode as well. The following manual examples demonstrate guided practice. They assume you already ran `ollama pull llama3.2:3b` once.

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
& $python agent.py --day5 --database practice_lab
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
.venv/bin/python agent.py --day5 --database practice_lab
.venv/bin/python manage.py verify --database practice_lab
```

Review each change in the **server terminal**. Type its four-digit code there or press Enter to deny. The live lab requires Ollama with `llama3.2:3b` installed. It checks ten synthetic scores, rolls back an update, commits it, restores the original data, adds 20 records for C, grants a reviewer read access and checks a query plan. With no model, replace `--day5` with `--demo --extended`. Every run needs a fresh database name. Keep `research_lab` for the live session.

## Native provider tool calling (tasks 07 and 08)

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

The service code in [pgmcp](pgmcp) is independent of the teaching dataset. The [research lab](examples/research_lab) contains the fixture, guided prompts, live checks and scripted fallback. [manage.py](manage.py) handles isolated cluster setup, lifecycle and verification. The MCP server uses 127.0.0.1 port 8765. The lab database uses port 55432. The operator can add target names with `python manage.py allow --database my_lab` followed by a server restart.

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

