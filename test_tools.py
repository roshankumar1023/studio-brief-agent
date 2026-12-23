"""One test per tool, plus extra checks. Needs studio.db: run build_data.py first."""
import shutil
import sqlite3

import tools
from tools import (
    check_data_quality,
    get_attendance_change,
    get_failed_payments,
    get_uncontacted_leads,
)


def test_check_data_quality():
    result = check_data_quality("Studio A")
    assert result["has_issues"]
    assert result["missing_days"] == ["2026-12-10"]
    assert result["negative_check_ins"] == []
    assert len(result["duplicate_payments"]) == 1
    assert result["duplicate_payments"][0]["date"] == "2026-12-14"


def test_get_uncontacted_leads():
    result = get_uncontacted_leads("Studio B")
    assert result["as_of"] == "2026-12-28"
    assert result["count"] == len(result["leads"]) > 0
    assert all(lead["days_waiting"] >= 1 for lead in result["leads"])
    # The newest lead came in on 2026-12-27 at 17:02, 31 hours before the data ends.
    assert result["newest_lead"] == result["leads"][0]
    assert result["newest_lead"]["created_at"] == "2026-12-27 17:02:00"
    assert result["newest_lead"]["days_waiting"] == 1.3


def test_get_attendance_change():
    # Studio C's planted -65 falls in the previous 7 days: flagged, not averaged.
    result = get_attendance_change("Studio C")
    assert result["bad_data"]["negative_check_ins"] == [{"date": "2026-12-17", "check_ins": -65}]
    assert result["previous_7_days"]["days_used"] == 6
    assert result["previous_7_days"]["average"] == 71.7
    assert result["last_7_days"]["average"] == 69.3
    assert result["percent_change"] == -3.3
    assert "2026-12-17" in result["warning"]


def test_get_failed_payments():
    result = get_failed_payments("Studio A")
    assert result["failed_count"] > 0
    assert result["failed_total"] == result["failed_count"] * 129
    assert result["has_bad_data"]  # the planted duplicate payment


def test_all_planted_errors_are_found():
    a = check_data_quality("Studio A")
    c = check_data_quality("Studio C")
    assert a["missing_days"] == ["2026-12-10"]
    assert [d["payment_ids"] for d in a["duplicate_payments"]] == [[271, 272]]
    assert [n["date"] for n in c["negative_check_ins"]] == ["2026-12-17"]


def test_duplicate_affects_failed_total(tmp_path, monkeypatch):
    # The planted duplicate is paid, so it was never in the failed total.
    before = get_failed_payments("Studio A")
    assert before["duplicate_affects_failed_total"] is False

    # Duplicate a failed payment in a temporary copy of the database.
    copy = tmp_path / "copy.db"
    shutil.copy(tools.DB, copy)
    con = sqlite3.connect(copy)
    con.execute("""
        INSERT INTO payments (member, studio, date, amount, status)
        SELECT member, studio, date, amount, status FROM payments
        WHERE studio = 'Studio A' AND status = 'failed' LIMIT 1
    """)
    con.commit()
    con.close()
    monkeypatch.setattr(tools, "DB", copy)

    after = get_failed_payments("Studio A")
    assert after["duplicate_affects_failed_total"] is True
    assert after["failed_count"] == before["failed_count"]  # still counted once
    assert after["failed_total"] == before["failed_total"]
