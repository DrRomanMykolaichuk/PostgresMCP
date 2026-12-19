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
                PROMPTS[14],
                "Insert a series of new rows into the results table. The first id is 11, the last id is 30. Use group_id C. The pre_test offset is 30 and the post_test offset is 40.",
                "Insert new rows into results for group C with consecutive ids 11 to 30. Add an offset of 30 to each id for pre_test and 40 for post_test.",
                "Add synthetic rows to the results table for group C. Use consecutive ids. First id 11, last id 30, pre_test offset 30, post_test offset 40.",
                "Insert a series of 20 new rows into the results table. Use consecutive ids 11 through 30. Use group_id C, pre_test equal to id plus 30, post_test equal to id plus 40.",
                "Generate a series in results for group C. For each id from 11 to 30 set pre_test to id plus 30 and post_test to id plus 40.",
                "Додай у results серію рядків з id від 11 до 30. Значення group_id C. Бал pre_test дорівнює id плюс 30, post_test дорівнює id плюс 40.",
            ],
            1,
        ):
            if i >= 1:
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
