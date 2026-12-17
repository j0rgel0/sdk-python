"""Compute queue age without retrieving findings or individual reviews."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from heapq import nsmallest
from uuid import UUID

from ._generated.models import ReviewSummary

# A later page can overlap an earlier one as a run changes state.
_STAGE = dict.fromkeys(
    ("COMPLETED", "INCOMPLETE", "FAILED", "SUPERSEDED", "STOPPED", "EXCLUDED"), 2
)
_STAGE.update(PENDING=0, RUNNING=1)


@dataclass(frozen=True)
class OverdueReview:
    review_id: UUID
    status: str
    age: timedelta


@dataclass(frozen=True)
class ReviewBacklog:
    pending: int
    running: int
    overdue_count: int
    oldest: tuple[OverdueReview, ...]


def _utc(value: datetime, label: str) -> datetime:
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError(f"{label} must include a timezone.")
    return value.astimezone(UTC)


def review_backlog(
    reviews: Iterable[ReviewSummary],
    *,
    as_of: datetime,
    older_than: timedelta,
    limit: int = 10,
) -> ReviewBacklog:
    """Count active reviews and return the oldest that reached the age threshold.

    Age is measured since creation, including queue time. Overlaps count once.
    A terminal state wins over RUNNING, which wins over PENDING, in either order.
    Future timestamps count as active but cannot be overdue. The sample limit
    does not truncate the counts or suppress errors raised by the source iterator.
    """
    now = _utc(as_of, "as_of")
    if not isinstance(older_than, timedelta) or older_than <= timedelta(0):
        raise ValueError("older_than must be a positive timedelta.")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("limit must be an integer from 1 to 100.")

    seen: dict[UUID, tuple[datetime, str]] = {}
    for item in reviews:
        created = _utc(item.created_at, "created_at")
        if not isinstance(item.id, UUID):
            raise ValueError("Invalid review ID.")
        if not isinstance(item.status, str) or item.status not in _STAGE:
            raise ValueError("Unrecognized review status.")
        previous = seen.get(item.id)
        if previous is not None:
            if previous[0] != created:
                raise ValueError("Conflicting created_at for the same review.")
            if _STAGE[previous[1]] >= _STAGE[item.status]:
                continue
        seen[item.id] = created, item.status

    pending = running = overdue = 0

    def candidates() -> Iterable[OverdueReview]:
        nonlocal pending, running, overdue
        for review_id, (created, status) in seen.items():
            if status == "PENDING":
                pending += 1
            elif status == "RUNNING":
                running += 1
            else:
                continue
            age = now - created
            if age >= older_than:
                overdue += 1
                yield OverdueReview(review_id, status, age)

    oldest = nsmallest(limit, candidates(), key=lambda item: (-item.age, item.review_id))
    return ReviewBacklog(pending, running, overdue, tuple(oldest))
