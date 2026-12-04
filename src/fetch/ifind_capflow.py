"""占位模块:这一路数据接口没有随公开版提供,需要按自己的数据账号实现。

函数名保持不变,系统其它部分照常 import;真正调用时抛 NotImplementedError。
"""

from __future__ import annotations

_MSG = "未接入:请实现 src.fetch.ifind_capflow 里的数据接口(见 docs/DATA-ADAPTER.md)"


class CapflowNotReadyError(RuntimeError):
    pass


def backfill_individual(*args, **kwargs):
    raise NotImplementedError(_MSG)


def board_params(*args, **kwargs):
    raise NotImplementedError(_MSG)


def build_individual_rows(*args, **kwargs):
    raise NotImplementedError(_MSG)


def build_market_row(*args, **kwargs):
    raise NotImplementedError(_MSG)


def catchup_needed(*args, **kwargs):
    raise NotImplementedError(_MSG)


def dedupe_board_rows(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fetch_individual(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fill_bj_flow(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fill_flow_dc(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_fetch_ifind_capflow(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_fill_board_flow_dc(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_fill_flow_dc_catchup(*args, **kwargs):
    raise NotImplementedError(_MSG)


def main(*args, **kwargs):
    raise NotImplementedError(_MSG)


def reconcile_board_flows(*args, **kwargs):
    raise NotImplementedError(_MSG)


def refresh_board_pct_if_missing(*args, **kwargs):
    raise NotImplementedError(_MSG)


def run_day(*args, **kwargs):
    raise NotImplementedError(_MSG)


def upsert_individual(*args, **kwargs):
    raise NotImplementedError(_MSG)


def write_boards(*args, **kwargs):
    raise NotImplementedError(_MSG)


def write_market(*args, **kwargs):
    raise NotImplementedError(_MSG)
