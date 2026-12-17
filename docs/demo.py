"""Demo uses the SDK's actual typed fixture, with synthetic inputs only."""

from datetime import UTC, datetime, timedelta
from uuid import UUID
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from proofline import review_backlog, models
from tests.fixtures import summary

now = datetime(2026, 12, 17, 12, tzinfo=UTC)


def run(n, minutes, status):
    data = summary(status)
    data.update(id=str(UUID(int=n)), created_at=(now - timedelta(minutes=minutes)).isoformat())
    return models.ReviewSummary.from_dict(data)


pages = [
    [run(1, 45, "PENDING"), run(2, 75, "RUNNING"), run(3, 11, "PENDING")],
    [run(1, 45, "RUNNING"), run(2, 75, "COMPLETED"), run(4, 32, "PENDING")],
]
items = [row for page in pages for row in page]


def scan(source):
    return review_backlog(source, as_of=now, older_than=timedelta(minutes=30), limit=1)


for i, page in enumerate(pages, 1):
    print(f"PAGE {i}       REVIEW          STATUS         AGE")
    for row in page:
        print(
            f"             #{row.id.int:<15}{row.status:<15}{(now - row.created_at).seconds // 60:>2} min"
        )
    print()
report = scan(iter(items))
print(f"Rows read                  {len(items)}")
print(f"Distinct IDs               {len({r.id for r in items})}")
print(f"Pending                    {report.pending}")
print(f"Running                    {report.running}")
print(f"At least 30 minutes old    {report.overdue_count}")
for entry in report.oldest:
    print(
        f"Oldest active review       #{entry.review_id.int}   {entry.status}   {entry.age.seconds // 60} min"
    )
assert (report.pending, report.running, report.overdue_count) == (2, 1, 2)
assert [r.review_id.int for r in report.oldest] == [1]
assert report == scan(reversed(items))
print("Reverse page order         PASS")
print("Sample limit = 1           PASS")
