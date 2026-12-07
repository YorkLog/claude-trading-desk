"""HTML 页的设计层(2026-09-28 · 用户拍板报告改造三档:版式 + 图文 + 交互 ·(略)).

## 读方

- 运维日报网页 `src/fetch/ops_digest_html.py`:``DESIGN_CSS`` / ``DESIGN_JS``(设计系统 · CSS 变量 · 明暗双轨 · 渐进增强脚本:
  筛选 / 搜索 / 悬停读数 / 主题切换)· ``chip`` / ``esc`` · ``label_tables``(表格手机端卡片化);
- 表 / 区块零件 `src/feishu/dash_kit.py`:``esc`` / ``fnum``。

终稿网页(五类任务)走 `src/feishu/final_pages*.py` 与 `page_kit`,不用本模块。

## 纪律(每条都能在代码里找到落点)

- **零外部依赖**:无 CDN、无字体文件、无图片;脚本内联且只做增强 —— 飞书附件预览不跑脚本时,全文与全部数字照样完整可读。
- **A 股色义**:涨 / 买 = 红,跌 / 卖 = 绿;颜色永远配文字 / 箭头 / 正负号,不单独承担含义(红绿是色觉障碍最易混的一对)。
- **悬停读数只是增强**,不是唯一读口。
- **卡面禁显 confidence**(v7.1 第 4 条同义变体):本模块不接收、不渲染任何信心字段。
- **过程附录默认收起**(用户 2026-09-28 拍板(略)· DEC-171 决议 12「完整落盘且一键可达」);论点 / 论据 / 最强反方一律展开。
"""

from __future__ import annotations

import html
import re
from typing import Any

# ════════════════════════════════════════ 设计系统 ════════════════════════════════════════

DESIGN_CSS = r"""
:root{
  --page:#eef0f6; --card:#ffffff; --card-2:#f7f8fc; --ink:#0d1222; --ink-2:#434a5f; --muted:#858ca1;
  --line:#e4e7f0; --line-2:#d3d8e6; --accent:#5b4ff5; --accent-2:#b0306b; --gold:#b78322;
  --up:#e0303a; --up-bg:#fdeced; --down:#0e9a60; --down-bg:#e4f6ee; --watch:#2f6fed; --watch-bg:#e9f0fe;
  --neutral:#6f768c; --neutral-bg:#eef0f5; --warn:#c77c00; --warn-bg:#fff3d9;
  --series:#2a78d6; --series-wash:rgba(42,120,214,.16); --grid:#e7e9f0;
  --shadow:0 1px 2px rgba(15,20,40,.05),0 10px 30px -12px rgba(15,20,40,.18);
  --hero:radial-gradient(1200px 380px at 88% -10%,rgba(255,92,138,.38),transparent 60%),
         radial-gradient(900px 420px at 6% 120%,rgba(91,79,245,.55),transparent 60%),
         linear-gradient(128deg,#0b1024 0%,#171a48 48%,#2a0f3d 100%);
  color-scheme:light;
}
@media (prefers-color-scheme:dark){ :root:not([data-theme="light"]){
  --page:#070a12; --card:#10151f; --card-2:#141a26; --ink:#eef1f9; --ink-2:#b9bfd0; --muted:#7d859b;
  --line:#1e2533; --line-2:#2a3346; --accent:#8f88ff; --accent-2:#ff6fa3; --gold:#e2b45a;
  --up:#ff5b61; --up-bg:rgba(255,91,97,.14); --down:#2fd08c; --down-bg:rgba(47,208,140,.13);
  --watch:#6aa2ff; --watch-bg:rgba(106,162,255,.14); --neutral:#9aa1b6; --neutral-bg:rgba(154,161,182,.12);
  --warn:#ffb43a; --warn-bg:rgba(255,180,58,.14); --series:#3987e5; --series-wash:rgba(57,135,229,.22); --grid:#1c2331;
  --shadow:0 1px 2px rgba(0,0,0,.4),0 14px 34px -14px rgba(0,0,0,.7); color-scheme:dark; } }
:root[data-theme="dark"]{
  --page:#070a12; --card:#10151f; --card-2:#141a26; --ink:#eef1f9; --ink-2:#b9bfd0; --muted:#7d859b;
  --line:#1e2533; --line-2:#2a3346; --accent:#8f88ff; --accent-2:#ff6fa3; --gold:#e2b45a;
  --up:#ff5b61; --up-bg:rgba(255,91,97,.14); --down:#2fd08c; --down-bg:rgba(47,208,140,.13);
  --watch:#6aa2ff; --watch-bg:rgba(106,162,255,.14); --neutral:#9aa1b6; --neutral-bg:rgba(154,161,182,.12);
  --warn:#ffb43a; --warn-bg:rgba(255,180,58,.14); --series:#3987e5; --series-wash:rgba(57,135,229,.22); --grid:#1c2331;
  --shadow:0 1px 2px rgba(0,0,0,.4),0 14px 34px -14px rgba(0,0,0,.7); color-scheme:dark; }
*{box-sizing:border-box}
html{scroll-behavior:smooth;-webkit-text-size-adjust:100%}
body{margin:0;background:var(--page);color:var(--ink);
  font:15px/1.72 -apple-system,BlinkMacSystemFont,"PingFang SC","HarmonyOS Sans SC","Microsoft YaHei UI","Microsoft YaHei","Noto Sans SC","Segoe UI",system-ui,sans-serif;
  -webkit-font-smoothing:antialiased}
a{color:var(--accent);text-decoration:none} a:hover{text-decoration:underline}
.num{font-variant-numeric:tabular-nums}
/* ── 页头 ── */
.hero{background:var(--hero);color:#fff;position:relative;overflow:hidden}
.hero::after{content:"";position:absolute;inset:auto 0 0 0;height:1px;background:linear-gradient(90deg,transparent,rgba(255,255,255,.35),transparent)}
.hero .in{max-width:1180px;margin:0 auto;padding:30px 20px 92px;position:relative}
.over{font-size:11.5px;letter-spacing:.22em;text-transform:uppercase;opacity:.72;font-weight:600}
.hero h1{font-size:clamp(24px,4.4vw,38px);line-height:1.18;margin:8px 0 4px;font-weight:800;letter-spacing:-.01em;word-break:keep-all;overflow-wrap:anywhere}
.hero h1 .sub{display:block;font-size:.5em;font-weight:600;opacity:.78;letter-spacing:0;margin-top:6px}
.hchips{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}
.hchip{display:inline-flex;align-items:center;gap:6px;padding:4px 12px;border-radius:99px;font-size:12.5px;
  background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.2);backdrop-filter:blur(6px);white-space:nowrap}
.hchip b{font-weight:700}
.tools{position:absolute;right:20px;top:26px;display:flex;gap:8px}
.tbtn{appearance:none;border:1px solid rgba(255,255,255,.28);background:rgba(255,255,255,.1);color:#fff;
  border-radius:12px;padding:6px 12px;font:inherit;font-size:12.5px;cursor:pointer}
.tbtn:hover{background:rgba(255,255,255,.2)}
/* ── 主体 ── */
.wrap{max-width:1180px;margin:-66px auto 0;padding:0 16px 56px;position:relative}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:14px 16px 13px;box-shadow:var(--shadow);position:relative;overflow:hidden}
.kpi .l{font-size:12px;color:var(--muted);font-weight:600;letter-spacing:.02em}
.kpi .v{font-size:30px;font-weight:800;line-height:1.15;margin-top:4px;letter-spacing:-.02em}
.kpi .v small{font-size:13px;font-weight:600;color:var(--ink-2);margin-left:4px;letter-spacing:0}
.kpi .d{font-size:12px;color:var(--ink-2);margin-top:2px}
.kpi::before{content:"";position:absolute;left:0;top:0;bottom:0;width:4px;background:var(--k,var(--accent))}
.kpi.up{--k:var(--up)} .kpi.down{--k:var(--down)} .kpi.watch{--k:var(--watch)} .kpi.neutral{--k:var(--neutral)}
.kpi.warn{--k:var(--warn)} .kpi.gold{--k:var(--gold)}
.kpi.warn .v{color:var(--warn)}
/* ── 工具条(筛选 · 搜索 · 目录)── */
.bar{position:sticky;top:0;z-index:20;margin:18px -16px 0;padding:10px 16px;background:var(--page);
  background:color-mix(in srgb,var(--page) 86%,transparent);backdrop-filter:saturate(1.4) blur(12px);
  border-bottom:1px solid var(--line)}
.bar .row{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.bar .row+.row{margin-top:8px}
.bar .srow{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none} .bar .srow::-webkit-scrollbar{display:none}
.fset{display:inline-flex;gap:6px;flex-wrap:nowrap;flex:0 0 auto}
.fchip{flex:0 0 auto;white-space:nowrap}
.selfcheck{margin-top:14px}
#qn{font-size:12px;white-space:nowrap}
.fchip{appearance:none;border:1px solid var(--line-2);background:var(--card);color:var(--ink-2);border-radius:99px;
  padding:5px 13px;font:inherit;font-size:13px;cursor:pointer;display:inline-flex;align-items:center;gap:6px}
.fchip .c{font-size:11.5px;color:var(--muted);font-weight:700}
.fchip.on{background:var(--ink);color:var(--card);border-color:var(--ink)} .fchip.on .c{color:inherit;opacity:.7}
.search{flex:0 0 220px;min-width:150px;max-width:320px;border:1px solid var(--line-2);background:var(--card);color:var(--ink);
  border-radius:12px;padding:6px 12px;font:inherit;font-size:13.5px;outline:none}
.search:focus{border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 22%,transparent)}
.toc{display:flex;gap:6px;overflow-x:auto;scrollbar-width:none;-webkit-overflow-scrolling:touch}
.toc::-webkit-scrollbar{display:none}
.toc a{white-space:nowrap;font-size:12.5px;padding:3px 10px;border-radius:8px;color:var(--ink-2);background:var(--card-2);border:1px solid var(--line)}
.toc a b{color:var(--accent);margin-right:4px}
.toc .miss{white-space:nowrap;font-size:12.5px;padding:3px 10px;border-radius:8px;color:var(--warn);background:var(--warn-bg);border:1px dashed var(--warn)}
.toc a:hover{text-decoration:none;border-color:var(--accent)}
.three{display:flex;flex-wrap:wrap;gap:6px;margin-right:4px}
.three .n{font-size:12px;padding:3px 10px;border-radius:8px;background:var(--card);border:1px solid var(--line);color:var(--ink-2);white-space:nowrap}
.three .n b{color:var(--ink)} .three .n.warn{color:var(--warn);border-color:var(--warn);background:var(--warn-bg)}
.navhint{margin:3px 0 0;font-size:12.5px;color:var(--muted)}
.sec,details.fold{scroll-margin-top:120px}
/* ── 区块标题 ── */
.blk{margin-top:30px}
.bh{display:flex;align-items:baseline;gap:12px;margin:0 2px 12px}
.bh .no{font-size:28px;font-weight:800;line-height:1;letter-spacing:-.03em;
  background:linear-gradient(135deg,var(--accent),var(--accent-2));-webkit-background-clip:text;background-clip:text;color:transparent}
.bh h2{font-size:20px;font-weight:800;margin:0;letter-spacing:-.005em}
.bh .hint{font-size:12.5px;color:var(--muted);margin-left:auto;text-align:right}
/* ── 卡片 ── */
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:20px;box-shadow:var(--shadow);overflow:hidden;position:relative;
  display:flex;flex-direction:column}
.card::before{content:"";position:absolute;left:0;right:0;top:0;height:4px;background:var(--k,var(--line-2))}
.card.k-up{--k:linear-gradient(90deg,var(--up),#ff8a5c)} .card.k-down{--k:linear-gradient(90deg,var(--down),#4fd6a8)}
.card.k-watch{--k:linear-gradient(90deg,var(--watch),#8fb8ff)} .card.k-neutral{--k:var(--neutral)}
.card.k-gold{--k:linear-gradient(90deg,var(--gold),#f0cf7f)} .card.k-warn{--k:linear-gradient(90deg,var(--warn),#ffd27a)}
.ch{padding:16px 16px 6px;display:flex;gap:10px;align-items:flex-start;justify-content:space-between}
.nm{font-size:18px;font-weight:800;line-height:1.25;letter-spacing:-.005em}
.nm .cd{font:600 12.5px/1 ui-monospace,SFMono-Regular,Consolas,monospace;color:var(--muted);margin-left:6px;letter-spacing:.02em}
.nm .sub{display:block;font-size:12px;font-weight:500;color:var(--muted);margin-top:4px}
.chips{display:flex;flex-wrap:wrap;gap:6px;justify-content:flex-end}
.chip{display:inline-flex;align-items:center;gap:5px;border-radius:99px;padding:2px 10px;font-size:12px;font-weight:700;white-space:nowrap;
  background:var(--neutral-bg);color:var(--neutral);border:1px solid transparent}
.chip.solid.up{background:var(--up);color:#fff} .chip.solid.down{background:var(--down);color:#fff}
.chip.solid.watch{background:var(--watch);color:#fff} .chip.solid.neutral{background:var(--neutral);color:#fff}
.chip.solid.gold{background:var(--gold);color:#fff} .chip.solid.warn{background:var(--warn);color:#fff}
.chip.up{background:var(--up-bg);color:var(--up)} .chip.down{background:var(--down-bg);color:var(--down)}
.chip.watch{background:var(--watch-bg);color:var(--watch)} .chip.warn{background:var(--warn-bg);color:var(--warn)}
.chip.line{background:transparent;border-color:var(--line-2);color:var(--ink-2);font-weight:600}
.cb{padding:4px 16px 14px;display:flex;flex-direction:column;gap:10px;flex:1}
.spark{width:100%;height:auto;display:block;overflow:visible}
.spark text{font-size:10px;fill:var(--muted);font-family:inherit}
.spark .lvl text{font-weight:700}
.stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px 10px}
.st .l{font-size:11.5px;color:var(--muted);font-weight:600}
.st .v{font-size:16px;font-weight:800;letter-spacing:-.01em;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.st .v small{display:block;font-size:11.5px;font-weight:600;color:var(--ink-2);margin-top:1px}
.up-t{color:var(--up)} .down-t{color:var(--down)} .warn-t{color:var(--warn)} .mut{color:var(--muted)}
.meter{height:8px;border-radius:99px;background:var(--card-2);border:1px solid var(--line);position:relative;overflow:hidden}
.meter i{position:absolute;left:0;top:0;bottom:0;border-radius:99px;background:linear-gradient(90deg,var(--gold),#f0cf7f)}
.meter b{position:absolute;top:-3px;bottom:-3px;width:2px;background:var(--ink);border-radius:2px}
.mcap{display:flex;justify-content:space-between;font-size:11.5px;color:var(--muted);margin-top:4px}
.legs{display:flex;flex-direction:column;gap:6px;margin:0;padding:0;list-style:none}
.legs li{background:var(--card-2);border:1px solid var(--line);border-radius:12px;padding:7px 10px;font-size:13px;line-height:1.5}
.legs li .lt{font-weight:800;margin-right:6px}
.legs li .px{font-variant-numeric:tabular-nums;font-weight:700}
.cf{padding:9px 16px;border-top:1px solid var(--line);display:flex;justify-content:space-between;gap:8px;font-size:11.5px;color:var(--muted)}
.cf code{font:11.5px ui-monospace,SFMono-Regular,Consolas,monospace}
.empty{background:var(--card);border:1px dashed var(--line-2);border-radius:18px;padding:16px;color:var(--muted);font-size:13.5px}
/* ── 预裁榜 ── */
.rank{background:var(--card);border:1px solid var(--line);border-radius:20px;box-shadow:var(--shadow);overflow-x:auto;-webkit-overflow-scrolling:touch}
.rank table{width:100%;border-collapse:collapse;font-size:13.5px}
.rank th{font-size:11.5px;color:var(--muted);text-align:left;font-weight:700;padding:10px 12px;background:var(--card-2);border-bottom:1px solid var(--line)}
.rank td{padding:9px 12px;border-bottom:1px solid var(--line);vertical-align:middle;overflow-wrap:anywhere}
.rank tr:last-child td{border-bottom:0}
.rank .rk{font-size:17px;font-weight:800;font-variant-numeric:tabular-nums;color:var(--accent);width:56px}
.rank th{white-space:nowrap}
.rank tr.unruled{background:var(--warn-bg)}
/* ── 正文(终稿六节 · 原样)── */
.sec{background:var(--card);border:1px solid var(--line);border-radius:22px;box-shadow:var(--shadow);margin-top:18px;overflow:hidden}
.sec.headline{border:2px solid var(--gold)}
.sec.headline .md p{margin:.45em 0}
.sec>.sh{display:flex;align-items:center;gap:14px;padding:18px 22px 14px;border-bottom:1px solid var(--line);
  background:linear-gradient(180deg,var(--card-2),var(--card))}
.sec>.sh .no{font-size:32px;font-weight:800;line-height:1;letter-spacing:-.04em;min-width:44px;
  background:linear-gradient(135deg,var(--accent),var(--accent-2));-webkit-background-clip:text;background-clip:text;color:transparent}
.sec>.sh h2{margin:0;font-size:19px;font-weight:800;line-height:1.3}
.sec>.sh p{margin:3px 0 0;font-size:12.5px;color:var(--muted)}
.md{padding:6px 22px 20px;overflow-wrap:anywhere}
.md h3{font-size:16.5px;font-weight:800;margin:22px 0 8px;padding-left:10px;border-left:4px solid var(--accent)}
.md h4{font-size:15px;font-weight:800;margin:18px 0 6px}
.md p{margin:10px 0} .md li{margin:4px 0} .md ul,.md ol{padding-left:1.35em}
.md strong{font-weight:800;color:var(--ink)}
.md code{font:12.5px ui-monospace,SFMono-Regular,Consolas,monospace;background:var(--card-2);border:1px solid var(--line);border-radius:6px;padding:1px 5px}
.md pre{background:var(--card-2);border:1px solid var(--line);border-radius:14px;padding:12px 14px;overflow-x:auto;font-size:12.5px;line-height:1.6}
.md pre code{border:0;background:transparent;padding:0}
.md blockquote{margin:12px 0;padding:10px 14px;border-left:4px solid var(--accent);background:var(--card-2);border-radius:0 12px 12px 0;color:var(--ink-2)}
.md hr{border:0;border-top:1px solid var(--line);margin:18px 0}
.md .lead{font-size:16px;line-height:1.75;padding:14px 16px;margin:14px 0 6px;border-radius:14px;background:var(--card-2);
  background:linear-gradient(135deg,color-mix(in srgb,var(--accent) 9%,var(--card)),color-mix(in srgb,var(--accent-2) 7%,var(--card)));
  border:1px solid var(--line);border:1px solid color-mix(in srgb,var(--accent) 22%,var(--line))}
.tbl{overflow-x:auto;margin:12px 0;border:1px solid var(--line);border-radius:14px}
.tbl table{border-collapse:collapse;width:100%;font-size:13.5px}
.tbl th{background:var(--card-2);color:var(--ink-2);font-weight:800;font-size:12px;text-align:left;padding:9px 12px;border-bottom:1px solid var(--line);white-space:nowrap}
.tbl td{padding:9px 12px;border-bottom:1px solid var(--line);vertical-align:top;min-width:5.5em}
.tbl tr:last-child td{border-bottom:0}
.tbl tbody tr:nth-child(even) td{background:var(--card-2);background:color-mix(in srgb,var(--card-2) 60%,var(--card))}
mark.hit{background:var(--warn-bg);background:color-mix(in srgb,var(--warn) 45%,transparent);color:inherit;border-radius:3px;padding:0 1px}
/* ── 过程附录(默认收起)── */
details.fold{background:var(--card);border:1px solid var(--line);border-radius:22px;margin-top:18px;box-shadow:var(--shadow);overflow:hidden}
details.fold>summary{list-style:none;cursor:pointer;display:flex;align-items:center;gap:14px;padding:16px 22px}
details.fold>summary::-webkit-details-marker{display:none}
details.fold>summary .no{font-size:28px;font-weight:800;line-height:1;color:var(--muted);min-width:44px}
details.fold>summary b{font-size:17px}
details.fold>summary .sm{font-size:12.5px;color:var(--muted);display:block;font-weight:500}
details.fold>summary::after{content:"展开 ▾";margin-left:auto;font-size:12.5px;color:var(--accent);font-weight:700;white-space:nowrap}
details.fold[open]>summary::after{content:"收起 ▴"}
details.fold[open]>summary{border-bottom:1px solid var(--line)}
.seg{border-left:3px solid var(--line-2);padding:2px 0 2px 14px;margin:18px 0 26px}
.seg>h3{font-size:14px;color:var(--accent);border:0;padding:0;margin:4px 0 8px}
/* ── 页脚 · 悬停读数 ── */
.foot{margin-top:28px;color:var(--muted);font-size:12px;text-align:center;line-height:1.7}
.tip{position:fixed;z-index:50;pointer-events:none;background:var(--ink);color:var(--card);border-radius:10px;padding:5px 9px;
  font-size:12px;font-weight:700;box-shadow:var(--shadow);transform:translate(-50%,-120%);white-space:nowrap;display:none}
.tip span{font-weight:500;opacity:.75;margin-right:6px}
.totop{position:fixed;right:18px;bottom:18px;z-index:30;width:42px;height:42px;border-radius:14px;display:grid;place-items:center;
  background:var(--ink);color:var(--card);box-shadow:var(--shadow);font-weight:800;font-size:16px}
.totop:hover{text-decoration:none;opacity:.9}
[hidden]{display:none!important}
@media (max-width:720px){
  body{font-size:15px}
  .hero .in{padding:22px 16px 84px} .tools{position:static;margin-top:14px}
  .grid{grid-template-columns:1fr}
  .bh{flex-wrap:wrap} .bh .hint{margin-left:0;text-align:left;width:100%}
  .md{padding:4px 16px 16px} .sec>.sh{padding:16px 16px 12px}
  /* 手机端表格改卡片:每行一张卡,每格带列名(列名来自表头 · data-label) */
  .tbl{border:0;overflow:visible}
  .tbl table,.tbl thead,.tbl tbody,.tbl tr,.tbl td{display:block;width:auto}
  .tbl thead{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
  .tbl tr{border:1px solid var(--line);border-radius:14px;margin:10px 0;padding:6px 0;background:var(--card)}
  .tbl tbody tr:nth-child(even) td{background:transparent}
  .tbl td{border:0;padding:5px 12px;min-width:0}
  .tbl td:first-child{font-weight:800;font-size:14.5px}
  .tbl td[data-label]::before{content:attr(data-label);display:block;font-size:11px;color:var(--muted);font-weight:700;letter-spacing:.02em}
  .rank td,.rank th{padding:8px 9px} .rank .opt{display:none}
  .stats{grid-template-columns:repeat(2,minmax(0,1fr))}
  .search{flex:0 0 170px;min-width:0}
  /* 手机上过程件(ckpt 进度账等)折行读,不横滑 */
  .md pre{white-space:pre-wrap;overflow-wrap:anywhere}
}
@media print{ .bar,.tools,.totop{display:none} .hero{print-color-adjust:exact;-webkit-print-color-adjust:exact} details.fold{display:block} }
"""

#: 渐进增强:没有脚本时页面完整可读(筛选 / 搜索框默认 hidden,脚本起来才露出)· 全部 textContent,不拼 innerHTML
DESIGN_JS = r"""
(function(){
  var root=document.documentElement;
  try{var t=localStorage.getItem('ci-theme'); if(t==='light'||t==='dark'){root.setAttribute('data-theme',t)}}catch(e){}
  function $(s,e){return (e||document).querySelector(s)} function $$(s,e){return Array.prototype.slice.call((e||document).querySelectorAll(s))}
  $$('[data-js]').forEach(function(el){el.hidden=false});
  var tb=$('#themeBtn');
  if(tb){var lab=function(){var t=root.getAttribute('data-theme');tb.textContent=t==='dark'?'☾ 暗色':(t==='light'?'☀ 亮色':'◐ 跟随系统')};lab();
    tb.addEventListener('click',function(){var t=root.getAttribute('data-theme');var n=t==='dark'?'light':(t==='light'?null:'dark');
      if(n){root.setAttribute('data-theme',n)}else{root.removeAttribute('data-theme')}
      try{if(n){localStorage.setItem('ci-theme',n)}else{localStorage.removeItem('ci-theme')}}catch(e){} lab();});}
  var kind='all', q='';
  function apply(){
    $$('[data-kind]').forEach(function(el){
      var ks=(el.getAttribute('data-kind')||'').split(' ');
      var okK=kind==='all'||ks.indexOf(kind)>=0;
      var okQ=!q||(el.getAttribute('data-q')||el.textContent||'').toLowerCase().indexOf(q)>=0;
      el.hidden=!(okK&&okQ);
    });
    $$('[data-group]').forEach(function(g){var vis=$$('[data-kind]',g).some(function(x){return !x.hidden});
      var em=$('.nohit',g); if(em){em.hidden=vis}});
    highlight();
  }
  $$('.fchip[data-f]').forEach(function(b){b.addEventListener('click',function(){
    kind=b.getAttribute('data-f'); $$('.fchip[data-f]').forEach(function(x){x.classList.toggle('on',x===b)}); apply();});});
  var box=$('#q'), timer=null;
  function unmark(){$$('mark.hit').forEach(function(m){var p=m.parentNode;p.replaceChild(document.createTextNode(m.textContent),m);p.normalize()})}
  function highlight(){
    unmark(); if(!q||q.length<2)return; var first=null;
    $$('.md').forEach(function(sc){
      var w=document.createTreeWalker(sc,NodeFilter.SHOW_TEXT,null), hits=[], n;
      while((n=w.nextNode())){ if(n.nodeValue.toLowerCase().indexOf(q)>=0){hits.push(n)} }
      hits.forEach(function(node){
        var txt=node.nodeValue, low=txt.toLowerCase(), i=low.indexOf(q), frag=document.createDocumentFragment(), last=0;
        while(i>=0){frag.appendChild(document.createTextNode(txt.slice(last,i)));
          var m=document.createElement('mark');m.className='hit';m.textContent=txt.slice(i,i+q.length);frag.appendChild(m);
          if(!first){first=m} last=i+q.length; i=low.indexOf(q,last)}
        frag.appendChild(document.createTextNode(txt.slice(last))); node.parentNode.replaceChild(frag,node);
      });
    });
    var cnt=$('#qn'); if(cnt){cnt.textContent=$$('mark.hit').length? $$('mark.hit').length+' 处':'正文无匹配'}
  }
  if(box){box.addEventListener('input',function(){clearTimeout(timer);timer=setTimeout(function(){
    q=box.value.trim().toLowerCase(); apply(); var c=$('#qn'); if(!q&&c){c.textContent=''}},160)});
    box.addEventListener('keydown',function(e){if(e.key==='Enter'){var m=$('mark.hit');if(m){
      var d=m.closest('details');while(d){d.open=true;d=d.parentElement?d.parentElement.closest('details'):null}
      m.scrollIntoView({block:'center'})}}});}
  var tip=document.createElement('div');tip.className='tip';document.body.appendChild(tip);
  $$('svg.spark[data-pts]').forEach(function(svg){
    var pts; try{pts=JSON.parse(svg.getAttribute('data-pts'))}catch(e){return}
    if(!pts||!pts.length)return;
    var hair=svg.querySelector('.hair'), dot=svg.querySelector('.hdot');
    function show(ev){var r=svg.getBoundingClientRect(), vb=svg.viewBox.baseVal, sx=vb.width/r.width;
      var x=(ev.clientX-r.left)*sx, best=0, bd=1e9;
      pts.forEach(function(p,i){var d=Math.abs(p[0]-x); if(d<bd){bd=d;best=i}});
      var p=pts[best]; if(hair){hair.setAttribute('x1',p[0]);hair.setAttribute('x2',p[0]);hair.style.display='block'}
      if(dot){dot.setAttribute('cx',p[0]);dot.setAttribute('cy',p[1]);dot.style.display='block'}
      tip.textContent=''; var s=document.createElement('span'); s.textContent=p[2]; tip.appendChild(s);
      tip.appendChild(document.createTextNode(p[3])); tip.style.display='block';
      tip.style.left=(r.left+p[0]/sx)+'px'; tip.style.top=(r.top+p[1]/(vb.height/r.height))+'px';}
    function hide(){tip.style.display='none'; if(hair){hair.style.display='none'} if(dot){dot.style.display='none'}}
    svg.addEventListener('pointermove',show); svg.addEventListener('pointerleave',hide);
  });
})();
"""

# ════════════════════════════════════════ 格式化小件 ════════════════════════════════════════


def esc(v: Any) -> str:
    return html.escape("" if v is None else str(v), quote=True)


def fnum(v: Any, nd: int = 2, *, dash: str = "—") -> str:
    """数字 → 定长小数 · None / 非数 ⇒ 「—」(缺就是缺,不补 0)."""
    try:
        return f"{float(v):,.{nd}f}"
    except (TypeError, ValueError):
        return dash


def chip(text: str, kind: str = "", *, solid: bool = False, title: str = "") -> str:
    cls = "chip" + (" solid" if solid else "") + (f" {kind}" if kind else "")
    t = f' title="{esc(title)}"' if title else ""
    return f'<span class="{cls}"{t}>{esc(text)}</span>'


# ════════════════════════════════════════ 正文后处理(只动呈现)════════════════════════════════════════

_TABLE_RE = re.compile(r"<table>(.*?)</table>", re.DOTALL)
_TH_RE = re.compile(r"<th[^>]*>(.*?)</th>", re.DOTALL)
_TR_RE = re.compile(r"<tr>(.*?)</tr>", re.DOTALL)
_TD_OPEN_RE = re.compile(r"<td(\s[^>]*)?>")
_TAG_RE = re.compile(r"<[^>]+>")


def label_tables(body_html: str) -> str:
    """每张表包一层 `.tbl`(桌面横向滚动)+ 每个 `<td>` 带 `data-label=<列名>`(手机端卡片化用).

    列名取自表头文字(去标签)· 没有表头 / 列数对不上的格不加标签,不猜 —— 正文文字一个不动。
    """

    def _one(m: re.Match[str]) -> str:
        inner = m.group(1)
        head_end = inner.find("</thead>")
        heads = (
            [html.unescape(_TAG_RE.sub("", h)).strip() for h in _TH_RE.findall(inner[:head_end])]
            if head_end >= 0
            else []
        )
        if heads:
            before, after = inner[: head_end + len("</thead>")], inner[head_end + len("</thead>") :]

            def _row(rm: re.Match[str]) -> str:
                cells = iter(heads)

                def _td(tm: re.Match[str]) -> str:
                    lab = next(cells, "")
                    attrs = tm.group(1) or ""
                    return f'<td{attrs} data-label="{esc(lab)}">' if lab else tm.group(0)

                return "<tr>" + _TD_OPEN_RE.sub(_td, rm.group(1)) + "</tr>"

            inner = before + _TR_RE.sub(_row, after)
        return f'<div class="tbl"><table>{inner}</table></div>'

    return _TABLE_RE.sub(_one, body_html)


_FIRST_P_RE = re.compile(r"^(\s*)<p>", re.DOTALL)


def lead_paragraph(section_html: str) -> str:
    """节内第一段(若紧跟节头)加 `.lead` 放大 —— 结论节的第一句就是它的摘要,只加样式不改字."""
    return _FIRST_P_RE.sub(r'\1<p class="lead">', section_html, count=1)


__all__ = [
    "DESIGN_CSS",
    "DESIGN_JS",
    "chip",
    "esc",
    "fnum",
    "label_tables",
    "lead_paragraph",
]
