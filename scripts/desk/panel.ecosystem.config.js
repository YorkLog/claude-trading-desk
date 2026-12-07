// 作战面板 pm2 条目(DEC-283 D6-1 · 第二档 S3 · 0-LLM · 只读 · 不推飞书)
//
// ⚠️ 2026-10-12 用户拍板已并进仓库根 ecosystem.config.js + 自愈名单 REQUIRED_APPS —— 本文件只作单独起停的备用入口。
// (原说明:那份是 DEC-047 钦定(重大变更需用户当场拍板),
//    且 3 分钟自愈 watchdog(scripts/ensure_scheduler_up.py)按它恢复 REQUIRED_APPS ——
//    面板要不要进自愈名单是另一个拍板项(见 docs/SYSTEM_SELF_CHECKS.md(略)行现况列)。
//
// 部署(主会话执行 · 本文件写成时没有注册进 pm2):
//   pm2 start scripts/desk/panel.ecosystem.config.js   # 起
//   pm2 save                                           # 存进 app 列表(开机 pm2 resurrect 恢复)
//   pm2 restart china-invest-desk-panel                # 面板死了 / 改了面板代码
//   pm2 logs china-invest-desk-panel                   # 看日志
//   uv run python scripts/desk/panel_health.py         # 探活(exit 0 活 / 1 死)
//
// 浏览器开 http://127.0.0.1:8765(局域网 GPU 电脑开 http://<本机局域网 IP>:8765 · 需防火墙放行 · 端口与监听地址单一真相 src/desk_panel/health.py)

module.exports = {
  apps: [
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
  ],
};
