"""占位模块:这一路数据接口没有随公开版提供,需要按自己的数据账号实现。

函数名保持不变,系统其它部分照常 import;真正调用时抛 NotImplementedError。
"""

from __future__ import annotations

_MSG = "未接入:请实现 src.fetch.ifind_earnings_forecast 里的数据接口(见 docs/DATA-ADAPTER.md)"


def fill_periods(*args, **kwargs):
    raise NotImplementedError(_MSG)


def gapfill_periods(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_ifind_earnings_forecast_gapfill(*args, **kwargs):
    raise NotImplementedError(_MSG)


def main(*args, **kwargs):
    raise NotImplementedError(_MSG)


def map_forecast_type(*args, **kwargs):
    raise NotImplementedError(_MSG)


def near_dup_with_tushare(*args, **kwargs):
    raise NotImplementedError(_MSG)


def pct_from_summary(*args, **kwargs):
    raise NotImplementedError(_MSG)


def period_query(*args, **kwargs):
    raise NotImplementedError(_MSG)


def rows_for_period(*args, **kwargs):
    raise NotImplementedError(_MSG)


def write_gap_rows(*args, **kwargs):
    raise NotImplementedError(_MSG)
