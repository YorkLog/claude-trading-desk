// PM2 ecosystem 配置(DEC-047 配套部署 · 2026-04-27)
//
// ⚠️ DEC-047 钦定 · 重大变更需用户当场拍板
// 历史背景:2026-04-27 真生产 605 条/天 throttle 实装后 · 改用 PM2 部署让 Claude Code / 终端窗口跟 scheduler 解耦
// DEC-022 钦定 scheduler 启动用 main.py(前台/daemon 两模式)· PM2 落地 daemon 模式
// 详见 docs/decisions/DEC-047-hook-throttle-architecture.md
//
// 部署:
//   pm2 start ecosystem.config.js     # 启动
//   pm2 save                          # 保存 app 列表(系统重启后 pm2 resurrect 恢复)
//   pm2 stop china-invest-scheduler   # 停
//   pm2 logs china-invest-scheduler   # 看日志
//
// 系统重启后开机自启:
//   schtasks /Create /SC ONSTART /TN PM2_Resurrect /TR "C:\\Users\\you\\AppData\\Roaming\\npm\\pm2.cmd resurrect" /F
//   (本 commit 已配置 · scripts/setup_pm2_startup.bat)

module.exports = {
  apps: [
    {
      // 进程标识
      name: 'china-invest-scheduler',
      namespace: 'china-invest',

      // 跑什么
      script: 'scripts/scheduler/main.py',
      // ⚠️ 2026-04-28 b2-hotfix · 用 pythonw.exe(无 console window 版)替代 python.exe
      // 历史:用户反馈"前台一直有黑窗口跳出 + 一个开着" · 改 pythonw 后桌面干净 · 后台 24/7 跑
      // pythonw 跟 python 唯一区别 = 无 console allocation · 功能完全一致
      // 详见 docs/known_limitations.md L-B2-55
      interpreter: 'C:/trading-desk/.venv/Scripts/pythonw.exe',
      cwd: 'C:/trading-desk',

      // 重启策略(scheduler 是关键服务 · 不允许长期下线)
      autorestart: true,
      max_restarts: 5, // 5s 内连续 5 次失败才放弃 · 防死循环
      min_uptime: '10s', // 启动 10s 内退出算失败
      restart_delay: 3000, // 重启间隔 3s

      // 干净 shutdown(对齐 main.py 的 SIGTERM handler · 10s 给 scheduler 干净停)
      kill_timeout: 10000,

      // 日志(独立于 src/core/logging 写的 logs/db-*.log · 这里只捕 stdout/stderr)
      out_file: 'logs/pm2-scheduler.out.log',
      error_file: 'logs/pm2-scheduler.err.log',
      merge_logs: true,
      log_date_format: 'YYYY-MM-DD HH:mm:ss',
      time: true,

      // 单实例(APScheduler 内部 max_instances=1 · PM2 层也 1 · 防双进程 jobstore 抢锁)
      instances: 1,
      exec_mode: 'fork', // Python 不是 cluster · 用 fork

      // 内存上限(防 leak · 600MB 触 graceful restart)
      max_memory_restart: '600M',
    },
    // DEC-283 第二档 S3 本地作战面板(2026-10-12 用户拍板(略)· 只读 · 127.0.0.1:8765 · 自愈名单 REQUIRED_APPS 同批加)
    {
      name: 'china-invest-desk-panel',
      namespace: 'china-invest',

      // panel.py 直接跑 ⇒ 自举成 `streamlit run panel.py <固定参数>`(参数在 panel.py::STREAMLIT_FLAGS)
      script: 'scripts/desk/panel.py',
      // 与调度器同款:pythonw.exe(无 console 窗口 · ecosystem.config.js 2026-04-28 b2-hotfix 同理)
      interpreter: 'C:/trading-desk/.venv/Scripts/pythonw.exe',
      cwd: 'C:/trading-desk',
      env: {
        // 只读双保险(panel.py 建连接前也会写)· 面板进程的每条 PG 连接在服务端都是只读事务
        PGOPTIONS: '-c default_transaction_read_only=on',
        PYTHONIOENCODING: 'utf-8',
        CHINA_INVEST_POOL_MIN: '1',
        // 台账 #1174 D5:与面板入口 scripts/desk/panel.py::PANEL_POOL_MAX 一致(入口本就取 max(环境变量, 8))
        CHINA_INVEST_POOL_MAX: '8',
      },

      autorestart: true,
      max_restarts: 5,
      min_uptime: '10s',
      restart_delay: 5000,
      kill_timeout: 5000,

      out_file: 'logs/pm2-desk-panel.out.log',
      error_file: 'logs/pm2-desk-panel.err.log',
      merge_logs: true,
      log_date_format: 'YYYY-MM-DD HH:mm:ss',
      time: true,

      instances: 1,
      exec_mode: 'fork',
      max_memory_restart: '500M',
    },
    // 🗄️ `akshare-one-mcp-http`(免费源 HTTP MCP · 8081)随 DEC-230(2026-09-17)下线 ·
    //    切换时 `pm2 delete akshare-one-mcp-http && pm2 save`(本文件删条目不会停掉已在跑的进程)
  ],
};
