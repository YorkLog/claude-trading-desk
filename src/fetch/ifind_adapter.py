"""占位模块:这一路数据接口没有随公开版提供,需要按自己的数据账号实现。

函数名保持不变,系统其它部分照常 import;真正调用时抛 NotImplementedError。
"""

from __future__ import annotations

_MSG = "未接入:请实现 src.fetch.ifind_adapter 里的数据接口(见 docs/DATA-ADAPTER.md)"

BJ_TX_GAP = ""

class IfindAdapter:
    def __init__(self, *args, **kwargs):
        raise NotImplementedError(_MSG)


def _to_ths_code(*args, **kwargs):
    raise NotImplementedError(_MSG)


def aggregate_bars(*args, **kwargs):
    raise NotImplementedError(_MSG)


def ds_rows_to_bars(*args, **kwargs):
    raise NotImplementedError(_MSG)


def get_ifind(*args, **kwargs):
    raise NotImplementedError(_MSG)


def valid_bar_time(*args, **kwargs):
    raise NotImplementedError(_MSG)
