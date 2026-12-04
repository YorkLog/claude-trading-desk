"""占位模块:这一路数据接口没有随公开版提供,需要按自己的数据账号实现。

函数名保持不变,系统其它部分照常 import;真正调用时抛 NotImplementedError。
"""

from __future__ import annotations

_MSG = "未接入:请实现 src.fetch.ifind_chem_price_edb 里的数据接口(见 docs/DATA-ADAPTER.md)"


def fetch(*args, **kwargs):
    raise NotImplementedError(_MSG)


def format_spot_cell(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_fetch_ifind_chem_price_edb(*args, **kwargs):
    raise NotImplementedError(_MSG)


def main(*args, **kwargs):
    raise NotImplementedError(_MSG)


def rows_from_edb(*args, **kwargs):
    raise NotImplementedError(_MSG)


def run(*args, **kwargs):
    raise NotImplementedError(_MSG)


def spot_cells(*args, **kwargs):
    raise NotImplementedError(_MSG)


def upsert(*args, **kwargs):
    raise NotImplementedError(_MSG)
