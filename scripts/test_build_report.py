#!/usr/bin/env python3
"""Smoke test for issue ranking and highlight generation. No network."""
import datetime as dt
import importlib.util
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("build_report", os.path.join(ROOT, "scripts", "build_report.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod.detect_lang_group = lambda text: "德语" if "Hallo" in (text or "") else "法语"


def row(i, text, sev="S2", likes=1, official="", secondary="充放电策略与逻辑异常",
        primary="产品使用/技术问题", product="SolarFlow 2400 Pro", sentiment="negative", summary=""):
    return {
        "记录编号": i,
        "原文": text,
        "内容类型": "comment",
        "情绪": sentiment,
        "严重度": sev,
        "点赞数": likes,
        "链接": f"https://community.zendure.com/d/{i}",
        "主贴链接": f"https://community.zendure.com/d/{i}",
        "官号相关信息": official,
        "二级分类": secondary,
        "一级分类": primary,
        "发布时间": "2026-12-12 10:00:00",
        "语义分析": summary,
        "数据源": "forum",
        "涉及产品": f'["{product}"]' if product else "",
    }


LONG = "Bonjour, la batterie ne charge plus du tout depuis plusieurs jours, c'est un vrai probleme pour la maison."


def test_non_issue_labels_stay_out_of_rankings():
    rows = []
    for i in range(8):
        rows.append(row(i + 1, LONG + f" cas {i}", secondary="好评晒单", primary="正向产品或品牌评价",
                        sentiment="positive", sev="S4", product="SolarFlow 4000 Mix Pro"))
    for i in range(3):
        rows.append(row(100 + i, LONG + " defaut " + str(i), secondary="设备不放电。卡在待机模式",
                        product="SolarFlow 4000 Mix Pro", sev="S1"))
    rows.append(row(200, LONG + " brand", secondary="品牌认可", primary="正向产品或品牌评价",
                    sentiment="positive", sev="S4"))
    ranked = mod.top_secondary(rows, 5)
    names = [s["name"] for s in ranked]
    assert "好评晒单" not in names, names
    assert "品牌认可" not in names, names
    assert names[0] == "设备不放电。卡在待机模式"
    report = mod.build(rows, "2026-12-11", "2026-12-17")
    mix = next(p for p in report["products"] if p["name"] == "SolarFlow 4000 Mix Pro")
    issue_names = [i["name"] for i in mix["top_issues"]]
    assert "好评晒单" not in issue_names, issue_names
    assert "设备不放电。卡在待机模式" in issue_names


def test_highlights_cover_s0_issues_topic_and_voc():
    rows = []
    rows.append(row(
        1, LONG + " hardware melted and overheated on the case",
        sev="S0", likes=4, secondary="过热熔化", product="SolarFlow 4000 Mix Pro",
        summary="设备外壳发热并有熔化风险",
    ))
    rows.append(row(
        2, LONG + " official safety note should be ignored",
        sev="S0", likes=99, official="official_post", secondary="过热熔化",
        product="SolarFlow 4000 Mix Pro", summary="官号说明",
    ))
    for i in range(6):
        rows.append(row(10 + i, LONG + " mode broken " + str(i), sev="S2", secondary="各个模式功能失效"))
    for i in range(4):
        rows.append(row(30 + i, LONG + " strategy " + str(i), sev="S1", secondary="充放电策略与逻辑异常", likes=2))
    for i in range(6):
        rows.append(row(
            50 + i, LONG + " 好评晒单 praise " + str(i),
            sev="S4", sentiment="positive", secondary="好评晒单", primary="正向产品或品牌评价",
            product="SolarFlow 4000 Mix Pro",
        ))
    for i in range(12):
        rows.append(row(
            80 + i, f"Bonjour firmware v2.1.0 is worse than the previous build, cas {i}. " + LONG,
            sev="S1", likes=3, secondary="各个模式功能失效",
        ))
    rows.append(row(
        81, "Hallo, ein Konkurrenzprodukt ist stabiler und unser SolarFlow faellt im Vergleich zurueck. " + LONG,
        sev="S2", likes=28, primary="竞品相关", secondary="品牌不满", product="SolarFlow 2400 Pro",
    ))
    rows.append(row(
        82, LONG + " gift card please", sev="S3", likes=40, secondary="礼品卡", primary="产品无关或社区治理",
        sentiment="neutral",
    ))
    report = mod.build(rows, "2026-12-11", "2026-12-17")
    sec_names = [s["name"] for s in report["secondary_issues"]]
    assert "好评晒单" not in sec_names
    assert "礼品卡" not in sec_names
    assert "各个模式功能失效" in sec_names
    hs = report["highlights"]
    assert isinstance(hs[0], str)
    assert "2056" not in hs[0]
    assert "S0" in hs[0] and "负向" in hs[0]
    texts = [h if isinstance(h, str) else h["text"] for h in hs]
    joined = "\n".join(texts)
    assert "语种维度：" not in joined
    assert "产品维度：" not in joined
    assert "话题监测：" not in joined
    assert texts[1].startswith("高风险差评：")
    assert "非官号 S0 有 1 条" in texts[1]
    assert "过热熔化" in texts[1]
    assert "熔化" in texts[1]
    q1 = hs[1]["quote"]
    assert q1["severity"] == "S0" and q1["id"] == 1
    assert q1["url"].startswith("https://")
    assert any(t.startswith("最集中的核心问题") for t in texts)
    assert any(t.startswith("监测话题") and "固件版本" in t for t in texts)
    assert any(t.startswith("高赞声音") and "28 赞" in t for t in texts)
    assert not any(t.startswith("另一条高负向话题") for t in texts)
    voc = next(h for h in hs if isinstance(h, dict) and h["text"].startswith("高赞声音"))
    assert voc["quote"]["id"] == 81
    assert voc["quote"]["url"].startswith("https://community.zendure.com/")


def test_no_s0_uses_s1_and_can_add_a_second_topic():
    rows = []
    for i in range(4):
        rows.append(row(i + 1, LONG + " s1 defect " + str(i), sev="S1", secondary="设备不放电。卡在待机模式",
                        product="SolarFlow 2400 AC"))
    for i in range(10):
        rows.append(row(
            20 + i,
            f"Bonjour firmware v2.1.0 failed again, cas {i}. " + LONG,
            sev="S2", secondary="各个模式功能失效",
        ))
    for i in range(10):
        rows.append(row(
            40 + i,
            "Bonjour le mode veille bloque la decharge depuis une semaine entiere. " + LONG,
            sev="S2", secondary="设备不放电。卡在待机模式",
        ))
    report = mod.build(rows, "2026-12-11", "2026-12-17")
    texts = [h if isinstance(h, str) else h["text"] for h in report["highlights"]]
    assert texts[1].startswith("高风险差评：")
    assert "没有非官号 S0" in texts[1]
    assert "SolarFlow 2400 AC" in texts[1]
    assert any(t.startswith("另一条高负向话题") for t in texts)


def test_curated_week_is_preserved():
    rep = {
        "week_id": "2026-12-02_2026-12-09",
        "highlights": ["自动要点，不应留下"],
        "countries": [{"group": "法语", "label": "法语（法国为主）"}],
        "products": [{"name": "SolarFlow 2400 Pro"}],
        "quotes": [{"id": 1}],
    }
    out = mod.apply_curated(rep)
    filled = mod.fill_missing_highlight_quotes(out["highlights"], [], [])
    assert isinstance(filled[0], str) and filled[0].startswith("整体偏负面")
    assert [h["quote"]["id"] for h in filled[1:]] == [2697034, 2700759, 2607538]
    assert out["quotes"][0]["id"] != 1
    assert out["countries"][0].get("focus")


def test_auto_window_is_friday_through_thursday():
    assert mod.auto_window(dt.date(2026, 12, 17)) == ("2026-12-11", "2026-12-17")
    assert mod.auto_window(dt.date(2026, 12, 18)) == ("2026-12-11", "2026-12-17")


if __name__ == "__main__":
    test_non_issue_labels_stay_out_of_rankings()
    test_highlights_cover_s0_issues_topic_and_voc()
    test_no_s0_uses_s1_and_can_add_a_second_topic()
    test_curated_week_is_preserved()
    test_auto_window_is_friday_through_thursday()
    print("ALL_OK")
