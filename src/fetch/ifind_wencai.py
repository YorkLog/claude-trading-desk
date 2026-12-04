"""占位模块:这一路数据接口没有随公开版提供,需要按自己的数据账号实现。

函数名保持不变,系统其它部分照常 import;真正调用时抛 NotImplementedError。
"""

from __future__ import annotations

_MSG = "未接入:请实现 src.fetch.ifind_wencai 里的数据接口(见 docs/DATA-ADAPTER.md)"


def fetch_actual_controller(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fetch_hot_money_ifind(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fetch_hot_rank_ifind(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fill_top10_float_concentration(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_fill_top10_float_concentration(*args, **kwargs):
    raise NotImplementedError(_MSG)


def map_hot_money_rows(*args, **kwargs):
    raise NotImplementedError(_MSG)


def map_hot_rank_rows(*args, **kwargs):
    raise NotImplementedError(_MSG)
