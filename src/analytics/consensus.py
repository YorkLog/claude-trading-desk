"""一致看多形态 + 失效信号(DEC-289 W6 · 纯函数 · 0-LLM · 只印读数不进闸)

⚠️ 「一致看多」= 筹码 / 资金的**看多一致性**(设计稿 §16-1),与分析师「一致预期」(`consensus_rc` / `query_consensus_revision`)无关,别混。

## 它回答什么(设计稿 `docs/audits/DESIGN-2026-10-16-phase-unit-multi-membership.md` §16-1 / §16-2 ·用户10-16 拍板)

> 一致看多 = **更高价上没人愿意卖、一直有人愿意买**。两种形态都算,但是两种买法。

| form | 一句话 | 判据(全部满足 · 缺读数 = 不认,不猜) |
|---|---|---|
| `lock` 锁仓 | 封死不开、获利盘不卖 | 收盘封涨停(`limit_list_daily.limit_status='U'`)∧ 开板 0 ∧ 封单 ÷ 流通市值 ≥ `LOCK_SEAL_RATIO_MIN` ∧(一字板 ∨ 换手 < `LOCK_TURN_MULT` × 自身常态) |
| `absorb` 承接 | 换手高但分歧被接住 | 换手 ≥ `HIGH_TURN_MULT` × 常态 ∧ 收在高位(收盘位置 ≥ `ABSORB_CLOSE_POS_MIN`)∧ 回撤浅(距日高 ≤ `ABSORB_DRAWDOWN_BOARD_FRAC` × 板幅)∧ 收 ≥ 当日均价(日线代理的「回踩不破均价」)∧ 20 日与 5 日净买方都是机构或游资且净额为正 |
| `distribute` 出货 | 放量收弱、强手在卖 | 换手 ≥ `HIGH_TURN_MULT` × 常态 ∧ 收 < 均价 ∧ 收盘位置 ≤ `DISTRIBUTE_CLOSE_POS_MAX` ∧ 5 日净卖方是机构或游资 |
| `diverge` 分歧 | 换手放大但既没被确认接住、也没确认出货 | 其余里 换手 ≥ `HIGH_TURN_MULT` × 常态,或当日炸板(`Z`) |
| `none` | 没有形态信号 | 其余 |

判序 lock > absorb > distribute > diverge > none。

🔴 **一字板豁免换手条件**(实现时的判断 · 写进回执):设计稿写「换手 < 自身 20 日中位一半」,而新华传媒 600825(设计稿 §13.5 /
§14 的锁仓原型)常态换手只有 0.5~1.0%,09-23 起一字板换手 0.44~4.78% —— 照字面只有前两天算锁仓。一字板价格全天没离开涨停价,
「更高价上没人愿意卖、一直有人愿意买」由盘面构造本身成立(换手是排队单的成交,不是分歧),所以一字板只核开板 0 与封单厚;
非一字的封板才用换手相对常态来区分「锁仓板」与「换手板」。

🔴 **常态换手 = 本票最近 `TURN_BASELINE_N` 个「非封死」交易日换手的中位**(收盘封涨停 U / 封跌停 D 的日子不算,炸板 Z 算):
连板 / 一字期间若把封板日也算进中位,常态会被锁仓日自己拉低,锁仓一长就判不出锁仓(新华传媒 10 个一字板后中位从 0.8% 掉到 0.4%)。
回看最多 `TURN_BASELINE_LOOKBACK_TD` 个市场交易日,找不够 `TURN_BASELINE_MIN_N` 个 ⇒ 常态 None(如实缺)。

## 失效信号 ⓐ~ⓔ(§16-2 · 一条 = 警示 · 两条 = 离场 —— 是**读数**,动作归庭与执行官)

- ⓐ 强手身份翻转:前一日的 20 日 / 5 日净买方(机构或游资)今天 5 日净额转负 ∨ 前一日龙虎榜**强手**(机构 / 游资身份)净买席位今天合计净卖(量化 / 拉萨散户 / 普通营业部不算)
- ⓑ 量价背离:换手 ≥ `FAIL_B_TURN_X5` × 自身前 5 日均 ∧(收 < 当日均价 ∨ 长上影 ≥ `FAIL_B_SHADOW_BOARD_FRAC` × 板幅)
- ⓒ 散户接盘度 5 日跳升 ≥ `FAIL_C_JUMP_PCTILE_PTS` 个分位点(**看变化不看水平** · 澳弘 96~100 是换手推进的常态)
- ⓓ 前一日锁仓、今天开板没回封(收盘不是 U)∨ 封单比前一日骤减 > `FAIL_D_SEAL_DROP`
- ⓔ 所在主线派发确认(🔴 DEC-312 起 = 线状态连续两天 ≥2 类 · 原「龙头断板次日分流失败」· 接口见 `src/fetch/consensus_job.fail_e_members`)

每条三值:`True` 命中 / `False` 可判未命中(含「不适用」)/ `None` 读数缺位判不了。`fail_hits` 只数 `True`。

## 判据五件(铁律 50)—— 全部常量登记 `scripts/seed_constant_registry.py`(初值 = 逻辑推导,依据写在 owner_ref)
"""

from __future__ import annotations

import bisect
import statistics
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from typing import Any

# ──────────────────────── 常量(判据五件 ① 定义)────────────────────────
#: 一致看多五形态(与迁移 0308 `CONSENSUS_FORMS` 同一闭集)
CONSENSUS_FORMS: tuple[str, ...] = ("lock", "absorb", "diverge", "distribute", "none")
#: 形态中文名(卡面 / 证据包)
FORM_CN: dict[str, str] = {
    "lock": "锁仓",
    "absorb": "承接",
    "diverge": "分歧",
    "distribute": "出货",
    "none": "无形态",
}
#: 强手身份(设计稿 §16-1「20 日与 5 日净买方为机构或游资」)
STRONG_IDENTITIES: tuple[str, ...] = ("inst", "hotmoney")
IDENTITY_CN: dict[str, str] = {
    "inst": "机构",
    "hotmoney": "游资",
    "foreign": "外资",
    "passive": "被动",
    "margin_retail": "融资散户",
    "none": "无",
    "unknown": "未知",
}

#: 常态换手 = 最近 N 个非封死(U / D 以外)交易日换手的中位
TURN_BASELINE_N = 20
#: 常态换手回看上限(市场交易日)
TURN_BASELINE_LOOKBACK_TD = 60
#: 回看窗里非封死交易日少于此 ⇒ 常态 None
TURN_BASELINE_MIN_N = 10
#: 锁仓:非一字封板的换手 < 此 × 常态
LOCK_TURN_MULT = 0.5
#: 锁仓:封单额 ÷ 流通市值 ≥ 此(封单厚 · 设计稿 §13.1 庭写改判条件「封单 / 流通 ≥1%」同一刻度)
LOCK_SEAL_RATIO_MIN = 0.01
#: 换手高:换手 ≥ 此 × 常态(承接 / 出货 / 分歧的前提 · 与点火中继「放量 ≥1.5×」同一刻度)
HIGH_TURN_MULT = 1.5
#: 承接:收盘位置 (收 − 低) ÷ (高 − 低) ≥ 此
ABSORB_CLOSE_POS_MIN = 0.6
#: 承接:距日高回撤(占昨收 %)≤ 此 × 板幅(10cm 即 3%)
ABSORB_DRAWDOWN_BOARD_FRAC = 0.3
#: 出货:收盘位置 ≤ 此
DISTRIBUTE_CLOSE_POS_MAX = 0.4
#: ⓑ 换手 ≥ 此 × 自身前 5 个交易日均换手
FAIL_B_TURN_X5 = 2.0
#: ⓑ 长上影:上影(日高 − max(开, 收),占昨收 %)≥ 此 × 板幅
FAIL_B_SHADOW_BOARD_FRAC = 0.3
#: ⓒ 散户接盘度 5 日跳升 ≥ 此(分位点 · 0~100 刻度)
FAIL_C_JUMP_PCTILE_PTS = 30.0
#: ⓒ 跳升的回看(交易日 · 今天对 5 个交易日前)
RETAIL_JUMP_TD = 5
#: ⓒ 分位池:近 N 个交易日全宇宙的散户接盘度
RETAIL_POOL_TD = 60
#: ⓒ 分位池少于此行 ⇒ 不算(与 `game_state` 结构分位同一下限)
RETAIL_POOL_MIN_N = 50
#: ⓓ 封单骤减:今日封单 < (1 − 此) × 前一日封单
FAIL_D_SEAL_DROP = 0.5
#: 失效条数读法:≥ 1 条 = 警示 · ≥ 2 条 = 离场(读数 · 动作归庭与执行官 · §16-2)
FAIL_WARN_HITS = 1
FAIL_EXIT_HITS = 2
#: 身份窗(交易日 · 与 `game_state.IDENTITY_WINDOW_TD` 同口径:[D − n, D] 闭区间)
IDENTITY_WINDOW_LONG_TD = 20
IDENTITY_WINDOW_SHORT_TD = 5
#: 散户接盘度人气件:5 日名次上升达到「榜长 × 此」⇒ 饱和(交给 `game_state.retail_absorb` 的 ±50 归一)· 0.5 = 半个榜
HOT_RANK_SATURATION_LIST_FRAC = 0.5
#: 盘中 ⓑ:近 30 分钟成交额 ≥ 此 × 前 30 分钟(`intraday_readings_5min.amt_30m / amt_prev_30m`)
INTRADAY_B_AMT_X = 2.0
#: 宇宙「在场」层:近 N 个交易日内收盘封过涨停的票(历史可复原 · 回补与夜里同一口径)
IN_PLAY_LOOKBACK_TD = 20

FAIL_KEYS: tuple[str, ...] = ("a", "b", "c", "d", "e")
FAIL_CN: dict[str, str] = {
    "a": "强手身份翻转",
    "b": "量价背离",
    "c": "散户接盘度跳升",
    "d": "锁仓开板失败 / 封单骤减",
    "e": "所在主线派发确认(线状态)",
}


def _f(v: Any) -> float | None:
    if v is None:
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x


def board_pct(code: str) -> float:
    """板幅 %(按代码前缀 · 创业板 / 科创板 20 · 北交所 30 · 其余 10 · ST 不认 —— 与 `game_state.board_pct` 同口径)."""
    c = str(code or "")
    if c.startswith(("30", "68")):
        return 20.0
    if c.startswith(("4", "8", "92")):
        return 30.0
    return 10.0


def is_traded(bar: Mapping[str, Any]) -> bool:
    """当日真成交(停牌行 `daily_quotes` 也有一行:OHLC = 0 或 = 昨收、volume / amount 空)."""
    vol, amt, hi = _f(bar.get("volume")), _f(bar.get("amount")), _f(bar.get("high"))
    return bool(vol and vol > 0 and amt and amt > 0 and hi and hi > 0)


# ════════════════════════════════════════════════════════════════
# ① 常态换手 · 当日读数
# ════════════════════════════════════════════════════════════════


def turnover_baseline(history: Sequence[Mapping[str, Any]]) -> tuple[float | None, int]:
    """常态换手(%)= 最近 `TURN_BASELINE_N` 个非封死交易日换手的中位 · 返 (中位, 用了几天).

    `history` = 本票 **D 之前**(不含 D)、回看窗内的交易日,按日期升序;每项含 `turnover`(%)与 `lim`(U / Z / D / None)。
    收盘封涨停 U、封跌停 D 的日子不算(锁仓日自己会把常态拉低);停牌日调用方已剔除。不足 `TURN_BASELINE_MIN_N` ⇒ (None, n)。
    """
    vals: list[float] = []
    for h in reversed(list(history)):
        if h.get("lim") in ("U", "D"):
            continue
        t = _f(h.get("turnover"))
        if t is None or t <= 0:
            continue
        vals.append(t)
        if len(vals) >= TURN_BASELINE_N:
            break
    if len(vals) < TURN_BASELINE_MIN_N:
        return None, len(vals)
    return round(statistics.median(vals), 4), len(vals)


def day_readings(
    bar: Mapping[str, Any],
    prev_close: float | None,
    baseline: float | None,
    prev5_turnovers: Sequence[float],
    code: str,
) -> dict[str, Any]:
    """一根日线 + 涨跌停池一行 ⇒ 形态与 ⓑ 用的读数(纯函数 · 缺什么就是 None).

    `bar` 键:open / high / low / close / volume(股)/ amount(元)/ turnover(%)/ lim / open_times / fd_amount(元)/ float_mv(元)。
    """
    o, h, lo, c = (_f(bar.get(k)) for k in ("open", "high", "low", "close"))
    vol, amt = _f(bar.get("volume")), _f(bar.get("amount"))
    turn = _f(bar.get("turnover"))
    lim = bar.get("lim")
    bp = board_pct(code)
    vwap = (amt / vol) if (amt and vol) else None
    one_word = bool(h is not None and lo is not None and h > 0 and abs(h - lo) < 1e-9)
    if h is not None and lo is not None and c is not None and h > lo:
        cpos: float | None = (c - lo) / (h - lo)
    elif one_word and lim == "U":
        cpos = 1.0
    elif one_word and lim == "D":
        cpos = 0.0
    else:
        cpos = None
    pc = prev_close if (prev_close and prev_close > 0) else None
    fd, fmv = _f(bar.get("fd_amount")), _f(bar.get("float_mv"))
    p5 = [t for t in prev5_turnovers if t is not None and t > 0]
    avg5 = (sum(p5) / len(p5)) if len(p5) >= 3 else None
    return {
        "lim": lim,
        "one_word": one_word,
        "open_n": (int(bar["open_times"]) if bar.get("open_times") is not None else None),
        "seal": (round(fd / fmv, 6) if (fd is not None and fmv) else None),
        "seal_amt": fd,
        "turn": turn,
        "turn_base": baseline,
        "turn_x": (round(turn / baseline, 4) if (turn is not None and baseline) else None),
        "turn_x5": (round(turn / avg5, 4) if (turn is not None and avg5) else None),
        "cpos": (round(cpos, 4) if cpos is not None else None),
        "vwap": (round(vwap, 4) if vwap is not None else None),
        "vs_vwap": (round((c / vwap - 1.0) * 100.0, 4) if (c and vwap) else None),
        "dd": (
            round((h - c) / pc * 100.0, 4) if (h is not None and c is not None and pc) else None
        ),
        "ushadow": (
            round((h - max(o, c)) / pc * 100.0, 4)
            if (h is not None and o is not None and c is not None and pc)
            else None
        ),
        "ret": (round((c / pc - 1.0) * 100.0, 4) if (c and pc) else None),
        "board": bp,
    }


# ════════════════════════════════════════════════════════════════
# ② 身份(20 日 / 5 日净买方 · 卖方)
# ════════════════════════════════════════════════════════════════


def buyer_seller(net: Mapping[str, float | None]) -> tuple[str, str]:
    """净额 → (买方, 卖方)· 规则与 `game_state.identity_roles` 一致:最大正净额 = 买方、最小负净额 = 卖方 · 全 None ⇒ unknown."""
    known = {k: v for k, v in net.items() if v is not None}
    if not known:
        return "unknown", "unknown"
    pos = {k: v for k, v in known.items() if v > 0}
    neg = {k: v for k, v in known.items() if v < 0}
    buyer = max(pos, key=lambda k: pos[k]) if pos else "none"
    seller = min(neg, key=lambda k: neg[k]) if neg else "none"
    return buyer, seller


def identity_view(
    nets20: Mapping[str, float | None], nets5: Mapping[str, float | None]
) -> dict[str, Any]:
    """两窗净额 ⇒ {b20, n20, s20, sn20, b5, n5, s5, sn5}(n = 该身份净额 · 元)."""
    b20, s20 = buyer_seller(nets20)
    b5, s5 = buyer_seller(nets5)
    return {
        "b20": b20,
        "n20": nets20.get(b20) if b20 in nets20 else None,
        "s20": s20,
        "sn20": nets20.get(s20) if s20 in nets20 else None,
        "b5": b5,
        "n5": nets5.get(b5) if b5 in nets5 else None,
        "s5": s5,
        "sn5": nets5.get(s5) if s5 in nets5 else None,
    }


# ════════════════════════════════════════════════════════════════
# ③ 形态
# ════════════════════════════════════════════════════════════════


def _ge(x: float | None, thr: float) -> bool:
    return x is not None and x >= thr


def _lt(x: float | None, thr: float) -> bool:
    return x is not None and x < thr


def is_lock(r: Mapping[str, Any]) -> bool:
    """锁仓(纯判 · 不看身份)—— ⓓ 判「前一日是否锁仓」与形态判序共用这一处."""
    if r.get("lim") != "U" or r.get("open_n") != 0:
        return False
    if not _ge(r.get("seal"), LOCK_SEAL_RATIO_MIN):
        return False
    return bool(r.get("one_word")) or _lt(r.get("turn_x"), LOCK_TURN_MULT)


def classify_form(r: Mapping[str, Any], idv: Mapping[str, Any]) -> tuple[str, list[str]]:
    """读数 + 身份 ⇒ (form, 成立的条件句列表)· 判序 lock > absorb > distribute > diverge > none · 缺读数 = 该条不成立."""
    if is_lock(r):
        why = ["收盘封涨停 · 开板 0", f"封单/流通 {100 * float(r['seal']):.1f}%"]
        why.append(
            "一字板(换手条件豁免 · 价格全天未离开涨停价)"
            if r.get("one_word")
            else f"换手 {r['turn_x']:.2f}× 常态 < {LOCK_TURN_MULT}"
        )
        return "lock", why
    high_turn = _ge(r.get("turn_x"), HIGH_TURN_MULT)
    bp = float(r.get("board") or 10.0)
    strong = set(STRONG_IDENTITIES)
    if (
        high_turn
        and _ge(r.get("cpos"), ABSORB_CLOSE_POS_MIN)
        and r.get("dd") is not None
        and float(r["dd"]) <= ABSORB_DRAWDOWN_BOARD_FRAC * bp
        and _ge(r.get("vs_vwap"), 0.0)
        and idv.get("b20") in strong
        and (idv.get("n20") or 0) > 0
        and idv.get("b5") in strong
        and (idv.get("n5") or 0) > 0
    ):
        return "absorb", [
            f"换手 {r['turn_x']:.2f}× 常态",
            f"收盘位置 {r['cpos']:.2f} · 距日高 {r['dd']:.2f}%",
            f"收/均价 {r['vs_vwap']:+.2f}%",
            f"20 日买方 {IDENTITY_CN.get(idv['b20'], idv['b20'])} · 5 日买方 {IDENTITY_CN.get(idv['b5'], idv['b5'])}",
        ]
    if (
        high_turn
        and _lt(r.get("vs_vwap"), 0.0)
        and r.get("cpos") is not None
        and float(r["cpos"]) <= DISTRIBUTE_CLOSE_POS_MAX
        and idv.get("s5") in strong
        and (idv.get("sn5") or 0) < 0
    ):
        return "distribute", [
            f"换手 {r['turn_x']:.2f}× 常态",
            f"收/均价 {r['vs_vwap']:+.2f}% · 收盘位置 {r['cpos']:.2f}",
            f"5 日卖方 {IDENTITY_CN.get(idv['s5'], idv['s5'])}",
        ]
    if high_turn or r.get("lim") == "Z":
        why = []
        if high_turn:
            why.append(f"换手 {r['turn_x']:.2f}× 常态")
        if r.get("lim") == "Z":
            why.append("当日炸板")
        return "diverge", why
    return "none", []


# ════════════════════════════════════════════════════════════════
# ④ 失效信号 ⓐ~ⓔ(每条 {"k", "hit": True/False/None, "why"})
# ════════════════════════════════════════════════════════════════


def fail_a(
    prev_idv: Mapping[str, Any] | None,
    nets5_now: Mapping[str, float | None],
    seat_flip_net: float | None,
    seat_flip_why: str | None = None,
) -> dict[str, Any]:
    """ⓐ 强手身份翻转:前一日 20 日 / 5 日净买方(强手)今天 5 日净额 < 0 ∨ 前一日龙虎榜强手净买席位今天合计净卖."""
    strong = set(STRONG_IDENTITIES)
    evaluable = False
    hits: list[str] = []
    if prev_idv:
        for k in ("b20", "b5"):
            who = prev_idv.get(k)
            if who in (None, "unknown"):
                continue
            if who not in strong:
                evaluable = True  # 昨日买方已知且不是强手 ⇒ 没有可翻转的强手(可判 · 未命中)
                continue
            v = nets5_now.get(who)
            if v is None:
                continue  # 强手今天的净额读不到 ⇒ 这一支判不了
            evaluable = True
            if v < 0:
                hits.append(
                    f"昨{'20' if k == 'b20' else '5'} 日净买方{IDENTITY_CN[who]} → 今 5 日净卖 {v / 1e8:+.2f} 亿"
                )
    if seat_flip_net is not None:
        evaluable = True
        if seat_flip_net < 0:
            hits.append(f"昨日强手净买席位今日合计净卖 {seat_flip_net / 1e8:+.2f} 亿")
    if hits:
        return {"k": "a", "hit": True, "why": " · ".join(dict.fromkeys(hits))}
    if evaluable:
        return {"k": "a", "hit": False, "why": seat_flip_why or "强手未翻转"}
    return {"k": "a", "hit": None, "why": "昨日身份未知且席位次日不可见"}


def fail_b(r: Mapping[str, Any]) -> dict[str, Any]:
    """ⓑ 量价背离:换手 ≥ 2× 自身前 5 日均 ∧(收 < 均价 ∨ 长上影)."""
    x5, vv, sh = _f(r.get("turn_x5")), _f(r.get("vs_vwap")), _f(r.get("ushadow"))
    if x5 is None or (vv is None and sh is None):
        return {"k": "b", "hit": None, "why": "前 5 日换手或均价缺"}
    bp = float(r.get("board") or 10.0)
    long_shadow = sh is not None and sh >= FAIL_B_SHADOW_BOARD_FRAC * bp
    below = vv is not None and vv < 0
    if x5 >= FAIL_B_TURN_X5 and (below or long_shadow):
        parts = [f"换手 {x5:.2f}× 前 5 日均"]
        if vv is not None and below:
            parts.append(f"收/均价 {vv:+.2f}%")
        if sh is not None and long_shadow:
            parts.append(f"上影 {sh:.2f}%")
        return {"k": "b", "hit": True, "why": " · ".join(parts)}
    return {"k": "b", "hit": False, "why": f"换手 {x5:.2f}× 前 5 日均"}


def pool_pctile(pool: Sequence[float], x: float, *, presorted: bool = False) -> float:
    """x 在池里的分位(0~100 · ≤ x 的占比 · 与 `game_state.pctile` 同口径,刻度 ×100)· 池已升序 ⇒ 二分(全宇宙一天上千次)."""
    if presorted:
        return 100.0 * bisect.bisect_right(pool, x) / len(pool)
    return 100.0 * sum(1 for v in pool if v <= x) / len(pool)


def retail_jump(
    pool: Sequence[float], score_now: float | None, score_prev: float | None
) -> float | None:
    """散户接盘度 5 日跳升(分位点)= 同一个池里 今日分位 − 5 日前分位 · 池 <`RETAIL_POOL_MIN_N` 或任一端缺 ⇒ None."""
    return retail_jump_by_sig(pool, score_now, pool, score_prev)


def retail_jump_by_sig(
    pool_now: Sequence[float],
    score_now: float | None,
    pool_prev: Sequence[float],
    score_prev: float | None,
    *,
    presorted: bool = False,
) -> float | None:
    """跳升(分位点)= 今日分在「今日签名池」里的分位 − 5 日前分在「5 日前签名池」里的分位.

    签名 = 接盘度四件里哪几件有数(`consensus_job.retail_score`)· 同签名才是同一把尺:件数变了(如今天进了人气榜)
    在各自同类里比相对位置,不把「多算了一件」读成「接盘度跳了」;水平高(换手推进的常态)不会因为高而命中。
    任一池 <`RETAIL_POOL_MIN_N` 或任一端缺 ⇒ None。
    """
    if score_now is None or score_prev is None:
        return None
    if presorted:  # 调用方已去 None 并升序(compute_day 每天每签名排一次)
        a, b = list(pool_now), list(pool_prev)
    else:
        a = sorted(float(v) for v in pool_now if v is not None)
        b = sorted(float(v) for v in pool_prev if v is not None)
    if len(a) < RETAIL_POOL_MIN_N or len(b) < RETAIL_POOL_MIN_N:
        return None
    return round(
        pool_pctile(a, score_now, presorted=True) - pool_pctile(b, score_prev, presorted=True), 2
    )


def hot_rank_scaled_delta(
    rank_today: int | None, rank_5d_ago: int | None, list_len: int | None
) -> float | None:
    """人气件输入(纯函数):5 日名次上升格数按榜长缩放到 `game_state.retail_absorb` 的 ±50 刻度.

    官方归一 `0.5 + Δ/100`(±50 格饱和)按百名榜写;ths 人气榜长 5,000 ⇒ 改成「上升了榜长的几成」:
    Δ' = Δ ÷ (榜长 × `HOT_RANK_SATURATION_LIST_FRAC`) × 50(半个榜 ⇒ 满格,保留原意)。
    语义同官方:今在榜而 5 日前不在 ⇒ 视作 +半个榜(50);今不在榜 ⇒ None;榜长缺 ⇒ 退回官方原刻度(不猜榜长)。
    """
    if rank_today is None:
        return None
    if rank_5d_ago is None:
        return 50.0
    delta = float(rank_5d_ago - rank_today)
    if not list_len or list_len <= 0:
        return delta
    return round(delta / (list_len * HOT_RANK_SATURATION_LIST_FRAC) * 50.0, 4)


def fail_c(jump: float | None) -> dict[str, Any]:
    """ⓒ 散户接盘度 5 日跳升 ≥ 30 分位点."""
    if jump is None:
        return {"k": "c", "hit": None, "why": "接盘度缺或分位池不足"}
    if jump >= FAIL_C_JUMP_PCTILE_PTS:
        return {"k": "c", "hit": True, "why": f"5 日跳升 {jump:+.0f} 分位点"}
    return {"k": "c", "hit": False, "why": f"5 日 {jump:+.0f} 分位点"}


def fail_d(prev_r: Mapping[str, Any] | None, r: Mapping[str, Any]) -> dict[str, Any]:
    """ⓓ 前一日锁仓 ⇒ 今天开板没回封(收盘不是 U)或封单骤减 > 50%;前一日不是锁仓 ⇒ 不适用(False)."""
    if prev_r is None:
        return {"k": "d", "hit": None, "why": "前一交易日读数缺"}
    if not is_lock(prev_r):
        return {"k": "d", "hit": False, "why": "前一日非锁仓 · 不适用"}
    if r.get("lim") != "U":
        tag = "炸板" if r.get("lim") == "Z" else ("跌停" if r.get("lim") == "D" else "未封板")
        return {"k": "d", "hit": True, "why": f"昨锁仓 · 今{tag}(开板未回封)"}
    a0, a1 = _f(prev_r.get("seal_amt")), _f(r.get("seal_amt"))
    if a0 and a1 is not None and a1 < (1.0 - FAIL_D_SEAL_DROP) * a0:
        return {
            "k": "d",
            "hit": True,
            "why": f"封单 {a0 / 1e8:.2f} → {a1 / 1e8:.2f} 亿(−{100 * (1 - a1 / a0):.0f}%)",
        }
    if a0 and a1 is not None:
        return {"k": "d", "hit": False, "why": f"封单 {a0 / 1e8:.2f} → {a1 / 1e8:.2f} 亿"}
    return {"k": "d", "hit": False, "why": "昨锁仓 · 今仍封板(封单额缺 · 不判骤减)"}


def fail_e(mainline_known: bool, member_basis: str | None) -> dict[str, Any]:
    """ⓔ 所在主线派发确认(DEC-312 线状态):`mainline_known` = 当日主线表有行;`member_basis` = 本票所在派发确认簇的依据句(不在 = None)."""
    if member_basis:
        return {"k": "e", "hit": True, "why": member_basis}
    if not mainline_known:
        return {"k": "e", "hit": None, "why": "当日主线表无行"}
    return {"k": "e", "hit": False, "why": "所在主线未见派发确认"}


def count_hits(signals: Iterable[Mapping[str, Any]]) -> int:
    return sum(1 for s in signals if s.get("hit") is True)


# ════════════════════════════════════════════════════════════════
# ⑤ 组装一行
# ════════════════════════════════════════════════════════════════

#: form_basis 里落的读数键(顺序 = 卡面顺序)
BASIS_KEYS: tuple[str, ...] = (
    "lim",
    "one_word",
    "open_n",
    "seal",
    "turn",
    "turn_base",
    "turn_x",
    "turn_x5",
    "cpos",
    "vs_vwap",
    "dd",
    "ushadow",
    "ret",
    "board",
)
IDENTITY_KEYS: tuple[str, ...] = ("b20", "n20", "s20", "sn20", "b5", "n5", "s5", "sn5")


def assemble_row(
    trade_date: date,
    code: str,
    r: Mapping[str, Any],
    idv: Mapping[str, Any],
    signals: Sequence[Mapping[str, Any]],
    retail_score: float | None,
    jump: float | None,
    presence: Mapping[str, Any],
) -> dict[str, Any]:
    """⇒ `stock_consensus_daily` 一行(form_basis = [{k, v}] 读数 + 身份 + 成立条件句 · fail_signals = ⓐ~ⓔ 五条)."""
    form, why = classify_form(r, idv)
    basis: list[dict[str, Any]] = [{"k": k, "v": r.get(k)} for k in BASIS_KEYS]
    basis += [
        {
            "k": k,
            "v": (round(float(idv[k]), 2) if isinstance(idv.get(k), int | float) else idv.get(k)),
        }
        for k in IDENTITY_KEYS
    ]
    basis.append({"k": "why", "v": why})
    return {
        "trade_date": trade_date,
        "code": code,
        "form": form,
        "form_basis": basis,
        "fail_signals": [dict(s) for s in signals],
        "fail_hits": count_hits(signals),
        "retail_absorb": (round(float(retail_score), 2) if retail_score is not None else None),
        "retail_absorb_5d_jump": jump,
        "inputs_presence": dict(presence),
    }


def basis_map(form_basis: Any) -> dict[str, Any]:
    """form_basis([{k, v}])⇒ {k: v}(读方用 · 容忍 None / 坏行)."""
    out: dict[str, Any] = {}
    for e in form_basis or []:
        if isinstance(e, Mapping) and "k" in e:
            out[str(e["k"])] = e.get("v")
    return out


# ════════════════════════════════════════════════════════════════
# ⑥ 盘中子集 · ⓑ「放量收均价下」(总控接 tactic_digest READINGS 行)
# ════════════════════════════════════════════════════════════════


def intraday_fail_b(reading_row: Mapping[str, Any]) -> dict[str, Any] | None:
    """盘中 ⓑ(纯函数)· `reading_row` = `intraday_readings_5min` 一行(dict)· 读数缺 ⇒ None(判不了,不猜).

    放量 = 近 30 分钟成交额 `amt_30m` ≥ `INTRADAY_B_AMT_X` × 前 30 分钟 `amt_prev_30m`(盘中没有「自身 5 日均」的同时刻量,用加速代替);
    且(现价 < 当日均价 `vwap` ∨ 长上影:(`lvl_day_high` − 现价)÷ 昨收 ≥ `FAIL_B_SHADOW_BOARD_FRAC` × 板幅)。
    返 {"k": "b", "hit", "label", "why", "readings"}。

    ⚠️ 判据无法区分的情况(如实):开盘放量后走弱(高开低走)—— 读数表的 `amt_prev_30m` 要再往前 6 根 5 分钟 K,
    开盘头 30 分钟的爆量没有可比的「前 30 分钟」⇒ 放量一支要到 ~10:25 才可算,而那时量已回落(10-16 605058 回放:
    10:45 起价一直在均价下 −0.8 ~ −2.9%、距日高 7 ~ 9%,加速比始终 ≤1.5× ⇒ 全天 0 次命中)。价的一半照印在 `why`
    (价/均价 · 距日高),执行官读数时看得到;收盘后的日线 ⓑ 用「换手对自身 5 日均」补这一缺口。
    """
    px, vwap = _f(reading_row.get("price")), _f(reading_row.get("vwap"))
    a30, a_prev = _f(reading_row.get("amt_30m")), _f(reading_row.get("amt_prev_30m"))
    if not px or not vwap or a30 is None or not a_prev:
        return None
    hi, pc = _f(reading_row.get("lvl_day_high")), _f(reading_row.get("lvl_prev_close"))
    bp = board_pct(str(reading_row.get("code") or ""))
    amt_x = a30 / a_prev
    vs_vwap = (px / vwap - 1.0) * 100.0
    shadow = ((hi - px) / pc * 100.0) if (hi and pc) else None
    long_shadow = shadow is not None and shadow >= FAIL_B_SHADOW_BOARD_FRAC * bp
    hit = amt_x >= INTRADAY_B_AMT_X and (vs_vwap < 0 or long_shadow)
    parts = [f"近 30 分钟额 {amt_x:.1f}× 前 30 分钟", f"价/均价 {vs_vwap:+.2f}%"]
    if shadow is not None:
        parts.append(f"距日高 {shadow:.2f}%")
    return {
        "k": "b",
        "hit": bool(hit),
        "label": "盘中放量收均价下" if hit else "盘中未见放量收均价下",
        "why": " · ".join(parts),
        "readings": {
            "amt_x": round(amt_x, 3),
            "vs_vwap": round(vs_vwap, 3),
            "shadow_pct": (round(shadow, 3) if shadow is not None else None),
            "board": bp,
        },
    }


# ════════════════════════════════════════════════════════════════
# ⑦ 渲染(纯 · 读方给行 dict)
# ════════════════════════════════════════════════════════════════


def _yi(v: Any) -> str:
    x = _f(v)
    return "—" if x is None else f"{x / 1e8:+.2f}亿"


def render_line(row: Mapping[str, Any], name: str | None = None, badge: str | None = None) -> str:
    """一行 `stock_consensus_daily` ⇒ 一句人话(证据包 / 就绪包 / 快审包同一句).

    例:`605058 澳弘电子 · 一致看多 absorb 承接 · 换手 12.95%(常态 1.62% · 8.0×)· 收盘位置 1.00 · 收/均价 +4.31% ·
    20日买方 机构 +0.17亿 / 5日 机构 +0.67亿 · 散户接盘 74(5日 +21 分位点)· 失效 0/5`
    """
    b = basis_map(row.get("form_basis"))
    form = str(row.get("form") or "none")
    head = f"{row.get('code')} {name or ''}".rstrip()
    seg = [f"{head} · 一致看多 {form} {FORM_CN.get(form, form)}"]
    if b.get("lim") == "U":
        seg.append(
            ("一字板" if b.get("one_word") else "封板")
            + (f" · 开板 {b['open_n']}" if b.get("open_n") is not None else "")
            + (f" · 封单/流通 {100 * float(b['seal']):.1f}%" if b.get("seal") is not None else "")
        )
    elif b.get("lim") == "Z":
        seg.append("炸板")
    elif b.get("lim") == "D":
        seg.append("跌停")
    if b.get("turn") is not None:
        t = f"换手 {float(b['turn']):.2f}%"
        if b.get("turn_base") is not None and b.get("turn_x") is not None:
            t += f"(常态 {float(b['turn_base']):.2f}% · {float(b['turn_x']):.1f}×)"
        else:
            t += "(常态缺 ⇒ 承接 / 出货 / 分歧判不了)"
        seg.append(t)
    else:
        seg.append("换手缺(形态只认一字锁仓 · 其余判不了)")
    if b.get("cpos") is not None and not b.get("one_word"):
        seg.append(f"收盘位置 {float(b['cpos']):.2f}")
    if b.get("vs_vwap") is not None and not b.get("one_word"):
        seg.append(f"收/均价 {float(b['vs_vwap']):+.2f}%")
    if b.get("b20") not in (None, "unknown") or b.get("b5") not in (None, "unknown"):
        seg.append(
            f"20日买方 {IDENTITY_CN.get(str(b.get('b20')), b.get('b20'))} {_yi(b.get('n20'))}"
            f" / 5日 {IDENTITY_CN.get(str(b.get('b5')), b.get('b5'))} {_yi(b.get('n5'))}"
        )
    else:
        seg.append("身份读数缺(窗内无龙虎榜 / 两融)")
    ra, jp = row.get("retail_absorb"), row.get("retail_absorb_5d_jump")
    if ra is not None:
        seg.append(
            f"散户接盘 {float(ra):.0f}"
            + (f"(5日 {float(jp):+.0f} 分位点)" if jp is not None else "")
        )
    sigs = [s for s in (row.get("fail_signals") or []) if isinstance(s, Mapping)]
    hits = [s for s in sigs if s.get("hit") is True]
    known = sum(1 for s in sigs if s.get("hit") is not None)
    n_hit = len(hits)
    if n_hit >= FAIL_EXIT_HITS:
        tag = f"⛔ 失效 {n_hit} 条(离场读数)"
    elif n_hit >= FAIL_WARN_HITS:
        tag = f"⚠ 失效 {n_hit} 条(警示)"
    else:
        tag = f"失效 0/{known}"
    if hits:
        tag += ":" + " · ".join(
            f"{s['k']} {FAIL_CN.get(str(s['k']), '')} {s.get('why') or ''}".rstrip() for s in hits
        )
    seg.append(tag)
    if badge:
        seg.append(badge)
    return " · ".join(seg)


__all__ = [
    "ABSORB_CLOSE_POS_MIN",
    "ABSORB_DRAWDOWN_BOARD_FRAC",
    "BASIS_KEYS",
    "CONSENSUS_FORMS",
    "DISTRIBUTE_CLOSE_POS_MAX",
    "FAIL_B_SHADOW_BOARD_FRAC",
    "FAIL_B_TURN_X5",
    "FAIL_CN",
    "FAIL_C_JUMP_PCTILE_PTS",
    "FAIL_D_SEAL_DROP",
    "FAIL_EXIT_HITS",
    "FAIL_KEYS",
    "FAIL_WARN_HITS",
    "FORM_CN",
    "HIGH_TURN_MULT",
    "HOT_RANK_SATURATION_LIST_FRAC",
    "IDENTITY_KEYS",
    "IDENTITY_WINDOW_LONG_TD",
    "IDENTITY_WINDOW_SHORT_TD",
    "INTRADAY_B_AMT_X",
    "IN_PLAY_LOOKBACK_TD",
    "LOCK_SEAL_RATIO_MIN",
    "LOCK_TURN_MULT",
    "RETAIL_JUMP_TD",
    "RETAIL_POOL_MIN_N",
    "RETAIL_POOL_TD",
    "STRONG_IDENTITIES",
    "TURN_BASELINE_LOOKBACK_TD",
    "TURN_BASELINE_MIN_N",
    "TURN_BASELINE_N",
    "assemble_row",
    "basis_map",
    "board_pct",
    "buyer_seller",
    "classify_form",
    "count_hits",
    "day_readings",
    "fail_a",
    "fail_b",
    "fail_c",
    "fail_d",
    "fail_e",
    "hot_rank_scaled_delta",
    "identity_view",
    "intraday_fail_b",
    "is_lock",
    "is_traded",
    "pool_pctile",
    "render_line",
    "retail_jump",
    "retail_jump_by_sig",
    "turnover_baseline",
]
