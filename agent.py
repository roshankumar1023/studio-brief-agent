"""Ask Claude about one studio's failed payments. Usage: python agent.py "Studio A" """
import json
import os
import sys
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from tools import get_failed_payments

MODEL = "claude-haiku-5-5"
MAX_ROUNDS = 10

SYSTEM = """You report on failed payments for a gym studio.
- Always call the tool before you answer.
- Only use numbers the tool returned. Never guess, estimate or calculate new ones.
- If the tool returns an error, say what went wrong and give no numbers.
- If the tool flags bad data, mention it.
Answer in a few plain sentences, without markdown."""

# What Claude sees: the tool's name, what it does and what input it needs.
TOOLS = [{
    "name": "get_failed_payments",
    "description": "Get the count and dollar total of one studio's failed payments over the "
                   "last 30 days. Duplicates are counted once and flagged as bad data.",
    "input_schema": {
        "type": "object",
        "properties": {"studio": {"type": "string", "description": 'Studio name, e.g. "Studio A"'}},
        "required": ["studio"],
    },
}]

# What we run: the tool's name matched to the real Python function.
FUNCTIONS = {"get_failed_payments": get_failed_payments}


def run_tool(call):
    """Run one tool call. Errors go back to Claude as a result, not a crash."""
    args = ", ".join(f"{name}={json.dumps(value)}" for name, value in call.input.items())
    print(f"[tool] {call.name}({args})")
    result = {"type": "tool_result", "tool_use_id": call.id}
    try:
        return {**result, "content": json.dumps(FUNCTIONS[call.name](**call.input))}
    except Exception as e:
        print(f"[tool error] {e}")
        return {**result, "content": f"Error: {e}", "is_error": True}


def run_agent(client, studio):
    messages = [{"role": "user", "content": f"Report the failed payments for this studio: {studio}"}]

    for _ in range(MAX_ROUNDS):
        # 1. Send the whole conversation so far. The API remembers nothing between calls.
        response = client.messages.create(
            model=MODEL, max_tokens=16000, system=SYSTEM, tools=TOOLS, messages=messages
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
