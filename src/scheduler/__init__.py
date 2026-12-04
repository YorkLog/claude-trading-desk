"""调度框架(A-5 · DEC-022 · Round 2 E1 · 2026-05-09 DEC-065 砍 Hook 后简化)

对外 API:
- build_scheduler()      构造配置好的 BackgroundScheduler(JobStore 指向 PG)
- scheduled_job          装饰器 · 注册 job 到 scheduler(operation 必填)
- collect_registered()   取 registry.py 里已注册的 (func, trigger, kwargs) 清单
- register_all(sch)      把 collect_registered 返回的清单注入 scheduler

DEC-065 钦定(2026-05-09):
- 砍 register_cron_yaml + cron_dispatcher.py(Hook 全砍 · hook_cron.yaml 物理删)
- ~50 scheduled task 改用 Cowork scheduled task 替代(详见 master_plan_v2 第 26 章)
- src/scheduler/ 保留 build_scheduler / collect_registered / register_all 真生效公共 API
"""

from __future__ import annotations

from src.scheduler.main import build_scheduler, prune_stale_jobs, register_all
from src.scheduler.registry import collect_registered, scheduled_job

__all__ = [
    "build_scheduler",
    "collect_registered",
    "prune_stale_jobs",
    "register_all",
    "scheduled_job",
]
