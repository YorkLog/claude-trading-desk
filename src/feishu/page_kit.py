"""终稿网页的视觉系统与零件(全盘复盘 12-03 · 路 D · 规范 `docs/audits/review-1203/HTML-STYLE.md` §3 · 定稿样张 `HTML-SAMPLE-endgame.html`).

## 它是什么

一份样式(`PAGE_CSS` · 样张 v3 的那一套:极光页头 · 浮起的数字格 · 渐变方块图标的区块标题 · 时间线 · 成交票 · 止损量尺 ·
第一把尺 · 列表卡 · 说明条 · 折叠 · 名词小抄)+ 一组只拼 HTML 的零件函数。五类终稿的版面骨架在 `final_pages`,只用这里的零件。

## 运行环境的硬约束(飞书云盘预览 · 规范 §2)

- **单文件 · 不连外网**:不引字体、不引外部脚本与图片;图标与小图都是内联 SVG。
- **不靠脚本**:折叠与名词解释一律 `<details>`;本模块不出任何 `<script>`。
- **手机优先**:430 宽度一栏到底不横向溢出(宽表格各自横滑 `.tw`);电脑上最宽 760 居中;两侧留白 ≥16px。
- **深浅两色**:每个颜色都是变量,浅色在 `:root`,深色在 `prefers-color-scheme: dark` 里只改变量。
- **色义**:涨 / 买 = 红 · 跌 / 卖 = 绿(A 股)· 止损 / 风险 = 橙;颜色永远配正负号或文字(`signed` 只出带号的数)。
- **转义**:所有外来文本经 `esc`;终稿原文经 markdown-it(`html=False` ⇒ 原文里的 HTML 一律转义 · 不执行不注入)。
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from markdown_it import MarkdownIt

# ════════════════════════════════════════ 样式(样张 v3 · 全部是变量)════════════════════════════════════════

PAGE_CSS = r"""
:root{
  --page:#eef0f7; --card:#ffffff; --card-2:#f6f7fc; --ink:#0d1222; --ink-2:#434a60; --muted:#878ea4; --line:#e3e6f0; --line-2:#d2d7e6;
  --accent:#5b4ff5; --accent-2:#e0356f; --gold:#c0892a; --teal:#1aa6a0;
  --up:#e0303a; --up-2:#ff8a5c; --up-bg:#fdeced; --down:#0e9a60; --down-2:#4fd6a8; --down-bg:#e4f6ee;
  --warn:#d07f00; --warn-2:#ffd27a; --warn-bg:#fff3d9; --info:#2f6fed; --info-bg:#e9f0fe;
  --shadow:0 1px 2px rgba(15,20,40,.05),0 12px 32px -14px rgba(15,20,40,.22);
  --hero:radial-gradient(900px 360px at 92% -12%,rgba(255,84,128,.42),transparent 62%),
         radial-gradient(700px 380px at -4% 110%,rgba(91,79,245,.62),transparent 62%),
         radial-gradient(420px 220px at 55% 120%,rgba(26,166,160,.28),transparent 70%),
         linear-gradient(130deg,#090d22 0%,#16174a 50%,#2a0e3b 100%);
  --sans:-apple-system,BlinkMacSystemFont,"PingFang SC","HarmonyOS Sans SC","MiSans","Microsoft YaHei UI","Microsoft YaHei","Noto Sans SC",system-ui,sans-serif;
  --mono:"SF Mono",ui-monospace,"Cascadia Mono",Consolas,monospace;
  color-scheme:light;
}
@media (prefers-color-scheme:dark){:root{
  --page:#070a12; --card:#10151f; --card-2:#151b28; --ink:#eef1f9; --ink-2:#b8bfd1; --muted:#7f879c; --line:#1d2433; --line-2:#2a3346;
  --accent:#8f88ff; --accent-2:#ff6fa3; --gold:#e6b85c; --teal:#3cd3cb;
  --up:#ff5b61; --up-2:#ff9b72; --up-bg:rgba(255,91,97,.14); --down:#2fd08c; --down-2:#7be3be; --down-bg:rgba(47,208,140,.13);
  --warn:#ffb43a; --warn-2:#ffd88f; --warn-bg:rgba(255,180,58,.14); --info:#6aa2ff; --info-bg:rgba(106,162,255,.14);
  --shadow:0 1px 2px rgba(0,0,0,.45),0 16px 36px -16px rgba(0,0,0,.8);
  color-scheme:dark;
}}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--page);color:var(--ink);font:15px/1.72 var(--sans);-webkit-font-smoothing:antialiased;overflow-wrap:anywhere}
.in{max-width:760px;margin:0 auto;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}
.num{font-variant-numeric:tabular-nums}
h1,h2,h3,p{margin:0}
a{color:var(--accent)}
.up{color:var(--up)} .down{color:var(--down)} .warn{color:var(--warn)} .mut{color:var(--muted)}
/* 极光页头 */
.hero{background:var(--hero);color:#fff;position:relative;overflow:hidden;padding-top:calc(env(safe-area-inset-top,0px) + 24px);padding-bottom:84px}
.hero::before{content:"";position:absolute;inset:0;background:repeating-linear-gradient(90deg,rgba(255,255,255,.045) 0 1px,transparent 1px 64px);mask-image:linear-gradient(180deg,#000,transparent 85%);-webkit-mask-image:linear-gradient(180deg,#000,transparent 85%)}
.hero::after{content:"";position:absolute;left:0;right:0;bottom:0;height:1px;background:linear-gradient(90deg,transparent,rgba(255,255,255,.4),transparent)}
.hero .in{position:relative;display:flex;flex-direction:column;gap:14px}
.over{display:flex;justify-content:space-between;align-items:center;gap:10px;font-size:12px;letter-spacing:.22em;font-weight:700;color:rgba(255,255,255,.78)}
.over .tag{letter-spacing:.08em;font-weight:600;padding:3px 10px;border-radius:99px;background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.22);white-space:nowrap}
.date{display:flex;align-items:flex-end;gap:14px;flex-wrap:wrap}
.date .d{font-size:64px;line-height:.92;font-weight:800;letter-spacing:-.035em;background:linear-gradient(180deg,#fff 30%,#d9ccff);-webkit-background-clip:text;background-clip:text;color:transparent}
.date .w{display:flex;flex-direction:column;padding-bottom:4px}
.date .w b{font-size:18px;font-weight:700}
.date .w span{font-size:13px;color:rgba(255,255,255,.7)}
.headline{font-size:19px;line-height:1.55;font-weight:700;letter-spacing:.005em;max-width:34em}
.headline em{font-style:normal;background:linear-gradient(transparent 60%,rgba(255,111,163,.45) 60%);padding:0 2px}
.headline.miss{font-weight:600;color:rgba(255,255,255,.75)}
.hsrc{margin-top:6px;font-size:12px;color:rgba(255,255,255,.72)}
.hchips{display:flex;flex-wrap:wrap;gap:8px}
.hchip{display:inline-flex;align-items:center;gap:6px;padding:4px 12px;border-radius:99px;font-size:12.5px;background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.22);max-width:100%}
.hchip i{width:7px;height:7px;flex:0 0 7px;border-radius:50%;background:var(--c,#fff);box-shadow:0 0 10px var(--c,#fff)}
.hchip b{font-weight:700}
/* 浮起的数字格 */
main.in{margin-top:-58px;position:relative;display:flex;flex-direction:column;gap:30px;padding-bottom:60px}
main section{display:flex;flex-direction:column;gap:14px;min-width:0}
main section>*,main>*{min-width:0;max-width:100%}
.kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:12px 14px;box-shadow:var(--shadow);min-width:0}
.kpi .l{font-size:12px;color:var(--muted);font-weight:600}
.kpi .v{font-size:clamp(20px,5.2vw,28px);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:800;line-height:1.15;letter-spacing:-.02em;margin-top:2px}
.kpi .v small{font-size:13px;color:var(--ink-2);font-weight:600;margin-left:3px;letter-spacing:0}
.kpi .v.g-up{background:linear-gradient(120deg,var(--up),var(--up-2));-webkit-background-clip:text;background-clip:text;color:transparent}
.kpi .v.g-down{background:linear-gradient(120deg,var(--down),var(--down-2));-webkit-background-clip:text;background-clip:text;color:transparent}
.kpi .v.g-acc{background:linear-gradient(120deg,var(--accent),var(--accent-2));-webkit-background-clip:text;background-clip:text;color:transparent}
.kpi .v.g-warn{color:var(--warn)}
.kpi .s{font-size:11.5px;color:var(--ink-2)}
/* 区块标题 */
.bh{display:flex;align-items:center;gap:12px;margin:4px 2px 0;flex-wrap:wrap}
.badge{width:34px;height:34px;flex:0 0 34px;border-radius:11px;display:grid;place-items:center;background:linear-gradient(135deg,var(--accent),var(--accent-2));box-shadow:0 8px 18px -8px var(--accent-2)}
.badge svg{width:18px;height:18px;fill:none;stroke:#fff;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
.bh h2{font-size:20px;font-weight:800;letter-spacing:-.005em;flex:1 1 0;min-width:0}
.bh .hint{font-size:12.5px;color:var(--muted);flex:0 1 auto;text-align:right}
@media (max-width:430px){.bh .hint{flex-basis:100%;text-align:left;margin-left:46px}}
/* 一分钟看懂 */
.brief{background:var(--card);border:1px solid var(--line);border-radius:20px;box-shadow:var(--shadow);padding:6px 16px}
.brief .r{display:grid;grid-template-columns:64px minmax(0,1fr);gap:12px;padding:12px 0;border-top:1px solid var(--line)}
.brief .r:first-child{border-top:0}
.brief .k{font-size:12.5px;font-weight:700;color:var(--accent);padding-top:2px;letter-spacing:.04em}
.brief .t{min-width:0}
.brief .t.miss{color:var(--muted);font-size:13.5px}
/* 时间线 */
.tl{position:relative;display:flex;flex-direction:column;gap:16px;padding-left:64px}
.tl::before{content:"";position:absolute;left:50px;top:8px;bottom:8px;width:2px;border-radius:2px;background:linear-gradient(180deg,var(--down),var(--accent) 35%,var(--up))}
.ev{position:relative;min-width:0;padding-left:10px}
.ev .tm{position:absolute;left:-64px;top:1px;width:44px;text-align:right;white-space:nowrap;font:700 13.5px/1.6 var(--mono);color:var(--ink-2)}
.ev::before{content:"";position:absolute;left:-19px;top:6px;width:12px;height:12px;border-radius:50%;background:var(--card);border:3px solid var(--c,var(--muted));box-shadow:0 0 0 4px color-mix(in srgb,var(--c,var(--muted)) 18%,transparent)}
.ev.b{--c:var(--up)} .ev.s{--c:var(--down)} .ev.n{--c:var(--accent)} .ev.w{--c:var(--warn)}
.ev .what{font-size:15px}
.ev .what b{font-weight:700}
.ev.n .what{color:var(--ink-2)}
/* 成交票 · 卡 */
.card{margin-top:10px;background:var(--card);border:1px solid var(--line);border-radius:20px;box-shadow:var(--shadow);overflow:hidden;position:relative;padding:16px 16px 14px;display:flex;flex-direction:column;gap:10px}
.card::before{content:"";position:absolute;left:0;right:0;top:0;height:4px;background:var(--k,var(--line-2))}
.card.kb{--k:linear-gradient(90deg,var(--up),var(--up-2))} .card.ks{--k:linear-gradient(90deg,var(--down),var(--down-2))}
.card.kw{--k:linear-gradient(90deg,var(--warn),var(--warn-2))} .card.ka{--k:linear-gradient(90deg,var(--accent),var(--accent-2))}
.ch{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}
.nm{font-size:19px;font-weight:800;letter-spacing:-.005em}
.cd{font:600 12.5px/1 var(--mono);color:var(--muted);white-space:nowrap}
.pill{margin-left:auto;font-size:12px;font-weight:700;padding:3px 10px;border-radius:99px;white-space:nowrap}
.pill.pb{background:var(--up-bg);color:var(--up)} .pill.ps{background:var(--down-bg);color:var(--down)} .pill.pw{background:var(--warn-bg);color:var(--warn)}
.pill.pn{background:var(--card-2);color:var(--ink-2);border:1px solid var(--line)} .pill.pi{background:var(--info-bg);color:var(--info)}
.trio{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;background:var(--card-2);border-radius:14px;padding:10px 12px}
.trio span{display:block;font-size:11.5px;color:var(--muted);font-weight:600}
.trio b{font-size:18px;font-weight:800;letter-spacing:-.01em}
.why{font-size:14px;color:var(--ink-2)}
.why i{font-style:normal;font-weight:700;color:var(--ink);margin-right:6px}
/* 止损量尺:入场在右端,往左按真实百分比 · 满刻度 −25% */
.gauge{display:flex;flex-direction:column;gap:8px;padding-top:2px}
.track{position:relative;height:12px;border-radius:99px;background:linear-gradient(90deg,var(--up-bg),var(--warn-bg) 60%,var(--card-2));border:1px solid var(--line)}
.zone{position:absolute;top:-1px;bottom:-1px;right:0;border-radius:0 99px 99px 0;background:repeating-linear-gradient(135deg,color-mix(in srgb,var(--gold) 38%,transparent) 0 4px,transparent 4px 8px);border-left:2px dashed var(--gold)}
.pin{position:absolute;top:-5px;width:4px;height:20px;border-radius:3px;transform:translateX(50%)}
.pin.dis{background:var(--up);box-shadow:0 0 8px var(--up)} .pin.st{background:var(--warn);box-shadow:0 0 8px var(--warn)} .pin.en{right:0;background:var(--ink);transform:none}
.legend{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12px;color:var(--ink-2)}
.legend span{display:inline-flex;align-items:center;gap:6px}
.legend span::before{content:"";width:10px;height:10px;flex:0 0 10px;border-radius:3px;background:var(--lc)}
.legend .l-st{--lc:var(--warn)} .legend .l-dis{--lc:var(--up)} .legend .l-z{--lc:color-mix(in srgb,var(--gold) 55%,transparent)}
.legend b{font-weight:800;color:var(--ink)}
/* 第一把尺 · 横条 */
.cmp{background:var(--card);border:1px solid var(--line);border-radius:20px;box-shadow:var(--shadow);padding:18px 16px 14px;display:flex;flex-direction:column;gap:14px}
.row{display:grid;grid-template-columns:84px minmax(0,1fr);gap:10px;align-items:center}
.row .k{font-size:13px;font-weight:600;color:var(--ink-2)}
.cbar{position:relative;height:26px}
.cbar .zero{position:absolute;top:0;bottom:0;width:1px;background:var(--line-2)}
.fill{position:absolute;top:4px;bottom:4px;border-radius:8px;background:linear-gradient(90deg,var(--up),var(--up-2));box-shadow:0 6px 16px -6px var(--up)}
.fill.dn{background:linear-gradient(90deg,var(--down-2),var(--down));box-shadow:0 6px 16px -6px var(--down)}
.fill.nt{background:linear-gradient(90deg,color-mix(in srgb,var(--accent) 35%,transparent),color-mix(in srgb,var(--accent) 60%,transparent));box-shadow:none}
.val{position:absolute;top:0;line-height:26px;padding:0 6px;font-size:13.5px;font-weight:800;white-space:nowrap}
.val.in{color:#fff}.val.in span{color:#fff}
.ax{display:grid;grid-template-columns:84px minmax(0,1fr);gap:10px}
.ax div{display:flex;justify-content:space-between;font-size:11px;color:var(--muted);border-top:1px dashed var(--line-2);padding-top:5px}
.say{display:flex;gap:10px;align-items:flex-start;font-size:14px;color:var(--ink-2);background:linear-gradient(90deg,color-mix(in srgb,var(--accent) 8%,var(--card)),var(--card));border:1px solid var(--line);border-radius:14px;padding:10px 14px}
.say::before{content:"说明";flex:0 0 auto;font-size:11.5px;font-weight:800;letter-spacing:.08em;color:var(--accent);padding-top:2px}
.say.miss{color:var(--muted)}
/* 列表卡 */
.list{background:var(--card);border:1px solid var(--line);border-radius:20px;box-shadow:var(--shadow);overflow:hidden}
.it{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px 12px;padding:13px 16px;border-top:1px solid var(--line)}
.it:first-child{border-top:0}
.it .n{font-weight:800;font-size:16px;min-width:0}
.it .n .cd{margin-left:6px}
.it .m{grid-column:1/-1;display:flex;flex-wrap:wrap;gap:4px 16px;font-size:13px;color:var(--muted)}
.it .m b{color:var(--ink);font-weight:800}
.it .x{grid-column:1/-1;font-size:13.5px;color:var(--ink-2)}
.meter{grid-column:1/-1;height:6px;border-radius:99px;background:var(--card-2);overflow:hidden}
.meter span{display:block;height:100%;border-radius:99px;background:linear-gradient(90deg,var(--accent),var(--accent-2))}
.empty{background:var(--card);border:1px dashed var(--line-2);border-radius:18px;padding:14px 16px;color:var(--muted);font-size:13.5px}
/* 线卡墙 · 剧本卡 */
.wall{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.wc{background:var(--card);border:1px solid var(--line);border-radius:18px;box-shadow:var(--shadow);padding:12px 14px;display:flex;flex-direction:column;gap:6px;min-width:0;position:relative;overflow:hidden}
.wc::before{content:"";position:absolute;left:0;top:0;bottom:0;width:4px;background:var(--k,var(--accent))}
.wc.st-ok{--k:var(--info)} .wc.st-split{--k:var(--warn)} .wc.st-dist{--k:var(--up)} .wc.st-re{--k:var(--teal)}
.wc .h{display:flex;gap:6px;align-items:baseline;flex-wrap:wrap}
.wc .h b{font-size:15.5px;font-weight:800}
.wc .c{font-size:13px;color:var(--ink-2)}
.wc .c i{font-style:normal;font-weight:700;margin-right:4px}
.wc .c i.g{color:var(--up)} .wc .c i.r{color:var(--down)}
.branches{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.branches div{background:var(--card-2);border-radius:12px;padding:8px 10px;font-size:13px;min-width:0}
.branches div b{display:block;font-size:11.5px;color:var(--muted);font-weight:700}
/* 事实 → 对象 → 改动 */
.flow{display:flex;flex-direction:column;gap:12px}
.fl{background:var(--card);border:1px solid var(--line);border-radius:18px;box-shadow:var(--shadow);padding:12px 14px;display:flex;flex-direction:column;gap:6px}
.fl .f{font-weight:700}
.fl .o{display:flex;flex-wrap:wrap;gap:6px;align-items:center;font-size:13px;color:var(--ink-2)}
.fl .o::before{content:"↳ 落到";font-size:11.5px;font-weight:800;color:var(--accent)}
.fl .o span{padding:1px 8px;border-radius:99px;background:var(--card-2);border:1px solid var(--line)}
.fl .x{font-size:13.5px;color:var(--ink-2)}
.fl .x::before{content:"改动 ";font-size:11.5px;font-weight:800;color:var(--accent-2)}
.ba{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.ba div{background:var(--card-2);border-radius:12px;padding:8px 10px;font-size:13px;min-width:0}
.ba div b{display:block;font-size:11.5px;color:var(--muted);font-weight:700}
/* 表格(宽表格各自横滑)· 两条线 */
.tw{background:var(--card);border:1px solid var(--line);border-radius:18px;box-shadow:var(--shadow);overflow-x:auto;-webkit-overflow-scrolling:touch}
table.tb{border-collapse:collapse;width:100%;font-size:13.5px}
table.tb th{font-size:11.5px;color:var(--muted);text-align:left;font-weight:700;padding:9px 12px;background:var(--card-2);border-bottom:1px solid var(--line);white-space:nowrap}
table.tb td{padding:9px 12px;border-bottom:1px solid var(--line);vertical-align:top}
table.tb tr:last-child td{border-bottom:0}
table.tb td.r{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
.lines{background:var(--card);border:1px solid var(--line);border-radius:20px;box-shadow:var(--shadow);padding:14px 12px 10px}
.lines svg{width:100%;height:auto;display:block;overflow:visible}
.lines svg text{font-size:10px;fill:var(--muted);font-family:var(--sans)}
/* 折叠 · 原文 · 页脚 */
details.fd{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:14px 16px}
details.fd>summary{cursor:pointer;list-style:none;display:flex;justify-content:space-between;align-items:center;gap:10px;font-weight:800}
details.fd>summary::-webkit-details-marker{display:none}
details.fd>summary::after{content:"展开";font-size:12px;font-weight:700;color:var(--accent);white-space:nowrap}
details.fd[open]>summary::after{content:"收起"}
details.fd>summary:focus-visible{outline:2px solid var(--accent);outline-offset:4px;border-radius:6px}
details.fd .sm{font-size:12px;color:var(--muted);font-weight:500}
dl{margin:12px 0 0;display:grid;gap:12px}
dt{font-weight:800} dd{margin:2px 0 0;color:var(--ink-2);font-size:14px}
.raw{margin-top:10px;font-size:14px;color:var(--ink-2)}
.raw h1,.raw h2,.raw h3,.raw h4{margin:18px 0 8px;line-height:1.35;color:var(--ink)}
.raw h1{font-size:19px} .raw h2{font-size:17.5px;padding-left:10px;border-left:4px solid var(--accent)} .raw h3{font-size:15.5px} .raw h4{font-size:14.5px}
.raw p{margin:8px 0} .raw ul,.raw ol{padding-left:1.3em;margin:6px 0} .raw li{margin:3px 0}
.raw strong{color:var(--ink)}
.raw code{font:12.5px var(--mono);background:var(--card-2);border:1px solid var(--line);border-radius:6px;padding:1px 5px}
.raw pre{background:var(--card-2);border:1px solid var(--line);border-radius:12px;padding:10px 12px;overflow-x:auto;white-space:pre-wrap;font-size:12.5px;line-height:1.6}
.raw pre code{border:0;background:transparent;padding:0}
.raw blockquote{margin:10px 0;padding:8px 12px;border-left:4px solid var(--accent);background:var(--card-2);border-radius:0 12px 12px 0}
.raw .tw{margin:10px 0;box-shadow:none}
.raw hr{border:0;border-top:1px solid var(--line);margin:16px 0}
.raw .seg{border-left:3px solid var(--line-2);padding-left:12px;margin:16px 0}
.raw .seg>h3{color:var(--accent);font-size:14px;margin-top:4px}
footer.pf{font-size:12px;color:var(--muted);text-align:center}
@media (max-width:600px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}.wall{grid-template-columns:minmax(0,1fr)}}
@media (max-width:430px){
  .date .d{font-size:56px}
  .headline{font-size:17.5px}
  .tl{padding-left:60px}.tl::before{left:47px}.ev .tm{left:-60px;width:42px;font-size:12px}.ev::before{left:-18px}
  .branches,.ba{grid-template-columns:minmax(0,1fr)}
  .row,.ax{grid-template-columns:72px minmax(0,1fr)}
}
"""

# ════════════════════════════════════════ 图标(内联 SVG · 区块标题的渐变方块里)════════════════════════════════════════

ICONS: dict[str, str] = {
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "timeline": '<path d="M6 4v16"/><circle cx="6" cy="7" r="1.6"/><circle cx="6" cy="17" r="1.6"/><path d="M10 7h8M10 17h6"/>',
    "bars": '<path d="M4 20h16"/><path d="M7 16v-5M12 16V7M17 16v-8"/>',
    "bag": '<rect x="3.5" y="7" width="17" height="12.5" rx="2.5"/><path d="M9 7V5.5h6V7"/>',
    "trend": '<path d="M3 17l5-6 4 3 5-7 4 4"/>',
    "chain": '<path d="M9 15l6-6"/><path d="M10.5 6.5l1.8-1.8a4 4 0 0 1 5.7 5.7l-1.8 1.8"/><path d="M13.5 17.5l-1.8 1.8a4 4 0 0 1-5.7-5.7l1.8-1.8"/>',
    "shield": '<path d="M12 3l7 3v5c0 4.5-3 8-7 10-4-2-7-5.5-7-10V6z"/>',
    "flag": '<path d="M5 21V4"/><path d="M5 4h11l-2 4 2 4H5"/>',
    "list": '<path d="M8 6h12M8 12h12M8 18h12"/><circle cx="4" cy="6" r="1"/><circle cx="4" cy="12" r="1"/><circle cx="4" cy="18" r="1"/>',
    "scale": '<path d="M12 4v16M5 20h14"/><path d="M5 8l-3 6h6zM19 8l-3 6h6z"/><path d="M5 8h14"/>',
    "eye": '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "check": '<path d="M5 12l4 4 10-10"/>',
    "tool": '<path d="M14 7a4 4 0 0 0-5.5 5.2L3 17.7 6.3 21l5.5-5.5A4 4 0 0 0 17 10l-3 1-1-1z"/>',
    "book": '<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/><path d="M8 7h7"/>',
    "wave": '<path d="M3 12c2-4 4-4 6 0s4 4 6 0 4-4 6 0"/>',
}

_md = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])


def _image_as_text(self: Any, tokens: Any, idx: int, options: Any, env: Any) -> str:
    """markdown 图片一律不出 `<img>`(网页单文件 · 不连外网 · 不引外部图片 · 评审 12-04 S-8)⇒ 退成一行文字(替代文字 + 地址照登 · 不删)."""
    t = tokens[idx]
    alt = "".join(str(c.content) for c in (t.children or [])) or str(t.content or "")
    src = str(t.attrGet("src") or "")
    return f'<span class="mut">〔图片不加载:{esc(alt) or "—"} · {esc(src)}〕</span>'


_md.add_render_rule("image", _image_as_text)
_TABLE_RE = re.compile(r"<table>(.*?)</table>", re.DOTALL)
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")


def esc(v: Any) -> str:
    return html.escape("" if v is None else str(v), quote=True)


def md_html(text: str) -> str:
    """终稿 markdown → HTML(原文 HTML 转义 · 宽表格包一层横滑)."""
    out = _md.render(text or "")
    return _TABLE_RE.sub(
        lambda m: f'<div class="tw"><table class="tb">{m.group(1)}</table></div>', out
    )


def inline_md(text: str) -> str:
    """一句话里的 `**粗体**` ⇒ 划重点(先转义 · 再标记)· 其余原样."""
    return _BOLD_RE.sub(lambda m: f"<em>{m.group(1)}</em>", esc(text))


def _f(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def signed(v: Any, nd: int = 2, unit: str = "%") -> str:
    """带号的涨跌(颜色配正负号 · 涨红跌绿)· 没数「—」."""
    x = _f(v)
    if x is None:
        return '<span class="mut">—</span>'
    if x > 0:
        return f'<span class="num up">+{x:,.{nd}f}{unit}</span>'
    if x < 0:
        return f'<span class="num down">−{abs(x):,.{nd}f}{unit}</span>'
    return f'<span class="num">{0:.{nd}f}{unit}</span>'


def num(v: Any, nd: int = 2, unit: str = "") -> str:
    x = _f(v)
    return (
        '<span class="mut">—</span>' if x is None else f'<span class="num">{x:,.{nd}f}{unit}</span>'
    )


# ════════════════════════════════════════ 零件 ════════════════════════════════════════


def hero(
    *,
    over_left: str,
    over_tag: str,
    date_big: str,
    weekday: str,
    sub: str,
    headline: str | None,
    headline_missing: str,
    chips: Sequence[tuple[str, str, str]] = (),
    headline_note: str | None = None,
) -> str:
    """极光页头:上沿(任务 · 场次 / 标签)· 大号日期 · 一句结论(关键短语划重点)· 出处小字 · 状态签(带发光小圆点).

    `headline_note`:那句结论不是终稿「一分钟看懂 · 一句话」时的出处(如「取自首屏①」)⇒ 结论下面印一行小字(评审 12-04 M-1)。
    """
    hl = (
        f'<p class="headline">{inline_md(headline)}</p>'
        + (f'<p class="hsrc">{esc(headline_note)}</p>' if headline_note else "")
        if headline
        else f'<p class="headline miss">{esc(headline_missing)}</p>'
    )
    ch = "".join(
        f'<span class="hchip" style="--c:{esc(color)}"><i></i>{esc(label)} <b>{esc(value)}</b></span>'
        for label, value, color in chips
    )
    return (
        '<header class="hero"><div class="in">'
        f'<div class="over"><span>{esc(over_left)}</span><span class="tag">{esc(over_tag)}</span></div>'
        f'<div class="date"><div class="d num">{esc(date_big)}</div><div class="w"><b>{esc(weekday)}</b>'
        f'<span class="num">{esc(sub)}</span></div></div>'
        f"{hl}" + (f'<div class="hchips">{ch}</div>' if ch else "") + "</div></header>"
    )


#: 页头状态签的发光色(固定几种 · 语义同卡片)
CHIP_UP, CHIP_DOWN, CHIP_WARN, CHIP_ACC, CHIP_PINK = (
    "#ff8a5c",
    "#4fd6a8",
    "#ffd27a",
    "#b9b2ff",
    "#ff7aa8",
)


def kpis(cells: Sequence[tuple[str, str, str, str]]) -> str:
    """浮起的数字格:(小灰字标题, 数字 HTML, 下面一行小字, 渐变类 g-up / g-down / g-acc / g-warn / '')."""
    out = []
    for label, value_html, sub, cls in cells:
        out.append(
            f'<div class="kpi"><div class="l">{esc(label)}</div><div class="v num {esc(cls)}">{value_html}</div>'
            f'<div class="s">{esc(sub)}</div></div>'
        )
    return f'<div class="kpis">{"".join(out)}</div>' if out else ""


def section(
    title: str, icon: str, body: str, *, hint: str | None = None, sid: str | None = None
) -> str:
    """一块:渐变方块图标 + 粗标题 + 右侧小字 + 内容."""
    svg = f'<svg viewBox="0 0 24 24">{ICONS.get(icon, ICONS["list"])}</svg>'
    h = f'<span class="hint">{esc(hint)}</span>' if hint else ""
    idattr = f' id="{esc(sid)}"' if sid else ""
    return (
        f'<section aria-label="{esc(title)}"{idattr}><div class="bh"><span class="badge">{svg}</span>'
        f"<h2>{esc(title)}</h2>{h}</div>{body}</section>"
    )


def brief(rows: Sequence[tuple[str, str | None]], *, missing: str) -> str:
    """一分钟看懂:每行(键, 原文一句)· 原文没有那一段 ⇒ 印 `missing`(不自己编)."""
    out = []
    for k, t in rows:
        if t:
            out.append(
                f'<div class="r"><span class="k">{esc(k)}</span><p class="t">{inline_md(t)}</p></div>'
            )
        else:
            out.append(
                f'<div class="r"><span class="k">{esc(k)}</span><p class="t miss">{esc(missing)}</p></div>'
            )
    return f'<div class="brief">{"".join(out)}</div>'


def say(text: str | None, *, missing: str | None = None) -> str:
    """每块下面一条「说明」浅底条(原文那一句 · 没有 ⇒ 缺省不出或印 missing)."""
    if text:
        return f'<p class="say">{inline_md(text)}</p>'
    return f'<p class="say miss">{esc(missing)}</p>' if missing else ""


def timeline(events: Sequence[Mapping[str, str]]) -> str:
    """一场的时间线:每个事件 {tm, cls(b 买 / s 卖 / n 中性 / w 风险), what(HTML), extra(HTML · 可空)}."""
    out = [
        f'<div class="ev {esc(e.get("cls") or "n")}"><span class="tm">{esc(e.get("tm") or "—")}</span>'
        f'<p class="what">{e.get("what") or ""}</p>{e.get("extra") or ""}</div>'
        for e in events
    ]
    return f'<div class="tl">{"".join(out)}</div>'


def pill(text: str, kind: str = "pn") -> str:
    return f'<span class="pill {esc(kind)}">{esc(text)}</span>'


def ticket(
    *,
    name: str,
    code: str,
    pill_html: str,
    side: str,
    trio: Sequence[tuple[str, str]],
    whys: Sequence[tuple[str, str]] = (),
    gauge_html: str = "",
) -> str:
    """成交票:票名 · 代码 · 状态签 · 三格数字(一块浅底)· 怎么进 / 谁在推 · 止损量尺."""
    k = {"buy": "kb", "sell": "ks", "warn": "kw"}.get(side, "ka")
    tr = "".join(f"<div><span>{esc(a)}</span><b>{b}</b></div>" for a, b in trio)
    wy = "".join(f'<p class="why"><i>{esc(a)}</i>{b}</p>' for a, b in whys if b)
    return (
        f'<div class="card {k}"><div class="ch"><span class="nm">{esc(name)}</span><span class="cd">{esc(code)}</span>{pill_html}</div>'
        + (f'<div class="trio">{tr}</div>' if tr else "")
        + wy
        + gauge_html
        + "</div>"
    )


#: 止损量尺满刻度(入场往下 25%)
GAUGE_FULL_PCT = 25.0


def gauge(entry: Any, structure: Any, disaster: Any, atr_pct: Any) -> str:
    """止损量尺:入场在右端,结构止损(橙)· 灾难止损(红)按真实距离画 · 金色斜纹 = 一个日波幅 · 满刻度 −25%(超出贴左端并照印真值)."""
    e = _f(entry)
    if e is None or e <= 0:
        return ""
    s, d, a = _f(structure), _f(disaster), _f(atr_pct)

    def dist(px: float | None) -> float | None:
        return None if px is None else (e - px) / e * 100.0

    ds, dd = dist(s), dist(d)
    if ds is None and dd is None:
        return ""

    def right(p: float) -> float:
        return round(max(0.0, min(p, GAUGE_FULL_PCT)) / GAUGE_FULL_PCT * 100.0, 1)

    track = ['<div class="track">']
    if a is not None and a > 0:
        track.append(f'<span class="zone" style="width:{right(a)}%"></span>')
    if dd is not None:
        track.append(f'<span class="pin dis" style="right:{right(dd)}%"></span>')
    if ds is not None:
        track.append(f'<span class="pin st" style="right:{right(ds)}%"></span>')
    track.append('<span class="pin en"></span></div>')
    leg = []
    if s is not None and ds is not None:
        leg.append(
            f'<span class="l-st">结构止损 <b class="num">{s:g}</b> <b class="num warn">−{ds:.2f}%</b></span>'
        )
    if a is not None:
        leg.append(f'<span class="l-z">一个日波幅 <b class="num">{a:.1f}%</b></span>')
    if d is not None and dd is not None:
        leg.append(
            f'<span class="l-dis">灾难止损 <b class="num">{d:g}</b> <b class="num">−{dd:.2f}%</b></span>'
        )
    return f'<div class="gauge">{"".join(track)}<div class="legend">{"".join(leg)}</div></div>'


def cmp_bars(rows: Sequence[tuple[str, Any, str]], *, unit: str = "%") -> str:
    """第一把尺横条:每行(名, 值, 类 'self' / 'ref')· 0 线按正负自动放 · 涨红跌绿带号 · 缺值印「没有这一段的数」."""
    vals = [v for _k, v, _c in rows if _f(v) is not None]
    if not vals:
        return '<div class="empty">这一段今天没有能比的数</div>'
    lo = min(0.0, *[float(v) for v in vals])
    hi = max(0.0, *[float(v) for v in vals])
    span = (hi - lo) or 1.0
    zero = (0.0 - lo) / span * 100.0
    out = ['<div class="cmp">']
    for k, v, cls in rows:
        x = _f(v)
        if x is None:
            out.append(
                f'<div class="row"><span class="k">{esc(k)}</span><div class="cbar"><span class="val mut" '
                'style="left:0;font-weight:600">没有这一段的数</span></div></div>'
            )
            continue
        a, b = sorted(((0.0 - lo) / span * 100.0, (x - lo) / span * 100.0))
        fcls = "fill" + ("" if cls == "self" and x >= 0 else " dn" if cls == "self" else " nt")
        # 条够长 ⇒ 数字写在条里(白字 · 右端对齐);不够长 ⇒ 写在条尾外侧(不压出卡片右沿)
        lab = (
            f'<span class="val in" style="right:{100.0 - b:.1f}%">{signed(x, 2, unit)}</span>'
            if (b - a) >= 38.0 and fcls != "fill nt"
            else f'<span class="val" style="left:{min(b, 64.0):.1f}%">{signed(x, 2, unit)}</span>'
        )
        out.append(
            f'<div class="row"><span class="k">{esc(k)}</span><div class="cbar">'
            f'<span class="zero" style="left:{zero:.1f}%"></span>'
            f'<span class="{fcls}" style="left:{a:.1f}%;width:{max(b - a, 0.6):.1f}%"></span>'
            f"{lab}</div></div>"
        )
    out.append(
        f'<div class="ax"><span></span><div class="num"><span>{lo:+.1f}{unit}</span><span>0</span><span>{hi:+.1f}{unit}</span></div></div>'
    )
    out.append("</div>")
    return "".join(out)


def items(rows: Sequence[Mapping[str, Any]], *, empty: str) -> str:
    """列表卡:每行 {name, code, pill_html, meta: [(标签, 值 HTML)], extra(HTML), meter(0~100)}."""
    if not rows:
        return f'<div class="empty">{esc(empty)}</div>'
    out = []
    for r in rows:
        meta = "".join(f"<span>{esc(a)} <b>{b}</b></span>" for a, b in r.get("meta") or [])
        mt = _f(r.get("meter"))
        out.append(
            f'<div class="it"><span class="n">{esc(r.get("name"))}'
            + (f'<span class="cd">{esc(r.get("code"))}</span>' if r.get("code") else "")
            + f"</span>{r.get('pill_html') or ''}"
            + (
                f'<div class="meter"><span style="width:{max(0.0, min(mt, 100.0)):.0f}%"></span></div>'
                if mt is not None
                else ""
            )
            + (f'<div class="m">{meta}</div>' if meta else "")
            + (f'<div class="x">{r["extra"]}</div>' if r.get("extra") else "")
            + "</div>"
        )
    return f'<div class="list">{"".join(out)}</div>'


#: 线状态 → 线卡左条颜色类
STATE_CLASS: dict[str, str] = {
    "正常": "st-ok",
    "待分流": "st-split",
    "派发确认": "st-dist",
    "再吸筹": "st-re",
}
STATE_PILL: dict[str, str] = {"正常": "pi", "待分流": "pw", "派发确认": "pb", "再吸筹": "ps"}


def wall(cards: Sequence[Mapping[str, Any]], *, empty: str) -> str:
    """线卡墙:每条线一张小卡 {name, kind, state, strong, bad, note}."""
    if not cards:
        return f'<div class="empty">{esc(empty)}</div>'
    out = []
    for c in cards:
        st = str(c.get("state") or "")
        out.append(
            f'<div class="wc {STATE_CLASS.get(st, "")}"><div class="h"><b>{esc(c.get("name"))}</b>'
            + (f'<span class="cd">{esc(c.get("kind"))}</span>' if c.get("kind") else "")
            + (pill(st, STATE_PILL.get(st, "pn")) if st else "")
            + "</div>"
            + (
                f'<p class="c"><i class="g">强</i>{esc(c.get("strong"))}</p>'
                if c.get("strong")
                else ""
            )
            + (f'<p class="c"><i class="r">坏</i>{esc(c.get("bad"))}</p>' if c.get("bad") else "")
            + (f'<p class="c mut">{esc(c.get("note"))}</p>' if c.get("note") else "")
            + "</div>"
        )
    return f'<div class="wall">{"".join(out)}</div>'


def branches(rows: Sequence[tuple[str, str]]) -> str:
    """次日预期表三支(超预期 / 符合 / 不及)."""
    return (
        '<div class="branches">'
        + "".join(f"<div><b>{esc(a)}</b>{esc(b)}</div>" for a, b in rows)
        + "</div>"
    )


def flow(rows: Sequence[Mapping[str, Any]], *, empty: str) -> str:
    """事实 → 对象 → 改动:每行 {fact, objects: [...], change}."""
    if not rows:
        return f'<div class="empty">{esc(empty)}</div>'
    out = []
    for r in rows:
        objs = "".join(f"<span>{esc(o)}</span>" for o in r.get("objects") or [])
        out.append(
            f'<div class="fl"><p class="f">{esc(r.get("fact"))}</p>'
            + (f'<p class="o">{objs}</p>' if objs else "")
            + (f'<p class="x">{esc(r.get("change"))}</p>' if r.get("change") else "")
            + "</div>"
        )
    return f'<div class="flow">{"".join(out)}</div>'


def before_after(before: str, after: str, *, a: str = "改之前", b: str = "改之后") -> str:
    return f'<div class="ba"><div><b>{esc(a)}</b>{esc(before)}</div><div><b>{esc(b)}</b>{esc(after)}</div></div>'


def table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    right: Iterable[int] = (),
    empty: str = "(没有行)",
) -> str:
    """表格(宽了各自横滑)· 单元格是已转义的 HTML · `right` = 右对齐的列号."""
    if not rows:
        return f'<div class="empty">{esc(empty)}</div>'
    rs = set(right)
    th = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = "".join(
        "<tr>"
        + "".join(f"<td{' class=r' if i in rs else ''}>{c}</td>" for i, c in enumerate(r))
        + "</tr>"
        for r in rows
    )
    return f'<div class="tw"><table class="tb"><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'


def two_lines(points: Sequence[tuple[str, Any, Any]], *, a: str, b: str) -> str:
    """两条线(周会:权益 vs 中证1000 · 累计 %)· 内联 SVG · 图下照印同值表(图有表孪生)."""
    pts = [(x, _f(y1), _f(y2)) for x, y1, y2 in points]
    ys = [y for _x, y1, y2 in pts for y in (y1, y2) if y is not None]
    if len(pts) < 2 or not ys:
        return '<div class="empty">这一段今天没有能画的数</div>'
    lo, hi = min(0.0, *ys), max(0.0, *ys)
    span = (hi - lo) or 1.0
    w, h, pad = 320.0, 120.0, 14.0

    def xy(i: int, y: float) -> str:
        return f"{pad + i * (w - 2 * pad) / (len(pts) - 1):.1f},{h - pad - (y - lo) / span * (h - 2 * pad):.1f}"

    def path(idx: int) -> str:
        seg = [xy(i, p[idx]) for i, p in enumerate(pts) if p[idx] is not None]  # type: ignore[arg-type]
        return " ".join(seg)

    zero_y = h - pad - (0 - lo) / span * (h - 2 * pad)
    svg = (
        f'<svg viewBox="0 0 {w:.0f} {h:.0f}" role="img" aria-label="{esc(a)} 与 {esc(b)}">'
        f'<line x1="{pad}" x2="{w - pad}" y1="{zero_y:.1f}" y2="{zero_y:.1f}" stroke="var(--line-2)" stroke-dasharray="3 3"/>'
        f'<polyline fill="none" stroke="var(--accent)" stroke-width="2.4" points="{path(1)}"/>'
        f'<polyline fill="none" stroke="var(--muted)" stroke-width="1.8" stroke-dasharray="5 4" points="{path(2)}"/>'
        f'<text x="{pad}" y="10">{esc(a)}(实线)· {esc(b)}(虚线)</text></svg>'
    )
    rows = [[esc(x), signed(y1), signed(y2)] for x, y1, y2 in pts]
    return f'<div class="lines">{svg}</div>' + table(["日", a, b], rows, right=(1, 2))


def fold(summary: str, body: str, *, sub: str | None = None, open_: bool = False) -> str:
    s = f"<span>{esc(summary)}{f'<br><span class=sm>{esc(sub)}</span>' if sub else ''}</span>"
    return f'<details class="fd"{" open" if open_ else ""}><summary>{s}</summary>{body}</details>'


def glossary(terms: Sequence[tuple[str, str]]) -> str:
    if not terms:
        return ""
    body = "<dl>" + "".join(f"<dt>{esc(t)}</dt><dd>{esc(d)}</dd>" for t, d in terms) + "</dl>"
    return fold("名词小抄", body)


def page(*, title: str, hero_html: str, main_html: str, footer_text: str) -> str:
    """整页(单文件 · 无脚本 · 无外链)."""
    return (
        '<!doctype html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
        f"<title>{esc(title)}</title>\n<style>{PAGE_CSS}</style>\n</head>\n<body>\n"
        f'{hero_html}\n<main class="in">\n{main_html}\n<footer class="pf">{esc(footer_text)}</footer>\n</main>\n</body>\n</html>\n'
    )


# ════════════════════════════════════════ 版面自检(用例与渲染末端共用)════════════════════════════════════════

_PX_WIDTH_RE = re.compile(r"(?<![-\w])(min-width|width)\s*:\s*(\d+(?:\.\d+)?)px")


def wide_fixed_blocks(doc: str, *, limit: float = 430.0) -> list[str]:
    """页面里固定宽度 > `limit` 像素的块(内联 style 与样式表都查 · `max-width` 不算)· 空 = 430 宽度不会被它撑出横向滚动."""
    bad: list[str] = []
    for m in _PX_WIDTH_RE.finditer(doc):
        if float(m.group(2)) > limit:
            start = max(0, m.start() - 40)
            bad.append(doc[start : m.end() + 5].replace("\n", " "))
    return bad


__all__ = [
    "CHIP_ACC",
    "CHIP_DOWN",
    "CHIP_PINK",
    "CHIP_UP",
    "CHIP_WARN",
    "GAUGE_FULL_PCT",
    "ICONS",
    "PAGE_CSS",
    "before_after",
    "branches",
    "brief",
    "cmp_bars",
    "esc",
    "flow",
    "fold",
    "gauge",
    "glossary",
    "hero",
    "inline_md",
    "items",
    "kpis",
    "md_html",
    "num",
    "page",
    "pill",
    "say",
    "section",
    "signed",
    "table",
    "ticket",
    "timeline",
    "two_lines",
    "wall",
    "wide_fixed_blocks",
]
