#!/usr/bin/env python3
"""Offline tests for four-brand homepage window, skip rule, parsers, and layout."""
import datetime as dt
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import homepage_status as hs
import collect_four_brand as col
import build_four_brand as build


CURRENT_HOME = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()


def test_next_thursday_window_is_friday_through_thursday():
    assert hs.auto_window(dt.date(2026, 12, 31)) == ("2026-12-25", "2026-12-31")
    assert hs.auto_window(dt.date(2026, 12, 24)) == ("2026-12-18", "2026-12-24")
    assert hs.auto_window(dt.date(2027, 1, 1)) == ("2026-12-25", "2026-12-31")


def test_current_homepage_is_previous_window_not_next():
    week_id, start, end = hs.parse_homepage_week(CURRENT_HOME)
    assert start == "2026-12-17" and end == "2026-12-24", (week_id, start, end)
    skip, start, end, week_id, published = hs.should_skip(
        "schedule", today=dt.date(2026, 12, 31), html=CURRENT_HOME
    )
    assert (start, end, week_id) == ("2026-12-25", "2026-12-31", "2026-12-25_2026-12-31")
    assert published is False
    assert skip is False


def test_skip_uses_visible_homepage_not_old_weekly_data():
    published_html = CURRENT_HOME.replace(
        "2026.12.17–2026.12.24", "2026.12.25–2026.12.31"
    ).replace(
        "2026.12.17 – 2026.12.24", "2026.12.25 – 2026.12.31"
    ).replace(
        "2026.12.17 10:08 – 2026.12.24 10:08", "2026.12.25 00:00 – 2026.12.31 23:59"
    )
    skip, *_ = hs.should_skip("schedule", today=dt.date(2026, 12, 31), html=published_html)
    assert skip is True
    skip, *_ = hs.should_skip(
        "workflow_dispatch", today=dt.date(2026, 12, 31), html=published_html
    )
    assert skip is True
    skip, start, end, week_id, published = hs.should_skip(
        "workflow_dispatch",
        start_in="2026-12-25",
        end_in="2026-12-31",
        today=dt.date(2026, 12, 31),
        html=published_html,
    )
    assert skip is False
    # Old weekly JSON week id must not count as the visible page.
    fake_old = "<html><title>舆论监控周报</title><body>data/index.json latest 2026-12-25_2026-12-31</body></html>"
    skip, *_, published = hs.should_skip("schedule", today=dt.date(2026, 12, 31), html=fake_old)
    assert published is False and skip is False


def test_tweakers_html_parser_counts_window_replies():
    html = """
    <div class="message" data-message-id="11">
      <span data-timestamp="1798156800"></span>
      <a href="https://tweakers.net/gallery/1" class="user ellipsis">alice</a>
      <div class="messagecontent ugcContent forumUgcContent">P1 meter offline</div>
    </div>
    <div class="message" data-message-id="12">
      <span data-timestamp="1700000000"></span>
      <a href="https://tweakers.net/gallery/2" class="user ellipsis">bob</a>
      <div class="messagecontent ugcContent forumUgcContent">old post</div>
    </div>
    """
    start_dt, end_dt = col.window_bounds("2026-12-25", "2026-12-31")
    thread = col.TWEAKERS_THREADS[0]
    rows = col.parse_tweakers_html(html, thread, start_dt, end_dt)
    assert len(rows) == 1
    assert rows[0]["author"] == "alice"
    assert rows[0]["counted"] is True
    assert "P1" in rows[0]["text"]


def test_renderer_keeps_four_brand_layout():
    collected = {
        "week_id": "2026-12-25_2026-12-31",
        "range_start": "2026-12-25",
        "range_end": "2026-12-31",
        "items": [
            {"id": "1", "brand": "zendure", "source": "zendure-forum", "site": "zendure-forum",
             "counted": True, "text": "Shelly Zähler bleibt offline nach Wartung", "title": "Shelly",
             "url": "https://community.zendure.com/d/1", "author": "u1", "created_at": "2026-12-26T10:00:00+08:00"},
            {"id": "2", "brand": "anker", "source": "tweakers", "site": "tw-anker",
             "counted": True, "text": "AI schema laadt vannacht niet", "title": "Anker",
             "url": "https://gathering.tweakers.net/forum/list_message/1", "author": "u2",
             "created_at": "2026-12-27T10:00:00+08:00"},
            {"id": "3", "brand": "ecoflow", "source": "pvforum", "site": "pv-vendor",
             "counted": True, "text": "E-348 Zählerkommunikation Shelly", "title": "Stream",
             "url": "https://www.photovoltaikforum.com/thread/1/", "author": "u3",
             "created_at": "2026-12-28T10:00:00+08:00"},
            {"id": "4", "brand": "marstek", "source": "pvforum", "site": "pv-vendor",
             "counted": True, "text": "Venus E 3.0 nur per Bluetooth stabil, LAN besser", "title": "Venus",
             "url": "https://www.photovoltaikforum.com/thread/2/", "author": "u4",
             "created_at": "2026-12-29T10:00:00+08:00"},
            {"id": "5", "brand": "other", "source": "pvforum", "site": "pv-balkon",
             "counted": True, "text": "Growatt Nexa Frage", "title": "Growatt",
             "url": "https://www.photovoltaikforum.com/thread/3/", "author": "u5",
             "created_at": "2026-12-29T11:00:00+08:00"},
        ],
        "coverage": {"facebook_sites": []},
    }
    report = build.build_report(collected)
    html = build.render(report)
    assert 'data-week-id="2026-12-25_2026-12-31"' in html
    assert "四品牌社群与论坛一周汇总 · 2026.12.25–2026.12.31" in html
    for needle in (
        "各品牌舆论概览", "关注站点", "存在的问题与评论区回复",
        "page-summary", "page-zendure", "page-anker", "page-ecoflow", "page-marstek",
        "建议重点关心的问题", "趋势与正负面反馈", "brand-tabs",
    ):
        assert needle in html, needle
    assert "Zendure" in html and "Anker SOLIX" in html and "EcoFlow" in html and "Marstek" in html
    # Current live page is left unchanged by this unit test.
    live = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
    assert "2026.12.17–2026.12.24" in live


if __name__ == "__main__":
    test_next_thursday_window_is_friday_through_thursday()
    test_current_homepage_is_previous_window_not_next()
    test_skip_uses_visible_homepage_not_old_weekly_data()
    test_tweakers_html_parser_counts_window_replies()
    test_renderer_keeps_four_brand_layout()
    print("ALL_OK")
