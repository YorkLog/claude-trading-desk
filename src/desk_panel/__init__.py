"""本地作战面板(DEC-283 D6-1 · 第二档 S3 · 0-LLM · 只读 · 不推飞书).

- `src/desk_panel/view.py`:快照 → 渲染用的行(纯函数 · `tests/unit/test_desk_panel.py` 打桩测)
- `src/desk_panel/load.py`:只读取数(`battle_plan_snapshot` 同一份快照 + 真名 / as_of / 现价实仓补充)
- 入口 `scripts/desk/panel.py`(Streamlit)· 启动 `scripts/desk/start_panel.ps1` · pm2 条目 `scripts/desk/panel.ecosystem.config.js`
"""
