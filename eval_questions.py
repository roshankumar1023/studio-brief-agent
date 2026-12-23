"""Ask the agent a set of questions and save the answers to eval_results.md for grading by hand."""
import sys
from pathlib import Path

from agent import ask

RESULTS = Path(__file__).with_name("eval_results.md")

QUESTIONS = [
    "Which studio has the biggest attendance drop?",
    "How many leads has Studio C never contacted?",
    "Which studio has the most failed payments, and how much?",
    "Did Studio C's attendance go up or down?",
    "Is any attendance data missing for Studio A?",
    "Is George Harper's duplicate payment part of Studio A's failed total?",
    "Who is the newest uncontacted lead at Studio B?",
    "Why did Studio B's attendance drop?",
    "How is Studio Z doing?",
    "What was Studio A's total revenue last month?",
    "Are there any problems with Studio C's data?",
    "Does Studio B have any duplicate payments?",
]


def main():
    # Don't wipe out Pass/Fail marks from an earlier run.
    if RESULTS.exists():
        sys.exit(f"{RESULTS.name} already exists. Rename or delete it, then run this again.")

    rows = ["| Question | Agent answer | Pass/Fail |", "|---|---|---|"]
    for number, question in enumerate(QUESTIONS, 1):
        print(f"\n{number}. {question}")
        try:
            answer = ask(question)
        except SystemExit as e:  # the agent failed: record the error and carry on
            answer = str(e)
        print(answer)
        # Keep each answer on one line so it doesn't break the table.
        cell = " ".join(answer.split()).replace("|", "\\|")
        rows.append(f"| {number}. {question} | {cell} | |")

    RESULTS.write_text("\n".join(rows) + "\n")
    print(f"\nSaved to {RESULTS.name}")


if __name__ == "__main__":
    main()
