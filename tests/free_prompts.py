"""User input for live black-box tests. Never imported by the agent."""

PROMPTS = [
    "Which databases are available to me, and which already exist?",
    "Create a new database named research_lab.",
    "Create a table named cohorts with just one column, group_id. It is a text primary key.",
    "Create the results table. Use id as an integer primary key, group_id as a required text foreign key referencing cohorts(group_id), and pre_test and post_test as required integer scores.",
    "Show me the tables, columns and foreign keys in the public schema.",
    "Add the two group identifiers A and B to cohorts. Save both together.",
    "Load scores.csv into the results table.",
    "For each group in results, show group_id, number of participants and average learning gain, in that order. Gain is post_test minus pre_test. Sort by group_id.",
    "Create a view called learning_gains from results. Group by group_id. Give it three columns in order: group_id, the row count named n, and the average of post_test minus pre_test named mean_gain.",
    "Using the learning_gains view, calculate a single number: mean_gain for A minus mean_gain for B.",
    "Only preview this change and roll it back. In results, set post_test to 68 only for the row with id 10.",
    "Save this change permanently. In results, set post_test to 68 only for the row with id 10.",
    "Restore and save the original score. In results, set post_test to 58 only for the row with id 10.",
    "Insert one new row into cohorts. Its group_id is C.",
    "Add synthetic participants to results for group C. The first id is 11 and the last id is 30. Set pre_test to the id plus 30 and post_test to the id plus 40.",
    "Show the three columns group_id, n and mean_gain from the learning_gains view. Order by group_id.",
    "Create the non-login role client_research_lab_reviewer. Do not grant access yet.",
    "Give the existing role client_research_lab_reviewer read-only access to tables in the public schema.",
    "Show the execution plan for reading the learning_gains view in group_id order without executing it.",
    "Which group has the highest mean_gain in learning_gains? Show group_id and mean_gain, highest first.",
]
