#!/usr/bin/env python3
"""Build the four-brand community homepage from collected items."""
import argparse
import collections
import datetime as dt
import html
import json
import os
import re
import sys

from homepage_status import TZ, auto_window, dotted, week_id_for

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

BRANDS = [
    ("zendure", "Zendure", "z"),
    ("anker", "Anker SOLIX", "a"),
    ("ecoflow", "EcoFlow", "e"),
    ("marstek", "Marstek", "m"),
]
BRAND_NAME = {k: n for k, n, _ in BRANDS}
BRAND_CLS = {k: c for k, _, c in BRANDS}

TOPICS = {
    "zendure": [
        ("shelly", "Shelly / 电表接入", r"shelly|电表|compteur|zähler|p1\b"),
        ("firmware", "固件更新与待机功耗", r"firmware|固件|standby|待机|update|mise à jour"),
        ("offline", "离线 / 本地模式与 App", r"offline|lokal|local mode|app v?7|本地模式|cloud"),
        ("aftersales", "售后与客服", r"support|garantie|售后|rma|umtausch|retour|ticket"),
        ("cert", "证书与保险", r"iec\s*62619|zertifikat|certificaat|versicherung|cb\b"),
    ],
    "anker": [
        ("charge", "充放电计划与智能模式", r"laden|charge|ai\b|schema|智能|nacht|nachtladen"),
        ("firmware", "固件与安全更新", r"firmware|update|zwangsupdate|eeg"),
        ("wallbox", "Wallbox / Power Dock 兼容", r"wallbox|power dock|ocpp"),
        ("meter", "电表 / CT / P1", r"p1\b|ct\b|smart.?meter|homewizard|shelly"),
        ("ha", "Home Assistant 与本地集成", r"home assistant|mqtt|ha\b"),
    ],
    "ecoflow": [
        ("meter", "电表掉线与通信", r"shelly|tibber|zähler|e-348|smart.?meter|offline"),
        ("connect", "蓝牙 / WiFi / App 连接", r"bluetooth|wifi|wlan|app|verbind"),
        ("ha", "Home Assistant / API", r"home assistant|api|modbus"),
        ("stream", "Stream / PowerOcean 使用问题", r"stream|powerocean|delta"),
    ],
    "marstek": [
        ("firmware", "固件与配对", r"firmware|fw\b|v1[0-9]{2}|update|modbus|ct00"),
        ("network", "联网：蓝牙与 LAN", r"wlan|wifi|lan\b|bluetooth|offline|verbind"),
        ("aftersales", "售后换货", r"umtausch|garantie|abhol|support|defekt"),
        ("ki", "KI / 充放电策略", r"ki[- ]?modus|laden|entladen|strategie"),
    ],
}

NEG = re.compile(
    r"nicht|kein|probleem|problem|fehler|defekt|kaputt|slecht|panne|broken|"
    r"fail|offline|wartung|schade|enttäuscht|enttäuscht|klacht|garantie",
    re.I,
)
POS = re.compile(
    r"zufrieden|super|goed|tevreden|perfekt|dank|merci|läuft|werkt goed|happy|freut",
    re.I,
)


def esc(s):
    return html.escape(str(s or ""), quote=True)


def pct(a, b):
    return round(a / b * 100, 1) if b else 0.0


def load_styles():
    path = os.path.join(ROOT, "index.html")
    raw = open(path, encoding="utf-8").read()
    head = raw.split("<body>", 1)[0]
    # Keep the current homepage CSS; drop the old title so the builder can rewrite it.
    return head


PAGE_JS = """
  <script>
    (function () {
      const pages = ["summary", "zendure", "anker", "ecoflow", "marstek"];
      const links = Array.from(document.querySelectorAll(".brand-tab"));
      const names = {zendure:"Zendure", anker:"Anker SOLIX", ecoflow:"EcoFlow", marstek:"Marstek"};
      function show() {
        let p = location.hash.slice(1);
        if (!pages.includes(p)) p = "summary";
        pages.forEach((k) => { document.getElementById("page-" + k).hidden = (k !== p); });
        links.forEach((a) => {
          const on = a.dataset.page === p;
          if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
        });
        document.title = (p === "summary" ? "汇总" : names[p]) + " · 四品牌社群与论坛一周汇总";
        window.scrollTo(0, 0);
      }
      window.addEventListener("hashchange", show);
      show();
    })();
  </script>
"""


def sentiment_of(text):
    t = text or ""
    n, p = len(NEG.findall(t)), len(POS.findall(t))
    if n > p and n:
        return "negative"
    if p > n and p:
        return "positive"
    return "neutral"


def topic_hits(brand, items):
    specs = TOPICS.get(brand) or []
    counted = [x for x in items if x.get("counted")]
    out = []
    used = set()
    for key, label, pat in specs:
        cre = re.compile(pat, re.I)
        hits = [x for x in counted if cre.search((x.get("title") or "") + " " + (x.get("text") or ""))]
        if not hits:
            continue
        used.update(id(x) for x in hits)
        out.append({"key": key, "label": label, "count": len(hits), "items": hits})
    out.sort(key=lambda r: r["count"], reverse=True)
    return out[:5], len(counted) - len([x for x in counted if id(x) in used])


def stance_text(items):
    counted = [x for x in items if x.get("counted")]
    if not counted:
        return "本周可见内容较少", "neu"
    c = collections.Counter(sentiment_of((x.get("title") or "") + " " + (x.get("text") or "")) for x in counted)
    if c["negative"] >= c["positive"] * 1.3 and c["negative"] >= 3:
        return "整体偏负面", "neg"
    if c["positive"] >= c["negative"] * 1.3 and c["positive"] >= 3:
        return "整体偏正面", "pos"
    return "整体中性，有正负面分化", "mix"


def pick_quote(items):
    pool = [x for x in items if (x.get("text") or "").strip() and x.get("url")]
    if not pool:
        pool = [x for x in items if (x.get("text") or "").strip()]
    if not pool:
        return None
    pool = sorted(pool, key=lambda x: (-len(x.get("text") or ""), x.get("created_at") or ""))
    q = pool[0]
    text = q.get("text") or ""
    if len(text) > 280:
        text = text[:280].rstrip() + "…"
    tone = sentiment_of(text)
    return {
        "author": q.get("author") or "",
        "text": text,
        "url": q.get("url") or "",
        "source": q.get("source") or "",
        "when": (q.get("created_at") or "")[:16].replace("T", " "),
        "tone": tone,
        "site": q.get("site") or "",
    }


def summarize_topic(topic, brand_total):
    hits = topic["items"]
    share = pct(topic["count"], brand_total)
    samples = []
    for x in hits[:3]:
        bit = (x.get("text") or x.get("title") or "").strip()
        if bit:
            samples.append(bit[:90] + ("…" if len(bit) > 90 else ""))
    detail = "；".join(samples) if samples else "窗口内有相关讨论。"
    return {
        "label": topic["label"],
        "count": topic["count"],
        "share": share,
        "detail": detail,
        "quote": pick_quote(hits),
        "links": [x.get("url") for x in hits if x.get("url")][:3],
    }


def brand_report(brand, items, total_counted):
    rows = [x for x in items if x.get("brand") == brand]
    counted = [x for x in rows if x.get("counted")]
    topics, rest = topic_hits(brand, rows)
    stance, tone = stance_text(rows)
    topic_rows = [summarize_topic(t, len(counted) or 1) for t in topics]
    forum_n = sum(1 for x in counted if x.get("source") != "facebook")
    fb_n = sum(1 for x in counted if x.get("source") == "facebook")
    overview = (
        f"{stance}。本周计入 {len(counted)} 条"
        f"（论坛 {forum_n}、Facebook {fb_n}）。"
    )
    if topic_rows:
        overview += "讨论较多的是" + "、".join(t["label"] for t in topic_rows[:3]) + "。"
        overview += topic_rows[0]["detail"]
    else:
        overview += "窗口内没有形成明显的集中话题。"
    issues = []
    for t in topic_rows:
        q = t.get("quote") or {}
        issues.append({
            "brand": brand,
            "problem": f"{t['label']}：{t['detail']}",
            "reply": (q.get("text") or "评论区围绕该问题继续补充使用情况。")[:180],
            "url": q.get("url") or (t["links"][0] if t["links"] else ""),
            "site": q.get("site") or "",
        })
    pos_bits = [x.get("text") for x in counted if sentiment_of(x.get("text") or "") == "positive"][:2]
    neg_bits = [x.get("text") for x in counted if sentiment_of(x.get("text") or "") == "negative"][:2]
    return {
        "brand": brand,
        "name": BRAND_NAME[brand],
        "cls": BRAND_CLS[brand],
        "count": len(counted),
        "forum": forum_n,
        "facebook": fb_n,
        "share": pct(len(counted), total_counted),
        "stance": stance,
        "tone": tone,
        "overview": overview,
        "topics": topic_rows,
        "rest": max(rest, 0),
        "issues": issues,
        "trend_pos": "；".join((b or "")[:80] for b in pos_bits) or "窗口内正面反馈不多。",
        "trend_neg": "；".join((b or "")[:80] for b in neg_bits) or "窗口内负面反馈不多。",
        "focus": [t["label"] + "：" + t["detail"][:80] for t in topic_rows[:4]] or ["继续观察本周主要站点的新帖和回复。"],
    }


def site_counts(collected):
    items = [x for x in collected.get("items") or [] if x.get("counted")]
    by_site = collections.Counter(x.get("site") for x in items)
    fb_sites = {s["id"]: s for s in (collected.get("coverage") or {}).get("facebook_sites") or []}
    circles = []
    from collect_four_brand import FACEBOOK_SITES
    for site in FACEBOOK_SITES:
        rec = fb_sites.get(site["id"]) or site
        status = rec.get("status") or site["status"]
        if status == "pending":
            label, pending = "待审", True
        elif status == "not_joined":
            label, pending = "未加入", True
        elif rec.get("count"):
            label, pending = str(rec["count"]), False
        else:
            label, pending = rec.get("label") or "未读取", True
        circles.append({
            "cls": site["cls"], "url": site["url"], "name": site["name"],
            "sub": site["sub"], "label": label, "pending": pending,
        })
    circles.extend([
        {"cls": "f", "url": "https://www.photovoltaikforum.com/board/156-pv-anlage-ohne-eeg-balkonkraftwerke/",
         "name": "德国光伏论坛", "sub": "阳台储能版块",
         "label": str(by_site.get("pv-balkon") or 0), "pending": False},
        {"cls": "f", "url": "https://www.photovoltaikforum.com/",
         "name": "德国光伏论坛", "sub": "Marstek / EcoFlow 厂商专区",
         "label": str(by_site.get("pv-vendor") or 0), "pending": False},
        {"cls": "z", "url": "https://community.zendure.com/",
         "name": "Zendure 官方论坛", "sub": "community.zendure.com",
         "label": str(by_site.get("zendure-forum") or 0), "pending": False},
        {"cls": "z", "url": "https://gathering.tweakers.net/forum/list_messages/2281796",
         "name": "Zendure 荷兰", "sub": "Tweakers 大帖",
         "label": str(by_site.get("tw-zendure") or 0), "pending": False},
        {"cls": "a", "url": "https://gathering.tweakers.net/forum/list_messages/2315764/last",
         "name": "Anker 荷兰", "sub": "Tweakers 大帖",
         "label": str(by_site.get("tw-anker") or 0), "pending": False},
    ])
    return circles


def build_report(collected):
    items = collected.get("items") or []
    counted = [x for x in items if x.get("counted")]
    total = len(counted)
    brands = [brand_report(k, items, total or 1) for k, _, _ in BRANDS]
    other = sum(1 for x in counted if x.get("brand") not in BRAND_NAME)
    issues = []
    for b in brands:
        issues.extend(b["issues"][:4])
    return {
        "week_id": collected["week_id"],
        "range_start": collected["range_start"],
        "range_end": collected["range_end"],
        "generated_at": dt.datetime.now(TZ).isoformat(timespec="seconds"),
        "total": total,
        "other": other,
        "brands": brands,
        "sites": site_counts(collected),
        "issues": issues[:16],
        "coverage": collected.get("coverage") or {},
    }


def tabs_html():
    links = [
        ("summary", "s", "汇总"),
        ("zendure", "z", "Zendure"),
        ("anker", "a", "Anker SOLIX"),
        ("ecoflow", "e", "EcoFlow"),
        ("marstek", "m", "Marstek"),
    ]
    bits = ['<nav class="brand-tabs" aria-label="页面切换">']
    for key, cls, label in links:
        bits.append(
            f'<a class="brand-tab {cls}" href="#{key}" data-page="{key}"><span class="dot"></span>{esc(label)}</a>'
        )
    bits.append("</nav>")
    return "".join(bits)


def stance_style(tone):
    if tone == "pos":
        return ' style="background:#e3f5ec;color:#2f9e6b"'
    if tone in ("mix", "neu"):
        return ' style="background:#fef0c7;color:#b54708"'
    return ""


def quote_html(q):
    if not q or not q.get("text"):
        return ""
    tone = " negative" if q.get("tone") == "negative" else (" positive" if q.get("tone") == "positive" else "")
    link = f'<a href="{esc(q["url"])}" target="_blank" rel="noopener">查看原帖</a>' if q.get("url") else ""
    meta = " · ".join(x for x in [q.get("site"), q.get("author"), q.get("when")] if x)
    return (
        f'<article class="quote hl-quote{tone}"><div class="meta"><span>{esc(meta)}</span>{link}</div>'
        f'<blockquote>{esc(q["text"])}</blockquote></article>'
    )


def render(report):
    start, end = report["range_start"], report["range_end"]
    start_dot, end_dot = dotted(start), dotted(end)
    week_label = f"{start_dot}–{end_dot}"
    range_label = f"{start_dot} 00:00 – {end_dot} 23:59（北京时间）"
    styles = load_styles()
    styles = re.sub(r"<title>.*?</title>",
                    f"<title>四品牌社群与论坛一周汇总 · {week_label}</title>",
                    styles, count=1, flags=re.S)
    brands = {b["brand"]: b for b in report["brands"]}
    total = report["total"]
    other = report["other"]

    overview_cards = []
    for key, name, cls in BRANDS:
        b = brands[key]
        topics = []
        for t in b["topics"]:
            topics.append(
                f'<li><b>{esc(t["label"])}：</b><span class="ov-topic-n">{t["count"]} 条 · {t["share"]}%</span>'
                f'{esc(t["detail"])}</li>'
            )
        if not topics:
            topics.append("<li>本周没有形成明显的集中话题。</li>")
        overview_cards.append(f"""
        <div class="ov {cls}">
          <div class="ov-head"><h3><span class="dot"></span>{esc(name)}</h3><div class="ov-right"><span class="ov-count"><b>{b["count"]}</b> 条<span class="pct">{b["share"]}%</span></span><span class="stance"{stance_style(b["tone"])}>{esc(b["stance"])}</span></div></div>
          <div class="ov-row"><div class="lbl">倾向</div><p>{esc(b["overview"])}</p></div>
          <div class="ov-row"><div class="lbl">重点讨论的话题</div>
            <ul class="ov-topics">{''.join(topics)}</ul>
          </div>
          <a class="ov-more" href="#{key}">查看 {esc(name)} 详情 →</a>
        </div>""")

    site_bits = []
    for s in report["sites"]:
        pending = " pending" if s.get("pending") else ""
        site_bits.append(
            f'<a class="site {s["cls"]}" href="{esc(s["url"])}" target="_blank" rel="noopener">'
            f'<span class="circle{pending}">{esc(s["label"])}</span>'
            f'<span class="nm2">{esc(s["name"])}<small>{esc(s["sub"])}</small></span></a>'
        )

    issue_rows = []
    for row in report["issues"]:
        cls = BRAND_CLS.get(row["brand"], "z")
        name = BRAND_NAME.get(row["brand"], row["brand"])
        link = (f'<a href="{esc(row["url"])}" target="_blank" rel="noopener">原帖 ↗</a>'
                if row.get("url") else esc(row.get("site") or "来源帖"))
        issue_rows.append(
            f'<tr><td><span class="tag {cls}">{esc(name)}</span></td>'
            f'<td>{esc(row["problem"])}</td><td>{esc(row["reply"])}</td>'
            f'<td class="links">{link}</td></tr>'
        )
    if not issue_rows:
        issue_rows.append('<tr><td colspan="4">本周没有抽出需要单独列出的问题。</td></tr>')

    brand_pages = []
    for key, name, cls in BRANDS:
        b = brands[key]
        vp = []
        for i, t in enumerate(b["topics"], start=2):
            vp.append(
                f'<li><span class="vp-no">{i}</span>{esc(t["label"])}<b>{t["count"]} 条</b>'
                f'<span class="vp-pct">{t["share"]}%</span></li>'
            )
        highlights = [
            f'<li><p class="hl-text">{esc(b["overview"])}</p></li>'
        ]
        for t in b["topics"]:
            links = "".join(
                f'<a href="{esc(u)}" target="_blank" rel="noopener">原帖 ↗</a>' for u in t.get("links") or []
            )
            highlights.append(
                f'<li><div class="hl-text case"><p class="case-title">{esc(t["label"])}'
                f'<span class="case-count">{t["count"]} 条 · {t["share"]}%</span></p>'
                f'<dl class="case-rows"><div class="case-row"><dt>讨论</dt><dd>{esc(t["detail"])}</dd></div></dl></div>'
                f'<div class="hl-links">{links}</div>{quote_html(t.get("quote"))}</li>'
            )
        focuses = "".join(f"<li>{esc(x)}</li>" for x in b["focus"])
        brand_pages.append(f"""
  <div class="page" id="page-{key}" data-page="{key}" hidden>
    <section class="hero brand-hero">
      <div>
        <p class="eyebrow">四品牌社群与论坛一周汇总 · {esc(name)} 分页</p>
        <h1>{esc(name)} · 过去一周</h1>
        <p class="range">{esc(range_label)}</p>
      </div>
      <div class="hero-meta"><a class="back-link" href="#summary">← 返回汇总页</a></div>
    </section>
    {tabs_html()}
    <section class="card" id="panel-{key}" role="tabpanel">
      <div class="panel-head"><h2><span class="num">一</span>{esc(name)} · 过去一周核心要点</h2></div>
      <div class="share {cls}"><p class="share-lead"><b>帖子数量与占比：</b>{esc(name)} 共计入 {b["count"]} 条：论坛 {b["forum"]} 条，Facebook {b["facebook"]} 条。其余未归入上方话题的约 {b["rest"]} 条。</p>
      <ul class="vp-list">{''.join(vp)}</ul></div>
      <ol class="highlights">{''.join(highlights)}</ol>
    </section>
    <section class="card">
      <h2><span class="num">二</span>趋势与正负面反馈</h2>
      <ul class="trend">
        <li class="pos"><b>正面：</b>{esc(b["trend_pos"])}</li>
        <li class="neg"><b>负面：</b>{esc(b["trend_neg"])}</li>
        <li class="mix"><b>其他：</b>计数口径与汇总页相同：论坛回复逐条计入；Zendure 官方论坛计新帖和老帖上的新回复；Facebook 只计新帖。</li>
      </ul>
    </section>
    <section class="card">
      <h2><span class="num">三</span>建议重点关心的问题</h2>
      <ol class="focus">{focuses}</ol>
    </section>
  </div>""")

    fb_unread = [
        s["name"] + s["sub"]
        for s in report["sites"]
        if s.get("pending") and s.get("label") == "未读取"
    ]
    fb_note = ""
    if fb_unread:
        fb_note = "Facebook 群未读取：" + "、".join(fb_unread[:8]) + (" 等" if len(fb_unread) > 8 else "") + "。"

    body = f"""
<body data-week-id="{esc(report["week_id"])}">
  <header class="topbar">
    <div class="brand">社群论坛 <span>一周汇总</span></div>
    <div class="week-picker"><span>统计日期</span><span style="color:var(--ink)">{start_dot} – {end_dot}</span></div>
  </header>
  <main>
  <div class="page" id="page-summary" data-page="summary">
    <section class="hero">
      <div>
        <p class="eyebrow">Zendure · Anker SOLIX · EcoFlow · Marstek · Facebook 官方群 / 用户群 / 论坛 / Zendure 官方论坛</p>
        <h1>四品牌社群与论坛一周汇总 · {week_label}</h1>
        <p class="range">{esc(range_label)}</p>
      </div>
      <div class="hero-meta">数据源：Facebook 群组、德国光伏论坛、Tweakers 荷兰大帖，Zendure 官方论坛 community.zendure.com</div>
    </section>
    {tabs_html()}
    <section class="card" aria-labelledby="h-overview">
      <h2 id="h-overview"><span class="num">一</span>各品牌舆论概览</h2>
      <p class="note">每个品牌看两方面：倾向和重点讨论的话题。详细内容和原文引用见各品牌分页。<br>统计口径：统计窗口为 {esc(range_label)}。论坛逐条计数：Tweakers 和德国光伏论坛的回复逐条计入；Zendure 官方论坛新帖计入、老帖上窗口内的新回复计入，新帖下的回复不单独计数。Facebook 只计窗口内的新帖，评论不单独计数。德国光伏论坛 EcoFlow 的 board 279 和 board 278 不计入。<br>品牌标题旁的占比，分母是本次计入的全部条数（{total} 条，其中其他品牌 {other} 条计入分母，不单独设品牌框）。重点讨论的话题后面的条数和占比，按该品牌自己计入的条数计算。</p>
      <div class="overview">
        {''.join(overview_cards)}
      </div>
    </section>
    <section class="card" aria-labelledby="h-sites">
      <h2 id="h-sites"><span class="num">二</span>关注站点</h2>
      <p class="note">圆圈内为统计窗口内各站点的计入条数。「待审」表示入群申请待审核，「未加入」表示尚未加入、看不到内容，「未读取」表示本次没有读到该群。<br>Facebook 只计新帖，评论不单独计数。德国光伏论坛 EcoFlow 的 board 279 和 board 278 不计入。</p>
      <div class="sites">
        {''.join(site_bits)}
      </div>
    </section>
    <section class="card" aria-labelledby="h-issues">
      <h2 id="h-issues"><span class="num">三</span>存在的问题与评论区回复</h2>
      <p class="note">没有链接的条目只保留来源说明。</p>
      <div class="table-wrap">
        <table>
          <thead><tr><th>品牌 / 国家</th><th>存在的问题</th><th>评论区回复</th><th>链接</th></tr></thead>
          <tbody>
            {''.join(issue_rows)}
          </tbody>
        </table>
      </div>
    </section>
  </div>
  {''.join(brand_pages)}
  </main>
  <footer>
    <span>数据来源：Facebook 群组、德国光伏论坛、Tweakers 荷兰大帖，Zendure 官方论坛 community.zendure.com · 统计窗口 {start_dot} – {end_dot}（北京时间）</span>
    <span>Anker 荷兰群入群申请仍在等待审核；EcoFlow 法国、荷兰、英国群尚未加入，这几个群的内容未纳入。Facebook 只计新帖。{esc(fb_note)}</span>
  </footer>
{PAGE_JS}
</body>
</html>
"""
    return styles + body


def write_outputs(collected, report, html_text):
    week_id = report["week_id"]
    data_dir = os.path.join(ROOT, "data", "four-brand")
    os.makedirs(data_dir, exist_ok=True)
    json.dump(collected, open(os.path.join(data_dir, f"{week_id}.raw.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    json.dump(report, open(os.path.join(data_dir, f"{week_id}.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    index_path = os.path.join(data_dir, "index.json")
    idx = {"weeks": [], "latest": week_id}
    if os.path.exists(index_path):
        idx = json.load(open(index_path, encoding="utf-8"))
    weeks = [w for w in idx.get("weeks", []) if w.get("week_id") != week_id]
    weeks.append({
        "week_id": week_id,
        "range_start": report["range_start"],
        "range_end": report["range_end"],
        "file": f"{week_id}.json",
    })
    weeks.sort(key=lambda w: w["range_end"], reverse=True)
    idx["weeks"] = weeks
    idx["latest"] = weeks[0]["week_id"]
    json.dump(idx, open(index_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    open(os.path.join(ROOT, "index.html"), "w", encoding="utf-8").write(html_text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--from-raw")
    ap.add_argument("--skip-collect", action="store_true")
    a = ap.parse_args()
    if a.from_raw:
        collected = json.load(open(a.from_raw, encoding="utf-8"))
    else:
        from collect_four_brand import collect
        if a.auto or not (a.start and a.end):
            start, end = auto_window()
        else:
            start, end = a.start, a.end
        collected = collect(start, end)
    report = build_report(collected)
    html_text = render(report)
    write_outputs(collected, report, html_text)
    print(f"wrote homepage {report['week_id']}: {report['total']} counted items")


if __name__ == "__main__":
    main()
