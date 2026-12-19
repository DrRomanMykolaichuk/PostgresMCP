# Day 5 · Показ PostgresMCP у VS Code

**12–15 хвилин · демонструє викладач · слухачам встановлювати програми не потрібно.** Після показу кожен має вміти відрізнити пропозицію моделі від виконаного запиту та пояснити, чому результат після ROLLBACK і COMMIT відрізняється. Доказом буде прогноз для нової зміни з коротким розрахунком.

## 1. Підготовка заздалегідь

Потрібні Python 3.12 x64, VS Code та інтернет для першого встановлення пакетів. Git можна замінити завантаженням ZIP з GitHub та розпакуванням. Для Windows зручно взяти короткий локальний шлях на зразок `C:\Labs\PostgresMCP`. Працюйте під звичайним користувачем. Для локального сценарію Docker і служба PostgreSQL не потрібні.

У PowerShell перейдіть у батьківську папку, де розміщуватимете проєкт.

```powershell
git clone https://github.com/DrRomanMykolaichuk/PostgresMCP.git
cd PostgresMCP
code .
```

Якщо команда `code` недоступна, у VS Code оберіть **File → Open Folder** і відкрийте каталог, що містить `prepare.py`. У **Terminal → New Terminal** перевірте, що поточна папка містить цей файл.

### Найкоротший шлях у VS Code

Натисніть **Ctrl+Shift+P → Tasks: Run Task**. Вибирайте завдання за номером. Активація PowerShell-скриптів не потрібна.

| Завдання | Коли запускати | Ознака готовності |
|---|---|---|
| **01** Prepare or start PostgreSQL | Перед репетицією та заняттям | Чотири рядки з ролями та OK |
| **02** MCP server - administrator | Залиште термінал відкритим | Адреса `http://127.0.0.1:8765/mcp` |
| **03** Check MCP tools and databases | В іншому терміналі | 15 інструментів, біля `research_lab` значення `false` |
| **04** Rehearse | Один раз до заняття | PASS для `practice_lab` |
| **05** Day 5 | Під час виступу | Покроковий сценарій у новій `research_lab` |
| **06** Verify | Після показу | Незалежне читання через psycopg дає 14,2 |
| **07** Ollama | Для запитань про вже створену БД | Модель бачить лише `inspect_schema` і `query` |
| **08** Ollama | Для самостійного керування через ШІ | Модель бачить усі інструменти поточного режиму |
| **09** MCP server - reader | Спочатку зупиніть 02 через Ctrl+C | Лише 5 інструментів читання |
| **10** Stop PostgreSQL | Після завершення роботи клієнта й сервера | Server stopped |

Перетягніть вкладку **02** у праву частину панелі термінала, щоб бачити обидва процеси. Ліворуч буде клієнт, праворуч сервер. У режимі `--step` **Enter у клієнті** запускає наступний виклик. У терміналі **сервера** перегляньте дію, базу, SQL і значення `commit`. Введіть показаний чотиризначний код і натисніть Enter для виконання. Порожній Enter у сервері відхиляє операцію. Код діє тільки для поточного запиту. Не передавайте його моделі. Для однієї операції відведено до 5 хвилин з боку клієнта. Якщо клієнт перервано, відхиліть запит, що залишився на сервері.

### Ті самі дії командами PowerShell

У першому терміналі виконайте дві команди. Повторний запуск `prepare.py` використовує наявне середовище та збережені дані.

```powershell
py -3.12 prepare.py
.\.venv\Scripts\python.exe server.py --mode administrator
```

У другому терміналі визначте шлях до Python та перевірте зв’язок.

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python agent.py --check
& $python agent.py --demo --database practice_lab
& $python manage.py verify --database practice_lab
```

Змінна `$python` існує лише в поточному терміналі. У новому вікні задайте її знову. На Ubuntu 24.04 першу команду замініть на `python3.12 prepare.py`, а замість `& $python` та `.\.venv\Scripts\python.exe` використовуйте `.venv/bin/python`.

### Підготовка моделі

Для локального ШІ встановіть [Ollama](https://ollama.com/download), запустіть програму та заздалегідь завантажте модель. Якщо фоновий сервіс уже працює, повторно запускати його не потрібно.

```powershell
ollama pull llama3.2:3b
ollama list
& $python agent.py --database practice_lab --focus query --ask "Use the query tool once. The database is practice_lab. Execute exactly this SQL: SELECT group_id, n, mean_gain FROM learning_gains ORDER BY group_id. Report both rows and stop."
```

Для повної перевірки перед заняттям можна також запустити `& $python -m tests.live_model`. Ця команда використовує тимчасову базу, окремий MCP-сервер і локальну Ollama. Вона не змінює `practice_lab` або `research_lab` у вашому основному кластері. [Результати перевірок на GitHub](TESTING.md).

Шукайте три окремі події — `AI tool request`, `MCP tools/call` та повернуті `rows`. Фраза `NO MCP CALL` означає, що модель не викликала інструмент. Можна вказати іншу встановлену модель з підтримкою tools через `--model`.

Для Groq створіть локальну копію `.env.example` з назвою `.env` і заповніть ключ за межами трансляції. Файл приховано в провіднику цього робочого простору. Відкрити його можна через **Ctrl+P** за точним шляхом або в окремому редакторі. У Groq передаються запит, описи інструментів і повернуті дані. Для демонстрації використовуйте тільки синтетичний приклад.

```powershell
& $python agent.py --provider groq --allow-cloud --database practice_lab --focus inspect_schema,query
```

## 2. Жива демонстрація

Покажіть `examples/research_lab/scores.csv`. Це десять синтетичних спостережень Research Data Analyst, по п’ять на групу. Кожен результат виміряний у балах. У коді `id` є ключем запису, `group_id` посилається на групу. Не відкривайте на екрані `.local`, `.env` чи вміст резервних копій.

| Час | Ваша репліка англійською | Що показати |
|---|---|---|
| 0–2 хв | “Can an AI assistant build a database from this file? What would you let it change?” | CSV та `agent.py --check`. Слухачі обирають між читанням, записом і створенням структури. |
| 2–5 хв | “Which part of this request should require my permission?” | Запустіть 05. Скажіть, що перші виклики задає сценарій. Схваліть створення БД і транзакцію зі структурою. Покажіть зовнішній ключ у `constraints`. |
| 5–7 хв | “Predict the difference between the two mean gains.” | Схваліть імпорт і представлення. Після прогнозу покажіть два середні та різницю. |
| 7–10 хв | “One score goes up by ten. Will the gap change by ten, two, or zero?” | Попросіть кожного записати прогноз. Порівняйте два однакові UPDATE із різними `commit`. Після повернення вихідного бала запустіть 06. |
| 10–13 хв | “Now the model chooses a tool. Where is the evidence that PostgreSQL actually ran the query?” | Запустіть 07, введіть запит нижче. Покажіть аргументи та рядки до пояснення моделі. |
| 13–15 хв | “Suppose one score in A increases by five and we commit. What should the new difference be?” | Попросіть назвати число, знаменник та спосіб перевірки. Відкрийте ключ тільки після відповіді. |

Для запуску завдання 05 вручну виконайте у другому терміналі

```powershell
& $python agent.py --demo --step
& $python manage.py verify
& $python agent.py --provider ollama --focus inspect_schema,query
```

Вставте одне коротке запитання у запрошення агента.

> Use query on research_lab. Read group_id, n and mean_gain from learning_gains. What is A minus B?

Потім дайте аудиторії обрати перевірку. Для перевірки структури попросіть модель показати зовнішній ключ. Для перевірки обчислень попросіть повторити розрахунок без представлення.

> In research_lab, use query to compute AVG(post_test - pre_test) by group_id from results. Show counts too.

Кожний запит починає окремий діалог. Зазначайте назви таблиць та умову явно. Для виходу наберіть `/quit`.

<details>
<summary>Ключ викладача</summary>

Вихідні середні прирости A = 22,0 та B = 7,8. Різниця A − B = 14,2 бала. Заміна 58 на 68 у записі 10 збільшує середнє групи B на 10 / 5 = 2 бали. Після відкату бачимо 14,2, після фіксації 12,2, після повернення бала 14,2. Запит з RETURNING показує рядок усередині транзакції. Перевірочний SELECT виконується в новому підключенні. У фінальному завданні 5 / 5 = 1, отже після фіксації маємо 15,2. Різниця описує вибірку. Даних для причинного висновку про методику немає.

</details>

## 3. Коли хочете доручити ШІ створення всієї бази

Цей варіант замінює кроки 2–10 хвилин у таблиці. Відведіть більше часу, якщо локальна модель працює повільно. Залиште `research_lab` вільною для запасного сценарію. Перед запуском сервера додайте окрему назву через термінал. Якщо сервер уже працює, перезапустіть його після зміни списку.

```powershell
& $python manage.py allow --database ai_lab
```

У першому терміналі запустіть завдання **02**, а в другому запустіть агента.

```powershell
& $python agent.py --database ai_lab --focus list_databases,create_database,transaction,inspect_schema,import_data,query,manage_role
```

Вводьте по одному запиту. Кожна дія моделі має бути підтверджена фактичним `MCP tools/call` і відповіддю сервера. Перед кожною зміною перевірте назву БД, SQL і очікуваний результат. Якщо модель запропонувала іншу дію, відхиліть її на сервері. Не повторюйте запис після помилки зв’язку без перевірки стану БД.

| Крок | Запит англійською | Що перевірити |
|---|---|---|
| 1 | Use list_databases. Is ai_lab available? | Назва дозволена, база відсутня |
| 2 | Use create_database to create ai_lab. | Повернуто created |
| 3 | Use transaction on ai_lab with commit true. Create cohorts(group_id text primary key) and results(id integer primary key, group_id text references cohorts(group_id), pre_test integer, post_test integer). Insert A and B into cohorts. One SQL statement per array item. | Дві таблиці, зовнішній ключ, дві групи |
| 4 | Inspect the public schema of ai_lab. Show the foreign key. | Посилання на cohorts |
| 5 | Use import_data on ai_lab. Load scores.csv into results. | Рівно 10 записів |
| 6 | Use query on ai_lab. Compute average post_test minus pre_test per group_id in results. | A = 22, B = 7,8 |
| 7 | Use transaction on ai_lab with commit true. Create view learning_gains as SELECT group_id, count(*) AS n, round(avg(post_test-pre_test),1) AS mean_gain FROM results GROUP BY group_id. | CREATE VIEW |
| 8 | Use transaction on ai_lab with commit true. Insert C into cohorts. Add 20 synthetic results for C using generate_series(1,20), ids 11 through 30, pre_test 41 through 60 and post_test ten points higher. | Перевірте обидві команди до виконання |
| 9 | Use query on ai_lab. Select all rows from learning_gains ordered by group_id. | Для С очікуємо n = 20 і приріст 10 |
| 10 | Use manage_role on ai_lab. Create a non-login role named client_ai_reviewer with action create_role. | Роль створено на рівні кластера |
| 11 | Use manage_role on ai_lab with action grant_reader for client_ai_reviewer in public. | Лише читання таблиць, без прав запису |

Вийдіть через `/quit` і незалежно перевірте A та B через `& $python manage.py verify --database ai_lab`. Для малої моделі можна залишити в `--focus` одну потрібну функцію. У цьому режимі вибір функції обмежено викладачем. Перевіряйте фактичні аргументи та результат.

**Швидкий показ запису через ШІ після завдання 05.** Відкрийте 08, запитайте “Use transaction in research_lab with commit false. Run UPDATE results SET post_test=68 WHERE id=10 RETURNING id,post_test.” До схвалення переконайтеся, що встановлено `commit: false`. Потім запитайте “Use query in research_lab. Read post_test from results where id=10.” Усередині транзакції має з’явитися 68, після відкату — 58. Якщо агент не викликав інструмент, покажіть відповідний етап завдання 04 на окремій базі.

## 4. Завершення і відновлення

- Вийдіть з агента через `/quit`. Відхиліть незавершене підтвердження через Enter на сервері та зупиніть сервер через Ctrl+C. Завершіть роботу БД через завдання 10 або `& $python manage.py stop`. Файли зберігаються.
- Якщо репетиція перервалася, використайте нову назву. Наприклад, `& $python manage.py allow --database rehearsal_two`, перезапустіть сервер, потім `& $python agent.py --demo --database rehearsal_two`. Старі дані залишаються доступними. Для іншої назви передавайте її також у `verify` та запитах моделі.
- Якщо немає моделі або інтернету після встановлення пакетів, запустіть `& $python agent.py --demo --extended --step` на вільній базі. Це реальні виклики MCP і PostgreSQL за готовим сценарієм. Вибір інструмента моделлю в цьому режимі не перевіряється.
- Для Linux потрібна бібліотека `libxml2.so.2`. Якщо у вашому дистрибутиві її немає, вкажіть у `PGMCP_BIN` шлях до сумісного каталогу bin PostgreSQL 17 або оберіть Docker Compose.
- Якщо порт 55432 зайнятий до першого налаштування, після встановлення залежностей виконайте `& $python manage.py setup --port 55433`. Для зайнятого 8765 вкажіть серверу й агенту однаковий `--port 8766`.
- Якщо агент не бачить сервера, перевірте `& $python manage.py status`, потім режим і порт сервера та `& $python agent.py --check`. Не відкривайте посилання MCP у браузері.
- Якщо на екрані є тільки п’ять інструментів, сервер працює як reader. Для створення об’єктів у навчальній базі перезапустіть його через завдання 02.
- Для установки на новій машині потрібен доступ до пакетів. Запуск із неперевіреним архівом або реальними даними під час заняття виключіть. Використовуйте локальний профіль користувача без синхронізації каталогу `.local`.
