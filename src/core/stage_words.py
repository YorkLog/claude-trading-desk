"""量级与状态的词表 + 标签过期(DEC-313 · 2026-10-29 · 单一出处)

## 它治的病

系统在五个量级(全市场 · 市场线 · 环节 · 研究方向 · 票)上贴「状态」标签,而:
① 「主力周期段」(票级概念 · 主力在一只票上吸筹 → 拉升 → 派发)被用在**方向**一级 ——
   10-28 夜研判场给人形机器人方向写「拉升早段」,而它所在的市场线 #492 已是这一轮第 9 天分歧,
   写的其实是「研究面核心件 / 减速器环节刚跟上」;
② 四套生命周期词表各说各的(「diverge」一个词五个意思);
③ 标签不带日期、不过期 —— 6 个停放方向的「派发」停在 09-23 / 09-25,依据 0 条,还在挡观察腿。

⇒ 方向一级改答「研究面和市场线是什么关系」(`RELATION_CN`);线 / 环节 / 方向研究生命周期印给人和模型时用同一套中文词
(`stage_cn`);方向 / 环节标签带判断日期,`LABEL_STALE_TD` 个交易日没重判 ⇒ 过期(不参与任何规则 · 只印「过期 · 未重判」)。
设计稿 `docs/audits/DESIGN-2026-10-29-scale-and-stress.md` §3 / §4 / §10。
"""

from __future__ import annotations

import datetime as _dt
import re

RELATION_CN: dict[str, str] = {
    "lead": "先手",
    "resonate": "共振",
    "follow": "跟随补涨",
    "detached": "脱节",
    "independent": "独立行情",
    "no_line": "无市场线",
}
RELATION_VALUES: frozenset[str] = frozenset(RELATION_CN)

LABEL_STALE_TD = 3

_STAGE_CN: dict[str, dict[str, str]] = {
    # 市场线相位(`market_mainline_daily.phase_reading`)
    "line": {
        "launch": "启动",
        "ferment": "发酵",
        "climax": "高潮",
        "diverge": "分歧",
        "ebb": "退潮",
        "unknown": "未定",
    },
    # 方向研究生命周期七态(`active_directions.lifecycle_stage`)· 括号里留原态的细分
    "direction": {
        "sprout": "启动(萌芽)",
        "build": "发酵(建立)",
        "main_rise": "高潮(主升)",
        "diverge": "分歧",
        "high_vol": "分歧(高位震荡)",
        "ebb_tail": "退潮",
        "retired_pending": "退潮(待退役)",
    },
    # 环节情绪轴(`segment_lifecycle`)· 启动前三态并成一个词,括号留原态
    "segment": {
        "quiet": "启动前(静默)",
        "ice": "启动前(冰点)",
        "repair": "启动前(修复)",
        "ferment": "发酵",
        "climax": "高潮",
        "ebb": "退潮",
    },
}


#: 票级依据里引「方向级段位」的形状(DEC-253 P2 → DEC-313 扩到全部取值 · 写口闸与作战台继承过滤同用这一个)·
#: 认:方向(级 / 层 / 图 / 的)+ 可选分隔(· : =)+ 可选「已进入 / 处于」+ 段位词;不认:「方向内点火榜」「方向生命周期」
#: 「所属线 #492 …」「同方向拉升家数」(那是计数读数)· 工具名 `direction_phase_leg_guard`
DIRECTION_PHASE_CITE_RE = re.compile(
    r"方向(?:级|层|图|的)?\s*[·:：=]?\s*(?:已进入|进入|处于)?\s*"
    r"(?:段位|段|派发|吸筹|拉升(?!家数)|distribute|accumulate|early_markup|cycle_phase)"
    r"|direction[-_ ]?(?:level|phase)(?![-_ ]?leg)",
    re.IGNORECASE,
)


def cites_direction_phase(text: str | None) -> bool:
    """一条依据是不是在引方向级段位(纯函数)."""
    return bool(text) and DIRECTION_PHASE_CITE_RE.search(str(text)) is not None


def stage_cn(kind: str, code: str | None) -> str:
    """生命周期内部代码 → 统一显示词(纯函数)· 认不出原样返回(不吞信息)· 空 ⇒ 「—」."""
    if not code:
        return "—"
    return _STAGE_CN.get(kind, {}).get(str(code), str(code))


def relation_cn(code: str | None) -> str:
    """关系代码 → 中文(纯函数)· 认不出原样返回."""
    if not code:
        return "—"
    return RELATION_CN.get(str(code), str(code))


def trading_days_since(as_of: _dt.date, today: _dt.date) -> int:
    """`as_of` 之后到 `today`(含)经过了几个交易日(纯函数 · 读交易日历 · 同日 = 0)."""
    from src.calendar.trade_calendar import is_trading_day

    if as_of >= today:
        return 0
    n, d = 0, as_of
    while d < today:
        d += _dt.timedelta(days=1)
        try:
            if is_trading_day(d):
                n += 1
        except Exception:  # noqa: BLE001 · 日历未载入 ⇒ 按周一至周五算(多算一天 = 更早判过期 · 护规则的方向)
            if d.weekday() < 5:
                n += 1
    return n


# rule:label.as_of_expiry
def label_expired(as_of: _dt.date | None, today: _dt.date) -> bool:
    """标签过期(纯函数):没有判断日期 ⇒ 过期;满 `LABEL_STALE_TD` 个交易日没重判 ⇒ 过期."""
    if as_of is None:
        return True
    return trading_days_since(as_of, today) >= LABEL_STALE_TD


def age_text(as_of: _dt.date | None, today: _dt.date) -> str:
    """印给人和模型的日期尾巴:「@10-28」/「@10-23 · 过期 · 未重判」/「· 无判断日期(过期)」."""
    if as_of is None:
        return "· 无判断日期(过期)"
    tail = f"@{as_of:%m-%d}"
    return f"{tail} · 过期 · 未重判" if label_expired(as_of, today) else tail


def relations_text(
    rels: list[dict] | None, as_of: _dt.date | None, today: _dt.date, *, max_rows: int = 3
) -> str:
    """方向 × 市场线关系印成一格(纯函数):「#492 机器人 共振 · 无市场线 @10-28」;没答 ⇒ 「未答」.

    读方(证据包方向页 / 看板 / 研究视图 / 读口)同用这一个 —— 词与过期尾巴只在这里拼。
    """
    rows = [r for r in (rels or []) if isinstance(r, dict)]
    if not rows:
        return "未答(研判场答关系 · DEC-313)"
    cells: list[str] = []
    for r in rows[:max_rows]:
        cid = r.get("cluster_id")
        head = f"#{cid} {r.get('line_name') or ''}".strip() if cid is not None else ""
        cells.append(f"{head} {relation_cn(r.get('relation'))}".strip())
    more = f" …共{len(rows)}行" if len(rows) > max_rows else ""
    return f"{' · '.join(cells)}{more} {age_text(as_of, today)}"


__all__ = [
    "DIRECTION_PHASE_CITE_RE",
    "LABEL_STALE_TD",
    "RELATION_CN",
    "RELATION_VALUES",
    "age_text",
    "cites_direction_phase",
    "label_expired",
    "relation_cn",
    "relations_text",
    "stage_cn",
    "trading_days_since",
]
