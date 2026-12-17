const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtDate = (d) => (d || "").replace(/-/g, ".");
const LANG_FLAG = { "法语": "🇫🇷", "德语": "🇩🇪", "荷兰语": "🇳🇱", "英语": "🇬🇧" };

function sevPill(s) {
  if (!s) return "";
  const cls = s === "S0" ? "s0" : s === "S1" ? "s1" : s === "S2" ? "s2" : "sx";
  return `<span class="pill ${cls}">${esc(s)}</span>`;
}
function pctPill(v, kind) { return `<span class="pill ${kind}">${v}%</span>`; }

function hbars(el, rows, opts = {}) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  el.innerHTML = rows.map((r) => {
    const w = (r.value / max) * 100;
    let inner;
    if (r.negPct != null) {
      // split bar: negative share in red, positive share in green, remainder neutral
      const neg = Math.min(100, r.negPct), pos = Math.min(100 - neg, r.posPct || 0);
      inner = `<div class="stack" style="width:${w}%"><div class="bar-seg" style="width:${neg}%;background:var(--neg)"></div><div class="bar-seg" style="width:${pos}%;background:var(--pos)"></div><div class="bar-seg" style="flex:1;background:#c7d2fe"></div></div>`;
    } else {
      inner = `<div class="bar-seg" style="width:${w}%;background:${opts.color || "#8ea4f5"}"></div>`;
    }
    return `<div class="bar-row"><div class="lbl" title="${esc(r.label)}">${esc(r.label)}</div><div class="bar-track">${inner}</div><div class="val">${esc(r.display ?? r.value)}</div></div>`;
  }).join("");
}

function highlightQuote(q) {
  if (!q || (!q.original && !q.url)) return "";
  const tone = q.sentiment === "positive" ? "positive" : (q.sentiment || "").includes("negative") ? "negative" : "";
  const flag = LANG_FLAG[q.language] || "";
  const lang = q.language ? `<span>${flag} ${esc(q.language)}</span>` : "";
  const link = q.url ? `<a href="${esc(q.url)}" target="_blank" rel="noopener">查看原帖</a>` : "";
  return `<article class="quote hl-quote ${tone}">
    <div class="meta">${lang}${sevPill(q.severity)}${link}</div>
    ${q.original ? `<blockquote>${esc(q.original)}</blockquote>` : ""}
    ${q.summary_zh ? `<div class="zh">${esc(q.summary_zh)}</div>` : ""}
  </article>`;
}

function dimColumn(title, href, rows, callout) {
  const body = rows.length
    ? `<ul class="dim-list">${rows.join("")}</ul>`
    : `<p class="note">暂无</p>`;
  const note = callout ? `<p class="dim-call">${callout}</p>` : "";
  return `<div class="dim"><div class="dim-h"><h3>${esc(title)}</h3><a href="${esc(href)}">详情 ↓</a></div>${body}${note}</div>`;
}

function renderDims(r) {
  const order = ["法语", "德语", "荷兰语", "英语"];
  const langs = order.map((g) => (r.countries || []).find((c) => c.group === g)).filter(Boolean);
  const langRows = langs.map((c) => `<li><span class="nm" title="${esc(c.label || c.group)}">${esc(c.label || c.group)}</span><span class="dim-meta">${c.count} · ${c.share_pct}%</span>${pctPill(c.negative_pct, "neg")}</li>`);
  let langCall = "";
  if (langs.length) {
    const byVol = langs.reduce((a, b) => (b.count > a.count ? b : a));
    const byNeg = langs.reduce((a, b) => (b.negative_pct > a.negative_pct || (b.negative_pct === a.negative_pct && b.count > a.count) ? b : a));
    langCall = `声量最高 ${esc(byVol.group)} ${byVol.count} 条 · 负向最高 ${esc(byNeg.group)} ${byNeg.negative_pct}%`;
  }

  const prods = [...(r.products || [])].sort((a, b) => b.count - a.count);
  const prodRows = prods.slice(0, 5).map((p) => `<li><span class="nm" title="${esc(p.name)}">${esc(p.name)}</span><span class="dim-meta">${p.count}</span>${pctPill(p.negative_pct, "neg")}</li>`);
  let prodCall = "";
  if (prods.length) {
    const eligible = prods.filter((p) => p.count >= 30);
    const pool = eligible.length ? eligible : prods;
    const worst = pool.reduce((a, b) => (b.negative_pct > a.negative_pct || (b.negative_pct === a.negative_pct && b.count > a.count) ? b : a));
    prodCall = `负向最高 ${esc(worst.name)} ${worst.negative_pct}%（${worst.count} 条）`;
  }

  const topics = [...(r.topics || [])].sort((a, b) => (b.count || 0) - (a.count || 0));
  const topicRows = topics.map((t) => {
    const ver = t.name === "固件版本" && (t.versions || [])[0];
    const tag = ver ? `<span class="dim-tag">${esc(ver.name)}</span>` : "";
    return `<li><span class="nm">${esc(t.name)}${tag}</span><span class="dim-meta">${t.count}</span>${pctPill(t.negative_pct, "neg")}</li>`;
  });

  $("dims").innerHTML = [
    dimColumn("语种 / 国家", "#h-country", langRows, langCall),
    dimColumn("产品维度", "#h-product", prodRows, prodCall),
    dimColumn("话题标签", "#h-topics", topicRows, ""),
  ].join("");
}

function renderHighlights(list) {
  return (list || []).map((h, i) => {
    const text = typeof h === "string" ? h : (h && h.text) || "";
    const quote = i > 0 && h && typeof h === "object" ? highlightQuote(h.quote) : "";
    return `<li><p class="hl-text">${esc(text)}</p>${quote}</li>`;
  }).join("");
}

function table(el, headers, rows) {
  el.innerHTML = `<thead><tr>${headers.map((h) => `<th class="${h.n ? "n" : ""}">${esc(h.t)}</th>`).join("")}</tr></thead><tbody>` +
    rows.map((r) => `<tr>${r.map((c, i) => `<td class="${headers[i].n ? "n" : ""}">${c}</td>`).join("")}</tr>`).join("") + `</tbody>`;
}

function issuesText(list) { return (list || []).map((i) => `${esc(i.name)}（${i.count}）`).join("、"); }

function render(r) {
  const o = r.overview;
  document.title = `舆论监控周报 ${fmtDate(r.range_start)}–${fmtDate(r.range_end)}`;
  $("title").textContent = r.title || "舆论监控周报";
  $("range").textContent = `${fmtDate(r.range_start)} – ${fmtDate(r.range_end)}`;
  const src = Object.entries(o.sources || {}).map(([k, v]) => `${k} ${v}`).join("，");
  $("hero-meta").innerHTML = `数据源：${esc(src || "—")}<br>内容生成：${esc(r.generated_by || "自动")}`;

  const sev = o.severity || {};
  $("kpis").innerHTML = [
    { k: "总条数", v: o.total, s: `${o.posts} 个主贴 · ${o.comments} 条评论` },
    { k: "负向情绪占比", v: o.negative_pct + "%", s: `${o.negative} / ${o.analyzed} 条已分析`, c: "neg" },
    { k: "正向情绪占比", v: o.positive_pct + "%", s: `${o.positive} / ${o.analyzed} 条已分析`, c: "pos" },
    { k: "S0 最高风险", v: sev.S0 || 0, s: "条", c: "risk" },
    { k: "S1 高风险", v: sev.S1 || 0, s: "条" },
    { k: "未完成分析", v: o.unanalyzed || 0, s: "条" },
  ].map((x) => `<div class="kpi ${x.c || ""}"><div class="k">${x.k}</div><div class="v">${esc(x.v)}</div><div class="s">${esc(x.s)}</div></div>`).join("");

  renderDims(r);
  $("highlights").innerHTML = renderHighlights(r.highlights);

  // country
  $("country-note").textContent = r.country_note || "";
  const cs = (r.countries || []).filter((c) => ["法语", "德语", "荷兰语", "英语"].includes(c.group));
  const rest = (r.countries || []).filter((c) => !["法语", "德语", "荷兰语", "英语"].includes(c.group));
  if (rest.length) {
    const n = rest.reduce((a, c) => a + c.count, 0);
    $("country-note").textContent = (r.country_note || "") + ` 另有 ${n} 条原文过短或为其他语种，未列入下表。`;
  }
  hbars($("country-chart"), cs.map((c) => ({ label: c.label, value: c.count, negPct: c.negative_pct, posPct: c.positive_pct, display: c.count })));
  table($("country-table"),
    [{ t: "语种（近似国家）" }, { t: "条数", n: 1 }, { t: "占比", n: 1 }, { t: "负向占比", n: 1 }, { t: "正向占比", n: 1 }, { t: "S0+S1", n: 1 }, { t: "本周重点" }],
    cs.map((c) => [`<span class="nm">${esc(c.label)}</span>`, c.count, c.share_pct + "%", pctPill(c.negative_pct, "neg"), pctPill(c.positive_pct, "pos"), c.s0_s1,
      esc(c.focus || (c.top_issues || []).map((i) => i.name).join("、"))]));

  // products
  const ps = r.products || [];
  hbars($("product-chart"), ps.map((p) => ({ label: p.name, value: p.count, negPct: p.negative_pct, posPct: p.positive_pct })));
  table($("product-table"),
    [{ t: "产品" }, { t: "提及条数", n: 1 }, { t: "负向占比", n: 1 }, { t: "正向占比", n: 1 }, { t: "主要问题" }],
    ps.map((p) => [esc(p.name), p.count, pctPill(p.negative_pct, "neg"), pctPill(p.positive_pct, "pos"),
      esc(p.focus || (p.top_issues || []).map((i) => i.name).join("、"))]));

  $("topics").innerHTML = (r.topics || []).map((t) => {
    const langs = Object.entries(t.by_language || {}).slice(0, 3).map(([k, v]) => `${esc(k)} ${v}`).join(" · ");
    const vers = (t.versions || []).map((v) => `${esc(v.name)} ${v.count}`).join(" · ");
    return `<div class="topic"><div class="t">${esc(t.name)}</div><div class="c">${t.count}<span style="font-size:13px;font-weight:400;color:var(--muted)"> 条</span></div>
      <div class="m">负向 ${t.negative_pct}%${vers ? "<br>版本：" + vers : ""}${langs ? "<br>" + langs : ""}</div></div>`;
  }).join("");

  // quotes
  $("quotes").innerHTML = (r.quotes || []).map((q) => {
    const tone = q.sentiment === "positive" ? "positive" : (q.sentiment || "").includes("negative") ? "negative" : "";
    const flag = LANG_FLAG[q.language] || "";
    const link = q.url ? `<a href="${esc(q.url)}" target="_blank" rel="noopener">查看原帖 ↗</a>` : "";
    return `<article class="quote ${tone}">
      <div class="meta"><span>${flag} ${esc(q.language)}</span>${sevPill(q.severity)}<span>👍 ${q.likes}</span><span>${esc((q.date || "").slice(5).replace("-", "/"))}</span>${(q.products || []).length ? `<span>${esc(q.products.join("、"))}</span>` : ""}${link}</div>
      <blockquote>${esc(q.original)}</blockquote>
      ${q.summary_zh ? `<div class="zh">${esc(q.summary_zh)}</div>` : ""}
    </article>`;
  }).join("");

  $("generated").textContent = r.generated_at ? `生成时间：${r.generated_at.replace("T", " ").slice(0, 16)}（北京时间）` : "";
}

async function loadWeek(file) {
  const r = await fetch(`./data/${file}`, { cache: "no-store" }).then((x) => x.json());
  render(r);
}

async function init() {
  const idx = await fetch("./data/index.json", { cache: "no-store" }).then((x) => x.json());
  const sel = $("week-select");
  sel.innerHTML = idx.weeks.map((w) => `<option value="${esc(w.file)}">${esc(fmtDate(w.range_start))} – ${esc(fmtDate(w.range_end))}</option>`).join("");
  const fromHash = decodeURIComponent(location.hash.replace("#", ""));
  const pick = idx.weeks.find((w) => w.week_id === fromHash) || idx.weeks.find((w) => w.week_id === idx.latest) || idx.weeks[0];
  if (!pick) { $("highlights").innerHTML = "<li>暂无周报数据</li>"; return; }
  sel.value = pick.file;
  sel.addEventListener("change", () => {
    const w = idx.weeks.find((x) => x.file === sel.value);
    if (w) history.replaceState(null, "", "#" + w.week_id);
    loadWeek(sel.value);
  });
  await loadWeek(pick.file);
}
init().catch((e) => { $("highlights").innerHTML = `<li>数据加载失败：${esc(e.message)}</li>`; });
