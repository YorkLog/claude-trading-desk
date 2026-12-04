"""占位模块:这一路数据接口没有随公开版提供,需要按自己的数据账号实现。

函数名保持不变,系统其它部分照常 import;真正调用时抛 NotImplementedError。
"""

from __future__ import annotations

_MSG = "未接入:请实现 src.fetch.ifind_block_trade 里的数据接口(见 docs/DATA-ADAPTER.md)"


class BlockTradeNotReadyError(RuntimeError):
    pass


def build_detail_rows(*args, **kwargs):
    raise NotImplementedError(_MSG)


def build_summary_rows(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fetch_detail(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fetch_sse(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fetch_summary(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_fetch_ifind_block_trade(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_fetch_ifind_block_trade_recheck(*args, **kwargs):
    raise NotImplementedError(_MSG)


def main(*args, **kwargs):
    raise NotImplementedError(_MSG)


def rederive_early_footprint_after_recheck(*args, **kwargs):
    raise NotImplementedError(_MSG)


def rederive_market_state_after_recheck(*args, **kwargs):
    raise NotImplementedError(_MSG)


def run_day(*args, **kwargs):
    raise NotImplementedError(_MSG)


def run_range(*args, **kwargs):
    raise NotImplementedError(_MSG)


def write_detail(*args, **kwargs):
    raise NotImplementedError(_MSG)


def write_summary(*args, **kwargs):
    raise NotImplementedError(_MSG)
