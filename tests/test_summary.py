"""A prose repair must never replay the query or invent evidence."""

import asyncio
import json

import httpx

from pgmcp.chat import Chat


def summarize_turn(prompt, data, first, second=None, statement="SELECT label,total FROM measurements"):
    class Client:
        tools = {"query": None}

        def __init__(self):
            self.calls = []

        async def call(self, name, args):
            self.calls.append((name, args))
            return data

    replies = [
        json.dumps({"tool": "query"}),
        json.dumps({"statement": statement}),
        json.dumps({"answer": first}),
    ]
    if second is not None:
        replies.append(second)
    replies = iter(replies)
    requests = []
    client = Client()

    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": next(replies)}})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            chat = Chat(client, http, "local", "sample")
            await chat.turn(prompt)
            return chat

    return asyncio.run(run()), client.calls, requests


def test_significance_claim_is_revised_without_another_query():
    data = {
        "columns": ["group", "mean"],
        "rows": [["North", "6.5"], ["South", "5.0"]],
    }
    corrected = "North has a mean of 6.5 and South has a mean of 5."
    chat, calls, requests = summarize_turn(
        "Compare the observed group means.",
        data,
        "North has a statistically significant advantage over South.",
        corrected,
    )
    assert chat.last_answer == corrected
    assert len(calls) == 1 and len(requests) == 4
    assert "tools" not in requests[-1] and "format" not in requests[-1]
    assert "unsupported statistical" in requests[-1]["messages"][-1]["content"]
    assert "Preserve the unit of each row" in requests[2]["messages"][0]["content"]


def test_question_threshold_absent_from_executed_query_is_not_numeric_evidence():
    data = {"columns": ["id", "gain"], "rows": [[101, 23], [102, 21]]}
    corrected = "Participants 101 and 102 have gains of 23 and 21."
    chat, calls, requests = summarize_turn(
        "Show participant gains of at least 20. Each row is one participant.",
        data,
        "These participants improved by at least 20.",
        corrected,
    )
    assert chat.last_answer == corrected
    assert len(calls) == 1 and len(requests) == 4
    message = requests[-1]["messages"][-1]["content"]
    allowed = message.split("Permitted numeric values from database rows: ", 1)[1].split("\n", 1)[0]
    assert json.loads(allowed) == ["101", "102", "21", "23"]


def test_executed_filter_threshold_can_be_described_as_a_criterion():
    data = {"columns": ["id", "gain"], "rows": [[101, 23], [102, 21]]}
    statement = "SELECT id,gain FROM measurements WHERE gain >= 20 ORDER BY id"
    answer = "The returned participants have gains of at least 20."
    chat, calls, requests = summarize_turn(
        "Show participant gains of at least 20.", data, answer, statement=statement
    )
    assert chat.last_answer == answer
    assert len(calls) == 1 and len(requests) == 3
    assert calls[0][1]["statement"] == statement
    context = requests[-1]["messages"][-1]["content"]
    assert 'criteria or limits, not measurements): ["20"]' in context


def test_returned_row_count_is_evidence_even_when_absent_from_values():
    data = {"columns": ["label", "total"], "rows": [["North", 12], ["South", 30]]}
    answer = "The query returned 2 rows, one for North and one for South."
    chat, calls, requests = summarize_turn("Describe the returned rows.", data, answer)
    assert chat.last_answer == answer
    assert len(calls) == 1 and len(requests) == 3
    assert "Returned row count (this selection only): 2" in requests[-1]["messages"][-1]["content"]


def test_second_unsupported_answer_is_suppressed_and_rows_remain_visible(capsys):
    data = {"columns": ["label", "total"], "rows": [["North", 2], ["South", 3]]}
    chat, calls, requests = summarize_turn(
        "Describe the totals.", data, "The totals prove effectiveness.", "There are 99 observations."
    )
    assert chat.last_answer is None
    assert len(calls) == 1 and len(requests) == 4
    output = capsys.readouterr().out
    assert "POSTGRES ROWS" in output and "total = 2" in output
    assert "UNVERIFIED COMMENT" in output and "OLLAMA ANSWER" not in output
    assert "99" not in output


def test_equivalent_decimal_format_does_not_need_a_retry():
    data = {"columns": ["label", "total"], "rows": [["North", 2], ["South", 3]]}
    answer = "North has 2.0 and South has 3,0."
    chat, calls, requests = summarize_turn("Describe the totals.", data, answer)
    assert chat.last_answer == answer
    assert len(calls) == 1 and len(requests) == 3
