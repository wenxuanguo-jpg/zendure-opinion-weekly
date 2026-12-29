# 舆论监控周报（Zendure 官网论坛）

把 Community Responder 后台（https://agents.zendure.tech/commres/items）的官网论坛数据，按周整理成可视化网页：

1. 维度汇总（语种、产品、话题，放在核心要点上方）
2. 本周核心要点（自动稿按高风险差评、核心问题、监测话题和高赞声音来写）
3. 国家维度（后台没有国家标签，按原文语种近似划分：法语≈法国，德语≈德/奥/瑞，荷兰语≈荷兰/比利时）
4. 产品维度
5. 话题监测
6. 代表性评论（原文 + 中文摘要 + 原帖链接）

另外附话题监测（固件版本、漏电保护 / Type B、EDF Tempo 等）。每日声量和问题分类仍保存在周数据里，页面不展示。

## 每周自动更新

访客打开的首页是「四品牌社群与论坛一周汇总」。它是静态 `index.html`，不再读取旧版 `data/weeks/` 周报。

`.github/workflows/weekly-opinion.yml` 在 GitHub Actions 里更新这一页。每周四 09:00（Asia/Shanghai）开始，同一天还有补跑：09:07、09:23、09:53、10:37、14:17、20:17。没有周五补跑。

- 统计周期为**上周五至本周四**（7 天）。周四早上运行时，取截至当天的这一周。下一期窗口是 2026-12-25 至 2026-12-31。
- 任务收集 Zendure 官方论坛、Tweakers 荷兰大帖、德国光伏论坛，以及能读到的 Facebook 群，按当前首页的版式重写 `index.html`。
- 是否已经发布，看首页上的统计窗口，不看旧版 `data/index.json`。本周首页已经写上该窗口后，当天后续补跑跳过，不再重做。
- 若配置了 `COMMRES_ADMIN_TOKEN`，仍会同步旧版 `data/weeks/` 数据；首页是否更新不以这份旧数据为准。

定时任务只在默认分支 `main` 上生效。也可以在 Actions 页面手动运行（workflow_dispatch），并指定开始、结束日期。

## 需要配置的 Secret

仓库 Settings → Secrets and variables → Actions → New repository secret：

| 名称 | 内容 |
|---|---|
| `COMMRES_ADMIN_TOKEN` | Community Responder 后台的访问令牌。用于旧版周数据和其中已收录的 Zendure Facebook 内容 |
| `FACEBOOK_COOKIE` | 可选。已登录 Facebook 的 Cookie，用来读取当前首页列出的品牌群。未配置时，这些群在首页上标为「未读取」 |

令牌只存在 Secret 里，不会写进代码或数据文件。

## 人工整理的内容

`data/curated/<开始>_<结束>.json` 可以覆盖某一期的“核心要点”“代表性评论”，以及国家和产品表里的“本周重点”。核心要点从第二条起会附一条非官方代表评论和原帖链接。同一文件里的 `highlight_quotes`（`highlight_index` 从 1 开始）优先于自动挑选。代表性评论自动收录全部非官号 S0，以及点赞不少于 20 的其他非官号内容，不含无关闲聊和礼品卡；curated 文件里的 `quotes` 优先于这份自动名单。没有这个文件时，这些内容由脚本按统计结果自动生成。

## 本地运行

```bash
pip install -r requirements.txt
export COMMRES_ADMIN_TOKEN=...   # 不要提交到仓库
python scripts/build_four_brand.py --auto
python scripts/build_report.py --auto
python -m http.server 8000       # 打开 http://localhost:8000
```
