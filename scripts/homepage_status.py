#!/usr/bin/env python3
"""Decide the Thursday window and whether the visible homepage is already current."""
import datetime as dt
import os
import re
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOMEPAGE = os.path.join(ROOT, "index.html")

TITLE_RE = re.compile(
    r"四品牌社群与论坛一周汇总 · (\d{4})\.(\d{2})\.(\d{2})[–-](\d{4})\.(\d{2})\.(\d{2})"
)
WEEK_ID_RE = re.compile(r'data-week-id="([^"]+)"')
RANGE_RE = re.compile(
    r"统计窗口\s+(\d{4})\.(\d{2})\.(\d{2})\s*[–-]\s*(\d{4})\.(\d{2})\.(\d{2})"
)


def auto_window(today=None):
    """Friday through Thursday. On Thursday, use the week ending that day."""
    today = today or dt.datetime.now(TZ).date()
    thu = today - dt.timedelta(days=(today.weekday() - 3) % 7)
    start = thu - dt.timedelta(days=6)
    return start.isoformat(), thu.isoformat()


def week_id_for(start, end):
    return f"{start}_{end}"


def dotted(iso_date):
    y, m, d = iso_date.split("-")
    return f"{y}.{m}.{d}"


def parse_homepage_week(html):
    """Return (week_id, start, end) from the visible homepage, or empty values."""
    week_id = ""
    m = WEEK_ID_RE.search(html or "")
    if m:
        week_id = m.group(1).strip()
        if "_" in week_id:
            start, end = week_id.split("_", 1)
            return week_id, start, end
    for cre in (TITLE_RE, RANGE_RE):
        m = cre.search(html or "")
        if m:
            start = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
            end = f"{m.group(4)}-{m.group(5)}-{m.group(6)}"
            return week_id_for(start, end), start, end
    return "", "", ""


def homepage_published_for(start, end, html=None, path=None):
    if html is None:
        path = path or HOMEPAGE
        if not os.path.exists(path):
            return False
        html = open(path, encoding="utf-8").read()
    week_id, got_start, got_end = parse_homepage_week(html)
    return week_id == week_id_for(start, end) or (got_start == start and got_end == end)


def should_skip(event_name, start_in="", end_in="", today=None, html=None):
    """Skip later Thursday runs once this week's visible homepage is published.

    Custom workflow_dispatch ranges always rebuild. Schedule and empty dispatch
    skip only when index.html already shows the current Friday-Thursday window.
    The old data/index.json weekly files are ignored.
    """
    custom_range = bool((start_in or "").strip() and (end_in or "").strip())
    if custom_range:
        start, end = start_in.strip(), end_in.strip()
        return False, start, end, week_id_for(start, end), False
    start, end = auto_window(today)
    published = homepage_published_for(start, end, html=html)
    skip = published and event_name in ("schedule", "workflow_dispatch")
    return skip, start, end, week_id_for(start, end), published


def main():
    event_name = os.environ.get("EVENT_NAME", "")
    start_in = os.environ.get("START", "")
    end_in = os.environ.get("END", "")
    skip, start, end, week_id, published = should_skip(event_name, start_in, end_in)
    print(
        f"event={event_name} week_id={week_id} start={start} end={end} "
        f"homepage_published={published} skip={skip}"
    )
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(f"skip={'true' if skip else 'false'}\n")
            fh.write(f"week_id={week_id}\n")
            fh.write(f"start={start}\n")
            fh.write(f"end={end}\n")


if __name__ == "__main__":
    main()
