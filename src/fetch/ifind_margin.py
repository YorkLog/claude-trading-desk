"""占位模块:这一路数据接口没有随公开版提供,需要按自己的数据账号实现。

函数名保持不变,系统其它部分照常 import;真正调用时抛 NotImplementedError。
"""

from __future__ import annotations

_MSG = "未接入:请实现 src.fetch.ifind_margin 里的数据接口(见 docs/DATA-ADAPTER.md)"


class MarginNotReadyError(RuntimeError):
    pass


def bucket_of(*args, **kwargs):
    raise NotImplementedError(_MSG)


def build_detail_rows(*args, **kwargs):
    raise NotImplementedError(_MSG)


def build_summary_rows(*args, **kwargs):
    raise NotImplementedError(_MSG)


def day_bucket_counts(*args, **kwargs):
    raise NotImplementedError(_MSG)


def day_bucket_counts_fine(*args, **kwargs):
    raise NotImplementedError(_MSG)


def exchange_of(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fetch_day(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fine_bucket_of(*args, **kwargs):
    raise NotImplementedError(_MSG)


def incomplete_exchanges(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_fetch_ifind_margin_am(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_fetch_ifind_margin_early(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_fetch_ifind_margin_pm(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_fetch_ifind_margin_sun(*args, **kwargs):
    raise NotImplementedError(_MSG)


def main(*args, **kwargs):
    raise NotImplementedError(_MSG)


def partial_buckets(*args, **kwargs):
    raise NotImplementedError(_MSG)


def pending_days(*args, **kwargs):
    raise NotImplementedError(_MSG)


def reference_counts(*args, **kwargs):
    raise NotImplementedError(_MSG)


def run_day(*args, **kwargs):
    raise NotImplementedError(_MSG)


def run_pending(*args, **kwargs):
    raise NotImplementedError(_MSG)


def summary_withheld(*args, **kwargs):
    raise NotImplementedError(_MSG)


def write_day(*args, **kwargs):
    raise NotImplementedError(_MSG)
