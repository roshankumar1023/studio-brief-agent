# studio-brief-agent

An AI agent that checks a gym studio's leads, attendance and payments, then writes a short daily brief ending with one thing to do first. All the data is fake and the studios are fictional.

## Example

Real output from `python agent.py "Studio B"`:

```
[tool] check_data_quality(studio="Studio B")
[tool] get_uncontacted_leads(studio="Studio B")
[tool] get_attendance_change(studio="Studio B")
[tool] get_failed_payments(studio="Studio B")
Studio B
Leads: 10 leads have never been contacted and are more than 24 hours old, the newest being Samuel Wong, waiting 1.3 days.
Attendance: Average daily check-ins fell 19.8% from 72.7 (Dec 15-21) to 58.3 (Dec 22-28).
Payments: 7 payments failed, totaling $903 over the last 30 days.
Data issues: No missing days, negative check-ins or duplicate payments were found, so the numbers in this brief are not affected.
Do first: Look into the attendance drop of 19.8%.
```

## How it works

1. **Data:** `build_data.py` creates `studio.db`, a SQLite file with 30 days of fake data for 3 studios. It includes 3 errors I planted on purpose.
2. **SQL tools:** `tools.py` has 4 read-only functions covering data quality, uncontacted leads, attendance and failed payments.
3. **Agent loop:** `agent.py` sends Claude the request, runs the tools it asks for and sends back the results. This repeats until Claude can answer, for up to 10 rounds. I used no agent framework.
4. **Brief:** Claude turns the results into the brief. With `--ask`, it answers a question instead.

## Why SQL does the math

AI models can get arithmetic wrong or make up numbers. Here, SQL and a little Python do the calculations, so they can be tested and come out the same every time. Claude picks the tools and explains the results. Its prompt tells it to use only numbers from the tools and never guess at causes. That is an instruction, not a guarantee, so I also test the answers.

## Handling bad data

One day at Studio C has an impossible value: -65 check-ins.

| Studio C attendance | Change from the week before |
|---|---|
| With the bad day | +32.9% |
| Without it | **-3.3%** |

One bad value makes a small dip look like a big jump. The tool leaves that day out and returns a warning, so the brief can say so.

## Testing

I wrote questions for the agent and graded the answers by hand.

- **First run: 9/10** ([results](eval_results_v1.md)). The agent said Studio A had no missing attendance data, but one day was missing. It had used a tool that covers 14 days instead of the one that checks all 30.
- **Fix:** each tool's description now says which dates it covers and when to use it. A new rule sends questions about data problems to the data quality tool.
- **Second run: 12/12** ([results](eval_results.md)). This was the same 10 questions plus 2 new ones, in a single run. AI answers can vary, so another run could score differently.

The tools also have 6 automated tests.

## Run it

You need Python 3 and an Anthropic API key. API calls cost a small amount.

```
git clone https://github.com/roshankumar1023/studio-brief-agent.git
cd studio-brief-agent
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create a file called `.env` with your own key. Git ignores this file.

```
ANTHROPIC_API_KEY=your-key-here
```

Then:

```
python build_data.py
python -m pytest
python agent.py "Studio B"
python agent.py --ask "Which studio has the biggest attendance drop?"
```

To rerun the 12 questions, rename `eval_results.md`, then run `python eval_questions.py`.

## Limits

- The data is fake, and tidier than real studio data would be. I built in Studio B's drop and the 3 errors.
- The test is small: 12 questions, graded by me.
- The "Do first" order is my own guess at what matters most, not advice from studio managers.
- It isn't connected to any real booking, payment or messaging system.

## How it was built

Built with help from Claude Code. I set the rules, tested the output and made the commits.
