"""Developer probe for alternate wording. Planning only, no actual tool execution."""

import asyncio

import httpx

from pgmcp.chat import CAPABILITIES, Chat
from tests.free_prompts import PROMPTS


class Preview:
    tools = CAPABILITIES

    async def call(self, name, args):
        print("PROPOSAL", name, args)
        raise RuntimeError("Dry run only")


async def main():
    async with httpx.AsyncClient(timeout=180, trust_env=False) as http:
        chat = Chat(Preview(), http, "llama3.2:3b", "research_lab")
        chat.observe("create_database", {}, {"created": "research_lab"})
        chat.schema = {
            "cohorts": ["group_id text"],
            "results": ["id integer", "group_id text", "pre_test integer", "post_test integer"],
        }
        for i, user in enumerate(
            [
                "Add two rows to cohorts. The group_id values are A and B. Save both together.",
                "Create a view named learning_gains. For each group in results return group_id, the count as n, and the average of post_test minus pre_test as mean_gain.",
                "Save a new view named learning_gains in the database. Use the results table and group by group_id. Output group_id, row count named n and average of post_test minus pre_test named mean_gain.",
                "Insert the following range into results in one step. Use generate_series as a table source in the FROM clause from 11 to 30 with an alias i. Read i, the letter C, i plus 30 and i plus 40 for the four columns in order.",
                "Insert 20 generated rows in the results table for group C only. Generate the integer column i from 11 to 30 inclusive with generate_series in the FROM clause. Set id to i, group_id to C, pre_test to i plus 30 and post_test to i plus 40.",
                "Add group C participants with ids 11 through 20 to the results table. Use group_id C. For each id use the id plus 30 as pre_test and the id plus 40 as post_test.",
                "Add group C participants with ids 21 through 30 to the results table. Use group_id C. For each id use the id plus 30 as pre_test and the id plus 40 as post_test.",
                PROMPTS[9],
                PROMPTS[15],
                PROMPTS[18],
                PROMPTS[19],
                PROMPTS[21],
                "What is the difference in mean_gain between group_id A and group_id B in learning_gains? Compute A minus B as one number using separate scalar subqueries.",
                "Read the learning_gains view. Show the columns group_id and mean_gain for all rows, sorted by mean_gain from largest to smallest.",
                "Show the group_id and the count n for every row in the learning_gains view. Sort by group_id.",
                "Покажи таблиці, стовпці та зовнішні ключі в схемі public.",
                "Покажи стовпці group_id, n і mean_gain з представлення learning_gains. Відсортуй за group_id.",
                "Скільки всього записів у таблиці results?",
            ],
            1,
        ):
            if i >= 4:
                chat.schema["learning_gains"] = ["group_id", "n", "mean_gain"]
            print("PROMPT", i, user)
            try:
                await chat.turn(user)
            except RuntimeError:
                pass
            except Exception as e:
                print("REJECT", repr(e))


if __name__ == "__main__":
    asyncio.run(main())
