"""A backlog is a point-in-time view of distinct reviews, including across pages."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest

from proofline import models, review_backlog

from .fixtures import PRIVATE, summary

NOW = datetime(2026, 1, 1, 12, tzinfo=UTC)
AGE = timedelta(minutes=30)


def row(n: int, status: str, minutes: int = 30) -> models.ReviewSummary:
    data: dict[str, Any] = dict(summary(status))
    data.update(
        id=str(UUID(int=n)),
        created_at=(NOW - timedelta(minutes=minutes)).isoformat(),
        environment_display_names=[PRIVATE],
    )
    return models.ReviewSummary.from_dict(data)


def test_boundary_oldest_first_and_total_separate_from_limit() -> None:
    items = [
        row(3, "RUNNING", 29),
        row(2, "PENDING"),
        row(5, "COMPLETED", 90),
        row(4, "RUNNING", 60),
        row(1, "PENDING"),
        row(6, "EXCLUDED", 120),
    ]
    report = review_backlog(iter(items), as_of=NOW, older_than=AGE, limit=2)
    assert (report.pending, report.running, report.overdue_count) == (2, 2, 3)
    assert [(item.review_id.int, item.status, item.age) for item in report.oldest] == [
        (4, "RUNNING", 2 * AGE),
        (1, "PENDING", AGE),
    ]
    assert PRIVATE not in repr(report)


def test_overlap_terminal_update_and_out_of_order_reads() -> None:
    items = [
        row(1, "PENDING"),
        row(1, "RUNNING"),
        row(1, "PENDING"),
        row(2, "COMPLETED"),
        row(2, "RUNNING"),
        row(3, "PENDING"),
        row(3, "SUPERSEDED"),
        row(1, "RUNNING"),
    ]
    for source in (items, list(reversed(items))):
        report = review_backlog(source, as_of=NOW, older_than=AGE)
        assert (report.pending, report.running, report.overdue_count) == (0, 1, 1)
        assert report.oldest[0].review_id == UUID(int=1)


def test_elapsed_utc_time_and_future_clock_skew() -> None:
    before = row(2, "PENDING")
    before.created_at = datetime.fromisoformat("2026-01-01T13:30:00+02:00")
    report = review_backlog([before, row(4, "RUNNING", -1)], as_of=NOW, older_than=AGE)
    assert report.running == 1
    assert [item.age for item in report.oldest] == [AGE]


def test_do_not_guess_on_inconsistent_pages() -> None:
    with pytest.raises(ValueError, match="created_at"):
        review_backlog([row(1, "PENDING"), row(1, "RUNNING", 50)], as_of=NOW, older_than=AGE)
    with pytest.raises(ValueError, match="status"):
        review_backlog([row(1, PRIVATE)], as_of=NOW, older_than=AGE)


def test_dates_must_carry_an_offset() -> None:
    with pytest.raises(ValueError, match="as_of"):
        review_backlog([], as_of=NOW.replace(tzinfo=None), older_than=AGE)
    item = row(1, "RUNNING")
    item.created_at = NOW.replace(tzinfo=None)
    with pytest.raises(ValueError, match="created_at"):
        review_backlog([item], as_of=NOW, older_than=AGE)


@pytest.mark.parametrize("limit", [0, -1, True, 101])
def test_limit(limit: int) -> None:
    with pytest.raises(ValueError, match="limit"):
        review_backlog([], as_of=NOW, older_than=AGE, limit=limit)


def test_empty_and_threshold() -> None:
    result = review_backlog([], as_of=NOW, older_than=AGE)
    assert (result.pending, result.running, result.overdue_count, result.oldest) == (0, 0, 0, ())
    with pytest.raises(ValueError, match="older_than"):
        review_backlog([], as_of=NOW, older_than=timedelta(0))
