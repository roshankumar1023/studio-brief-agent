"""Build studio.db: 30 days of fake data for 3 studios, with 3 planted errors."""
import random
import sqlite3
from datetime import date, datetime, time, timedelta
from pathlib import Path

from faker import Faker

SEED = 42
END_DATE = date(2026, 12, 28)
STUDIOS = ["Studio A", "Studio B", "Studio C"]
DAYS = [END_DATE - timedelta(days=n) for n in range(29, -1, -1)]  # oldest first
DB = Path(__file__).with_name("studio.db")

random.seed(SEED)
Faker.seed(SEED)
fake = Faker()

leads, attendance, payments = [], [], []

for day in DAYS:
    for studio in STUDIOS:
        # Attendance: quieter on weekends; Studio B drops 20% in the last 7 days.
        weekend = day.weekday() >= 5
        check_ins = random.randint(50, 60) if weekend else random.randint(65, 90)
        if studio == "Studio B" and day in DAYS[-7:]:
            check_ins = round(check_ins * 0.8)
        attendance.append([studio, day.isoformat(), check_ins])

        # Leads: most are contacted within 5 hours, about 20% late or never.
        for _ in range(random.randint(1, 5)):
            created = datetime.combine(day, time(random.randint(8, 18), random.randint(0, 59)))
            contacted = created + timedelta(minutes=random.randint(10, 300))
            if random.random() < 0.20:
                contacted = created + timedelta(days=random.randint(2, 5))
                # Half are never contacted; nor is anyone due after the data ends.
                if random.random() < 0.5 or contacted.date() > END_DATE:
                    contacted = None
            leads.append([fake.name(), studio, str(created), str(contacted) if contacted else None])

        # Payments: $129 each, about 5% fail.
        for _ in range(random.randint(3, 8)):
            status = "failed" if random.random() < 0.05 else "paid"
            payments.append([fake.name(), studio, day.isoformat(), 129, status])

# Plant the 3 errors.
negative = next(r for r in attendance if r[:2] == ["Studio C", DAYS[18].isoformat()])
negative[2] = -negative[2]

missing = next(r for r in attendance if r[:2] == ["Studio A", DAYS[11].isoformat()])
attendance.remove(missing)

original = next(i for i, r in enumerate(payments) if r[2] == DAYS[15].isoformat() and r[4] == "paid")
payments.insert(original + 1, payments[original])

# Write the database from scratch.
DB.unlink(missing_ok=True)
con = sqlite3.connect(DB)
con.executescript("""
CREATE TABLE leads (id INTEGER PRIMARY KEY, name TEXT, studio TEXT, created_at TEXT, contacted_at TEXT);
CREATE TABLE attendance (id INTEGER PRIMARY KEY, studio TEXT, date TEXT, check_ins INTEGER);
CREATE TABLE payments (id INTEGER PRIMARY KEY, member TEXT, studio TEXT, date TEXT, amount INTEGER, status TEXT);
""")
con.executemany("INSERT INTO leads (name, studio, created_at, contacted_at) VALUES (?, ?, ?, ?)", leads)
con.executemany("INSERT INTO attendance (studio, date, check_ins) VALUES (?, ?, ?)", attendance)
con.executemany("INSERT INTO payments (member, studio, date, amount, status) VALUES (?, ?, ?, ?, ?)", payments)
con.commit()
con.close()

print(f"Built {DB.name}: {len(leads)} leads, {len(attendance)} attendance rows, {len(payments)} payments")
print("Planted errors:")
print(f"  1. Missing attendance day: {missing[0]}, {missing[1]}")
print(f"  2. Duplicate payment: {payments[original][0]}, {payments[original][1]}, "
      f"{payments[original][2]} (payment ids {original + 1} and {original + 2})")
print(f"  3. Negative check-ins: {negative[0]}, {negative[1]} ({negative[2]})")
