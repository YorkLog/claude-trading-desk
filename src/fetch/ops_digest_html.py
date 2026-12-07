"""运维日报的 HTML 载体 + 摘要卡(0-LLM · 2026-09-23 · 用户:(略)).

## 它治什么

18:20 运维日报 09-19 起按「≤60 行 ∧ ≤3600 字」分卡送(治 `lines[:60]` 静默截断),09-23 实测
**535 行 / 3.2 万字 ⇒ 11 张卡 × 单聊 + 群镜像 = 22 条消息**,两分钟内连发。人在手机上要在
11 张卡里找「今天到底哪里红了」—— 而红的那几行散在第 4 / 7 / 9 张里,和几十条「盘中涨停池 · 14:52」
重印混在一起。**载体收敛(DEC-171 决议 7)做到了「一行不丢」,但没做到「一眼看清」。**

## 现在怎么送(一份日报 = 一张摘要卡 + 一份 HTML 附件)

1. `render_digest` 照旧产 `lines`(全部读方 / 单测 / 措辞不动);
2. `parse_sections` 把 lines 按段切开、逐段判严重度(🔴 / ⚠️ / ✅);
3. `render_html` 渲染成**自包含 HTML** —— 2026-09-28 起与终稿同一套设计层(`final_design` + `dash_kit` ·
   DEC-255 推广 · 明暗双轨 · 零外部依赖 · 手机端表格卡片化 · 唯一的 `<script data-ci="enhance">` 只做增强):
   渐变页头(日期 / 窗口 / 严重度 / 段行数 / 生成时刻)→ 读数行(需处置 / 观察 / 正常段数 · 运维告警 ·
   业务卡投递 · errors.db · 未送达未核 —— **只用本函数入参与 `parse_sections` / `group_alerts` 已算出的数**)→
   吸顶工具条(搜索 · 按严重度筛选 · 目录带红黄绿点)→ A「今天要处置的」/ B「观察」清单(每条链到对应段)→
   C 全文(每段一张卡 · 日报原顺序 · 红 / 黄段展开、绿段折叠 —— 折叠 ≠ 不可达 · DEC-171 决议 12);
   【告警】段改从台账结构渲染:运维族全文(它们没有独立卡,这里是唯一出口)·
   业务卡族记投递账(每张已独立送达 · 这里只答「送到没有」)· 日报自身一行;
4. `summary_card_lines` 产**一张**卡的正文:需处置清单 / 观察 / 运维告警 / 业务卡投递账 / 一眼读数;
5. `ops_digest._push`:先写盘 `var/ops_digest/ops-digest-<日>.html` → 上传拿 file_key →
   **拿到 file_key 才推摘要卡** → 发文件消息;任一步失败 ⇒ **回落 09-19 的分卡路径**(一行不丢)。

## 三条不变量(单测钉死)

- **HTML 含 `lines` 的每一行**(`test_html_contains_every_line`)—— 换载体不是换内容;
- **未知告警键默认按运维族全文印**(观测层默认朝多报偏 · 业务卡族是显式白名单,住 `alerts._BUSINESS_CARD_PREFIXES`);
- **附件失败 ⇒ 分卡回落**,摘要卡绝不单独到达(否则「全文在附件里」那句就是截断)。

红线自证:红线 7/8 —— 0 LLM 纯函数渲染;红线 9 / v7.1 铁律 3/5 —— 不按数量截断,折叠一键可达。
"""

from __future__ import annotations

import html as _html
import re
from dataclasses import dataclass, field
from datetime import date as date_type
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

from src.feishu.alerts import _BUSINESS_CARD_PREFIXES, _DIGEST_ONLY_PREFIXES
from src.feishu.dash_kit import Row, filter_chips, kpi, kpi_row, section, table
from src.feishu.final_design import DESIGN_CSS, DESIGN_JS, chip, esc, label_tables

ROOT = Path(__file__).resolve().parents[2]
#: HTML 落盘目录(`var/` 整目录 gitignore · 本机可达 · 附件失败时这份仍在)
OUT_DIR = ROOT / "var" / "ops_digest"
_CN = ZoneInfo("Asia/Shanghai")

Severity = Literal["red", "amber", "ok", "none"]
_SEV_RANK: dict[str, int] = {"red": 3, "amber": 2, "ok": 1, "none": 0}
_SEV_LABEL: dict[str, str] = {"red": "🔴", "amber": "⚠️", "ok": "✅", "none": "·"}

#: `render_digest` 用来分段的横线(常与段头同在一个 list 元素里:`"──────────\\n【…】"`)
SEP = "──────────"

#: 没有横线也不以【开头的独立段头(各 append 段渲染器的首行前缀 · 见 `ops_digest.run_ops_digest`)。
#  认不出的新段会并进上一段 —— 一行不丢,只是分组粗一点;补一条前缀即可。
_HEAD_PREFIXES: tuple[str, ...] = (
    "🌙",  # night_chain_status
    "⚖️ 候选面机械核",  # court_face_check(随夜链段来)
    "**📡 机会捕获对账",  # opportunity_audit_job
    "🚩 红旗门覆盖",  # redflag coverage
    "📉 E1",  # e1_gap_fade
    "📋 非标审计意见",  # audit opinion
    "🔴 生产 `stocks`",  # universe hygiene
    "🔁 **主线名单轮换",  # key_stock_rotation
    "存活核 ",  # plan_survival digest_line
    "哨兵卡一兜底 ",  # sentinel_guard digest_line(`council_watchdog.read_sentinel_guard_receipt` 的行头)
    "预案探针",  # plan_probes(三项全 0)
    "🔴 **预案探针",  # plan_probes(待办 / 没查成)
    # 台账 #1236:这两段绿着以【…】开头能认出来,红 / 黄着以「🔴 / ⚠️ + 【…】」开头却认不出 ⇒ 并进上一段
    # (红黄色记到上一段名下,自己那一段当天凭空消失 ⇒ 段级恒绿判据看不见它真的红过)
    "🔴 【技能插件】",  # sandbox_skill_drift.drift_lines(三方不一致)
    "⚠️ 【技能插件】",  # 同上(本格判不出)
    "🔴 【静默面】",  # ops_digest._silent_swallow_lines(仪表自己失败了)
    "🔴🔴 **持仓保护面",  # unguarded positions
    "🕐 **夜链时间戳",  # clock drift
    "🔴 **ckpt 日期",  # date semantics
    "🔴 **STALE_SUMMARY",
    "⚠️ 夜链状态段",
    "⚠️ 证据包输入覆盖段",
    "⚠️ E1 高开走弱段",
    "⚠️ 宇宙口径体检",
    "⚠️ 非标审计意见段",
    "⚠️ 存活核回执缺",
    # 哨兵卡一兜底的三种 ⚠️ 行头都认:「回执缺 digest_line」(ops_digest)· 「{日期} 回执读不出」(council_watchdog)·
    # 「回执读口异常」(ops_digest)—— 原前缀只写「回执缺」,后两种并进上一段(评审建议 5 · 2026-11-24)
    "⚠️ 哨兵卡一兜底",
)

#: 判「运维族告警」自身严重度用的前缀(键级 · 与台账 urgency / 未送达数并用)
_RED_OPS_PREFIXES: tuple[str, ...] = (
    "job_fail",
    "data_source:",
    "pg_unreachable",
    "scheduler_dead",
)
_AMBER_OPS_PREFIXES: tuple[str, ...] = ("job_soft_fail",)
#: 同一 key 当日重复到几次算「重复噪声」—— 与 `ops_digest.REPEAT_NOISE_N` 同义;这里不 import 那边
#  (那边 import 本模块,反向引用会成环),值由 `ops_digest` 调用时传入,此处只是默认。
_REPEAT_N_DEFAULT = 3


# ════════════════════════════════════════════════════════════════
# 1 · 行 → 段(纯函数)
# ════════════════════════════════════════════════════════════════


@dataclass
class Section:
    """日报的一段:段头 + 段内行 + 严重度 + 锚点."""

    title: str  # 显示名(去掉【】/ markdown / 横线)
    head: str  # 段头原文(不含横线)
    lines: list[str] = field(default_factory=list)  # 段内行(原样 · 不含段头)
    severity: str = "none"
    key: str = ""  # 锚点 id(sec-N)

    @property
    def all_lines(self) -> list[str]:
        return [self.head, *self.lines]


def _flatten(lines: list[str]) -> list[str]:
    """一个 list 元素可能内含 `\\n`(段头常与横线同元素 · playbook 段多行)⇒ 先拆成真正的行."""
    out: list[str] = []
    for raw in lines:
        for ln in str(raw).split("\n"):
            out.append(ln)
    return out


def _strip_md(s: str) -> str:
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"`([^`]*)`", r"\1", s)
    return s.strip()


def _display_title(head: str) -> str:
    """段头 → 目录里的短名:【…】取括号内;否则取 markdown 剥掉后的首段(到 ` · ` / `(` / `:` 为止)."""
    m = re.match(r"^\s*(?:🔴🔴|🔴|⚠️)?\s*\*?\*?【([^】]+)】", head)
    if m:
        return re.sub(r"^[^\w一-鿿]+", "", m.group(1)).strip() or m.group(1).strip()
    t = _strip_md(head)
    # 开头的标记 / 图标(🔴🔴 ⚠️ 🌙 📡 ⚖️ 📉 …)不进段名:颜色归红黄绿点,目录与摘要卡只留字
    t = re.sub(r"^[^\w\u4e00-\u9fff]+", "", t).strip()
    cut = len(t)
    for sep in (" · ", "(", "(", ":", "—"):
        i = t.find(sep)
        if 0 < i < cut:
            cut = i
    t = t[:cut]
    return t.strip()[:28] or "(未命名段)"


def line_severity(s: str) -> str:
    """一行的严重度:🔴 / ❌ / ⛔ ⇒ red · ⚠️ / 🟠 / 🕓 ⇒ amber · ✅ / 🟢 ⇒ ok · 其余 none.

    同一行几种都有时取最重(🔴 **持仓保护面 …** 后面跟着 ✅ 也是红)。
    """
    if any(m in s for m in ("🔴", "❌", "⛔")):
        return "red"
    if any(m in s for m in ("⚠️", "🟠", "🕓")):
        return "amber"
    if any(m in s for m in ("✅", "🟢")):
        return "ok"
    return "none"


def _is_head(line: str, prev_was_sep: bool) -> bool:
    if not line or line[0] in "　 \t│":
        return False
    s = line.lstrip()
    if not s:
        return False
    if prev_was_sep:
        return True
    if s.startswith("【"):
        return True
    return s.startswith(_HEAD_PREFIXES)


def parse_sections(lines: list[str]) -> list[Section]:
    """把 `render_digest` 的行切成段 · 一行不丢(段头行也在段里)· 严重度取段内最重."""
    sections: list[Section] = []
    cur: Section | None = None
    prev_sep = False
    for ln in _flatten(lines):
        if ln.strip() == SEP:
            prev_sep = True
            continue
        if not ln.strip():
            continue
        if cur is None or _is_head(ln, prev_sep):
            cur = Section(title=_display_title(ln), head=ln)
            sections.append(cur)
        else:
            cur.lines.append(ln)
        prev_sep = False
    for i, sec in enumerate(sections, start=1):
        sec.key = f"sec-{i}"
        worst = "none"
        for ln in sec.all_lines:
            sv = line_severity(ln)
            if _SEV_RANK[sv] > _SEV_RANK[worst]:
                worst = sv
        sec.severity = worst
    return sections


# ════════════════════════════════════════════════════════════════
# 2 · 告警键三分(self / ops / business)
# ════════════════════════════════════════════════════════════════

AlertClass = Literal["self", "ops", "business"]


def classify_alert_key(key: str) -> AlertClass:
    """日报自身 → 业务卡族(显式白名单)→ 运维族(digest_only 名单 · 唯一出口)→ **默认运维族**.

    🔴 DEC-287 L11(2026-10-13):业务白名单先判 —— `trigger_reminder`(久未触发腿 · 投资读数)/
    `exec_cap_demoted`(上限降级)同在 digest_only 名单里,先判 digest 会把它们当运维告警逐条全文印,
    10-13「运维告警 24h · 23 类」里 18 类是业务卡(`intraday_fact` 漏登)。两张表其余前缀互不相交(测试钉住)。
    """
    k = str(key or "")
    if k.startswith("ops_digest"):
        return "self"
    if k.startswith(_BUSINESS_CARD_PREFIXES):
        return "business"
    if k.startswith(_DIGEST_ONLY_PREFIXES):
        return "ops"
    return "ops"


def family_of(key: str) -> str:
    """`limit_watch:2026-09-23:1452` → `limit_watch` · `card:A:📡 …` → `card:A`."""
    k = str(key or "")
    parts = k.split(":")
    if parts[0] == "card" and len(parts) >= 2:
        return f"card:{parts[1]}"
    return parts[0]


def fmt_time(v: Any) -> str:
    if isinstance(v, datetime):
        try:
            return v.astimezone(_CN).strftime("%H:%M")
        except Exception:  # noqa: BLE001 · naive datetime
            return v.strftime("%H:%M")
    return str(v or "")[:16]


def _n(a: dict[str, Any], k: str) -> int:
    v = a.get(k)
    return int(v) if v is not None else 0


def group_alerts(alerts: list[dict[str, Any]]) -> dict[str, Any]:
    """台账聚合行(`ops_digest.read_alerts` 的输出)→ {self, ops, business}.

    `business[fam]` = {fam, label, n, keys, sent, digest_only, queued, undelivered, first, last, last_title}
    —— label 取最后一张标题的第一段(「🔥 盘中涨停池」),键名是英文,标题才是人看的。
    """
    out: dict[str, Any] = {"self": [], "ops": [], "business": {}}
    for a in alerts:
        cls = classify_alert_key(a.get("alert_key", ""))
        if cls == "business":
            fam = family_of(a.get("alert_key", ""))
            b = out["business"].setdefault(
                fam,
                {
                    "fam": fam,
                    "label": "",
                    "n": 0,
                    "keys": 0,
                    "sent": 0,
                    "digest_only": 0,
                    "queued": 0,
                    "routed": 0,
                    "undelivered": 0,
                    "first": None,
                    "last": None,
                    "last_title": "",
                    "items": [],
                },
            )
            n = _n(a, "n")
            b["n"] += n
            b["keys"] += 1
            b["digest_only"] += _n(a, "n_digest_only")
            b["queued"] += _n(a, "n_queued")
            b["routed"] += _n(a, "n_routed")  # DEC-287 G-1 · 面板 / 文件档(不推飞书 · 不是失败)
            b["undelivered"] += _n(a, "n_undelivered")
            # sent = 台账没细分时按「总 − 三类非 sent」推;`read_alerts` 带 n_sent 时直接用
            b["sent"] += (
                _n(a, "n_sent")
                if a.get("n_sent") is not None
                else max(
                    n
                    - _n(a, "n_digest_only")
                    - _n(a, "n_queued")
                    - _n(a, "n_undelivered")
                    - _n(a, "n_routed"),
                    0,
                )
            )
            la, fa = a.get("last_at"), a.get("first_at") or a.get("last_at")
            if b["last"] is None or (la is not None and str(la) > str(b["last"])):
                b["last"] = la
                b["last_title"] = str(a.get("last_title") or "")
            if b["first"] is None or (fa is not None and str(fa) < str(b["first"])):
                b["first"] = fa
            if not b["label"] and a.get("last_title"):
                b["label"] = str(a["last_title"]).split(" · ")[0].strip()[:24]
            b["items"].append(a)
        else:
            out[cls].append(a)
    for b in out["business"].values():
        if not b["label"]:
            b["label"] = b["fam"]
        b["items"].sort(key=lambda x: str(x.get("last_at") or ""))
    return out


def ops_alert_severity(a: dict[str, Any], *, repeat_n: int = _REPEAT_N_DEFAULT) -> str:
    """运维族告警自身的严重度:未送达 / 硬崩溃族 / 标题带 🔴 ❌ ⛔ ⇒ red;软失败族 / 当日重复 / 标题带 ⚠️ 🟠 🕓 ⇒ amber.

    ⚠️ 刻意不看台账 `urgency`:调用方给 urgency 太随手(§2.B 立项时 14 天 urgent 卡 220 张 · 真执行卡 1 张),
    按它判会把 daily_fetch_health「ok 7 / fail 0」也标红 —— 标题里的标记才是渲染方自己的判断。
    🔴 标题标记与 `line_severity` 同一套(2026-09-28 对齐):此前只认 🔴 / ⚠️,而 P0「⛔ Cowork 槽未起跑」
       「⛔ job 漏登 · 193 个模块永不 fire」在本段被当成无标记(灰卡 · 14 行正文还被折起),
       同一页的「今天要处置的」清单却按 `line_severity` 把它们列成红 —— 同一条告警一页两种颜色。
    """
    key = str(a.get("alert_key") or "")
    title_sev = line_severity(str(a.get("last_title") or ""))
    if _n(a, "n_undelivered") or key.startswith(_RED_OPS_PREFIXES) or title_sev == "red":
        return "red"
    if key.startswith(_AMBER_OPS_PREFIXES) or _n(a, "n") >= repeat_n or title_sev == "amber":
        return "amber"
    return "none"


# ════════════════════════════════════════════════════════════════
# 3 · HTML(终稿同一套设计层 · 自包含 · 明暗双轨 · 零外部依赖)
# ════════════════════════════════════════════════════════════════

#: 严重度 → 设计层色义 token(2026-09-28 换装 · DEC-255 推广)。
#  ⚠️ 设计层 token 按**股价色义**命名(up = 红 / down = 绿 / warn = 琥珀);日报借它表达**健康度**:
#     红 = 要处置(P0 / 🔴)· 琥珀 = 观察 · 绿 = 正常 —— 与 09-23 起日报 🔴 / ⚠️ / ✅ 的语义一致。
#     颜色永远配图标 + 文字(`_SEV_TEXT`),不单独承担含义(红绿是色觉障碍最易混的一对)。
_SEV_TONE: dict[str, str] = {"red": "up", "amber": "warn", "ok": "down", "none": "neutral"}
_SEV_TEXT: dict[str, str] = {
    "red": "🔴 需处置",
    "amber": "⚠️ 观察",
    "ok": "✅ 正常",
    "none": "只读数",
}
_WEEKDAY_ZH = "一二三四五六日"
#: 段头行首附近的【段名】—— 加粗当扫读的锚(只加标签,文字一个不动)
_BRACKET_RE = re.compile(r"【[^】<>]+】")

#: 日报页专用样式:叠在 `final_design.DESIGN_CSS` 之后、只随本页出;**只用设计层 token,不另立颜色**。
#  设计层是五个看板的共用件(本模块不改它);日报特有的零件 —— 红黄绿点 / 段卡色条 / 日报行 /
#  运维告警卡 / 投递账表 / 手机端清单堆叠 —— 住这里。
_OPS_CSS = r"""
/* ═══ 运维日报页(叠在设计层之后 · 只用设计层 token)═══ */
.dot{display:inline-block;flex:0 0 auto;width:8px;height:8px;border-radius:50%;margin-right:6px;vertical-align:1px;background:var(--line-2)}
.dot.red{background:var(--up)} .dot.amber{background:var(--warn)} .dot.ok{background:var(--down)}
.hchip.alarm{background:rgba(255,91,97,.3);border-color:rgba(255,150,155,.7)}
.bar .toc{flex:1 1 100%;min-width:0;max-width:100%}
/* 日报目录常有 40+ 段(终稿只有 6 节):桌面端露一条细滚动条,鼠标用户才看得出它能横滑 */
@media (min-width:721px){ .bar .toc{scrollbar-width:thin;padding-bottom:3px}
  .bar .toc::-webkit-scrollbar{display:block;height:6px}
  .bar .toc::-webkit-scrollbar-thumb{background:var(--line-2);border-radius:99px} }
/* A 需处置 / B 观察:清单(每行链到全文里的段)*/
.todo .rank{border-color:color-mix(in srgb,var(--up) 36%,var(--line))}
.watch .rank{border-color:color-mix(in srgb,var(--warn) 40%,var(--line))}
.stack .rank td{overflow-wrap:anywhere;vertical-align:top}
.stack .rank td:first-child{width:44px}
.stack .rank td:first-child b{font-size:16px;font-weight:800;font-variant-numeric:tabular-nums}
.todo .rank td:first-child b{color:var(--up)} .watch .rank td:first-child b{color:var(--warn)}
.stack .rank td:nth-child(2){width:24%;font-weight:800}
.stack .rank .hit{line-height:1.6}
.stack .rank .hit+.hit{border-top:1px dashed var(--line);margin-top:4px;padding-top:4px}
/* C 全文:一段一张卡 · 左侧色条 = 严重度(永远配芯片文字)*/
.sec{position:relative;margin-top:12px}
.sec::before{content:"";position:absolute;left:0;top:0;bottom:0;width:4px;background:var(--k,var(--line-2));z-index:1}
.sec.red{--k:var(--up)} .sec.amber{--k:var(--warn)} .sec.ok{--k:var(--down)}
.sec>.sh{align-items:flex-start;padding:14px 20px 12px 22px}
.sec>.sh .no{font-size:24px;min-width:38px;padding-top:1px}
.sec .sht{display:block;flex:1;min-width:0;padding:0}
.sec>.sh h2{font-size:15.5px;font-weight:600;line-height:1.55}
.sec>.sh h2 b{font-weight:800}
.sec .meta{display:flex;flex-wrap:wrap;align-items:center;gap:6px 8px;margin-top:5px;font-size:12px;color:var(--muted)}
details.sec>summary{list-style:none;cursor:pointer}
details.sec>summary::-webkit-details-marker{display:none}
details.sec>summary::after{content:"展开 ▾";align-self:center;margin-left:auto;padding-left:10px;font-size:12.5px;font-weight:700;color:var(--accent);white-space:nowrap}
details.sec[open]>summary::after{content:"收起 ▴"}
details.sec:not([open])>.sh,section.sec>.sh{border-bottom-color:transparent}
.sec>.md{padding:10px 22px 18px}
/* 日报行(原样 · 只加样式:缩进 / 引用 / 红黄底)*/
.ln{font-size:14px;line-height:1.68;padding:1px 0}
.ln.i1{margin-left:1.3em} .ln.i2{margin-left:2.6em} .ln.i3{margin-left:3.9em}
.ln.q{color:var(--ink-2);border-left:2px solid var(--line-2);padding-left:.8em}
.ln.red,.ln.amber{border-radius:8px;padding:2px 9px;margin:2px 0}
.ln.red{background:var(--up-bg)} .ln.amber{background:var(--warn-bg)}
.ln.q.red,.ln.q.amber{border-radius:0 8px 8px 0}
.ln b{font-weight:800}
/* 【告警】段:运维族卡 · 业务卡投递账 · 逐张清单 */
.md h3 .h3n{font-size:13px;font-weight:500;color:var(--muted);margin-left:2px}
.md h3 .chip{margin-left:8px;vertical-align:2px}
.oa{background:var(--card-2);border:1px solid var(--line);border-left:4px solid var(--line-2);border-radius:14px;padding:10px 14px 9px;margin:10px 0}
.oa.red{border-left-color:var(--up)} .oa.amber{border-left-color:var(--warn)}
.oah{display:flex;flex-wrap:wrap;align-items:center;gap:6px 8px}
.oah code.k{font:700 13px/1.45 ui-monospace,SFMono-Regular,Consolas,monospace;background:none;border:0;padding:0;color:var(--ink);overflow-wrap:anywhere}
.oah .x{font-weight:800;font-variant-numeric:tabular-nums}
.oah .t,.more .t{color:var(--muted);font-size:12.5px}
.oat{font-weight:700;margin:5px 0 2px}
.oa .ln,.more .ln{font-size:13.5px}
details.more{margin:8px 0 2px}
details.more>summary{cursor:pointer;color:var(--accent);font-weight:700;font-size:13px}
details.more[open]>summary{margin-bottom:6px}
.tbl td.r{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
.tbl th.r{text-align:right}
.tbl td.bad{color:var(--up);font-weight:800}
.ledger .tbl td:first-child{white-space:nowrap} .ledger .tbl td:last-child{min-width:16em}
@media (max-width:720px){
  .sec>.sh{padding:12px 14px 10px 16px;gap:10px}
  .sec>.sh .no{font-size:20px;min-width:28px}
  .sec>.md{padding:8px 14px 14px}
  .ln.i2{margin-left:1.8em} .ln.i3{margin-left:2.4em}
  .tbl td.r{text-align:left}
  .ledger .tbl td:first-child{white-space:normal} .ledger .tbl td:last-child{min-width:0}
  /* 清单在手机上堆叠:序号一列,段名与命中行上下排(不横滑、不裁字)*/
  .stack .rank table,.stack .rank tbody{display:block}
  .stack .rank thead{display:none}
  .stack .rank tr{display:grid;grid-template-columns:30px minmax(0,1fr);column-gap:8px;padding:10px 12px;border-bottom:1px solid var(--line)}
  .stack .rank tr:last-child{border-bottom:0}
  .stack .rank td{display:block;width:auto;padding:0;border:0}
  .stack .rank td:first-child,.stack .rank td:nth-child(2){width:auto}
  .stack .rank td:nth-child(3){grid-column:2;margin-top:4px;font-weight:400}
}
"""


def _inline(s: str) -> str:
    """转义后只做两种内联标记:`**粗体**` / `` `代码` ``(日报行里只用这两种)."""
    e = _html.escape(s, quote=False)
    e = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", e)
    e = re.sub(r"`([^`]+)`", r"<code>\1</code>", e)
    return e


def _line_html(s: str) -> str:
    n_full = len(s) - len(s.lstrip("　"))
    rest = s.lstrip("　")
    n_sp = len(rest) - len(rest.lstrip(" \t"))
    body = rest.lstrip(" \t")
    indent = min(n_full + (n_sp // 2), 3)
    quote = body.startswith("│")
    if quote:
        body = body[1:].lstrip()
    cls = ["ln"]
    if indent:
        cls.append(f"i{indent}")
    if quote:
        cls.append("q")
    sv = line_severity(body)
    if sv != "none":
        cls.append(sv)
    return f'<div class="{" ".join(cls)}">{_inline(body)}</div>'


def _clip(s: str, n: int) -> str:
    """清单里的命中行超长只截**显示**并标「…」—— 整行在对应段里(不静默截)."""
    return s if len(s) <= n else s[:n].rstrip() + "…"


def _severity_lines(sec: Section, want: str, limit: int) -> list[str]:
    out = [ln for ln in sec.all_lines if line_severity(ln) == want]
    res = []
    for x in out[:limit]:
        t = _strip_md(x.lstrip("　 │"))
        if x == sec.head:  # 段头本身命中 ⇒ 段名已单独印,去掉开头的【段名】/ 与段名重复的开头
            t = re.sub(r"^【[^】]+】\s*", "", t)
            t2 = re.sub(r"^[^\w一-鿿]+", "", t)
            if sec.title and t2.startswith(sec.title):
                t = t2[len(sec.title) :].lstrip(" ·:")
        res.append(t)
    return res


def _kind_of(sev: str) -> str:
    """筛选键:ok 与 none 同归「正常」(与读数行、摘要卡「✅ 正常 N 段」同一口径)."""
    return sev if sev in ("red", "amber") else "ok"


def _sev_chip(sev: str) -> str:
    """严重度芯片 = 设计层色义 + 图标 + 文字(颜色不单独承担含义)."""
    return chip(_SEV_TEXT.get(sev, sev), _SEV_TONE.get(sev, "neutral"))


def _head_html(head: str) -> str:
    """段头原文(内联渲染 · 一个字不改)· 行首附近的【段名】加粗当锚 —— 只多一层标签,文字不动."""
    e = _inline(head.strip())
    m = _BRACKET_RE.search(e)
    if m and m.start() <= 16:
        e = f'{e[: m.start()]}<b class="sn">{m.group(0)}</b>{e[m.end() :]}'
    return e


def _num0(v: int) -> str:
    """投递账里的 0 印成淡色「0」(不留空格 —— 手机端卡片里空格读不出是 0 还是没查)."""
    return str(v) if v else '<span class="mut">0</span>'


def _render_ops_alert(a: dict[str, Any], repeat_n: int) -> str:
    sv = ops_alert_severity(a, repeat_n=repeat_n)
    key = str(a.get("alert_key") or "")
    n = _n(a, "n")
    tags: list[str] = []
    if sv != "none":
        tags.append(_sev_chip(sv))
    if _n(a, "n_undelivered"):
        tags.append(chip(f"未送达 {_n(a, 'n_undelivered')}", "up", solid=True))
    if _n(a, "n_digest_only"):
        tags.append(chip(f"决议 7 收敛 {_n(a, 'n_digest_only')}(非失败)", "line"))
    if n >= repeat_n:
        tags.append(chip(f"🔁 当日重复 ×{n}", "warn"))
    title = str(a.get("last_title") or "")
    body = str(a.get("last_body") or "").strip()
    body_lines = body.splitlines() if body else []
    if body_lines:
        inner = "".join(_line_html(x) for x in body_lines)
        if len(body_lines) > 8 and sv == "none":
            body_html = (
                f'<details class="more"><summary>最后一条正文 · {len(body_lines)} 行</summary>'
                f"{inner}</details>"
            )
        else:
            body_html = f'<div class="oab">{inner}</div>'
    else:
        body_html = (
            '<div class="ln q">(无正文 · 该告警在 0131 之前推送,或调用方未传 info_lines)</div>'
        )
    return (
        f'<div class="oa{" " + sv if sv != "none" else ""}"><div class="oah">'
        f'<code class="k">{_html.escape(key, quote=False)}</code> <b class="x">×{n}</b> '
        f'<span class="t">最后 {fmt_time(a.get("last_at"))}</span> {" ".join(tags)}</div>'
        f'<div class="oat">{_inline(title)}</div>{body_html}</div>'
    )


def _render_alert_section(
    alerts: list[dict[str, Any]], repeat_n: int, window_hours: int = 24
) -> str:
    g = group_alerts(alerts)
    total = sum(_n(a, "n") for a in alerts)
    parts: list[str] = [
        f'<div class="ln">近 {window_hours}h 台账 {total} 条 · {len(alerts)} 个键</div>'
    ]
    # ── 运维族(唯一出口 · 全文 · 红在前)──
    parts.append(
        f"<h3>运维告警 · {len(g['ops'])} 类"
        '<span class="h3n">(没有独立卡 · 本页是它们唯一的出口 · 全文)</span></h3>'
    )
    if not g["ops"]:
        parts.append('<div class="ln ok">(无)</div>')
    for a in sorted(g["ops"], key=lambda x: -_SEV_RANK[ops_alert_severity(x, repeat_n=repeat_n)]):
        parts.append(_render_ops_alert(a, repeat_n))
    # ── 业务卡族(投递账)──
    fams = sorted(g["business"].values(), key=lambda b: -b["n"])
    n_cards = sum(b["n"] for b in fams)
    n_bad = sum(b["undelivered"] for b in fams)
    n_q = sum(b["queued"] for b in fams)
    parts.append(
        f"<h3>业务卡投递账 · {n_cards} 张 / {len(fams)} 族"
        '<span class="h3n">(每张当天已独立送达 · 这里只答「送到没有」)</span>'
        + (chip(f"🔴 未送达 {n_bad}", "up", solid=True) if n_bad else "")
        + (chip(f"排队中 {n_q}", "warn") if n_q else "")
        + "</h3>"
    )
    if fams:
        rows = "".join(
            "<tr>"
            f"<td>{_inline(b['label'])}<br><code>{_inline(b['fam'])}</code></td>"
            f'<td class="r">{b["n"]}</td>'
            f'<td class="r">{b["sent"]}</td>'
            f'<td class="r">{_num0(b["digest_only"])}</td>'
            f'<td class="r">{_num0(b["queued"])}</td>'
            + (
                f'<td class="r bad">🔴 {b["undelivered"]}</td>'
                if b["undelivered"]
                else f'<td class="r">{_num0(0)}</td>'
            )
            + f'<td class="r">{fmt_time(b["first"])}~{fmt_time(b["last"])}</td>'
            f"<td>{_inline(b['last_title'])}</td></tr>"
            for b in fams
        )
        # 表头 → 每格 data-label(手机端一行一张卡 · 每格带列名)
        parts.append(
            '<div class="ledger">'
            + label_tables(
                '<table><thead><tr><th>族</th><th class="r">张</th><th class="r">sent</th>'
                '<th class="r">收敛</th><th class="r">排队</th><th class="r">未送达</th>'
                '<th class="r">首~末</th><th>最后一张</th></tr></thead>'
                f"<tbody>{rows}</tbody></table>"
            )
            + "</div>"
        )
        items = []
        for b in fams:
            for a in b["items"]:
                bad = _n(a, "n_undelivered")
                items.append(
                    f'<div class="ln{" red" if bad else ""}">{fmt_time(a.get("last_at"))} · '
                    f"{_inline(str(a.get('last_title') or ''))}"
                    + (f" · <b>🔴 未送达 {bad}</b>" if bad else "")
                    + f' <span class="t"><code>{_html.escape(str(a.get("alert_key") or ""), quote=False)}</code></span></div>'
                )
        parts.append(
            f'<details class="more"><summary>逐张清单 · {len(items)} 条(标题 · 时刻 · 键 · 投递态)</summary>'
            + "".join(items)
            + "</details>"
        )
    else:
        parts.append('<div class="ln">(无)</div>')
    # ── 日报自身 ──
    if g["self"]:
        n_self = sum(_n(a, "n") for a in g["self"])
        bad = sum(_n(a, "n_undelivered") for a in g["self"])
        parts.append(
            f"<h3>上一份日报 · {n_self} 张 · "
            + (chip(f"🔴 未送达 {bad}", "up", solid=True) if bad else "全部送出")
            + "</h3>"
        )
    return "".join(parts)


def _render_section(
    sec: Section, *, alerts: list[dict[str, Any]] | None, repeat_n: int, window_hours: int = 24
) -> str:
    """一段一张卡:段头(序号 · 原文 · 严重度芯片 · 行数)+ 段内行;有行的段可折叠,红黄与【告警】默认展开.

    ⚠️ 外层属性顺序 `data-kind` 在前、`class="sec <严重度>" id="sec-N"` 紧挨 —— 单测按这串钉「红开绿合」。
    """
    sv = sec.severity
    is_alert = sec.head.lstrip().startswith("【告警】")
    structured = is_alert and alerts is not None
    if structured:
        # 结构化渲染在前;卡面原文折叠附后 —— 一行不丢的不变量对本段同样成立(也是回落分卡时人看到的那份)
        body = (
            _render_alert_section(alerts or [], repeat_n, window_hours)
            + f'<details class="more"><summary>卡面原文 · {len(sec.lines)} 行(回落分卡时送的就是这份)</summary>'
            + "".join(_line_html(x) for x in sec.lines)
            + "</details>"
        )
    else:
        body = "".join(_line_html(x) for x in sec.lines)
    num = sec.key.rsplit("-", 1)[-1]
    no = f"{int(num):02d}" if num.isdigit() else num
    cnt = f"{len(sec.lines)} 行" if sec.lines else "段头即全文"
    if structured:
        cnt += " · 按台账结构渲染(卡面原文在段末)"
    head = (
        f'<span class="no">{esc(no)}</span>'
        f'<span class="sht md"><h2>{_head_html(sec.head)}</h2>'
        f'<span class="meta">{_sev_chip(sv)} <span>{esc(cnt)}</span></span></span>'
    )
    attrs = f'data-kind="{_kind_of(sv)}" class="sec {sv}" id="{sec.key}"'
    if not body:  # 只有段头:段头就是全文,不给折叠开关
        return f'<section {attrs}><div class="sh">{head}</div></section>'
    open_attr = " open" if sv in ("red", "amber") or is_alert else ""
    return (
        f'<details {attrs}{open_attr}><summary class="sh">{head}</summary>'
        f'<div class="md">{body}</div></details>'
    )


def _index_rows(secs: list[Section], want: str, *, limit: int, cut: int) -> list[Row]:
    """A / B 清单的行:序号 · 【段名】(链到全文里的段)· 命中行(超长截显示并标「…」)."""
    rows: list[Row] = []
    for i, s in enumerate(secs, start=1):
        hits = _severity_lines(s, want, limit) or [_strip_md(s.head)]
        rows.append(
            Row(
                cells=[
                    f"<b>{i}</b>",
                    f'<a href="#{s.key}"><span class="dot {s.severity}"></span>【{_inline(s.title)}】</a>',
                    "".join(f'<div class="hit">{_inline(_clip(h, cut))}</div>' for h in hits),
                ],
                kinds=want,
                q=f"{s.title} {' '.join(hits)}",
            )
        )
    return rows


def _kpis(
    secs: list[Section],
    g: dict[str, Any],
    *,
    repeat_n: int,
    err_total: int,
    n_critical: int,
    undelivered_unreviewed: int,
) -> str:
    """读数行 —— 全是本模块入参与 `parse_sections` / `group_alerts` 已算出的数(不另造数)."""
    n_red = sum(1 for s in secs if s.severity == "red")
    n_amber = sum(1 for s in secs if s.severity == "amber")
    n_ok = len(secs) - n_red - n_amber
    ops_sev = [ops_alert_severity(a, repeat_n=repeat_n) for a in g["ops"]]
    ops_red, ops_amber = ops_sev.count("red"), ops_sev.count("amber")
    fams = list(g["business"].values())
    n_cards = sum(b["n"] for b in fams)
    n_bad = sum(b["undelivered"] for b in fams)
    n_q = sum(b["queued"] for b in fams)
    if n_bad:
        card_kind, card_det = "up", f"🔴 未送达 {n_bad}" + (f" · 排队 {n_q}" if n_q else "")
    elif n_q:
        card_kind, card_det = "warn", f"⚠️ 排队 {n_q} · 未送达 0"
    else:
        card_kind, card_det = "down", "✅ 全部送达"
    return kpi_row(
        [
            kpi("🔴 需处置", str(n_red), "段", "up" if n_red else "down", "段内有 🔴 ❌ ⛔"),
            kpi("⚠️ 观察", str(n_amber), "段", "warn" if n_amber else "neutral", "段内有 ⚠️ 🟠 🕓"),
            kpi("✅ 正常", str(n_ok), "段", "down", "含只读数段"),
            kpi(
                "运维告警",
                str(len(g["ops"])),
                "类",
                "up" if ops_red else ("warn" if ops_amber else "neutral"),
                f"🔴 {ops_red} · ⚠️ {ops_amber}",
            ),
            kpi("业务卡", str(n_cards), "张", card_kind, f"{card_det} · {len(fams)} 族"),
            kpi(
                "errors.db",
                str(err_total),
                "条",
                "up" if n_critical else "neutral",
                f"CRITICAL {n_critical}",
            ),
            kpi(
                "未送达未核",
                str(undelivered_unreviewed),
                "条",
                "up" if undelivered_unreviewed else "down",
                "推了没到 · 还没核" if undelivered_unreviewed else "✅ 无欠账",
            ),
        ]
    )


def render_html(
    *,
    day: date_type,
    lines: list[str],
    urgency: str,
    generated_at: datetime,
    alerts: list[dict[str, Any]] | None = None,
    err_total: int = 0,
    n_critical: int = 0,
    undelivered_unreviewed: int = 0,
    repeat_n: int = _REPEAT_N_DEFAULT,
    window_hours: int = 24,
) -> str:
    """日报 → 自包含 HTML(终稿同一套设计层 · 一行不丢 · 红段置顶清单 · 绿段折叠)."""
    secs = parse_sections(lines)
    reds = [s for s in secs if s.severity == "red"]
    ambers = [s for s in secs if s.severity == "amber"]
    oks = [s for s in secs if s.severity in ("ok", "none")]
    g = group_alerts(alerts or [])
    n_lines = len(_flatten(lines))
    urgent = urgency == "urgent"
    title = f"运维日报 · {day.isoformat()}"

    # ── 页头(渐变)· 胶囊 = 日期 / 窗口 / 严重度 / 段行数 / 生成时刻 ──
    chips = [
        f'<span class="hchip">日期 <b>{day.isoformat()} 周{_WEEKDAY_ZH[day.weekday()]}</b></span>',
        f'<span class="hchip">窗口 <b>近 {window_hours}h</b></span>',
        f'<span class="hchip{" alarm" if urgent else ""}">{"🔴 " if urgent else ""}'
        f"严重度 <b>{esc(urgency)}</b></span>",
        f'<span class="hchip"><b>{len(secs)}</b> 段 · <b>{n_lines}</b> 行</span>',
        f'<span class="hchip">生成 <b>{generated_at.strftime("%Y-%m-%d %H:%M")}</b>(北京)</span>',
    ]
    hero = (
        '<header class="hero" id="top"><div class="in">'
        '<div class="over">China-Invest · 运维</div>'
        f'<h1>{esc(title)}<span class="sub">唯一运维载体 · 卡面只放摘要,全文在这一页</span></h1>'
        f'<div class="hchips">{"".join(chips)}</div>'
        '<div class="tools" data-js hidden><button id="themeBtn" class="tbtn" type="button">◐ 跟随系统</button></div>'
        "</div></header>"
    )

    # ── 吸顶工具条:搜索 + 按严重度筛选(脚本起来才露出)+ 目录(红黄绿点)──
    search = (
        '<input id="q" class="search" type="search" data-js hidden '
        'placeholder="搜索 段名 / 告警键 / 关键词" aria-label="搜索"><span id="qn" class="mut"></span>'
    )
    fchips = filter_chips(
        [
            ("red", "🔴 需处置", len(reds)),
            ("amber", "⚠️ 观察", len(ambers)),
            ("ok", "✅ 正常", len(oks)),
        ]
    )
    toc = (
        '<div class="toc">'
        + "".join(
            f'<a href="#{s.key}"><span class="dot {s.severity}"></span>{_inline(s.title)}</a>'
            for s in secs
        )
        + "</div>"
    )
    bar = (
        f'<nav class="bar"><div class="row srow">{search}{fchips}</div>'
        f'<div class="row">{toc}</div></nav>'
    )

    # ── A 今天要处置的 · B 观察(置顶清单 · 每条链到全文)· C 全文(原顺序)──
    todo = section(
        "A",
        f"今天要处置的 · {len(reds)} 段",
        "段内有 🔴 / ❌ / ⛔ 即列入 · 每段前 3 条 · 点段名跳到全文",
        f'<div class="stack">{table(["#", "段", "要处置的行"], _index_rows(reds, "red", limit=3, cut=160))}</div>'
        if reds
        else "",
        empty_text="✅ 今天没有红段(按段内 🔴 / ❌ 标记判)",
        nohit_text="当前筛选下没有需处置段。",
    )
    watch = section(
        "B",
        f"观察 · {len(ambers)} 段",
        "段内有 ⚠️ / 🟠 / 🕓 即列入 · 每段第 1 条",
        f'<div class="stack">{table(["#", "段", "观察的行"], _index_rows(ambers, "amber", limit=1, cut=140))}</div>'
        if ambers
        else "",
        empty_text="今天没有观察段(按段内 ⚠️ / 🟠 / 🕓 标记判)",
        nohit_text="当前筛选下没有观察段。",
    )
    full = section(
        "C",
        f"全文 · {len(secs)} 段",
        "日报原顺序 · 红 / 黄段展开、绿段折叠(点段头展开 · 折叠 ≠ 不可达)",
        "".join(
            _render_section(s, alerts=alerts, repeat_n=repeat_n, window_hours=window_hours)
            for s in secs
        ),
        empty_text="今日无运维事件(如实)",
        nohit_text="当前筛选下没有匹配的段。",
    )
    foot = (
        '<footer class="foot">本文件 = 18:20 运维日报全文(DEC-171 决议 7 · 唯一运维载体)· 卡面只放摘要'
        "<br>红 / 黄段默认展开、绿段折叠(点标题展开 · 折叠 ≠ 不可达)"
        "<br>要追某一条 → Claude Code 施工会话「运维日报追溯:&lt;alert_key&gt; 近 7 天全部正文与投递状态」"
        f"<br>{esc(title)} · 生成 {generated_at.strftime('%Y-%m-%d %H:%M')}(北京)</footer>"
    )
    return (
        '<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{esc(title)}</title>\n<style>{DESIGN_CSS}{_OPS_CSS}</style>\n</head>\n<body>\n"
        f'{hero}\n<main class="wrap">\n'
        + _kpis(
            secs,
            g,
            repeat_n=repeat_n,
            err_total=err_total,
            n_critical=n_critical,
            undelivered_unreviewed=undelivered_unreviewed,
        )
        + f'\n{bar}\n<div class="todo" id="todo">{todo}</div>\n'
        f'<div class="watch" id="watch">{watch}</div>\n{full}\n{foot}\n</main>\n'
        '<a class="totop" href="#top" aria-label="回到顶部">↑</a>\n'
        f'<script data-ci="enhance">{DESIGN_JS}</script>\n'
        "</body>\n</html>\n"
    )


def write_html(html_text: str, day: date_type, *, out_dir: Path | None = None) -> Path:
    """落盘 `<out_dir>/ops-digest-<日>.html`(同名覆盖 · 幂等)· 返路径."""
    d = out_dir or OUT_DIR
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"ops-digest-{day.isoformat()}.html"
    out.write_text(html_text, encoding="utf-8")
    return out


# ════════════════════════════════════════════════════════════════
# 4 · 摘要卡正文(一张卡 · 全文在附件)
# ════════════════════════════════════════════════════════════════

#: 摘要卡上「需处置」最多列几条 —— 超出的**明写「另 N 段见附件」**(不静默)
_CARD_MAX_RED = 12
_CARD_MAX_AMBER = 8


def summary_card_lines(
    *,
    lines: list[str],
    alerts: list[dict[str, Any]] | None,
    html_rel_path: str,
    repeat_n: int = _REPEAT_N_DEFAULT,
) -> list[str]:
    """摘要卡的 info_lines(每行非空 · 一张卡装得下)· 它是「十秒摘要」,全文在 HTML."""
    secs = parse_sections(lines)
    reds = [s for s in secs if s.severity == "red"]
    ambers = [s for s in secs if s.severity == "amber"]
    oks = [s for s in secs if s.severity in ("ok", "none")]
    g = group_alerts(alerts or [])
    out: list[str] = [
        f"📎 全文 = 本卡之后的 HTML 附件(一份文件 · 红段置顶 · 绿段折叠)· 本机 `{html_rel_path}`",
        f"🔴 需处置 {len(reds)} 段 · ⚠️ 观察 {len(ambers)} 段 · ✅ 正常 {len(oks)} 段(共 {len(secs)} 段)",
    ]
    if reds:
        out.append("── 🔴 需处置 ──")
        for i, s in enumerate(reds[:_CARD_MAX_RED], start=1):
            hit = (_severity_lines(s, "red", 1) or [_strip_md(s.head)])[0]
            out.append(f"{i}. 【{s.title}】{hit[:110]}")
        if len(reds) > _CARD_MAX_RED:
            out.append(f"　…另 {len(reds) - _CARD_MAX_RED} 段见附件(只截显示不截信息)")
    if ambers:
        out.append("── ⚠️ 观察 ──")
        for s in ambers[:_CARD_MAX_AMBER]:
            hit = (_severity_lines(s, "amber", 1) or [_strip_md(s.head)])[0]
            out.append(f"· 【{s.title}】{hit[:90]}")
        if len(ambers) > _CARD_MAX_AMBER:
            out.append(f"　…另 {len(ambers) - _CARD_MAX_AMBER} 段见附件")
    # 运维告警(唯一出口 · 卡面列到键级,正文在附件)
    ops = sorted(g["ops"], key=lambda x: -_SEV_RANK[ops_alert_severity(x, repeat_n=repeat_n)])
    out.append(f"── 运维告警 24h · {len(ops)} 类(正文全在附件)──")
    if not ops:
        out.append("　(无)")
    for a in ops:
        sv = ops_alert_severity(a, repeat_n=repeat_n)
        mark = _SEV_LABEL[sv] if sv != "none" else "·"
        extra = f" ⚠️ 未送达 {_n(a, 'n_undelivered')}" if _n(a, "n_undelivered") else ""
        out.append(
            f"{mark} {a.get('alert_key')} ×{_n(a, 'n')}{extra} · {str(a.get('last_title') or '')[:60]}"
        )
    fams = sorted(g["business"].values(), key=lambda b: -b["n"])
    n_cards = sum(b["n"] for b in fams)
    n_bad = sum(b["undelivered"] for b in fams)
    n_q = sum(b["queued"] for b in fams)
    out.append(
        f"── 业务卡投递 24h · {n_cards} 张 / {len(fams)} 族 · "
        + ("全部送达" if not (n_bad or n_q) else f"⚠️ 未送达 {n_bad} · 排队 {n_q}")
        + " ──"
    )
    if fams:
        out.append("　" + " · ".join(f"{b['label']} {b['n']}" for b in fams)[:900])
        for b in fams:
            if b["undelivered"]:
                out.append(
                    f"　🔴 {b['label']}(`{b['fam']}`)未送达 {b['undelivered']} 张 —— 见附件逐张清单"
                )
    if g["self"]:
        n_self = sum(_n(a, "n") for a in g["self"])
        bad = sum(_n(a, "n_undelivered") for a in g["self"])
        out.append(f"　上一份日报 {n_self} 张 · " + (f"🔴 未送达 {bad}" if bad else "全部送出"))
    if oks:
        names = " · ".join(s.title for s in oks)
        out.append(f"── ✅ 正常 / 只读数({len(oks)} 段)── {names}"[:900])
    return [x for x in out if x.strip()]


__all__ = [
    "OUT_DIR",
    "Section",
    "classify_alert_key",
    "family_of",
    "fmt_time",
    "group_alerts",
    "line_severity",
    "ops_alert_severity",
    "parse_sections",
    "render_html",
    "summary_card_lines",
    "write_html",
]
