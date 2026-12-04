"""证据包「输入覆盖表」的键清单(DEC-243 D2.2 · 2026-09-25)—— `record_decision` 校验 `unknown_gap_sources` 用的轻镜像.

为什么单开一个模块:`unknown_kind='data_gap'` 必须点名缺的源,键名要与证据包覆盖表(`evidence_pack.build_input_coverage`
的 `_PER_CODE_SINGLE` ∪ `_PER_CODE_MULTI`)一致,否则周会念「data_gap 桶点名的源分布」对不上覆盖表;而 MCP 进程 import
`src.fetch.evidence_pack`(几千行 · 带 job 注册)只为拿 38 个键,代价不对。⇒ 这里放一份轻镜像,
守卫 `tests/unit/test_dec243_unknown_kind_and_basis.py` 钉两者集合相等(三份镜像纪律 · 铁律 38④)。
"""

from __future__ import annotations

#: 与 `src.fetch.evidence_pack._PER_CODE_SINGLE` + `_PER_CODE_MULTI` 的键**集合相等**(守卫钉 · 改那边必改这边)
COVERAGE_INPUT_KEYS: tuple[str, ...] = (
    "price",
    "basic",
    "flow",
    "flow_dc",
    "margin",
    "block",
    "disposal",
    "accumulation",
    "lhb",
    "chip",
    "holders",
    "hot",
    "hot_em",  # DEC-287 F-3 · W2-5(2026-10-14)· 东财人气(并排同花顺 hot · 迁移 0307)
    "concept",
    "fwd",
    "sys_eps",
    "repeat_bet",
    "sw",
    "pledge",
    "survey",
    "pool",
    "footprint",
    "limit",
    "auction",
    "persona",
    "stock",
    "rhythm",
    "ah",
    "exit_quality",
    "earnings_next",
    "lhb_seats",
    "hot_money",
    "hm_round_trip",  # DEC-273 L2 · 游资双向(只印)
    "cal_earnings",
    "cal_unlock",
    "cal_dividend",
    "decisions",
    "reflections",
    "consensus_rc",
    "top10_float",
    # W3(DEC-246 · 2026-09-26)· 四个 tushare 独有维度输入类
    "flow_l2",
    "tdx",
    "exch_alert",
    "seasoned",
    # W5(DEC-247 · 2026-09-26)· tushare 筹码模型最新行
    "chip_ts",
    # W7(DEC-248 · 2026-09-26)· 技术因子三因子截面分位
    "tech",
    # DEC-261 批 3 后半(2026-10-02)· 票级博弈状态行(深页「博弈」一行 · 缺 = `unknown_gap_sources` 可点名的源)
    "game_state",
)

UNKNOWN_KINDS: tuple[str, ...] = ("data_gap", "judgment")
