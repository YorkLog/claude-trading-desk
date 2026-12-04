"""占位模块:这一路数据接口没有随公开版提供,需要按自己的数据账号实现。

函数名保持不变,系统其它部分照常 import;真正调用时抛 NotImplementedError。
"""

from __future__ import annotations

_MSG = "未接入:请实现 src.fetch.ifind_pool_ledger 里的数据接口(见 docs/DATA-ADAPTER.md)"


def append_server_snapshot(*args, **kwargs):
    raise NotImplementedError(_MSG)


def read_snapshots(*args, **kwargs):
    raise NotImplementedError(_MSG)


def read_usage_calls(*args, **kwargs):
    raise NotImplementedError(_MSG)


def reconcile_day(*args, **kwargs):
    raise NotImplementedError(_MSG)


def render_digest_section(*args, **kwargs):
    raise NotImplementedError(_MSG)


def server_delta(*args, **kwargs):
    raise NotImplementedError(_MSG)


def window_gaps(*args, **kwargs):
    raise NotImplementedError(_MSG)
