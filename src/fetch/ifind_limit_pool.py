"""占位模块:这一路数据接口没有随公开版提供,需要按自己的数据账号实现。

函数名保持不变,系统其它部分照常 import;真正调用时抛 NotImplementedError。
"""

from __future__ import annotations

_MSG = "未接入:请实现 src.fetch.ifind_limit_pool 里的数据接口(见 docs/DATA-ADAPTER.md)"


class LimitPoolNotReadyError(RuntimeError):
    pass


def build_rows(*args, **kwargs):
    raise NotImplementedError(_MSG)


def empty_pool_tripwire(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fetch_pools(*args, **kwargs):
    raise NotImplementedError(_MSG)


def floor_live_limit_times(*args, **kwargs):
    raise NotImplementedError(_MSG)


def get(*args, **kwargs):
    raise NotImplementedError(_MSG)


def hhmmss(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_fetch_ifind_limit_pool(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_fetch_ifind_limit_pool_retry(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_limit_pool_tushare_fallback(*args, **kwargs):
    raise NotImplementedError(_MSG)


def l2_industry(*args, **kwargs):
    raise NotImplementedError(_MSG)


def load_prev_up(*args, **kwargs):
    raise NotImplementedError(_MSG)


def main(*args, **kwargs):
    raise NotImplementedError(_MSG)


def rank_ladder(*args, **kwargs):
    raise NotImplementedError(_MSG)


def run_day(*args, **kwargs):
    raise NotImplementedError(_MSG)


def tripwire_alarms(*args, **kwargs):
    raise NotImplementedError(_MSG)


def ts_hhmmss(*args, **kwargs):
    raise NotImplementedError(_MSG)


def tushare_fallback_day(*args, **kwargs):
    raise NotImplementedError(_MSG)


def tushare_rows(*args, **kwargs):
    raise NotImplementedError(_MSG)


def up_stat(*args, **kwargs):
    raise NotImplementedError(_MSG)


def write_ladder(*args, **kwargs):
    raise NotImplementedError(_MSG)


def write_pool(*args, **kwargs):
    raise NotImplementedError(_MSG)
