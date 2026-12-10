"""
Export what Pingpal has done (the activity log) to CSV and print a summary.
This is the data for your go / no-go decision after testing.

    python tools/export_activity.py > activity.csv      # reads chat.db in the current folder
"""
import csv
import sqlite3
import sys
from collections import Counter

db_path = sys.argv[1] if len(sys.argv) > 1 else "chat.db"
conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
try:
    rows = conn.execute(
        "SELECT timestamp, session_id, tool_name, read_only, success, summary FROM activity_log ORDER BY id"
    ).fetchall()
except sqlite3.OperationalError:
    sys.exit("No activity_log table yet \u2014 run Pingpal and use it first.")

writer = csv.writer(sys.stdout)
writer.writerow(["timestamp", "session_id", "tool_name", "read_only", "success", "summary"])
for r in rows:
    writer.writerow([r["timestamp"], r["session_id"], r["tool_name"], r["read_only"], r["success"], r["summary"]])

fixes = [r for r in rows if not r["read_only"]]
ok = sum(1 for r in fixes if r["success"])
print(f"\n# actions logged: {len(rows)}  |  sessions: {len({r['session_id'] for r in rows})}", file=sys.stderr)
if fixes:
    print(f"# changes attempted: {len(fixes)}  |  succeeded: {ok}  ({100 * ok // len(fixes)}%)", file=sys.stderr)
    for tool, n in Counter(r["tool_name"] for r in fixes).most_common():
        print(f"#   {tool}: {n}", file=sys.stderr)
