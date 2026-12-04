"""占位模块:这一路数据接口没有随公开版提供,需要按自己的数据账号实现。

函数名保持不变,系统其它部分照常 import;真正调用时抛 NotImplementedError。
"""

from __future__ import annotations

_MSG = "未接入:请实现 src.fetch.ifind_etf_fund 里的数据接口(见 docs/DATA-ADAPTER.md)"


class EtfFundNotReadyError(RuntimeError):
    pass


def build_rows(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fetch_day(*args, **kwargs):
    raise NotImplementedError(_MSG)


def first_ready_line(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fund_type_of(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_fetch_ifind_etf_fund(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_fetch_ifind_etf_fund_2130(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_fetch_ifind_etf_fund_2320(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_fetch_ifind_etf_fund_am(*args, **kwargs):
    raise NotImplementedError(_MSG)


def main(*args, **kwargs):
    raise NotImplementedError(_MSG)


def run_day(*args, **kwargs):
    raise NotImplementedError(_MSG)


def run_recent(*args, **kwargs):
    raise NotImplementedError(_MSG)


def write_day(*args, **kwargs):
    raise NotImplementedError(_MSG)
