"""行业 ETF 映射表读口(整链 1.12 · DEC-331 · 2026-11-09)· 单一真相 = `config/etf_line_map.yaml`.

写口侧 = 白天买入写口 `desk_act.etf_wide_line_checks`(DEC-341 起行业 ETF 作载体 · 三本账都可用):机器只核三样 ——
在表里 · 第 ① 行认的对象(`lines` 的原因词线 / `ths_boards` 的板块)对得上 · 对象那一拍读数新鲜;五行另须引 ETF 自己的两条读数之一。
🪦 旧门「14:30 之后 · 本线封板 ≥10 家 · 与线成员重合度达标」随 DEC-341 退(前两样退成指令账背景读数 · 重合度不再算)。
运行侧(P1:`board_rules` 板幅 · 线状态底线 · `SAME_LINE_MAX`)按 `lines` 认 ETF 的归属线、按 `limit_pct` 认涨跌幅。初版按 ETF 名称 + 跟踪指数手配。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

# 🔴 2026-11-11 统一口径:ETF 码判据只有一处 = `board_rules.is_etf_code`(沪 51 / 56 / 58 · 深 15 · 深 16 是 LOF 不算)·
#    这里原先另写一份且认 16 号段 ⇒ 同一只码两处判法相反;名字保留给现有调用方(`battle_plan` 写口 · 测试)
from src.core.board_rules import is_etf_code

MAP_PATH = Path(__file__).resolve().parents[2] / "config" / "etf_line_map.yaml"
#: 🪦 原「宽线 ETF 腿只许 ④ 尾盘确认」的买法常量回修四 D3 删(买法编号那套随夜里买单退场 · 全仓没有读方);
#:   「14:30 之后」改由白天写口 `desk_act.etf_wide_line_checks` 按契约例外的定义核(`ETF_LINE_FROM_HHMM`)


@lru_cache(maxsize=1)
def _load(path_str: str) -> dict[str, dict[str, Any]]:
    data = yaml.safe_load(Path(path_str).read_text(encoding="utf-8")) or {}
    out: dict[str, dict[str, Any]] = {}
    for e in data.get("etfs") or []:
        if isinstance(e, dict) and e.get("code"):
            out[str(e["code"])] = dict(e)
    return out


def etf_map(path: Path | None = None) -> dict[str, dict[str, Any]]:
    """{ETF 码: 表项}(读失败抛给调用方 · 写口按「不在表」拒)."""
    return dict(_load(str(path or MAP_PATH)))


def etf_lines(code: str, path: Path | None = None) -> list[str]:
    """ETF 映射到的线(题材键)· 不在表 ⇒ []."""
    return [str(x) for x in (etf_map(path).get(str(code)) or {}).get("lines") or []]


__all__ = [
    "MAP_PATH",
    "etf_lines",
    "etf_map",
    "is_etf_code",
]
