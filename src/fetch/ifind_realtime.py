"""占位模块:这一路数据接口没有随公开版提供,需要按自己的数据账号实现。

函数名保持不变,系统其它部分照常 import;真正调用时抛 NotImplementedError。
"""

from __future__ import annotations

_MSG = "未接入:请实现 src.fetch.ifind_realtime 里的数据接口(见 docs/DATA-ADAPTER.md)"

RQ_BATCH = 0
SNAPSHOT_INDICATORS = ""
_LIMIT_EPS = 0.0

def _is_index(*args, **kwargs):
    raise NotImplementedError(_MSG)


def a_share_codes(*args, **kwargs):
    raise NotImplementedError(_MSG)


def last_prices(*args, **kwargs):
    raise NotImplementedError(_MSG)


def limit_state(*args, **kwargs):
    raise NotImplementedError(_MSG)


def market_snapshot(*args, **kwargs):
    raise NotImplementedError(_MSG)


def normalize(*args, **kwargs):
    raise NotImplementedError(_MSG)


def quotes(*args, **kwargs):
    raise NotImplementedError(_MSG)
