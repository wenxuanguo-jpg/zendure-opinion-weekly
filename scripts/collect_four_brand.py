#!/usr/bin/env python3
"""Collect one Friday-Thursday window for the four-brand homepage."""
import datetime as dt
import html as htmlmod
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

from homepage_status import TZ, auto_window

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

FACEBOOK_SITES = [
    {"id": "z-de-official", "brand": "zendure", "cls": "z", "name": "Zendure 德国", "sub": "FB 官方群",
     "url": "https://www.facebook.com/groups/167439306092447/", "status": "join"},
    {"id": "z-fr-official", "brand": "zendure", "cls": "z", "name": "Zendure 法国", "sub": "FB 官方群",
     "url": "https://www.facebook.com/groups/8540388606004002/", "status": "join"},
    {"id": "z-nl-official", "brand": "zendure", "cls": "z", "name": "Zendure 荷兰", "sub": "FB 官方群",
     "url": "https://www.facebook.com/groups/1253930799957312/", "status": "join"},
    {"id": "z-fr-user", "brand": "zendure", "cls": "z", "name": "Zendure 法国", "sub": "FB 用户群",
     "url": "https://www.facebook.com/groups/2013096569057541/", "status": "join"},
    {"id": "z-nl-user", "brand": "zendure", "cls": "z", "name": "Zendure 荷兰", "sub": "FB 用户群",
     "url": "https://www.facebook.com/groups/674213125584749/", "status": "join"},
    {"id": "z-de-user", "brand": "zendure", "cls": "z", "name": "Zendure 德国", "sub": "FB 用户群 SolarFlow 800 Pro",
     "url": "https://www.facebook.com/groups/1388806272424910/", "status": "join"},
    {"id": "a-de", "brand": "anker", "cls": "a", "name": "Anker 德国", "sub": "FB 群",
     "url": "https://www.facebook.com/groups/ankersolixde/", "status": "join"},
    {"id": "a-fr", "brand": "anker", "cls": "a", "name": "Anker 法国", "sub": "FB 群",
     "url": "https://www.facebook.com/groups/ankersolixfr/", "status": "join"},
    {"id": "a-nl", "brand": "anker", "cls": "a", "name": "Anker 荷兰", "sub": "FB 群",
     "url": "https://www.facebook.com/groups/1095092075836926/", "status": "pending"},
    {"id": "a-uk", "brand": "anker", "cls": "a", "name": "Anker 英国", "sub": "FB 群",
     "url": "https://www.facebook.com/groups/ankersolixrenewableenergysupporthub/", "status": "join"},
    {"id": "e-de", "brand": "ecoflow", "cls": "e", "name": "EcoFlow 德国", "sub": "FB 群",
     "url": "https://www.facebook.com/groups/ecoflowclubdeutsch/", "status": "join"},
    {"id": "e-fr", "brand": "ecoflow", "cls": "e", "name": "EcoFlow 法国", "sub": "FB 群",
     "url": "https://www.facebook.com/groups/ecoflowfrancophone/", "status": "not_joined"},
    {"id": "e-nl", "brand": "ecoflow", "cls": "e", "name": "EcoFlow 荷兰", "sub": "FB 群",
     "url": "https://www.facebook.com/groups/efnetherlands", "status": "not_joined"},
    {"id": "e-uk", "brand": "ecoflow", "cls": "e", "name": "EcoFlow 英国", "sub": "FB 群",
     "url": "https://www.facebook.com/groups/ecoflowuk/", "status": "not_joined"},
    {"id": "m-nl-official", "brand": "marstek", "cls": "m", "name": "Marstek 荷兰", "sub": "FB 官方群",
     "url": "https://www.facebook.com/groups/4100738610206720/", "status": "join"},
    {"id": "m-nl-user", "brand": "marstek", "cls": "m", "name": "Marstek 荷兰", "sub": "FB 用户群",
     "url": "https://www.facebook.com/groups/9076528425802065/", "status": "join"},
    {"id": "m-de-user", "brand": "marstek", "cls": "m", "name": "Marstek 德语", "sub": "FB 用户群 Jupiter C+",
     "url": "https://www.facebook.com/groups/1484510439594908/", "status": "join"},
]

PV_BOARDS = [
    {"id": "pv-balkon", "brand": None, "name": "德国光伏论坛阳台储能版块",
     "url": "https://www.photovoltaikforum.com/board/156-pv-anlage-ohne-eeg-balkonkraftwerke/",
     "site": "pv-balkon"},
    {"id": "pv-marstek-venus", "brand": "marstek", "name": "Marstek Venus",
     "url": "https://www.photovoltaikforum.com/board/247-marstek-venus-series/",
     "site": "pv-vendor"},
    {"id": "pv-marstek-jupiter", "brand": "marstek", "name": "Marstek Jupiter",
     "url": "https://www.photovoltaikforum.com/board/250-marstek-jupiter-series/",
     "site": "pv-vendor"},
    {"id": "pv-ecoflow-balkon", "brand": "ecoflow", "name": "EcoFlow 阳台储能",
     "url": "https://www.photovoltaikforum.com/board/275-ecoflow-balkonkraftwerke-speicher/",
     "site": "pv-vendor"},
]
# Same exclusion as the current homepage and daily report.
PV_EXCLUDED_BOARDS = {278, 279}

TWEAKERS_THREADS = [
    {"id": "tw-zendure", "brand": "zendure", "name": "Tweakers Zendure 大帖",
     "topic": "2281796", "url": "https://gathering.tweakers.net/forum/list_messages/2281796"},
    {"id": "tw-anker", "brand": "anker", "name": "Tweakers Anker 大帖",
     "topic": "2315764", "url": "https://gathering.tweakers.net/forum/list_messages/2315764/last"},
]

BRAND_PATTERNS = [
    ("zendure", re.compile(r"zendure|solarflow|hyper\s*2000|hub\s*1200|hub\s*2000|ab3000|ab2000", re.I)),
    ("anker", re.compile(r"anker|solix|solarbank", re.I)),
    ("ecoflow", re.compile(r"ecoflow|delta\s*2|stream\s*5000|powerocean|powerstream", re.I)),
    ("marstek", re.compile(r"marstek|venus\s*[a-e]|jupiter\s*c", re.I)),
]


def window_bounds(start, end):
    start_dt = dt.datetime.fromisoformat(start).replace(tzinfo=TZ)
    end_dt = dt.datetime.fromisoformat(end).replace(tzinfo=TZ) + dt.timedelta(days=1)
    return start_dt, end_dt


def parse_when(value):
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 10**12:
            ts /= 1000.0
        return dt.datetime.fromtimestamp(ts, TZ)
    s = str(value).strip()
    if re.fullmatch(r"\d{10,13}", s):
        return parse_when(int(s))
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        parsed = dt.datetime.fromisoformat(s)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(TZ)
    except ValueError:
        pass
    try:
        parsed = parsedate_to_datetime(s)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(TZ)
    except Exception:
        return None


def in_window(when, start_dt, end_dt):
    return when is not None and start_dt <= when < end_dt


def clean_html(s):
    s = s or ""
    s = re.sub(r"(?is)<blockquote\b.*?</blockquote>", " ", s)
    s = re.sub(r"(?is)<script\b.*?</script>", " ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = htmlmod.unescape(s).replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip()


def detect_brand(text, default=None):
    blob = text or ""
    hits = [name for name, pat in BRAND_PATTERNS if pat.search(blob)]
    if len(hits) == 1:
        return hits[0]
    if default:
        return default
    return hits[0] if hits else "other"


def fetch_bytes(url, headers=None, timeout=40):
    h = {"User-Agent": UA, "Accept": "*/*"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(), resp.getcode(), dict(resp.headers)


def chrome_dump(url, timeout=90):
    chrome = os.environ.get("CHROME_BIN") or "google-chrome"
    profile = os.environ.get("CHROME_PROFILE") or "/tmp/chrome-four-brand"
    os.makedirs(profile, exist_ok=True)
    cmd = [
        chrome, "--headless=new", "--disable-gpu", "--no-sandbox",
        "--disable-dev-shm-usage", f"--user-data-dir={profile}",
        "--virtual-time-budget=8000", "--dump-dom", url,
    ]
    proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
    html = proc.stdout.decode("utf-8", "replace")
    if proc.returncode != 0 and not html:
        raise RuntimeError(f"chrome dump failed for {url}: {proc.stderr[-300:]}")
    return html


def _blocked(text):
    head = (text or "")[:800]
    return "403 Forbidden" in head or "Access Denied" in head or "Request forbidden" in head


def fetch_html(url):
    blocked = False
    try:
        body, code, _ = fetch_bytes(url, headers={"Accept": "text/html"})
        text = body.decode("utf-8", "replace")
        if code == 200 and not _blocked(text):
            return text
        blocked = code in (401, 403) or _blocked(text)
    except urllib.error.HTTPError as exc:
        blocked = exc.code in (401, 403)
    except Exception:
        pass
    try:
        html = chrome_dump(url, timeout=35 if blocked else 90)
    except Exception as exc:
        raise RuntimeError(f"blocked fetching {url}: {exc}") from exc
    if _blocked(html) or not html.strip():
        raise RuntimeError(f"blocked fetching {url}")
    return html


def fetch_json(url):
    body, _, _ = fetch_bytes(url, headers={"Accept": "application/json"})
    return json.loads(body.decode("utf-8"))


def item(**kwargs):
    kwargs.setdefault("counted", True)
    kwargs.setdefault("brand", "other")
    kwargs.setdefault("kind", "post")
    kwargs.setdefault("text", "")
    kwargs.setdefault("author", "")
    kwargs.setdefault("url", "")
    kwargs.setdefault("site", "")
    kwargs.setdefault("source", "")
    kwargs.setdefault("title", "")
    return kwargs


# ---------------- Zendure official forum ----------------
def collect_zendure(start_dt, end_dt):
    items = []
    page = 1
    size = 50
    scanned = 0
    while page <= 80:
        data = fetch_json(
            f"https://community.zendure.com/api/discussions?page={page}&size={size}"
        ).get("data") or {}
        rows = data.get("items") or []
        if not rows:
            break
        stop = True
        for disc in rows:
            scanned += 1
            created = parse_when(disc.get("createdAt"))
            last = parse_when(disc.get("lastPostedAt") or disc.get("updatedAt") or disc.get("createdAt"))
            if disc.get("isSticky"):
                # Keep scanning after sticky rows.
                pass
            elif last and last >= start_dt:
                stop = False
            title = disc.get("title") or ""
            author = ((disc.get("author") or {}).get("nickname")
                      or (disc.get("author") or {}).get("username") or "")
            url = f"https://community.zendure.com/d/{disc.get('id')}"
            detail = None
            if created and in_window(created, start_dt, end_dt):
                text = clean_html(disc.get("content") or disc.get("contentPreview") or "")
                if not text:
                    detail = fetch_json(f"https://community.zendure.com/api/discussions/{disc['id']}").get("data") or {}
                    text = clean_html(detail.get("content") or detail.get("contentPreview") or title)
                items.append(item(
                    id=f"zf-d-{disc['id']}", brand="zendure", source="zendure-forum",
                    site="zendure-forum", kind="post", counted=True,
                    created_at=created.isoformat(), author=author, title=title,
                    text=text or title, url=url,
                ))
            if last and last >= start_dt and created and created < start_dt:
                items.extend(_zendure_old_thread_replies(disc, start_dt, end_dt, title, url))
            elif last and last >= start_dt and created and in_window(created, start_dt, end_dt):
                # Replies under new posts are used for context, not counted.
                for reply in _zendure_posts(disc["id"]):
                    when = parse_when(reply.get("createdAt"))
                    if not in_window(when, start_dt, end_dt):
                        continue
                    items.append(item(
                        id=f"zf-p-{reply.get('id')}", brand="zendure", source="zendure-forum",
                        site="zendure-forum", kind="reply-on-new", counted=False,
                        created_at=when.isoformat(),
                        author=((reply.get("author") or {}).get("nickname") or ""),
                        title=title, text=clean_html(reply.get("content") or ""),
                        url=url,
                    ))
        if stop and not any(r.get("isSticky") for r in rows):
            break
        if stop and page > 2:
            break
        page += 1
        time.sleep(0.15)
    return items, {"scanned_discussions": scanned, "pages": page}


def _zendure_posts(discussion_id):
    out = []
    page = 1
    while page <= 30:
        data = fetch_json(
            f"https://community.zendure.com/api/posts?discussionId={discussion_id}&page={page}&size=50"
        ).get("data") or {}
        rows = data.get("items") or []
        if not rows:
            break
        out.extend(rows)
        if page >= int(data.get("totalPages") or 1):
            break
        page += 1
        time.sleep(0.1)
    return out


def _zendure_old_thread_replies(disc, start_dt, end_dt, title, url):
    items = []
    for reply in _zendure_posts(disc["id"]):
        when = parse_when(reply.get("createdAt"))
        if not in_window(when, start_dt, end_dt):
            continue
        items.append(item(
            id=f"zf-p-{reply.get('id')}", brand="zendure", source="zendure-forum",
            site="zendure-forum", kind="reply-on-old", counted=True,
            created_at=when.isoformat(),
            author=((reply.get("author") or {}).get("nickname") or ""),
            title=title, text=clean_html(reply.get("content") or ""),
            url=url,
        ))
    return items


# ---------------- Tweakers ----------------
def collect_tweakers(start_dt, end_dt):
    items = []
    notes = {}
    for thread in TWEAKERS_THREADS:
        got, rss_oldest = _tweakers_rss(thread, start_dt, end_dt)
        # RSS keeps about 100 latest replies. If that feed does not reach the
        # start of the window, page backward through the HTML thread.
        if (not got) or (rss_oldest and rss_oldest > start_dt):
            try:
                html_items = _tweakers_html(thread, start_dt, end_dt)
                if html_items:
                    got = html_items
            except Exception:
                if not got:
                    raise
        items.extend(got)
        notes[thread["id"]] = len([x for x in got if x.get("counted")])
    return items, notes


def _tweakers_rss(thread, start_dt, end_dt):
    url = f"https://gathering.tweakers.net/rss/list_messages/{thread['topic']}"
    body, _, _ = fetch_bytes(url, headers={"Accept": "application/rss+xml, text/xml"})
    root = ET.fromstring(body)
    out = []
    oldest = None
    for node in root.findall("./channel/item"):
        when = parse_when(node.findtext("pubDate"))
        if when and (oldest is None or when < oldest):
            oldest = when
        if not in_window(when, start_dt, end_dt):
            continue
        link = node.findtext("link") or thread["url"]
        text = clean_html(node.findtext("{http://purl.org/rss/1.0/modules/content/}encoded")
                          or node.findtext("description") or "")
        author = (node.findtext("{http://purl.org/dc/elements/1.1/creator}")
                  or node.findtext("title") or "")
        out.append(item(
            id=f"{thread['id']}-{link}", brand=thread["brand"], source="tweakers",
            site=thread["id"], kind="reply", counted=True,
            created_at=when.isoformat(), author=author, title=thread["name"],
            text=text, url=link,
        ))
    return out, oldest


def _tweakers_html(thread, start_dt, end_dt):
    out = []
    last_html = fetch_html(f"https://gathering.tweakers.net/forum/list_messages/{thread['topic']}/last")
    pages = [int(x) for x in re.findall(rf"list_messages/{thread['topic']}/(\d+)", last_html)]
    last_page = max(pages) if pages else 0
    page = last_page
    seen = set()
    while page >= 0 and page >= last_page - 12:
        html = last_html if page == last_page else fetch_html(
            f"https://gathering.tweakers.net/forum/list_messages/{thread['topic']}/{page}"
        )
        page_items = parse_tweakers_html(html, thread, start_dt, end_dt)
        older = False
        for row in page_items:
            if row["id"] in seen:
                continue
            seen.add(row["id"])
            out.append(row)
        stamps = re.findall(r'data-timestamp="(\d+)"', html)
        if stamps and min(int(x) for x in stamps) < start_dt.timestamp():
            older = True
        if older:
            break
        page -= 1
        time.sleep(0.2)
    return out


def parse_tweakers_html(html, thread, start_dt, end_dt):
    out = []
    blocks = re.split(r'<div class="message" data-message-id="', html)[1:]
    for block in blocks:
        mid = block.split('"', 1)[0]
        ts = re.search(r'data-timestamp="(\d+)"', block)
        when = parse_when(int(ts.group(1))) if ts else None
        if not in_window(when, start_dt, end_dt):
            continue
        author_m = re.search(r'<a href="https://tweakers.net/gallery/\d+" class="user[^"]*">([^<]+)</a>', block)
        text_m = re.search(r'<div class="messagecontent[^"]*">(.*?)</div>', block, re.S)
        out.append(item(
            id=f"{thread['id']}-{mid}", brand=thread["brand"], source="tweakers",
            site=thread["id"], kind="reply", counted=True,
            created_at=when.isoformat(),
            author=(author_m.group(1).strip() if author_m else ""),
            title=thread["name"],
            text=clean_html(text_m.group(1) if text_m else ""),
            url=f"https://gathering.tweakers.net/forum/list_message/{mid}#{mid}",
        ))
    return out


# ---------------- Photovoltaikforum ----------------
def collect_pvforum(start_dt, end_dt):
    items = []
    notes = {}
    errors = []
    for board in PV_BOARDS:
        try:
            board_items = _pv_board(board, start_dt, end_dt)
            items.extend(board_items)
            notes[board["id"]] = len([x for x in board_items if x.get("counted")])
        except Exception as exc:
            errors.append(f"{board['id']}: {exc}")
            notes[board["id"]] = 0
    if errors and not items:
        raise RuntimeError("photovoltaikforum collection failed: " + "; ".join(errors))
    return items, {"counts": notes, "errors": errors}


def _pv_board(board, start_dt, end_dt):
    html = fetch_html(board["url"])
    threads = parse_pv_board(html)
    out = []
    for th in threads[:40]:
        last = parse_when(th.get("last_at"))
        created = parse_when(th.get("created_at"))
        if last and last < start_dt and (not created or created < start_dt):
            continue
        try:
            thread_html = fetch_html(th["url"] if th["url"].endswith("/") else th["url"] + "/")
            # Prefer last page when the thread is long.
            last_link = re.search(r'href="([^"]+pageNo=\d+)"[^>]*>\s*Letzte', thread_html)
            if last_link:
                thread_html = fetch_html(urllib.parse.urljoin(th["url"], last_link.group(1)))
        except Exception:
            continue
        posts = parse_pv_thread(thread_html, th, board, start_dt, end_dt)
        out.extend(posts)
        time.sleep(0.15)
    return out


def parse_pv_board(html):
    threads = []
    for m in re.finditer(
        r'href="(https://www\.photovoltaikforum\.com/thread/[^"]+)"[^>]*>([^<]{4,180})</a>',
        html,
    ):
        url, title = m.group(1), clean_html(m.group(2))
        if "/thread/" not in url or title.lower() in {"antworten", "zugriffe"}:
            continue
        threads.append({"url": url.split("?")[0], "title": title})
    # de-duplicate
    seen, uniq = set(), []
    for th in threads:
        if th["url"] in seen:
            continue
        seen.add(th["url"])
        uniq.append(th)
    return uniq


def parse_pv_thread(html, thread, board, start_dt, end_dt):
    out = []
    articles = re.split(r"<article\b", html)[1:]
    if not articles:
        articles = re.split(r'class="message\b', html)[1:]
    for i, block in enumerate(articles):
        when = None
        tm = re.search(r'datetime="([^"]+)"', block)
        if tm:
            when = parse_when(tm.group(1))
        if when is None:
            dm = re.search(r"(\d{1,2}\.\s+\w+\s+\d{4}).{0,40}?(\d{1,2}:\d{2})", block)
            if dm:
                when = _parse_de_date(dm.group(0))
        if not in_window(when, start_dt, end_dt):
            continue
        author_m = re.search(r'class="username[^"]*"[^>]*>([^<]+)', block)
        text_m = re.search(r'class="messageText[^"]*"[^>]*>(.*?)</div>', block, re.S) or re.search(
            r'class="messageBody[^"]*"[^>]*>(.*?)</div>', block, re.S
        )
        text = clean_html(text_m.group(1) if text_m else "")
        brand = board["brand"] or detect_brand((thread.get("title") or "") + " " + text, default="other")
        post_id_m = re.search(r'id="post(\d+)"', block) or re.search(r"postID=(\d+)", block)
        post_id = post_id_m.group(1) if post_id_m else f"{i}"
        url = thread["url"]
        if post_id_m:
            url = f"{thread['url']}?postID={post_id}#post{post_id}"
        kind = "post" if i == 0 else "reply"
        out.append(item(
            id=f"{board['id']}-{post_id}", brand=brand, source="pvforum",
            site=board["site"], kind=kind, counted=True,
            created_at=when.isoformat(),
            author=(author_m.group(1).strip() if author_m else ""),
            title=thread.get("title") or board["name"],
            text=text, url=url,
        ))
    return out


DE_MONTHS = {
    "januar": 1, "februar": 2, "märz": 3, "marz": 3, "april": 4, "mai": 5, "juni": 6,
    "juli": 7, "august": 8, "september": 9, "oktober": 10, "november": 11, "dezember": 12,
}


def _parse_de_date(text):
    m = re.search(
        r"(\d{1,2})\.\s+([A-Za-zäöüÄÖÜ]+)\s+(\d{4}).*?(\d{1,2}):(\d{2})",
        text,
    )
    if not m:
        return None
    month = DE_MONTHS.get(m.group(2).lower())
    if not month:
        return None
    naive = dt.datetime(int(m.group(3)), month, int(m.group(1)), int(m.group(4)), int(m.group(5)))
    return naive.replace(tzinfo=ZoneInfo("Europe/Berlin")).astimezone(TZ)


# ---------------- Facebook / COMMRES ----------------
def collect_facebook(start, end, start_dt, end_dt):
    sites = []
    items = []
    cookie = os.environ.get("FACEBOOK_COOKIE", "").strip()
    commres_items = _commres_facebook(start, end, start_dt, end_dt)
    items.extend(commres_items)
    for site in FACEBOOK_SITES:
        rec = dict(site)
        rec["count"] = None
        rec["label"] = {"pending": "待审", "not_joined": "未加入"}.get(site["status"], "未读取")
        if site["status"] != "join":
            sites.append(rec)
            continue
        group_items = [x for x in commres_items if site["url"].rstrip("/") in (x.get("url") or "")]
        if cookie:
            try:
                scraped = _facebook_group(site, cookie, start_dt, end_dt)
                group_items = scraped or group_items
                items.extend(scraped)
            except Exception as exc:
                rec["error"] = str(exc)
        if group_items:
            rec["count"] = len(group_items)
            rec["label"] = str(len(group_items))
        sites.append(rec)
    return items, sites


def _facebook_group(site, cookie, start_dt, end_dt):
    html = ""
    try:
        body, _, _ = fetch_bytes(site["url"], headers={"Cookie": cookie, "Accept": "text/html"})
        html = body.decode("utf-8", "replace")
    except Exception:
        html = chrome_dump(site["url"])
    if "login" in html.lower()[:2000] and "facebook.com/login" in html.lower():
        raise RuntimeError("facebook login wall")
    # Best-effort: count story links; Facebook markup changes often.
    posts = re.findall(r'href="(https://www\.facebook\.com/groups/[^"]+/posts/[^"]+)"', html)
    out = []
    seen = set()
    for href in posts:
        if href in seen:
            continue
        seen.add(href)
        out.append(item(
            id=f"{site['id']}-{len(out)+1}", brand=site["brand"], source="facebook",
            site=site["id"], kind="post", counted=True,
            created_at=start_dt.isoformat(), author="", title=site["name"],
            text="", url=href.split("?")[0],
        ))
    return out


def _commres_facebook(start, end, start_dt, end_dt):
    token = os.environ.get("COMMRES_ADMIN_TOKEN", "").strip()
    if not token:
        return []
    try:
        import sys
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import build_report
        rows = build_report.read_rows_xlsx(build_report.fetch_export(start, end))
    except Exception:
        return []
    out = []
    for i, row in enumerate(rows):
        url = str(row.get("链接") or row.get("主贴链接") or "")
        source = str(row.get("数据源") or "").lower()
        if "facebook" not in source and "facebook.com" not in url:
            continue
        day = str(row.get("发布时间") or "")[:10]
        if day and not (start <= day <= end):
            continue
        kind = str(row.get("内容类型") or "")
        # Current homepage counts Facebook new posts only.
        counted = kind in ("", "post", "帖子")
        out.append(item(
            id=f"commres-fb-{row.get('记录编号') or i}",
            brand="zendure", source="facebook", site="commres-facebook",
            kind="post" if counted else "comment", counted=counted,
            created_at=str(row.get("发布时间") or start),
            author=str(row.get("作者") or ""),
            title="", text=build_report.clean_text(row.get("原文") or ""),
            url=url,
        ))
    return out


def collect(start=None, end=None):
    if not (start and end):
        start, end = auto_window()
    start_dt, end_dt = window_bounds(start, end)
    coverage = {"errors": []}
    items = []

    z_items, z_meta = collect_zendure(start_dt, end_dt)
    items.extend(z_items)
    coverage["zendure"] = z_meta

    tw_items, tw_meta = collect_tweakers(start_dt, end_dt)
    items.extend(tw_items)
    coverage["tweakers"] = tw_meta

    try:
        pv_items, pv_meta = collect_pvforum(start_dt, end_dt)
        items.extend(pv_items)
        coverage["pvforum"] = pv_meta
        if pv_meta.get("errors"):
            coverage["errors"].extend(pv_meta["errors"])
    except Exception as exc:
        coverage["errors"].append(str(exc))
        coverage["pvforum"] = {"counts": {}, "errors": [str(exc)]}

    fb_items, fb_sites = collect_facebook(start, end, start_dt, end_dt)
    # Avoid double-counting COMMRES facebook already added.
    seen = {x["id"] for x in items}
    for row in fb_items:
        if row["id"] not in seen:
            items.append(row)
            seen.add(row["id"])
    coverage["facebook_sites"] = fb_sites

    counted = [x for x in items if x.get("counted")]
    if not any(x.get("source") == "zendure-forum" and x.get("counted") for x in counted):
        raise RuntimeError("Zendure official forum returned no counted items")
    if not any(x.get("source") == "tweakers" and x.get("counted") for x in counted):
        raise RuntimeError("Tweakers returned no counted items")
    if not any(x.get("source") == "pvforum" and x.get("counted") for x in counted):
        raise RuntimeError("Photovoltaikforum returned no counted items")

    return {
        "range_start": start,
        "range_end": end,
        "week_id": f"{start}_{end}",
        "collected_at": dt.datetime.now(TZ).isoformat(timespec="seconds"),
        "items": items,
        "coverage": coverage,
    }


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument("--out")
    a = ap.parse_args()
    data = collect(a.start, a.end)
    out = a.out or os.path.join(ROOT, "data", "four-brand", f"{data['week_id']}.raw.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(data, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"wrote {out}: {len(data['items'])} items")


if __name__ == "__main__":
    main()
