# Day 5 · Що запропонувала модель і що підтвердила база

[Сценарій у VS Code](DAY5-UK.md) · [Первинний журнал GitHub Actions](https://github.com/DrRomanMykolaichuk/PostgresMCP/actions/runs/50469261112/job/155726300849) · [Код на момент тесту](https://github.com/DrRomanMykolaichuk/PostgresMCP/tree/e3933ba927e3bc65450221711ae7d698d9633e77)

Учасники можуть порівняти кожен англомовний запит із відповіддю локальної Llama 3.2 3B (`a80c4f17acd5`) та результатом у PostgreSQL. Тут наведено запити й прийняті пропозиції з одного прогону. Пояснення українською узагальнюють перевірки. Усі дані синтетичні.

**Умови прогону.** Ubuntu 24.04, CPU, Python 3.12, PostgreSQL 17.11, Ollama на тому самому виконавці GitHub Actions. Керована частина тривала 71,2 с без підготовки, завантаження моделі та пауз викладача. Усі 19 пропозицій пройшли з першої спроби. У тимчасовому кластері тестовий оператор дозволив 13 дій. Для живого показу їх підтверджує людина.

Клієнт задає межі операції та надсилає [системну інструкцію зі схемою відповіді](../examples/research_lab/live.py) разом із текстом запиту. Модель формує SQL або параметри. Для кроку 15 клієнт використовує п’ять параметрів моделі для побудови пакетного INSERT. На кроках 11–13 клієнт додає перевірку рядка 10 у транзакції та повторює запит із кроку 10 після її завершення. Журнал містить усі аргументи й відповіді сервера.

## 1. Доступні бази

> List the databases I can use and show which already exist.

```json
{"tool":"list_databases"}
```

`list_databases` · Дозволена назва research_lab ще вільна.

## 2. Створення БД

> Create a new database named research_lab.

```json
{"tool":"create_database"}
```

`create_database` · Створено research_lab без користувацьких таблиць.

## 3. Групи

> Create a table named cohorts with just one column, group_id. It is a text primary key.

```sql
CREATE TABLE cohorts (group_id TEXT PRIMARY KEY)
```

`transaction` · Таблиця cohorts порожня.

## 4. Результати учасників

> Create the results table. Use id as an integer primary key, group_id as a required text foreign key referencing cohorts(group_id), and pre_test and post_test as required integer scores.

```sql
CREATE TABLE results (id INTEGER PRIMARY KEY, group_id TEXT NOT NULL, pre_test INTEGER NOT NULL, post_test INTEGER NOT NULL, FOREIGN KEY (group_id) REFERENCES cohorts (group_id))
```

`transaction` · Таблиця results порожня та має зовнішній ключ.

## 5. Ключі й обмеження

> Inspect the public schema. Show the columns and the foreign key linking the two tables.

```json
{"tool":"inspect_schema"}
```

`inspect_schema` · Поле results.group_id посилається на cohorts.group_id.

## 6. Початкові групи

> Add the two group identifiers A and B to cohorts. Save both together.

```sql
INSERT INTO cohorts (group_id) VALUES ('A'), ('B')
```

`transaction` · Збережено два рядки, A і B.

## 7. Імпорт

> Import scores.csv into the results table.

```json
{"filename":"scores.csv","table":"results"}
```

`import_data` · Усі 10 рядків збігаються зі scores.csv.

## 8. Середній приріст

> For each group in results, show group_id, number of participants and average learning gain, in that order. Gain is post_test minus pre_test. Sort by group_id.

```sql
SELECT group_id, COUNT(id) AS num_participants, AVG(post_test - pre_test) AS avg_gain FROM results GROUP BY group_id ORDER BY group_id
```

`query` · A має 5 учасників і середній приріст 22,0. Для B це 5 і 7,8.

## 9. Представлення

> Create a view called learning_gains from results. Group by group_id. Give it three columns in order: group_id, the row count named n, and the average of post_test minus pre_test named mean_gain.

```sql
CREATE VIEW learning_gains AS SELECT group_id, COUNT(*) AS n, AVG(post_test - pre_test) AS mean_gain FROM results GROUP BY group_id;
```

`transaction` · Значення learning_gains збігаються з перерахунком за результатами учасників.

## 10. Різниця A − B

> Using the learning_gains view, calculate a single number: mean_gain for A minus mean_gain for B. Use a separate scalar subquery for each group.

```sql
SELECT (SELECT mean_gain FROM learning_gains WHERE group_id = 'A') - (SELECT mean_gain FROM learning_gains WHERE group_id = 'B')
```

`query` · Різниця становить 14,2 бала.

## 11. Пробна зміна

> In results, set post_test to 68 only for the row with id 10.

```sql
UPDATE results SET post_test = 68 WHERE id = 10
```

`transaction` → `query` · ROLLBACK. У транзакції бал 68, після відкату 58. Різниця 14,2.

## 12. Фіксація

> In results, set post_test to 68 only for the row with id 10.

```sql
UPDATE results SET post_test = 68 WHERE id = 10
```

`transaction` → `query` · COMMIT. Значення 68 зберігається. Різниця 12,2.

## 13. Відновлення

> In results, set post_test to 58 only for the row with id 10.

```sql
UPDATE results SET post_test = 58 WHERE id = 10
```

`transaction` → `query` · COMMIT. Бал повернувся до 58. Різниця 14,2.

## 14. Нова група

> Insert one new row into cohorts. Its group_id is C.

```sql
INSERT INTO cohorts (group_id) VALUES ('C')
```

`transaction` · У таблиці `cohorts` три записи.

## 15. Нові учасники

> Add synthetic participants for group C. The first id is 11 and the last id is 30. Use a pre-test offset of 30 and a post-test offset of 40, added to each id.

```json
{"group_id":"C","first_id":11,"last_id":30,"pre_offset":30,"post_offset":40}
```

Клієнт склав запит із цих параметрів.

```sql
INSERT INTO results(id, group_id, pre_test, post_test) SELECT i, 'C', i + 30, i + 40 FROM generate_series(11, 30) AS s(i)
```

`transaction` · Збережено 20 нових рядків з ідентифікаторами 11–30. Приріст кожного становить 10.

## 16. Повторний аналіз

> Show the three columns group_id, n and mean_gain from the learning_gains view. Order by group_id.

```sql
SELECT group_id, n, mean_gain FROM learning_gains ORDER BY group_id
```

`query` · У тому самому представленні тепер є A, B і C. Середні прирости дорівнюють 22,0, 7,8 та 10,0 відповідно.

## 17. Роль рецензента

> Create the non-login role client_research_lab_reviewer. Do not grant access yet.

```json
{"action":"create_role","role":"client_research_lab_reviewer"}
```

`manage_role` · Роль не може входити самостійно і не має прав суперкористувача.

## 18. Права читання

> Give the existing role client_research_lab_reviewer read-only access to tables in the public schema.

```json
{"action":"grant_reader","role":"client_research_lab_reviewer"}
```

`manage_role` · Підтверджено SELECT без INSERT, UPDATE, DELETE і TRUNCATE для обох таблиць і представлення.

## 19. План запиту

> Plan a read of all columns from the learning_gains view in group_id order. The server will explain the query without running it.

```sql
SELECT group_id, n, mean_gain FROM learning_gains ORDER BY group_id
```

`explain` · Сервер повернув план у форматі JSON через EXPLAIN без ANALYZE.

## 20. Інтерпретація

> Which of A, B and C had the largest mean gain? Report the measured gap in score points for A relative to B. Describe this sample only.

```json
{
  "leader": "A",
  "difference": 14.2,
  "sentence": "Group A had the largest mean gain among the three groups."
}
```

Модель отримала різницю з кроку 10 та відсортовані клієнтом середні прирости з кроку 16. Автоматично перевірено лідера A і різницю A − B. У цій синтетичній вибірці A має найбільший середній приріст. За цими результатами не можна встановити причину відмінностей.

## Два запитання у вільному режимі

Обидва запити виконані після основної демонстрації. Вільний агент отримав доступ до огляду схеми й читання. Порівняйте SQL, результат MCP та англомовну відповідь.

### Де найбільше учасників?

> Use the query tool once. The database is research_lab. Read all three rows of the learning_gains view. Show only group_id and n, ordered by group_id. No grouping or aggregation. Report the three rows and stop.

```sql
SELECT group_id, n FROM learning_gains ORDER BY group_id LIMIT 3
```

У групах A і B по 5 учасників, у C — 20.

Відповідь моделі з журналу

> The three rows of the learning_gains view, ordered by group_id, are:
>
> | group_id | n |
> |----------|---|
> | A        | 5 |
> | B        | 5 |
> | C        | 20 |

### Який середній приріст за первинними даними?

> Use the query tool once. The database is research_lab. The table name is results. The columns in results are id, group_id, pre_test and post_test. Show group_id and the average of post_test minus pre_test from the results table. Group by group_id and order by group_id. Report the three rows and stop.

```sql
SELECT group_id, AVG(post_test - pre_test) AS avg_diff FROM results GROUP BY group_id ORDER BY group_id LIMIT 3
```

Для A, B і C знову отримано 22,0, 7,8 і 10,0 бала відповідно.

Відповідь моделі з журналу

> The query tool has returned the three rows of data as requested. The results show the group_id and the average difference between post_test and pre_test for each group. The average difference for group A is 22, for group B is 7.8, and for group C is 10.
