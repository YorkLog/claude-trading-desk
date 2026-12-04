"""三套分类对照表 · 每日自动重算 job(DEC-287 M-2 · W1-F F.2 · 17:20 · 0-LLM)

`src/db/sector_taxonomy.run_sector_taxonomy_map`:按成员重叠自动对一版(`source='auto'` 行 upsert · `ruled` 行不覆盖)。
时刻 17:20 = 板块目录与成分 17:10 `ifind_boards`(`.TI` 板块 · 写完即 `concept_taxonomy`)之后、20:08 证据包之前;
周一 00:40 的 iFinD 独有概念板块刷新不影响(那些 `001042_*` 无 .TI 码,本表只认 .TI 锚)。
表未建(0305 未跑)⇒ 只 warning 返 `table_missing`,不抛。
"""

from __future__ import annotations

from typing import Any

from src.db.sector_taxonomy import run_sector_taxonomy_map
from src.scheduler.registry import scheduled_job


@scheduled_job(
    trigger="cron",
    operation="sector_taxonomy_map",
    trading_day_only=False,
    hour=17,
    minute=20,
)
def job_sector_taxonomy_map() -> dict[str, Any]:
    """17:20 · 对照表自动重算(每日 · 板块目录 17:10 之后)· 幂等."""
    return run_sector_taxonomy_map()


if __name__ == "__main__":  # pragma: no cover · 手跑入口(部署后首次建数 · 工单 §2.5 ②)
    import sys

    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    print(run_sector_taxonomy_map())
