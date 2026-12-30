"""Is today's daily brief worth preparing? (IMP-099) A pure rule used by session_start.py.

A brief written yesterday, with no pull since and nothing happening today, would only repeat itself and cost a session's tokens for nothing.
It is needed when any of these hold:
  - no brief was ever made, or the last one is STALE_DAYS (3) days old or more and something is on the list (a task, a follow-up, an owner step);
  - a pull finished after the last brief was made (there is something new);
  - a meeting is today, a review is due, or time away starts within a week (these change the day).
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
from datetime import date, datetime, time

STALE_DAYS = 3


def _at(x):
    """A datetime from a date (midnight) or a datetime; None stays None."""
    if x is None or isinstance(x, datetime):
        return x
    return datetime.combine(x, time())


def needed(today, last_brief, last_pull, meeting_today=False, review_due=False, away_soon=False, open_work=False):
    """today: date. last_brief: when the last brief was made (a datetime, or a date counted as midnight) or None. last_pull: when the
    last pull finished, the same way, or None. The rest are plain facts about today. Times are compared, so a pull later on the
    brief's own day makes the next brief worth it (bug hunt 2026-12-29, L1)."""
    if meeting_today or review_due or away_soon:
        return True
    if last_brief is None:
        return open_work
    if last_pull is not None and _at(last_pull) > _at(last_brief):
        return True
    return open_work and (today - _at(last_brief).date()).days >= STALE_DAYS


def parse(value):
    """A datetime from 'YYYY-MM-DD' (midnight) or 'YYYY-MM-DDTHH:MM[:SS]', or None."""
    v = str(value or "").strip()
    try:
        return datetime.fromisoformat(v[:19]) if len(v) > 10 else datetime.combine(date.fromisoformat(v[:10]), time())
    except ValueError:
        return None


def brief_time(suggestions):
    """When the last daily brief was made, from suggestions.json: its brief_at (kept through the day's added suggestions),
    or its date for a file written before brief_at existed. None when no brief is recorded."""
    if "brief_at" in suggestions:
        return parse(suggestions.get("brief_at"))
    return parse(suggestions.get("date"))
