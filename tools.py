"""Four read-only tools that answer questions about one studio in studio.db."""
import sqlite3
from contextlib import closing
from pathlib import Path

DB = Path(__file__).with_name("studio.db")


def _query(sql, **params):
    """Run one SELECT and return the rows as dictionaries. mode=ro blocks writes."""
    with closing(sqlite3.connect(f"{DB.as_uri()}?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        return [dict(row) for row in con.execute(sql, params)]


def _date_range(studio):
    """Return the first and last dates in the data. The last one is "today"."""
    # An unknown studio must fail loudly, not look like a studio with no problems.
    if not _query("SELECT 1 FROM attendance WHERE studio = :studio LIMIT 1", studio=studio):
        raise ValueError(f"Unknown studio: {studio!r}")
    # Uses all studios, so one studio missing its last day doesn't shift "today".
    row = _query("SELECT MIN(date) AS first, MAX(date) AS today FROM attendance")[0]
    return row["first"], row["today"]


def _days_before(day, days):
    return _query("SELECT date(:day, :shift) AS d", day=day, shift=f"-{days} days")[0]["d"]


def _attendance_issues(studio, start, end):
    """Find missing days and negative counts between two dates (inclusive)."""
    missing = _query("""
        WITH RECURSIVE days(date) AS (
            SELECT :start
            UNION ALL
            SELECT date(date, '+1 day') FROM days WHERE date < :end
        )
        SELECT date FROM days
        WHERE date NOT IN (SELECT date FROM attendance WHERE studio = :studio)
        ORDER BY date
    """, studio=studio, start=start, end=end)
    negative = _query("""
        SELECT date, check_ins FROM attendance
        WHERE studio = :studio AND date BETWEEN :start AND :end AND check_ins < 0
        ORDER BY date
    """, studio=studio, start=start, end=end)
    return {"missing_days": [row["date"] for row in missing], "negative_check_ins": negative}


def _duplicate_payments(studio, start, end):
    """Find payments that match on member, date, amount and status."""
    rows = _query("""
        SELECT member, date, amount, status, GROUP_CONCAT(id) AS payment_ids
        FROM payments WHERE studio = :studio AND date BETWEEN :start AND :end
        GROUP BY member, date, amount, status HAVING COUNT(*) > 1
        ORDER BY date
    """, studio=studio, start=start, end=end)
    for row in rows:  # SQLite returns the ids as text, like "271,272"
        row["payment_ids"] = sorted(int(i) for i in row["payment_ids"].split(","))
    return rows


def check_data_quality(studio):
    """List missing attendance days, negative check-ins and duplicate payments."""
    first, today = _date_range(studio)
    issues = _attendance_issues(studio, first, today)
    issues["duplicate_payments"] = _duplicate_payments(studio, first, today)
    return {
        "studio": studio,
        "start_date": first,
        "end_date": today,
        "has_issues": any(issues.values()),
        **issues,
    }


def get_uncontacted_leads(studio):
    """List leads never contacted and over 24 hours old at the end of "today".

    Newest first. newest_lead is None if there are no such leads.
    """
    _, today = _date_range(studio)
    leads = _query("""
        SELECT id, name, created_at,
               ROUND(julianday(:today, '+1 day') - julianday(created_at), 1) AS days_waiting
        FROM leads
        WHERE studio = :studio AND contacted_at IS NULL
          AND julianday(:today, '+1 day') - julianday(created_at) > 1
        ORDER BY created_at DESC
    """, studio=studio, today=today)
    return {
        "studio": studio,
        "as_of": today,
        "count": len(leads),
        "newest_lead": leads[0] if leads else None,
        "leads": leads,
    }


def get_attendance_change(studio):
    """Compare average daily check-ins: last 7 days vs the 7 days before.

    Negative counts are left out of the averages. The warning lists every day
    that was left out or missing, and is None if there were none.
    """
    _, today = _date_range(studio)

    def week(start, end):
        row = _query("""
            SELECT ROUND(AVG(check_ins), 1) AS average, COUNT(*) AS days_used
            FROM attendance
            WHERE studio = :studio AND date BETWEEN :start AND :end AND check_ins >= 0
        """, studio=studio, start=start, end=end)[0]
        return {"start_date": start, "end_date": end, **row}

    last = week(_days_before(today, 6), today)
    previous = week(_days_before(today, 13), _days_before(today, 7))
    change = None  # stays None if there is nothing valid to compare
    if last["average"] is not None and previous["average"]:
        change = round((last["average"] / previous["average"] - 1) * 100, 1)

    issues = _attendance_issues(studio, previous["start_date"], today)
    problems = [f"{r['date']} left out ({r['check_ins']} check-ins)" for r in issues["negative_check_ins"]]
    problems += [f"{day} missing" for day in issues["missing_days"]]
    return {
        "studio": studio,
        "last_7_days": last,
        "previous_7_days": previous,
        "percent_change": change,
        "warning": "; ".join(problems) or None,
        "has_bad_data": any(issues.values()),
        "bad_data": issues,
    }


def get_failed_payments(studio):
    """Count and total failed payments over the last 30 days.

    A duplicated failed payment is counted once. All duplicates are flagged, but
    only failed ones affect the total: paid ones were never part of it.
    """
    _, today = _date_range(studio)
    start = _days_before(today, 29)
    row = _query("""
        SELECT COUNT(*) AS failed_count, COALESCE(SUM(amount), 0) AS failed_total
        FROM (
            SELECT DISTINCT member, date, amount FROM payments
            WHERE studio = :studio AND status = 'failed' AND date BETWEEN :start AND :today
        )
    """, studio=studio, start=start, today=today)[0]
    duplicates = _duplicate_payments(studio, start, today)
    return {
        "studio": studio,
        "start_date": start,
        "end_date": today,
        **row,
        "duplicate_affects_failed_total": any(d["status"] == "failed" for d in duplicates),
        "has_bad_data": bool(duplicates),
        "bad_data": {"duplicate_payments": duplicates},
    }
