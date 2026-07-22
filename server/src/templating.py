"""Shared Jinja2 environment. Routes import `templates` from here rather
than each constructing their own — avoids v1's pattern of HTML embedded as
Python f-strings directly in route functions (app.py was 3,760 lines of
that). See ARCHITECTURE.md §2/§10.

Also registers the small set of custom filters the dashboard templates need
(SLA countdown formatting) — kept here rather than doing datetime math
inline in Jinja, which has no real datetime arithmetic of its own.
"""

from datetime import UTC, datetime
from pathlib import Path

from fastapi.templating import Jinja2Templates

TEMPLATES_DIR = Path(__file__).parent / "templates"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# SLA remaining is shown in red once inside this window — matches the "3h
# left" red-text treatment in the mockups vs. the plain "1d 4h" elsewhere.
SLA_URGENT_WINDOW_HOURS = 24


def sla_text(due_at: datetime | None) -> str:
    if due_at is None:
        return "—"
    now = datetime.now(UTC)
    delta = due_at - now
    total_seconds = int(delta.total_seconds())
    if total_seconds <= 0:
        return "Overdue"
    days, rem = divmod(total_seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days > 0:
        return f"{days}d {hours}h"
    if hours > 0:
        return f"{hours}h left" if days == 0 and hours < SLA_URGENT_WINDOW_HOURS else f"{hours}h"
    return f"{minutes}m left"


def sla_urgent(due_at: datetime | None) -> bool:
    if due_at is None:
        return False
    now = datetime.now(UTC)
    delta = (due_at - now).total_seconds()
    return 0 < delta <= SLA_URGENT_WINDOW_HOURS * 3600


def relative_time(dt: datetime | None) -> str:
    if dt is None:
        return "never"
    now = datetime.now(UTC)
    delta = int((now - dt).total_seconds())
    if delta < 60:
        return "just now"
    if delta < 3600:
        return f"{delta // 60} min ago"
    if delta < 86400:
        return f"{delta // 3600}h ago"
    return f"{delta // 86400}d ago"


templates.env.filters["sla_text"] = sla_text
templates.env.filters["sla_urgent"] = sla_urgent
templates.env.filters["relative_time"] = relative_time
