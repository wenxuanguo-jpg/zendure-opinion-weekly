#!/usr/bin/env python3
"""Build a weekly opinion-report JSON from the Community Responder admin export.

Usage:
  python scripts/build_report.py --start 2026-12-02 --end 2026-12-09            # fetch via API (needs COMMRES_ADMIN_TOKEN)
  python scripts/build_report.py --start 2026-12-02 --end 2026-12-09 --xlsx week.xlsx
  python scripts/build_report.py --auto                                         # latest Fri..Thu window ending on or before today, Asia/Shanghai
"""
import argparse, collections, datetime as dt, html, io, json, os, re, sys, time
from zoneinfo import ZoneInfo

BASE = os.environ.get("COMMRES_BASE", "https://agents.zendure.tech/commres/api/v1")
TZ = ZoneInfo("Asia/Shanghai")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NEG = {"negative", "very_negative"}
SEV_RANK = {"S0": 0, "S1": 1, "S2": 2, "S3": 3, "S4": 4, "S5": 5}

LG_LABEL = {"法语": "法语（法国为主）", "德语": "德语（德/奥/瑞）", "荷兰语": "荷兰语（荷兰/比利时）", "英语": "英语"}
LG_ORDER = ["法语", "德语", "荷兰语", "英语"]

# Topic watchlist: keyword regex over the original text -> label
TOPICS = [
    ("固件版本", r"\b(?:firmware|固件|version|update|mise à jour|aktualisierung)?\s*v?\d\.\d{1,2}\.\d{1,2}\b"),
    ("漏电保护 / Type B", r"aardlek|type[\s-]?b\b|漏电|fehlerstrom|rcd|fi[\s-]?schalter"),
    ("EDF Tempo 电价", r"\btempo\b"),
    ("待机 / 不放电", r"\bveille\b|standby|stand[\s-]?by|待机|不放电"),
    ("离线 / 连接", r"hors ligne|offline|déconnect|verbindung|verbinding|离线"),
]

def clean_text(s):
    s = s or ""
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(html.unescape(s)).replace("\xa0", " ")
    s = re.sub(r"&[a-zA-Z]{1,6};?", " ", s)
    s = re.sub(r"^\s*\[[^\]]{1,60}\]\s*", "", s)  # leading [author] tag
    return re.sub(r"\s+", " ", s).strip()

# ---------------- data loading ----------------
def fetch_export(start, end):
    import requests
    token = os.environ.get("COMMRES_ADMIN_TOKEN", "").strip()
    if not token:
        sys.exit("COMMRES_ADMIN_TOKEN is not set")
    h = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    body = {"filter": {"published_from": start, "published_to": end}, "async": False}
    r = requests.post(f"{BASE}/admin/items/export", headers=h, json=body, timeout=120)
    r.raise_for_status()
    job = r.json()
    job_id = job.get("job_id") or job.get("id") or (job.get("data") or {}).get("job_id")
    if not job_id:
        sys.exit(f"export did not return a job id: {str(job)[:300]}")
    for _ in range(30):
        d = requests.get(f"{BASE}/admin/exports/{job_id}/download.xlsx", headers=h, timeout=300)
        if d.status_code == 200 and d.content[:2] == b"PK":
            return d.content
        time.sleep(10)
    sys.exit("export download did not become ready")

def read_rows_xlsx(content_or_path):
    import pandas as pd
    src = io.BytesIO(content_or_path) if isinstance(content_or_path, bytes) else content_or_path
    sheets = pd.read_excel(src, sheet_name=None, dtype=str)
    df = sheets.get("内容池")
    if df is None:
        df = next(iter(sheets.values()))
    df = df.fillna("")
    return df.to_dict(orient="records")

# ---------------- enrichment ----------------
def detect_lang_group(text):
    t = clean_text(text)
    letters = re.sub(r"[^A-Za-zÀ-ÿ]", "", t)
    if len(letters) < 12:
        return "过短无法判断"
    try:
        from langdetect import detect, DetectorFactory
        DetectorFactory.seed = 0
        lg = detect(t)
    except Exception:
        return "过短无法判断"
    if lg == "fr":
        return "法语"
    if lg == "de":
        return "德语"
    if lg in ("nl", "af"):
        return "荷兰语"
    if lg == "en":
        return "英语"
    return "其他"

def parse_products(v):
    if isinstance(v, list):
        return [str(p).strip() for p in v if str(p).strip()]
    s = str(v or "").strip()
    if not s:
        return []
    try:
        j = json.loads(s)
        if isinstance(j, list):
            return [str(p).strip() for p in j if str(p).strip()]
    except Exception:
        pass
    return [p.strip() for p in re.split(r"[,，;；]", s) if p.strip()]

def secondary_parts(s):
    """Split multi-label secondary categories, keeping bracketed code lists intact."""
    s = str(s or "").strip()
    if not s:
        return []
    parts, depth, cur = [], 0, ""
    for ch in s:
        if ch in "（(":
            depth += 1
        elif ch in "）)":
            depth = max(0, depth - 1)
        if ch in ",，" and depth == 0:
            parts.append(cur); cur = ""
        else:
            cur += ch
    parts.append(cur)
    out = []
    for p in parts:
        p = p.strip()
        p = re.sub(r"^重点产品(相关|误关联)\s*/\s*", "", p)
        if p:
            out.append(p)
    return out

def day_of(v):
    s = str(v)
    return s[:10]

def pct(a, b):
    return round(a / b * 100) if b else 0

def sentiment_block(rows):
    an = [x for x in rows if x.get("情绪")]
    neg = sum(1 for x in an if x["情绪"] in NEG)
    pos = sum(1 for x in an if x["情绪"] == "positive")
    return {"analyzed": len(an), "negative": neg, "positive": pos,
            "negative_pct": pct(neg, len(an)), "positive_pct": pct(pos, len(an))}

# Positive or off-topic labels are not product problems. Keep them out of issue rankings.
NON_ISSUE_CATS = {
    "无关闲聊", "礼品卡", "好评晒单", "品牌认可", "品牌赞美", "正向评价",
    "感谢/鼓励", "社区互动", "官方活动", "抽奖/福利",
}
NON_ISSUE_PRIMARY = {"正向产品或品牌评价", "产品无关或社区治理"}

def top_secondary(rows, n=3, exclude=()):
    """Most common real issue labels. Skips praise, chit-chat, and non-issue primaries."""
    skip = set(NON_ISSUE_CATS) | set(exclude or ())
    c = collections.Counter()
    for x in rows:
        if str(x.get("一级分类") or "").strip() in NON_ISSUE_PRIMARY:
            continue
        for p in set(secondary_parts(x.get("二级分类"))):
            if p and p not in skip:
                c[p] += 1
    return [{"name": k, "count": v} for k, v in c.most_common(n)]

def likes(x):
    try:
        return int(float(x.get("点赞数") or 0))
    except Exception:
        return 0

def sev(x):
    return str(x.get("严重度") or "").strip()

# ---------------- report ----------------
def build(rows, start, end):
    for x in rows:
        x["_clean"] = clean_text(x.get("原文"))
        x["_lg"] = detect_lang_group(x.get("原文"))
        x["_prods"] = parse_products(x.get("涉及产品"))

    total = len(rows)
    sb = sentiment_block(rows)
    sev_counts = collections.Counter(sev(x) or "未分级" for x in rows)
    posts = sum(1 for x in rows if x.get("内容类型") == "post")
    sources = collections.Counter(str(x.get("数据源") or "") for x in rows)
    unanalyzed = sum(1 for x in rows if not x.get("情绪"))

    # daily
    daily = collections.defaultdict(list)
    for x in rows:
        daily[day_of(x.get("发布时间"))].append(x)
    daily_list = []
    for d in sorted(daily):
        s = sentiment_block(daily[d])
        daily_list.append({"date": d, "count": len(daily[d]), "negative": s["negative"], "positive": s["positive"]})

    # country (language proxy)
    countries = []
    for lg in LG_ORDER + ["过短无法判断", "其他"]:
        grp = [x for x in rows if x["_lg"] == lg]
        if not grp:
            continue
        s = sentiment_block(grp)
        countries.append({
            "group": lg, "label": LG_LABEL.get(lg, lg), "count": len(grp), "share_pct": pct(len(grp), total),
            "negative_pct": s["negative_pct"], "positive_pct": s["positive_pct"],
            "s0_s1": sum(1 for x in grp if sev(x) in ("S0", "S1")),
            "posts": sum(1 for x in grp if x.get("内容类型") == "post"),
            "top_issues": top_secondary(grp, 3),
        })

    # products
    pc = collections.Counter()
    for x in rows:
        for p in set(x["_prods"]):
            pc[p] += 1
    products = []
    for p, n in pc.most_common(12):
        grp = [x for x in rows if p in x["_prods"]]
        s = sentiment_block(grp)
        products.append({"name": p, "count": n, "negative_pct": s["negative_pct"], "positive_pct": s["positive_pct"],
                         "top_issues": top_secondary(grp, 3)})

    # categories
    prim = collections.Counter(str(x.get("一级分类") or "").strip() or "未分类" for x in rows)
    primary = [{"name": k, "count": v} for k, v in prim.most_common()]
    secondary = top_secondary(rows, 10)

    # topics
    topics = []
    for label, pat in TOPICS:
        hits = [x for x in rows if re.search(pat, x["_clean"], re.I)]
        if label == "固件版本":
            vers = collections.Counter()
            for x in hits:
                for m in re.findall(r"v?(\d\.\d{1,2}\.\d{1,2})\b", x["_clean"], re.I):
                    vers[m] += 1
            detail = [{"name": f"V{k}", "count": v} for k, v in vers.most_common(3)]
        else:
            detail = []
        s = sentiment_block(hits)
        topics.append({"name": label, "count": len(hits), "negative_pct": s["negative_pct"],
                       "by_language": dict(collections.Counter(x["_lg"] for x in hits).most_common()),
                       "versions": detail})

    quotes = pick_quotes(rows)
    highlights = build_highlights(rows, total, posts, sb, sev_counts, secondary, countries, products, topics)

    return {
        "title": "舆论监控周报（官网论坛）",
        "week_id": f"{start}_{end}",
        "range_start": start, "range_end": end,
        "generated_at": dt.datetime.now(TZ).isoformat(timespec="seconds"),
        "generated_by": "auto",
        "overview": {
            "total": total, "posts": posts, "comments": total - posts,
            "sources": dict(sources), "unanalyzed": unanalyzed,
            "severity": dict(sev_counts), **sb,
        },
        "highlights": highlights,
        "daily": daily_list,
        "countries": countries,
        "country_note": "后台渠道字段没有国家标签，这里按原文语种近似划分国家/语区，同一语种内的国家无法再拆开。",
        "products": products,
        "primary_categories": primary,
        "secondary_issues": secondary,
        "topics": topics,
        "quotes": quotes,
    }

QUOTE_EXCLUDE_CATS = {"无关闲聊", "礼品卡"}
QUOTE_LIKE_FLOOR = 20

def quote_excluded(x):
    """Official posts, and 无关闲聊 / 礼品卡, stay out of 代表性评论."""
    if is_official(x):
        return True
    labels = set(secondary_parts(x.get("二级分类")))
    labels.add(str(x.get("一级分类") or "").strip())
    labels.add(str(x.get("二级分类") or "").strip())
    return bool(labels & QUOTE_EXCLUDE_CATS)

def pick_quotes(rows):
    """All non-official S0, then other non-official items with likes >= 20.

    Both groups are ordered by likes, highest first. A curated quotes list
    replaces this result later.
    """
    pool = []
    seen = set()
    for x in rows:
        if quote_excluded(x):
            continue
        text = (x.get("_clean") or "").strip()
        if not text:
            continue
        rid = str(x.get("记录编号") or "")
        if rid and rid in seen:
            continue
        if rid:
            seen.add(rid)
        pool.append(x)
    def by_likes(x):
        return (-likes(x), str(x.get("记录编号") or ""))
    s0 = sorted([x for x in pool if sev(x) == "S0"], key=by_likes)
    high = sorted([x for x in pool if sev(x) != "S0" and likes(x) >= QUOTE_LIKE_FLOOR], key=by_likes)
    return [row_to_quote(x) for x in s0 + high]

def row_to_quote(x):
    text = x.get("_clean") or clean_text(x.get("原文"))
    if len(text) > 420:
        text = text[:420].rstrip() + "…"
    return {
        "id": x.get("记录编号"), "language": x.get("_lg") or "", "severity": sev(x), "sentiment": x.get("情绪") or "",
        "likes": likes(x), "date": day_of(x.get("发布时间")),
        "url": x.get("链接") or x.get("主贴链接") or "",
        "original": text,
        "summary_zh": clean_text(x.get("语义分析"))[:260],
        "products": x.get("_prods") if x.get("_prods") is not None else parse_products(x.get("涉及产品")),
    }

def is_official(x):
    return str(x.get("官号相关信息") or "").strip().lower().startswith("official")

def user_comments(rows, min_len=40):
    """Non-official posts/comments long enough to quote, with a link to the thread."""
    out = []
    for x in rows:
        if is_official(x):
            continue
        text = x.get("_clean") or ""
        url = x.get("链接") or x.get("主贴链接") or ""
        if len(text) < min_len or not url:
            continue
        out.append(x)
    return out

def _quote_rank(x):
    neg_rank = 0 if (x.get("情绪") in NEG or sev(x) in ("S0", "S1", "S2")) else 1
    return (neg_rank, SEV_RANK.get(sev(x), 9), -likes(x), -min(len(x.get("_clean") or ""), 400))

def pick_highlight_quote(rows, predicate, used, min_len=40):
    pool = []
    for x in user_comments(rows, min_len=min_len):
        rid = str(x.get("记录编号") or "")
        if rid and rid in used:
            continue
        try:
            ok = predicate(x)
        except Exception:
            ok = False
        if ok:
            pool.append(x)
    if not pool:
        return None
    best = sorted(pool, key=_quote_rank)[0]
    rid = str(best.get("记录编号") or "")
    if rid:
        used.add(rid)
    return row_to_quote(best)

def pack_highlight(text, quote):
    if quote:
        return {"text": text, "quote": quote}
    return text

def clean_issue_label(name):
    """Drop an unclosed bracket tail so a cut-off export label stays readable."""
    s = str(name or "").strip()
    for opener, closer in (("（", "）"), ("(", ")"), ("【", "】"), ("[", "]")):
        if opener in s:
            head, tail = s.split(opener, 1)
            if closer not in tail:
                s = head
    s = re.sub(r"^[“\"'`]+|[”\"'`]+$", "", s.strip())
    return s.strip(" ,，、;；")

def _heat_melt_phrase(labels):
    """One short phrase when several labels are the same overheating fault."""
    if len(labels) < 2:
        return ""
    heat = ("过热", "烧熔", "熔化")
    conn = ("插头", "连接", "触点", "绝缘", "部位")
    if all(any(k in n for k in heat) for n in labels) and any(any(k in n for k in conn) for n in labels):
        return "连接插头过热烧熔"
    return ""

def _fmt_issues(items, n=3):
    parts = []
    for s in (items or [])[:n]:
        name = clean_issue_label(s.get("name") if isinstance(s, dict) else s)
        if not name:
            continue
        count = s.get("count") if isinstance(s, dict) else None
        parts.append(f"“{name}”{count} 条" if count is not None else f"“{name}”")
    return "、".join(parts)

def _risk_phrase(items):
    cleaned = []
    for s in items or []:
        name = clean_issue_label(s.get("name") if isinstance(s, dict) else s)
        if name:
            cleaned.append((name, s.get("count") or 0 if isinstance(s, dict) else 0))
    if not cleaned:
        return ""
    phrase = _heat_melt_phrase([n for n, _ in cleaned])
    if phrase:
        return f"{phrase}（{sum(c for _, c in cleaned)} 条）"
    return "、".join(f"“{n}”{c} 条" for n, c in cleaned)

_GRADING = re.compile(
    r"处理为\s*S\d|判为\s*S\d|定为\s*S\d|按安全隐患|无需人工|风险极低|不提取产品|"
    r"需客观回应|暂无明显|人工处理|人工介入|人工跟进|升级处理|群体转向|"
    r"未涉及|无抱怨|无负面|无购买|可按\s*S\d|普通互动|需要官方|引导至|引导用户|"
    r"回复应|回复不能|属于典型|故为常规|按常规|故不提取|风险极低"
)

def complaint_blurb(x, limit=80):
    """One finished sentence about what the user wrote, without grader notes."""
    raw = clean_text(x.get("语义分析"))
    text = ""
    if raw:
        for sent in re.findall(r"[^。！？!?]+[。！？!?]?", raw):
            kept = []
            for clause in re.split(r"[，,]", sent):
                clause = clause.strip(" ，,。！？!?")
                if not clause or _GRADING.search(clause):
                    continue
                kept.append(clause)
                if len("".join(kept)) >= 16:
                    break
            if not kept:
                continue
            acc = ""
            for clause in kept:
                trial = (acc + "，" + clause).strip("，") if acc else clause
                if len(trial) > limit and acc:
                    break
                if len(trial) > limit:
                    break
                acc = trial
            text = acc
            if text:
                break
    if not text:
        return ""
    lg = x.get("_lg") or ""
    named = re.match(r"^用户用(法语|德语|荷兰语|英语)(?:兴奋地|详细地)?", text)
    if named:
        text = named.group(1) + "用户" + text[named.end():]
    elif lg in LG_ORDER and text.startswith("用户") and not text.startswith(lg):
        text = lg + text
    text = text.strip(" ，,")
    if text and text[-1] not in "。！？":
        text += "。"
    if _GRADING.search(text):
        return ""
    return text

def _top_products(rows, n=3):
    c = collections.Counter()
    for x in rows:
        for p in set(x.get("_prods") or []):
            if p:
                c[p] += 1
    return c.most_common(n)

def _top_langs(rows, n=3):
    c = collections.Counter(x.get("_lg") for x in rows if x.get("_lg") in LG_ORDER)
    return c.most_common(n)

def _voc_bucket(x):
    sec = set(secondary_parts(x.get("二级分类")))
    pri = str(x.get("一级分类") or "").strip()
    if pri == "竞品相关" or "竞品相关" in sec:
        return "竞品/替代"
    if pri in NON_ISSUE_PRIMARY or sec & {"好评晒单", "品牌认可", "品牌赞美", "正向评价"}:
        return "好评与认可"
    if pri == "售前咨询" or any(("咨询" in s or "需求" in s or "功能建议" in s) for s in sec):
        return "购买与功能需求"
    if x.get("情绪") in NEG or sev(x) in ("S0", "S1", "S2"):
        return "产品与体验不满"
    return "其他讨论"

def _topic_blurb(t):
    extra = ""
    if t.get("versions"):
        extra = "版本上 " + "、".join(f"{v['name']} {v['count']} 条" for v in t["versions"][:3]) + "。"
    langs = "、".join(f"{k} {v}" for k, v in list((t.get("by_language") or {}).items())[:3])
    lang_bit = f"语种以{langs}为主。" if langs else ""
    return f"“{t['name']}”{t['count']} 条，负向 {t.get('negative_pct', 0)}%。{extra}{lang_bit}"

def _topic_preds(t):
    pat = dict(TOPICS).get(t.get("name") or "")
    preds = []
    if pat:
        preds.append(lambda x, pat=pat: (x.get("情绪") in NEG or sev(x) in ("S0", "S1", "S2")) and bool(re.search(pat, x.get("_clean") or "", re.I)))
        preds.append(lambda x, pat=pat: bool(re.search(pat, x.get("_clean") or "", re.I)))
    return preds

def _judgment(sb, sev_counts):
    neg, pos = sb.get("negative_pct") or 0, sb.get("positive_pct") or 0
    if neg >= pos + 5:
        tone = "整体偏负面"
    elif pos >= neg + 5:
        tone = "整体偏正面"
    else:
        tone = "整体情绪相对均衡"
    return (
        f"{tone}。已完成分析的 {sb.get('analyzed') or 0} 条里，负向情绪占 {neg}%，正向占 {pos}%。"
        f"最高风险的 S0 有 {sev_counts.get('S0', 0)} 条，S1 有 {sev_counts.get('S1', 0)} 条。"
    )

def _story_topic(rows, topics):
    """Biggest concrete topic, preferably a firmware version users actually named."""
    fw = next((t for t in topics or [] if t.get("name") == "固件版本" and t.get("count", 0) >= 10 and t.get("versions")), None)
    if fw:
        ver = fw["versions"][0]
        num = str(ver.get("name") or "").lstrip("Vv")
        hits = [x for x in rows if not is_official(x) and num and re.search(rf"(?<![\d.]){re.escape(num)}(?![\d.])", x.get("_clean") or "")]
        pool = [x for x in hits if x.get("情绪") in NEG or sev(x) in ("S0", "S1", "S2")] or hits
        langs = _top_langs(hits or pool, 1)
        lang = langs[0][0] if langs else ""
        lead = max(pool, key=lambda x: (likes(x), len(x.get("_clean") or "")), default=None) if pool else None
        blurb = complaint_blurb(lead) if lead else ""
        text = f"固件 {ver['name']} 是本周最大的话题。固件相关讨论共 {fw['count']} 条，其中提到 {ver['name']} 的有 {ver['count']} 条，负向占 {fw.get('negative_pct', 0)}%"
        text += f"，{lang}用户最多。" if lang else "。"
        issues = top_secondary(pool, 2)
        if issues and not blurb:
            text += "用户主要反映" + "、".join(clean_issue_label(i["name"]) for i in issues) + "。"
        elif blurb:
            text += blurb if blurb.endswith("。") else blurb + "。"
        return text, _topic_preds({"name": "固件版本"})
    pool = [t for t in topics or [] if t.get("count", 0) >= 10 and t.get("negative_pct", 0) > 0]
    pool.sort(key=lambda t: (-t.get("count", 0), -t.get("negative_pct", 0)))
    if not pool:
        return None
    t = pool[0]
    langs = list((t.get("by_language") or {}).items())
    lang = langs[0][0] if langs else ""
    text = f"{t['name']}是本周讨论最多的问题。共 {t['count']} 条，负向占 {t.get('negative_pct', 0)}%"
    text += f"，{lang}用户最多。" if lang else "。"
    return text, _topic_preds(t)

def _story_issues(rows, secondary, products):
    real = [s for s in (secondary or []) if s.get("name") not in NON_ISSUE_CATS][:3]
    if not real:
        return None
    names = [clean_issue_label(s["name"]) for s in real]
    blob = "".join(names)
    if any(k in blob for k in ("充放电", "待机", "不放电", "模式")):
        opening = "充放电策略和待机问题仍是技术类投诉的主体。"
    else:
        opening = f"{names[0]}仍是技术类投诉的主体。"
    counts = "，".join(f"“{clean_issue_label(s['name'])}”{s['count']} 条" for s in real)
    name_set = {s["name"] for s in real}
    hit = [x for x in rows if set(secondary_parts(x.get("二级分类"))) & name_set and str(x.get("一级分类") or "").strip() not in NON_ISSUE_PRIMARY and not is_official(x)]
    neg = [x for x in hit if x.get("情绪") in NEG or sev(x) in ("S0", "S1", "S2")] or hit
    langs = _top_langs(hit, 1)
    voice = [x for x in neg if sev(x) != "S0"] or neg
    lead = max(voice, key=lambda x: (sev(x) == "S1", likes(x)), default=None) if voice else None
    blurb = complaint_blurb(lead) if lead else ""
    text = opening + counts + "。"
    if langs:
        text += f"{langs[0][0]}用户更多。"
    if blurb:
        text += blurb if blurb.endswith("。") else blurb + "。"
    eligible = [p for p in products or [] if p.get("count", 0) >= 30 and p.get("top_issues")]
    if eligible:
        worst = max(eligible, key=lambda p: (p.get("negative_pct") or 0, p.get("count") or 0))
        issue = clean_issue_label((worst.get("top_issues") or [{}])[0].get("name"))
        if issue and issue not in NON_ISSUE_CATS:
            text += f"产品里 {worst['name']} 负向占比最高，为 {worst.get('negative_pct', 0)}%，主要也是{issue}。"
    return text, [
        lambda x, names=name_set: sev(x) in ("S1", "S2") and x.get("情绪") in NEG and bool(set(secondary_parts(x.get("二级分类"))) & names),
        lambda x, names=name_set: x.get("情绪") in NEG and bool(set(secondary_parts(x.get("二级分类"))) & names),
    ]

def _story_risk(rows, topics, used_topic):
    s0_rows = [x for x in rows if sev(x) == "S0" and not is_official(x) and (x.get("_clean") or "").strip()]
    if s0_rows:
        issues = top_secondary(s0_rows, 3)
        cleaned = [clean_issue_label(s["name"]) for s in issues]
        phrase = _heat_melt_phrase(cleaned) or (cleaned[0] if cleaned else "硬件安全隐患")
        n = len(s0_rows)
        same = bool(_heat_melt_phrase(cleaned)) or len(cleaned) <= 1
        if same and n > 1:
            text = f"本周{n}条 S0 都是{phrase}。"
        elif same:
            text = f"本周这条 S0 是{phrase}。"
        else:
            text = f"本周{n}条 S0，主要是{phrase}。"
        bits = []
        seen_lang = set()
        for x in sorted(s0_rows, key=lambda r: (-likes(r), r.get("_lg") or "")):
            lg = x.get("_lg") or ""
            if lg in seen_lang:
                continue
            seen_lang.add(lg)
            blurb = complaint_blurb(x)
            if blurb:
                bits.append(blurb if blurb.endswith("。") else blurb + "。")
            if len(bits) >= 2:
                break
        text += "".join(bits)
        if n <= 3:
            text += "条数不多，但是安全隐患。"
        return text, [lambda x: sev(x) == "S0"], 12
    for name in ("漏电保护 / Type B", "EDF Tempo 电价"):
        if name == used_topic:
            continue
        t = next((x for x in topics or [] if x.get("name") == name and x.get("count", 0) >= 8), None)
        if not t:
            continue
        langs = list((t.get("by_language") or {}).items())
        lang = langs[0][0] if langs else ""
        text = f"{name}相关讨论有 {t['count']} 条，负向占 {t.get('negative_pct', 0)}%"
        text += f"，{lang}用户最多。" if lang else "。"
        return text, _topic_preds(t), 40
    return None

def _story_voc(rows):
    """One or two high-like posts that are a real voice, not a praise roundup."""
    want = {"竞品/替代", "购买与功能需求", "产品与体验不满"}
    pool = [x for x in rows if not quote_excluded(x) and likes(x) >= QUOTE_LIKE_FLOOR and _voc_bucket(x) in want and (x.get("_clean") or "").strip()]
    pool.sort(key=lambda x: (-likes(x), -len(x.get("_clean") or "")))
    chosen = []
    for x in pool:
        if complaint_blurb(x):
            chosen.append(x)
        if len(chosen) >= 2:
            break
    if not chosen:
        return None
    def sentence(x):
        desc = complaint_blurb(x).rstrip("。")
        return f"{likes(x)} 赞，{desc}"
    if len(chosen) == 1:
        text = f"高赞讨论里有一条值得单独看。{sentence(chosen[0])}。"
    else:
        text = f"高赞讨论里有两条值得单独看。一条 {sentence(chosen[0])}。另一条 {sentence(chosen[1])}。"
    ids = {str(x.get("记录编号") or "") for x in chosen}
    first = str(chosen[0].get("记录编号") or "")
    return text, [
        lambda x, rid=first: str(x.get("记录编号") or "") == rid,
        lambda x, ids=ids: str(x.get("记录编号") or "") in ids,
    ]

def build_highlights(rows, total, posts, sb, sev_counts, secondary, countries, products, topics):
    """Judgment first, then a few concrete stories. Not one bullet per dimension."""
    used = set()
    highlights = []

    def add(text, preds, min_len=40):
        quote = None
        if highlights:
            for pred in preds or []:
                quote = pick_highlight_quote(rows, pred, used, min_len=min_len)
                if quote:
                    break
        highlights.append(pack_highlight(text, quote))

    add(_judgment(sb, sev_counts), [])
    topic = _story_topic(rows, topics)
    used_topic = ""
    if topic:
        text, preds = topic
        if text.startswith("固件"):
            used_topic = "固件版本"
        add(text, preds)
    issues = _story_issues(rows, secondary, products)
    if issues:
        add(*issues)
    risk = _story_risk(rows, topics, used_topic)
    if risk:
        text, preds, min_len = risk
        add(text, preds, min_len=min_len)
    voc = _story_voc(rows)
    if voc:
        add(*voc)
    return highlights

def _score_row_for_highlight(text, row, product_names):
    score = 0
    clean = row.get("_clean") or ""
    versions = {v.lower().lstrip("v") for v in re.findall(r"v?\d+\.\d{1,2}\.\d{1,2}", text, re.I)}
    row_versions = {v.lower().lstrip("v") for v in re.findall(r"v?\d+\.\d{1,2}\.\d{1,2}", clean, re.I)}
    if versions and versions & row_versions:
        score += 6
    for label, pat in TOPICS:
        parts = [label] + [p.strip() for p in label.split("/")]
        if any(p and p in text for p in parts) and re.search(pat, clean, re.I):
            score += 5
    for name in product_names:
        if name and name in text and name in (row.get("_prods") or []):
            score += 5
    for lg in LG_ORDER:
        if lg in text and row.get("_lg") == lg:
            score += 3
    issues = re.findall(r"[“\"]([^”\"]{2,40})[”\"]", text)
    parts = set(secondary_parts(row.get("二级分类")))
    for issue in issues:
        if issue in parts or issue in clean:
            score += 4
    return score

def fill_missing_highlight_quotes(highlights, rows, products):
    """Attach a related comment under later points that do not already have one."""
    product_names = [p.get("name") for p in products or [] if isinstance(p, dict) and p.get("name")]
    normalized = []
    for h in highlights or []:
        if isinstance(h, dict):
            quote = h.get("quote") if isinstance(h.get("quote"), dict) else None
            normalized.append({"text": str(h.get("text") or ""), "quote": quote})
        else:
            normalized.append({"text": str(h), "quote": None})
    if normalized:
        normalized[0]["quote"] = None
    used = set()
    for h in normalized[1:]:
        q = h.get("quote")
        if q and q.get("id") not in (None, ""):
            used.add(str(q.get("id")))
    for h in normalized[1:]:
        if h.get("quote"):
            continue
        best, best_score = None, 0
        for x in user_comments(rows):
            rid = str(x.get("记录编号") or "")
            if rid and rid in used:
                continue
            score = _score_row_for_highlight(h["text"], x, product_names)
            if score < 3:
                continue
            if best is None or score > best_score or (score == best_score and _quote_rank(x) < _quote_rank(best)):
                best, best_score = x, score
        if best is not None:
            h["quote"] = row_to_quote(best)
            rid = str(best.get("记录编号") or "")
            if rid:
                used.add(rid)
    return [pack_highlight(h["text"], h.get("quote")) for h in normalized]

def attach_curated_quotes(highlights, specs):
    """Curated comments replace whatever the generator attached. Index is 1-based."""
    normalized = []
    for h in highlights or []:
        if isinstance(h, dict):
            quote = h.get("quote") if isinstance(h.get("quote"), dict) else None
            normalized.append({"text": str(h.get("text") or ""), "quote": quote})
        else:
            normalized.append({"text": str(h), "quote": None})
    for spec in specs or []:
        if not isinstance(spec, dict) or not isinstance(spec.get("quote"), dict):
            continue
        idx = None
        if spec.get("highlight_index") not in (None, ""):
            try:
                n = int(spec["highlight_index"])
            except (TypeError, ValueError):
                n = 0
            if n > 1:
                idx = n - 1
        if idx is None:
            prefix = str(spec.get("highlight_starts_with") or "")
            if prefix:
                for i, h in enumerate(normalized):
                    if i and h["text"].startswith(prefix):
                        idx = i
                        break
        if idx is None or idx <= 0 or idx >= len(normalized):
            continue
        normalized[idx]["quote"] = spec["quote"]
    if normalized:
        normalized[0]["quote"] = None
    return [pack_highlight(h["text"], h.get("quote")) for h in normalized]

def auto_window(today=None):
    today = today or dt.datetime.now(TZ).date()
    # most recent Thursday on or before today; window is that Friday-to-Thursday week
    thu = today - dt.timedelta(days=(today.weekday() - 3) % 7)
    start = thu - dt.timedelta(days=6)
    end = thu
    return start.isoformat(), end.isoformat()

def apply_curated(rep):
    """Overlay hand-written highlights/quotes for a week, if a curated file exists.

    highlight_quotes in that file win over comments the generator attached.
    """
    p = os.path.join(ROOT, "data", "curated", f"{rep['week_id']}.json")
    if not os.path.exists(p):
        return rep
    cur = json.load(open(p, encoding="utf-8"))
    for k in ("quotes", "generated_by"):
        if cur.get(k):
            rep[k] = cur[k]
    if cur.get("highlights") or cur.get("highlight_quotes"):
        base = cur["highlights"] if cur.get("highlights") else rep.get("highlights") or []
        rep["highlights"] = attach_curated_quotes(base, cur.get("highlight_quotes"))
    for c in rep.get("countries", []):
        f = (cur.get("country_focus") or {}).get(c["group"])
        if f:
            c["focus"] = f
    for pr in rep.get("products", []):
        f = (cur.get("product_focus") or {}).get(pr["name"])
        if f:
            pr["focus"] = f
    return rep

def update_index(week_id, start, end):
    p = os.path.join(ROOT, "data", "index.json")
    idx = {"weeks": []}
    if os.path.exists(p):
        idx = json.load(open(p, encoding="utf-8"))
    weeks = [w for w in idx.get("weeks", []) if w["week_id"] != week_id]
    weeks.append({"week_id": week_id, "range_start": start, "range_end": end, "file": f"weeks/{week_id}.json"})
    weeks.sort(key=lambda w: w["range_end"], reverse=True)
    idx["weeks"] = weeks
    idx["latest"] = weeks[0]["week_id"]
    json.dump(idx, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start"); ap.add_argument("--end")
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--xlsx")
    a = ap.parse_args()
    if a.auto or not (a.start and a.end):
        start, end = auto_window()
    else:
        start, end = a.start, a.end
    if a.xlsx:
        rows = read_rows_xlsx(a.xlsx)
    else:
        rows = read_rows_xlsx(fetch_export(start, end))
    # keep only rows inside window (defensive)
    rows = [r for r in rows if start <= day_of(r.get("发布时间")) <= end] or rows
    rep = apply_curated(build(rows, start, end))
    rep["highlights"] = fill_missing_highlight_quotes(rep.get("highlights") or [], rows, rep.get("products") or [])
    out = os.path.join(ROOT, "data", "weeks", f"{rep['week_id']}.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(rep, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    update_index(rep["week_id"], start, end)
    print(f"wrote {out}: {rep['overview']['total']} rows")

if __name__ == "__main__":
    main()
