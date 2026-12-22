# PostgresMCP · Ten prompts for the 30-minute demonstration

[Start in VS Code](../README.md#start-in-vs-code) · [Instructor guide · Українською](DEMO-30-UK.md)

Open task **03 Chat with the database**. Send each request separately and wait for the next chat prompt. The agent chooses an MCP tool for each request. Keep task **02 Start MCP server** visible: requests **1, 2, 3, 5 and 6** require your approval there.

The default database name is `research_lab`. If you selected a different name during preparation, replace it in **prompt 1**. The rest of the requests use the database pinned to the chat session. All ten records are synthetic.

## 1. Create the database

```text
Create a new database named research_lab.
```

## 2. Create the group table

```text
Create a table named cohorts with one column: group_id, a text primary key. Save it.
```

## 3. Create the results table

```text
Create a table named results with id as an integer primary key, group_id as a required text foreign key referencing cohorts(group_id), and pre_test and post_test as required integer scores. Save it.
```

## 4. Inspect the structure

```text
Show the tables, columns and foreign keys in the public schema.
```

## 5. Add the two groups

```text
Insert two rows into cohorts: group_id A and group_id B. Save them.
```

## 6. Import ten records

```text
Load scores.csv into the results table.
```

## 7. Read the original records

```text
From results, show id, group_id, pre_test and post_test, ordered by id. Each row is one participant. Briefly name the columns and the number of participants returned.
```

## 8. Compare group averages

```text
For each group in results, show group_id, number of participants and average learning gain. Gain is post_test minus pre_test. Sort by group_id. Briefly compare the groups.
```

## 9. Filter by learning gain

```text
From results, show id, group_id and post_test minus pre_test as gain for participants whose post_test minus pre_test is at least 20. Order by id. Explain what this selection shows.
```

## 10. Find the three largest gains

```text
From results, show id, group_id and post_test minus pre_test as gain. Sort by gain descending, then by id. Return the first three rows and briefly summarize them.
```

## Finish

Run task **04 Verify demo data** to check the stored records independently. Compare each analytical explanation with the actual returned rows. These synthetic group differences support a demonstration of data access; they do not establish the effect of a teaching method.

To close the lab, type `/quit` in the agent, stop the server with **Ctrl+C**, then run **05 Stop PostgreSQL**.
