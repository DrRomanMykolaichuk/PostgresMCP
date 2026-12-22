"""Keyboard requests for the short demo. Never imported by the model client."""

PROMPTS = (
    "Create a new database named research_lab.",
    "Create a table named cohorts with one column: group_id, a text primary key. Save it.",
    "Create a table named results with id as an integer primary key, group_id as a required text foreign key referencing cohorts(group_id), and pre_test and post_test as required integer scores. Save it.",
    "Show the tables, columns and foreign keys in the public schema.",
    "Insert two rows into cohorts: group_id A and group_id B. Save them.",
    "Load scores.csv into the results table.",
    "From results, show id, group_id, pre_test and post_test, ordered by id. Each row is one participant. Briefly name the columns and the number of participants returned.",
    "For each group in results, show group_id, number of participants and average learning gain. Gain is post_test minus pre_test. Sort by group_id. Briefly compare the groups.",
    "From results, show id, group_id and post_test minus pre_test as gain for participants whose post_test minus pre_test is at least 20. Order by id. Explain what this selection shows.",
    "From results, show id, group_id and post_test minus pre_test as gain. Sort by gain descending, then by id. Return the first three rows and briefly summarize them.",
)


def prompts(database="research_lab"):
    """Only the target name in the first request changes for a repeat demonstration."""
    return (f"Create a new database named {database}.", *PROMPTS[1:])
