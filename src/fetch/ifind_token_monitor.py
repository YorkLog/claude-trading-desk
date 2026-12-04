"""占位模块:这一路数据接口没有随公开版提供,需要按自己的数据账号实现。

函数名保持不变,系统其它部分照常 import;真正调用时抛 NotImplementedError。
"""

from __future__ import annotations

_MSG = "未接入:请实现 src.fetch.ifind_token_monitor 里的数据接口(见 docs/DATA-ADAPTER.md)"


def check_token_expiry(*args, **kwargs):
    raise NotImplementedError(_MSG)

is_basic_pool_exhausted = None

def job_ifind_token_monitor(*args, **kwargs):
    raise NotImplementedError(_MSG)


def probe_dp_quota(*args, **kwargs):
    raise NotImplementedError(_MSG)


def probe_quote_quota(*args, **kwargs):
    raise NotImplementedError(_MSG)
