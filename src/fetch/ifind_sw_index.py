"""占位模块:这一路数据接口没有随公开版提供,需要按自己的数据账号实现。

函数名保持不变,系统其它部分照常 import;真正调用时抛 NotImplementedError。
"""

from __future__ import annotations

_MSG = "未接入:请实现 src.fetch.ifind_sw_index 里的数据接口(见 docs/DATA-ADAPTER.md)"


class SwMember:
    def __init__(self, *args, **kwargs):
        raise NotImplementedError(_MSG)


class SwNotReadyError(RuntimeError):
    pass


def backfill_kline(*args, **kwargs):
    raise NotImplementedError(_MSG)


def build_member_rows(*args, **kwargs):
    raise NotImplementedError(_MSG)


def current_sw_codes(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fetch_index_constituents(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fetch_index_turnover(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fetch_members(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fetch_sw_kline(*args, **kwargs):
    raise NotImplementedError(_MSG)


def heal_recent_kline(*args, **kwargs):
    raise NotImplementedError(_MSG)


def index_valuations(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_fetch_ifind_sw_index(*args, **kwargs):
    raise NotImplementedError(_MSG)


def kline_gaps(*args, **kwargs):
    raise NotImplementedError(_MSG)


def main(*args, **kwargs):
    raise NotImplementedError(_MSG)


def map_levels(*args, **kwargs):
    raise NotImplementedError(_MSG)


def parse_members(*args, **kwargs):
    raise NotImplementedError(_MSG)


def prune(*args, **kwargs):
    raise NotImplementedError(_MSG)


def ratio(*args, **kwargs):
    raise NotImplementedError(_MSG)


def recompute_valuations(*args, **kwargs):
    raise NotImplementedError(_MSG)


def refresh_members(*args, **kwargs):
    raise NotImplementedError(_MSG)


def run_day(*args, **kwargs):
    raise NotImplementedError(_MSG)


def scan_catalog(*args, **kwargs):
    raise NotImplementedError(_MSG)


def sw_valuations(*args, **kwargs):
    raise NotImplementedError(_MSG)


def to_si(*args, **kwargs):
    raise NotImplementedError(_MSG)


def to_sl(*args, **kwargs):
    raise NotImplementedError(_MSG)


def valuation_basis_for(*args, **kwargs):
    raise NotImplementedError(_MSG)


def write_index_valuation(*args, **kwargs):
    raise NotImplementedError(_MSG)


def write_members(*args, **kwargs):
    raise NotImplementedError(_MSG)


def write_sw_kline(*args, **kwargs):
    raise NotImplementedError(_MSG)


def write_sw_valuation(*args, **kwargs):
    raise NotImplementedError(_MSG)
