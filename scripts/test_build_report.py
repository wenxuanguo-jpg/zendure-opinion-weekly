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
        281, "Hallo, ein Konkurrenzprodukt ist stabiler und unser SolarFlow faellt im Vergleich zurueck. " + LONG,
        sev="S2", likes=28, primary="竞品相关", secondary="品牌不满", product="SolarFlow 2400 Pro",
        summary="用户用德语展示一套方案并称其为 HEMS 的替代。定为S2。",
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
    assert texts[0].startswith("整体偏负面")
    assert "S0 有 2 条" in texts[0] and "S1 有" in texts[0]
    for banned in ("高风险差评", "监测话题", "高赞声音", "语种维度", "产品维度", "好评晒单"):
        assert banned not in joined, banned
    assert any("固件 V2.1.0 是本周最大的话题" in t for t in texts)
    assert any(t.startswith("充放电策略和待机问题") for t in texts)
    assert any("过热熔化" in t and "S0" in t for t in texts)
    assert any("HEMS 的替代" in t for t in texts)
    q_ids = [h["quote"]["id"] for h in hs if isinstance(h, dict) and h.get("quote")]
    assert 1 in q_ids and 281 in q_ids
    assert all((h.get("quote") or {}).get("url", "").startswith("https://") for h in hs if isinstance(h, dict) and h.get("quote"))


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
    assert texts[0].startswith("整体偏负面")
    assert "S0 有 0 条" in texts[0]
    joined = "\n".join(texts)
    assert "高风险差评" not in joined and "监测话题" not in joined
    assert any("固件 V2.1.0" in t for t in texts)
    assert any("待机" in t for t in texts)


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


def test_broken_s0_labels_and_voc_descriptions():
    assert mod.clean_issue_label("连接部位过热烧熔（硬件安全隐患") == "连接部位过热烧熔"
    assert mod.clean_issue_label("连接插头过热/绝缘层熔化（安全隐患, 图片上传方式咨询") == "连接插头过热/绝缘层熔化"
    phrase = mod._risk_phrase([
        {"name": "连接部位过热烧熔（硬件安全隐患", "count": 1},
        {"name": "连接插头过热/绝缘层熔化（安全隐患, 图片上传方式咨询", "count": 1},
    ])
    assert phrase == "连接插头过热烧熔（2 条）", phrase
    assert "“" not in phrase and "（硬件" not in phrase

    s0 = row(
        9,
        "Hallo, die Isolierung an der Steckverbindung zwischen dem 2400 und dem AB3000X ist weggeschmolzen. " + LONG,
        sev="S0", likes=1, secondary="连接插头过热/绝缘层熔化（安全隐患, 图片上传方式咨询",
        product="SolarFlow 2400 AC",
        summary="用户反馈 2400 与 AB3000X 之间的连接插头触点绝缘层已熔化，属于过热导致的硬件损坏，存在起火与财产损失风险，且用户上周还追加订购了第四台 AB3000X，因此按安全隐患处理为 S0。",
    )
    s0["_lg"] = "德语"
    blurb = mod.complaint_blurb(s0)
    assert blurb.startswith("德语用户反馈")
    assert "绝缘层已熔化" in blurb
    assert "因此按" not in blurb and "处理为" not in blurb
    assert not blurb.endswith("AB300。")

    praise = row(
        33, "Off-Grid gesägt " + LONG, sev="S4", likes=33, sentiment="positive",
        secondary="好评晒单", primary="正向产品或品牌评价", product="",
        summary="用户用德语兴奋地展示以SolarFlow实现100%离网、锯切15立方米柴火的实践成果，属于典型的好评晒单，无抱怨或改进诉求。内容仅泛称SolarFlow，未提及具体型号，故不提取产品型号；风险极低，无需人工处理。",
    )
    praise["_lg"] = "德语"
    shelly = row(
        26, "Shelly Multi Device Suite HEMS Ersatz " + LONG, sev="S2", likes=26,
        primary="竞品相关", secondary="品牌不满", product="HEMS 2.0",
        summary="用户用德语展示Shelly Multi Device Suite并称其为“HEMS的替代方案”，还以暗示功能不足。属具体竞品功能对比，需客观回应，但暂无明显放弃迹象，定为S2。",
    )
    shelly["_lg"] = "德语"
    stock = row(
        25, "2400AC rupture de stock " + LONG, sev="S3", likes=25, sentiment="neutral",
        primary="售前咨询", secondary="价格/促销咨询", product="SolarFlow 2400 AC",
        summary="用户围绕 SolarFlow 2400 AC 的供货状态、是否停产以及后续生产与升级支持提出购买前咨询，未涉及价格吐槽或性能投诉。该问题需要官方信息核实，按常规售前库存与产品生命周期咨询定为 S3。",
    )
    stock["_lg"] = "法语"
    rows = [s0, praise, shelly, stock]
    for i in range(6):
        rows.append(row(100 + i, LONG + " mode " + str(i), sev="S2", secondary="各个模式功能失效"))
    report = mod.build(rows, "2026-12-11", "2026-12-17")
    texts = [h if isinstance(h, str) else h["text"] for h in report["highlights"]]
    risk = next(t for t in texts if "S0" in t and "连接插头过热烧熔" in t)
    assert "（硬件" not in risk and "图片上传" not in risk
    assert "因此按" not in risk and "第四台 AB300。" not in risk
    assert "绝缘层已熔化" in risk
    assert any(isinstance(h, dict) and (h.get("quote") or {}).get("id") == 9 for h in report["highlights"])
    voc = next(t for t in texts if t.startswith("高赞声音"))
    assert "33 赞，德语用户展示以SolarFlow实现100%离网" in voc
    assert "26 赞，德语用户展示Shelly Multi Device Suite并称其为“HEMS的替代方案”" in voc
    assert "25 赞，法语用户围绕 SolarFlow 2400 AC 的供货状态、是否停产以及后续生产与升级支持提出购买前咨询" in voc
    assert "赞（" not in voc
    assert "定为" not in voc and "好评晒单" not in voc.split("高赞声音：", 1)[-1]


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
