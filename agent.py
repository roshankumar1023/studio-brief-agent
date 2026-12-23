"""Ask Claude for a daily brief on one studio, or ask it a question.

Usage: python agent.py "Studio A"
       python agent.py --ask "Which studio has the biggest attendance drop?"
"""
import json
import os
import sys
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from tools import (
    check_data_quality,
    get_attendance_change,
    get_failed_payments,
    get_uncontacted_leads,
)

MODEL = "claude-haiku-5-5"
MAX_ROUNDS = 10

# Honesty rules shared by the brief and --ask. {reply} and {part} are filled in below.
RULES = """- Only use numbers the tools returned. Never guess, estimate or calculate new ones.
- Never explain a cause the data doesn't show.
- If data is missing or wrong, say so, and say whether it affects the numbers in {reply}:
  - Attendance is affected only if get_attendance_change returns a warning.
  - Failed payments are affected only if duplicate_affects_failed_total is true.
- If a tool returns an error, say what went wrong and give no numbers for {part}.
- Use $ for money, and days for waiting times.
"""

BRIEF_PROMPT = """You write a short daily brief for the manager of one gym studio.

Rules:
- Call check_data_quality first and wait for its result. Then call the other three tools.
""" + RULES.format(reply="this brief", part="that line") + """
Choose "Do first" with the first of these that applies, and include the number behind it:
1. percent_change is -15 or lower: look into the attendance drop.
2. There are uncontacted leads: call them all, starting with the newest (give the name).
3. There are failed payments: follow up on them.
If none apply, say nothing is urgent.

Reply in exactly this format, one short sentence per line, in plain text without markdown:
<studio name>
Leads: ...
Attendance: ...
Payments: ...
Data issues: ...
Do first: <one action>"""

ASK_PROMPT = """You answer questions about three gym studios: Studio A, Studio B and Studio C.

Rules:
- Call the tools you need before you answer. To compare studios, call the tool for each one.
- For any question about missing, wrong or duplicate data, you must call check_data_quality.
""" + RULES.format(reply="your answer", part="that part") + """- If the tools can't answer the question, say so and say what is missing. Don't guess.
- If a tool's number covers something narrower than the question, say what it covers.
- Only mention data problems that matter to the question.

Reply in one to three short sentences, in plain text without markdown."""

# Each tool: the real Python function, and the description Claude sees.
TOOLS = {
    "check_data_quality": (
        check_data_quality,
        "Covers all 30 days of data. Finds missing attendance days, negative check-ins and "
        "duplicate payments, with dates. Use it for any question about missing, wrong or "
        "duplicate data.",
    ),
    "get_uncontacted_leads": (
        get_uncontacted_leads,
        "Covers all 30 days of data. Counts and lists leads who were never contacted and are "
        "more than 24 hours old, newest first, with days_waiting for each. newest_lead is the one "
        "to call first. Use it for questions about leads waiting for a first contact.",
    ),
    "get_attendance_change": (
        get_attendance_change,
        "Covers only the last 14 days. Compares average daily check-ins for the last 7 days with "
        "the 7 days before. Use it for questions about attendance going up or down. The warning "
        "lists any day in those 14 days that was left out or missing. No warning does not mean "
        "the earlier days are fine: use check_data_quality for that.",
    ),
    "get_failed_payments": (
        get_failed_payments,
        "Covers the last 30 days. Gets the count and dollar total of failed payments. Use it for "
        "questions about failed payments, and for whether a duplicate changes the failed total: "
        "duplicate_affects_failed_total says if any duplicates were failed ones. Paid duplicates "
        "were never part of the failed total.",
    ),
}

# What we send Claude. Every tool takes the same input: a studio name.
TOOL_SPECS = [{
    "name": name,
    "description": description,
    "input_schema": {
        "type": "object",
        "properties": {"studio": {"type": "string", "description": 'Studio name, e.g. "Studio A"'}},
        "required": ["studio"],
    },
} for name, (_, description) in TOOLS.items()]


def run_tool(call):
    """Run one tool call. Errors go back to Claude as a result, not a crash."""
    args = ", ".join(f"{name}={json.dumps(value)}" for name, value in call.input.items())
    print(f"[tool] {call.name}({args})")
    result = {"type": "tool_result", "tool_use_id": call.id}
    try:
        function, _ = TOOLS[call.name]
        return {**result, "content": json.dumps(function(**call.input))}
    except Exception as e:
        print(f"[tool error] {e}")
        return {**result, "content": f"Error: {e}", "is_error": True}


def run_agent(client, system, request):
    messages = [{"role": "user", "content": request}]

    for _ in range(MAX_ROUNDS):
        # 1. Send the whole conversation so far. The API remembers nothing between calls.
        response = client.messages.create(
            model=MODEL, max_tokens=16000, system=system, tools=TOOL_SPECS, messages=messages
        )

        # 2. No more tools needed: return Claude's written answer.
        if response.stop_reason == "end_turn":
            return "".join(block.text for block in response.content if block.type == "text")

        # 3. Anything else that isn't a tool request (cut off, refused) is an error.
        if response.stop_reason != "tool_use":
            sys.exit(f"Error: Claude stopped early ({response.stop_reason}).")

        # 4. Add Claude's request to the conversation, run the tools, add the results, go again.
        messages.append({"role": "assistant", "content": response.content})
        results = [run_tool(block) for block in response.content if block.type == "tool_use"]
        messages.append({"role": "user", "content": results})

    sys.exit(f"Error: no answer after {MAX_ROUNDS} rounds.")


def get_answer(system, request):
    """Load the key, run the loop, and turn API errors into clear messages."""
    load_dotenv(Path(__file__).with_name(".env"), override=True)
    if not os.getenv("ANTHROPIC_API_KEY"):
        sys.exit("Error: ANTHROPIC_API_KEY is not set in .env.")

    try:
        return run_agent(anthropic.Anthropic(), system, request)
    except anthropic.AuthenticationError:
        sys.exit("Error: the API key was rejected. Check ANTHROPIC_API_KEY in .env.")
    except anthropic.RateLimitError:
        sys.exit("Error: rate limited. Wait a minute and try again.")
    except anthropic.APIStatusError as e:
        sys.exit(f"Error: the API returned {e.status_code}: {e.message}")
    except anthropic.APIConnectionError:
        sys.exit("Error: could not reach the API. Check your internet connection.")


def write_brief(studio):
    return get_answer(BRIEF_PROMPT, f"Write the brief for this studio: {studio}")


def ask(question):
    return get_answer(ASK_PROMPT, question)


def main():
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == "--ask":
        print(ask(args[1]))
    elif len(args) == 1 and args[0] != "--ask":
        print(write_brief(args[0]))
    else:
        sys.exit('Usage: python agent.py "Studio A"\n       python agent.py --ask "Your question"')


if __name__ == "__main__":
    main()
