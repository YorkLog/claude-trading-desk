"""推翻协议(DEC-289 P6 / P7-3 · 2026-10-16 · W12)· 纯函数 · 写口 / 建单 / 执行官三处同一把尺.

⚠️ DEC-289 钦定(2026-10-16)· B 类预测型规则降为默认先验 + 推翻协议 · 重大变更需用户当场拍板 · 详见 docs/decisions/DEC-289-*.md

## 为什么

回测给的是**平均结局**(兑现窗 ≤10 当时引的距点火分桶:自有账本 4~10 日 +5.3% / 21~60 日 −16% —— DEC-298 候选面不复现;追涨停 2.8 年各形态 5 日中位为负;
高潮龙头 n=577 t5 中位 −4.31%;游资出口日 C8 自己的定义**没有单独回测** —— 原引的「n=9,892 −2.96% vs −1.25%」是游资双向席位日的回测,不是出口日定义 · DEC-312 订正)。规则把平均数做成了**对每一只票的否决**,
而模型的价值正在识别偏离平均的个案(澳弘电子 605058:19 日 11 板、换手式趋势、20 日买方 = 机构,被「距点火 16~18 td 越窗」挡掉)。
「无例外」让「模型能不能认出右尾」**结构上无法被检验**(DEC-226:不让上线,结论永远是错的)。
⇒ 默认照旧否决;要推翻,写明推翻的是哪条先验、凭什么(≥2 条**不同类**的筹码 / 资金结构读数 + 主线不在退潮),
A 类底线与红旗 hard 不受推翻(它们不在 `OVERRIDE_KINDS` 里)。仓位不另设上限 —— 以损定仓已把宽止损压小,再加上限 = 哲学 7 禁止的打折。

## 可推翻的先验(闭集)

| key | 先验 | 默认在哪里拦 |
|---|---|---|
| `bet_window` | 兑现窗 ≤ `BET_WINDOW_MAX_TD`(距点火天数与离点火位不在此列:必答读数、不必推翻 · DEC-298) | `record_decision` 闸门 15 |
| `breakout_quality` | 突破腿资格(价在 MA20 上 · pre5 不低于下限;🔴 DEC-298 起距点火 >10 与已离开点火位只印不降) | `record_trade_plan` / `trigger_ledger` 降 advisory |
| `climax_channel` | 高潮龙头(DEC-272 ⑦)· 🔴 DEC-298 起不再默认否决(读数照印、庭必答 · 键留作兼容,不必推翻) | — |
| `hot_money_exit` | 游资出口日默认拒新买腿(DEC-287 L-2 · DEC-289 P6 起是默认先验) | `record_decision` C8 |
| `buy_zone` | 🪦 已退役(DEC-338:没有夜里的买区,盘中买入不核买区;距离改由买入五行的 `distance` 必答)· 最后一轮清扫起不在写口闭集里:新写入带它拒收并指路(`RETIRED_OVERRIDE_KINDS`)· 历史行照读 | — |
| `new_burst_follower` | 新爆线(今天归属涨停 ≥ 自身 20 日均 × 6)的跟风默认不买 · 龙头 / 前排照常(整链 1.9 · DEC-331 · 次日家数中位剩 31%) | `record_decision` `_gate_new_burst_follower` |
"""

from __future__ import annotations

import re
from typing import Any

#: 可推翻的 B 类先验闭集(A 类底线 · 红旗 hard · 派发禁新买 **永远不在这里**)
# rule:prior.new_burst_follower
OVERRIDE_KINDS: frozenset[str] = frozenset(
    {
        "bet_window",
        "breakout_quality",
        "climax_channel",
        "hot_money_exit",
        "new_burst_follower",
    }
)

#: 🪦 已退出写口闭集的先验(读侧照认:历史行里的这些键周会照念 · 新写入带它们拒收并指路现行类别)
#:   `buy_zone`:DEC-338 买区随夜里买单退场(盘中买入不核买区 · 距离由买入五行的 `distance` 必答)· 最后一轮清扫(2026-11-23)从闭集拿掉
RETIRED_OVERRIDE_KINDS: dict[str, str] = {
    "buy_zone": "买区栏杆(旧 · 已不收)",
}

#: 筹码 / 资金结构读数键 → 所属类(「≥2 条独立」= 至少两类)
#: 设计稿 §16-1:一致看多 = 更高价上没人愿意卖、一直有人愿意买 —— 读数从「谁在里面 · 锁没锁 · 成本在哪 · 弱手接没接 · 钱往哪走」五类取
STRUCTURE_READING_FAMILY: dict[str, str] = {
    "consensus_form": "form",  # 一致看多形态 lock / absorb(stock_consensus_daily)
    "buyer_20d": "identity",  # 20 日边际买方身份 + 金额
    "buyer_5d": "identity",
    "seller_20d": "identity",
    "inst_seat": "identity",  # 机构专用席位
    "hot_money_seat": "identity",  # 龙虎榜买方席位次日是否净卖
    "lock_turnover": "lock",  # 换手 vs 自身 20 日中位
    "seal_ratio": "lock",  # 封单 / 流通
    "open_times": "lock",  # 开板次数 / 回封
    "strong_hand_cost": "cost",  # 强手成本带与现价差
    "chip_profit": "cost",  # 获利盘 / 筹码集中度
    "retail_absorb_delta": "retail",  # 散户接盘度 5 日变化(看变化不看水平)
    "margin_change": "retail",  # 融资余额变化
    "large_order_net": "flow",  # 大单 / 超大单净额(5 日尺度)
}

OVERRIDE_MIN_FAMILIES = 2
#: `line_state`(主驱动 / 缝合主线不在退潮的那句读数)最少字数 —— 写不出一句带数字的话就是没看
OVERRIDE_LINE_STATE_MIN_CHARS = 8

_HAS_NUM = re.compile(r"\d")


def normalize_override_of(v: Any) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        v = [v]
    return [str(x).strip() for x in v if str(x).strip()]


def override_errors(override_of: Any, override_basis: Any) -> list[str]:
    """推翻协议的格式核(纯函数)· 返回拒收原因(空 = 合格)· 不传 `override_of` ⇒ 不核(没推翻)."""
    kinds = normalize_override_of(override_of)
    if not kinds:
        if override_basis:
            return ["传了 override_basis 却没写 override_of(推翻的是哪条先验)"]
        return []
    errs: list[str] = []
    retired = [k for k in kinds if k in RETIRED_OVERRIDE_KINDS]
    if retired:
        errs.append(
            f"override_of 里的 {retired} 已退役(DEC-338 · 买区随夜里买单退场,盘中买入不核买区 · 距离写在买入五行的 distance)"
            f"—— 现行可推翻的先验只有 {sorted(OVERRIDE_KINDS)}"
        )
    bad = [k for k in kinds if k not in OVERRIDE_KINDS and k not in RETIRED_OVERRIDE_KINDS]
    if bad:
        errs.append(
            f"override_of 只认 {sorted(OVERRIDE_KINDS)}(A 类底线 · 红旗 hard · 派发禁新买不可推翻)· 收到 {bad}"
        )
    if not isinstance(override_basis, dict):
        return errs + [
            "推翻必带 override_basis = {readings: [{key, reading, source}…] ≥2 类独立的筹码 / 资金结构读数, "
            "line_state: '主驱动 / 缝合主线不在退潮的那句读数'}(DEC-289 P6 推翻协议)"
        ]
    readings = override_basis.get("readings") or []
    fams: set[str] = set()
    for i, r in enumerate(readings if isinstance(readings, list) else []):
        r = r if isinstance(r, dict) else {}
        key = str(r.get("key") or "")
        text = str(r.get("reading") or "")
        if key not in STRUCTURE_READING_FAMILY:
            errs.append(
                f"readings[{i}].key={key!r} 不是筹码 / 资金结构读数(认 {sorted(STRUCTURE_READING_FAMILY)})"
            )
            continue
        if not _HAS_NUM.search(text):
            errs.append(f"readings[{i}]({key})要一句带数字的读数,收到 {text!r}")
            continue
        if not str(r.get("source") or "").strip():
            errs.append(f"readings[{i}]({key})缺来源标签(MCP / PG / 证据包)")
            continue
        fams.add(STRUCTURE_READING_FAMILY[key])
    if len(fams) < OVERRIDE_MIN_FAMILIES:
        errs.append(
            f"推翻要 ≥{OVERRIDE_MIN_FAMILIES} 类独立的结构读数(谁在里面 / 锁没锁 / 成本 / 弱手 / 钱往哪走 / 形态),"
            f"现在只有 {sorted(fams) or '0 类'}(同一类两条不算独立)"
        )
    ls = str(override_basis.get("line_state") or "").strip()
    if len(ls) < OVERRIDE_LINE_STATE_MIN_CHARS or not _HAS_NUM.search(ls):
        errs.append(
            f"line_state 要一句带数字的读数说明主驱动 / 缝合主线不在退潮(≥{OVERRIDE_LINE_STATE_MIN_CHARS} 字)· 收到 {ls!r}"
        )
    return errs


def overrides(override_of: Any, kind: str) -> bool:
    """这条决策是否推翻了 `kind` 这条先验(格式已由 `override_errors` 在写口核过)."""
    return kind in normalize_override_of(override_of)
