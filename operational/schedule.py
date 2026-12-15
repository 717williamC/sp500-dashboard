"""NYSE sessions, with the final retry on the following UTC day."""

from datetime import date, datetime, time, timedelta, timezone
import exchange_calendars as xc

NYSE = xc.get_calendar("XNYS")


def deadline(day):
    session = NYSE.date_to_session(
        date.fromisoformat(day) + timedelta(days=1), direction="next"
    )
    return datetime.combine(
        session.date() + timedelta(days=1), time(3), timezone.utc
    ).isoformat()


def target(now):
    today = now.astimezone(timezone.utc).date()
    due = datetime.combine(today, time(23, 15), timezone.utc)
    candidate = today if now >= due else today - timedelta(days=1)
    return candidate.isoformat() if NYSE.is_session(candidate) else None
