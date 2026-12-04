"""占位模块:这一路数据接口没有随公开版提供,需要按自己的数据账号实现。

函数名保持不变,系统其它部分照常 import;真正调用时抛 NotImplementedError。
"""

from __future__ import annotations

_MSG = "未接入:请实现 src.fetch.ifind_history_drip 里的数据接口(见 docs/DATA-ADAPTER.md)"


def apply_valuation(*args, **kwargs):
    raise NotImplementedError(_MSG)


def build_valuation_stage(*args, **kwargs):
    raise NotImplementedError(_MSG)


def capflow_days_pending(*args, **kwargs):
    raise NotImplementedError(_MSG)


def heal_reserve_points(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_ifind_history_drip(*args, **kwargs):
    raise NotImplementedError(_MSG)


def main(*args, **kwargs):
    raise NotImplementedError(_MSG)


def refill_capflow_day(*args, **kwargs):
    raise NotImplementedError(_MSG)


def refill_valuation_day(*args, **kwargs):
    raise NotImplementedError(_MSG)


def run_drip(*args, **kwargs):
    raise NotImplementedError(_MSG)


def spendable(*args, **kwargs):
    raise NotImplementedError(_MSG)


def valuation_days_pending(*args, **kwargs):
    raise NotImplementedError(_MSG)
