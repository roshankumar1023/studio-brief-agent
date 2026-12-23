"""Ask Claude for a daily brief on one studio. Usage: python agent.py "Studio A" """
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

SYSTEM = """You write a short daily brief for the manager of one gym studio.

Rules:
- Call check_data_quality first and wait for its result. Then call the other three tools.
- Only use numbers the tools returned. Never guess, estimate or calculate new ones.
- Never explain a cause the data doesn't show.
- If data is missing or wrong, say so, and say whether it affects the numbers in this brief:
  - Attendance is affected only if get_attendance_change returns a warning.
  - Failed payments are affected only if duplicate_affects_failed_total is true.
- If a tool returns an error, say what went wrong and give no numbers for that line.
- Use $ for money, and days for waiting times.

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

# Each tool: the real Python function, and the description Claude sees.
TOOLS = {
    "check_data_quality": (
        check_data_quality,
        "Find missing attendance days, negative check-ins and duplicate payments, with dates, "
        "across all the data.",
    ),
    "get_uncontacted_leads": (
        get_uncontacted_leads,
        "Count and list leads who were never contacted and are more than 24 hours old, newest "
        "first, with days_waiting for each. newest_lead is the one to call first.",
    ),
    "get_attendance_change": (
        get_attendance_change,
        "Compare average daily check-ins for the last 7 days with the 7 days before. The warning "
        "lists any day in those two weeks that was left out or missing.",
    ),
    "get_failed_payments": (
        get_failed_payments,
        "Get the count and dollar total of failed payments over the last 30 days. Also lists "
        "duplicate payments, and duplicate_affects_failed_total says if any were failed ones. "
        "Paid duplicates were never part of the failed total.",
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


def run_agent(client, studio):
    messages = [{"role": "user", "content": f"Write the brief for this studio: {studio}"}]

    for _ in range(MAX_ROUNDS):
        # 1. Send the whole conversation so far. The API remembers nothing between calls.
        response = client.messages.create(
            model=MODEL, max_tokens=16000, system=SYSTEM, tools=TOOL_SPECS, messages=messages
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


def main():
    if len(sys.argv) != 2:
        sys.exit('Usage: python agent.py "Studio A"')

    load_dotenv(Path(__file__).with_name(".env"), override=True)
    if not os.getenv("ANTHROPIC_API_KEY"):
        sys.exit("Error: ANTHROPIC_API_KEY is not set in .env.")

    try:
        print(run_agent(anthropic.Anthropic(), sys.argv[1]))
    except anthropic.AuthenticationError:
        sys.exit("Error: the API key was rejected. Check ANTHROPIC_API_KEY in .env.")
    except anthropic.RateLimitError:
        sys.exit("Error: rate limited. Wait a minute and try again.")
    except anthropic.APIStatusError as e:
        sys.exit(f"Error: the API returned {e.status_code}: {e.message}")
    except anthropic.APIConnectionError:
        sys.exit("Error: could not reach the API. Check your internet connection.")


if __name__ == "__main__":
    main()
