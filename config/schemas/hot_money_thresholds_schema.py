"""hot_money_thresholds.yaml pydantic schema(A-6 阶段 5 · DEC-026)

反偷懒硬门:
- 所有字段必填 · 缺字段 pydantic raise
- 金额 / 股数 >= 0 · 百分比 0-100 · 倍数 >= 1.0
- 时间格式 HH:MM 正则校验
"""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict, Field, field_validator

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class Hook63Thresholds(BaseModel):
    model_config = ConfigDict(extra="forbid")

    single_order_amount: int = Field(ge=0, description="单笔金额阈值(元)")
    single_order_shares: int = Field(ge=0, description="单笔股数阈值(股)")
    daily_net_buy_large: int = Field(ge=0, description="日终净买大单累计阈值(元)")
    tail_concentration_pct: float = Field(ge=0.0, le=100.0, description="尾盘大单占比阈值 %")
    tail_time_start: str = Field(description="尾盘窗口起(HH:MM)")
    tail_time_end: str = Field(description="尾盘窗口止(HH:MM)")
    turnover_rate_multiple: float = Field(
        ge=1.0, description="换手率异常倍数(当日 / 历史 20 日均值)"
    )

    @field_validator("tail_time_start", "tail_time_end")
    @classmethod
    def _check_time_format(cls, v: str) -> str:
        if not _TIME_RE.match(v):
            raise ValueError(f"时间格式非法(期望 HH:MM)· got '{v}'")
        return v


class HotMoneyThresholdsSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hook_63_thresholds: Hook63Thresholds


__all__ = ["Hook63Thresholds", "HotMoneyThresholdsSchema"]
