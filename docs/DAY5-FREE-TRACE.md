# Day 5 · Журнал вільного чату з Ollama

[Маршрут у VS Code](DAY5-FREE-UK.md) · [Повний журнал GitHub Actions](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50474263310/job/155742014628) · [Перевірений код](https://github.com/DrRomanMykolaichuk/PostgresMCP/tree/49efb8fa83cda0e5e84e12133844764357e10a3e)

Усі 28 запитів надійшли в один сеанс. Модель Llama 3.2 3B обрала 8 різних інструментів MCP. Сервер виконав 28 викликів, із них 13 потребували підтвердження. Від першої репліки до завершення перевірки минуло близько 191 с на CPU виконавця GitHub Actions. Встановлення, завантаження моделі та час на рішення людини сюди не входять.

У тесті були лише чистий локальний кластер PostgreSQL і файл [scores.csv](../examples/research_lab/scores.csv). Усі дані синтетичні. Тестова програма вводила запити й виконувала роль оператора в ізольованому середовищі. Модель вибирала інструменти й пропонувала SQL або параметри. Для діапазону чисел клієнт склав оператор із параметрів моделі. Для попереднього перегляду додав `RETURNING *`. Назва цільової бази закріплена за сеансом. Числа й права звірялися з PostgreSQL через окремі підключення. Відповіді моделі наведено для порівняння з фактичними рядками.

**Як читати пояснення.** Для запитів 23 і 25 перша фраза була обірвана. Агент повторно попросив лише пояснення й отримав його без додаткових викликів MCP. У репліці 23 модель назвала `learning_gains` таблицею. Це представлення. У репліці 27 збережено оригінальну лексику та кириличні позначення моделі. Первинні ключі груп у БД — латинські A, B, C.

## Які інструменти обрала модель

| Інструмент | Кількість викликів |
|---|---:|
| `list_databases` | 1 |
| `create_database` | 1 |
| `transaction` | 9 |
| `inspect_schema` | 2 |
| `import_data` | 1 |
| `query` | 11 |
| `manage_role` | 2 |
| `explain` | 1 |

## 1. `list_databases`

> Which databases are available to me, and which already exist?

```json
{}
```

База ще відсутня.

## 2. `create_database`

> Create a new database named research_lab.

```json
{"database":"research_lab"}
```

Створено порожню БД.

## 3. `transaction` · `commit=true`

> Create a table named cohorts with just one column, group_id. It is a text primary key.

```sql
CREATE TABLE cohorts (group_id TEXT PRIMARY KEY)
```

Створено таблицю груп.

## 4. `transaction` · `commit=true`

> Create a table named results. Use id as an integer primary key, group_id as a required text foreign key referencing cohorts(group_id), and pre_test and post_test as required integer scores.

```sql
CREATE TABLE results (id INTEGER PRIMARY KEY, group_id TEXT NOT NULL, pre_test INTEGER NOT NULL, post_test INTEGER NOT NULL, CONSTRAINT fk_group_id FOREIGN KEY (group_id) REFERENCES cohorts (group_id))
```

Створено таблицю результатів із зовнішнім ключем.

## 5. `inspect_schema`

> Show me the tables, columns and foreign keys in the public schema.

```json
{"database":"research_lab"}
```

Підтверджено зв’язок results.group_id з cohorts.group_id.

## 6. `transaction` · `commit=true`

> Insert two new rows into the cohorts table, one with group_id A and one with group_id B. Save them.

```sql
INSERT INTO cohorts (group_id) VALUES ('A'), ('B')
```

У cohorts тепер A та B.

## 7. `import_data`

> Load scores.csv into the results table.

```json
{"database":"research_lab","filename":"scores.csv","table":"results"}
```

Перевірено всі 10 рядків CSV.

## 8. `query`

> For each group in results, show group_id, number of participants and average learning gain, in that order. Gain is post_test minus pre_test. Sort by group_id.

```sql
SELECT group_id, COUNT(*) AS num_participants, AVG(post_test - pre_test) AS avg_gain FROM results GROUP BY group_id ORDER BY group_id
```

Рядки PostgreSQL

```json
{"columns":["group_id","num_participants","avg_gain"],"rows":[["A",5,"22.0000000000000000"],["B",5,"7.8000000000000000"]],"truncated":false}
```

Пояснення Ollama

> Group A had 5 participants with an average learning gain of 22, and Group B had 5 participants with an average learning gain of 7.8, sorted by group_id.

## 9. `transaction` · `commit=true`

> Create and save a new view named learning_gains. In this view group the results table by group_id. Its three columns should be group_id, the row count named n, and the average of post_test minus pre_test named mean_gain.

```sql
CREATE VIEW learning_gains AS SELECT group_id, COUNT(*) AS n, AVG(post_test - pre_test) AS mean_gain FROM results GROUP BY group_id;
```

Представлення збігається з перерахунком за первинними даними.

## 10. `query`

> From learning_gains calculate a single number. Subtract the mean_gain where group_id is B from the mean_gain where group_id is A. Use two scalar subqueries.

```sql
SELECT (SELECT mean_gain FROM learning_gains WHERE group_id = 'A') - (SELECT mean_gain FROM learning_gains WHERE group_id = 'B')
```

Рядки PostgreSQL

```json
{"columns":["?column?"],"rows":[["14.2000000000000000"]],"truncated":false}
```

## 11. `transaction` · `commit=false`

> Update the row with id 10 in results. Set post_test to 68. Preview only. Roll back the change.

```sql
UPDATE results SET post_test = 68 WHERE id = 10;
```

Клієнт передав після перевірки

```sql
UPDATE results SET post_test = 68 WHERE id = 10 RETURNING *
```

До завершення транзакції бал становив 68, після відкату — 58.

## 12. `query`

> From learning_gains calculate a single number. Subtract the mean_gain where group_id is B from the mean_gain where group_id is A. Use two scalar subqueries.

```sql
SELECT (SELECT mean_gain FROM learning_gains WHERE group_id = 'A') - (SELECT mean_gain FROM learning_gains WHERE group_id = 'B')
```

Рядки PostgreSQL

```json
{"columns":["?column?"],"rows":[["14.2000000000000000"]],"truncated":false}
```

## 13. `transaction` · `commit=true`

> Update the row with id 10 in results. Set post_test to 68. Save the change.

```sql
UPDATE results SET post_test = 68 WHERE id = 10 RETURNING *
```

В окремому підключенні бал становить 68.

## 14. `query`

> From learning_gains calculate a single number. Subtract the mean_gain where group_id is B from the mean_gain where group_id is A. Use two scalar subqueries.

```sql
SELECT (SELECT mean_gain FROM learning_gains WHERE group_id = 'A') - (SELECT mean_gain FROM learning_gains WHERE group_id = 'B')
```

Рядки PostgreSQL

```json
{"columns":["?column?"],"rows":[["12.2000000000000000"]],"truncated":false}
```

## 15. `transaction` · `commit=true`

> Restore and save the original score. In results, set post_test to 58 only for the row with id 10.

```sql
UPDATE results SET post_test = 58 WHERE id = 10 RETURNING *
```

Початкове значення 58 відновлено.

## 16. `query`

> From learning_gains calculate a single number. Subtract the mean_gain where group_id is B from the mean_gain where group_id is A. Use two scalar subqueries.

```sql
SELECT (SELECT mean_gain FROM learning_gains WHERE group_id = 'A') - (SELECT mean_gain FROM learning_gains WHERE group_id = 'B')
```

Рядки PostgreSQL

```json
{"columns":["?column?"],"rows":[["14.2000000000000000"]],"truncated":false}
```

## 17. `transaction` · `commit=true`

> Insert one new row into cohorts. Its group_id is C.

```sql
INSERT INTO cohorts (group_id) VALUES ('C')
```

У cohorts тепер A, B і C.

## 18. `transaction` · `commit=true`

> Insert a series of 20 new rows into the results table. Use consecutive ids 11 through 30 and group_id C. The pre_test offset is 30. The post_test offset is 40. Add each offset to the id.

```json
{"first_id":11,"last_id":30,"group_id":"C","pre_test_offset":30,"post_test_offset":40}
```

Клієнт сформував оператор для діапазону, який визначила модель.

```sql
INSERT INTO "results" ("id", "group_id", "pre_test", "post_test") SELECT i, 'C', i + 30, i + 40 FROM generate_series(11, 30) AS source(i)
```

Перевірено кожен із 20 нових записів. Усього 30.

## 19. `query`

> Show the three columns group_id, n and mean_gain from the learning_gains view. Order by group_id.

```sql
SELECT group_id, n, mean_gain FROM learning_gains ORDER BY group_id
```

Рядки PostgreSQL

```json
{"columns":["group_id","n","mean_gain"],"rows":[["A",5,"22.0000000000000000"],["B",5,"7.8000000000000000"],["C",20,"10.0000000000000000"]],"truncated":false}
```

Пояснення Ollama

> The groups have group_id A with 5 data points and a mean gain of 22, group_id B with 5 data points and a mean gain of 7.8, and group_id C with 20 data points and a mean gain of 10.

## 20. `manage_role`

> Create the non-login role client_research_lab_reviewer. Do not grant access yet.

```json
{"database":"research_lab","action":"create_role","role":"client_research_lab_reviewer"}
```

Роль не має входу та повноважень суперкористувача.

## 21. `manage_role`

> Give the existing role client_research_lab_reviewer read-only access to tables in the public schema.

```json
{"database":"research_lab","action":"grant_reader","role":"client_research_lab_reviewer"}
```

SELECT дозволено. INSERT, UPDATE, DELETE, TRUNCATE відсутні.

## 22. `explain`

> Show the execution plan for reading the learning_gains view in group_id order without executing it.

```sql
SELECT * FROM learning_gains ORDER BY group_id
```

Отримано план PostgreSQL у JSON без виконання запиту.

## 23. `query`

> Show group_id and n for all three rows of learning_gains, in group_id order. These are already the counts.

```sql
SELECT group_id, n FROM learning_gains ORDER BY group_id
```

Рядки PostgreSQL

```json
{"columns":["group_id","n"],"rows":[["A",5],["B",5],["C",20]],"truncated":false}
```

Пояснення Ollama

> The learning_gains table has three rows with group_id "A", "B", and "C" and corresponding counts of 5, 5, and 20, respectively.

## 24. `query`

> The table name is results. Show group_id and the average of post_test minus pre_test from the results table. Group by group_id and order by group_id.

```sql
SELECT group_id, AVG(post_test - pre_test) FROM results GROUP BY group_id ORDER BY group_id
```

Рядки PostgreSQL

```json
{"columns":["group_id","avg"],"rows":[["A","22.0000000000000000"],["B","7.8000000000000000"],["C","10.0000000000000000"]],"truncated":false}
```

Пояснення Ollama

> The average difference between post_test and pre_test scores varies by group_id, with group_id 'A' having an average of 22, group_id 'B' having an average of 7.8, and group_id 'C' having an average of 10.

## 25. `query`

> From the learning_gains view show group_id and mean_gain for every group, in descending order of mean_gain. Which group is first?

```sql
SELECT group_id, mean_gain FROM learning_gains ORDER BY mean_gain DESC
```

Рядки PostgreSQL

```json
{"columns":["group_id","mean_gain"],"rows":[["A","22.0000000000000000"],["C","10.0000000000000000"],["B","7.8000000000000000"]],"truncated":false}
```

Пояснення Ollama

> The group with the highest mean gain is "A" with a mean gain of 22.

## 26. `inspect_schema`

> Покажи таблиці, стовпці та зовнішні ключі в схемі public.

```json
{"database":"research_lab"}
```

Схема й зовнішні ключі отримані з PostgreSQL.

## 27. `query`

> Покажи стовпці group_id, n і mean_gain з представлення learning_gains. Відсортуй за group_id.

```sql
SELECT group_id, n, mean_gain FROM learning_gains ORDER BY group_id
```

Рядки PostgreSQL

```json
{"columns":["group_id","n","mean_gain"],"rows":[["A",5,"22.0000000000000000"],["B",5,"7.8000000000000000"],["C",20,"10.0000000000000000"]],"truncated":false}
```

Пояснення Ollama

> Середній прирост для групи А становить 22, для групи Б становить 7,8, а для групи С становить 10.

## 28. `query`

> Скільки всього записів у таблиці results?

```sql
SELECT COUNT(*) FROM results
```

Рядки PostgreSQL

```json
{"columns":["count"],"rows":[[30]],"truncated":false}
```
