# CLAUDE.md

请先完整阅读本仓库根目录的 [`AGENTS.md`](AGENTS.md)，并立即运行：

```bash
python3 求职罗盘/workspace.py --status
```

- 若输出 `UNINITIALIZED`：阅读 `docs/首次启动引导.md`，通过 3 轮渐进式对话收集用户的实习硬条件、简历与目标赛道，完成脱敏建档、清理示例数据、立即跑出首份专属实习日报并生成本机定时提示词。
- 若输出 `READY`：按 `求职罗盘/每日运行提示词.local.md`（或 `docs/自动化提示词.md`）生成当日实习日报，或处理用户的投递反馈口令。
