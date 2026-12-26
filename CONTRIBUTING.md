# 参与贡献

谢谢你有兴趣一起改。不管是提 Bug、提配置模板、改文档还是修代码，都欢迎。

## 提 Issue

- 用仓库的 Issue 模板，标题写清楚是哪一步出的问题（例如「build_report 校验：岗位卡缺 ignore-btn 时没有报错」）。
- 如果是日报/岗位库输出不对，**先脱敏**再贴：删掉自己的简历内容、投递记录、姓名、学号、学校名。
- 附上复现命令（例如 `python3 求职罗盘/build_report.py --date 2026-12-18 --check`）与实际输出。

## 提 PR

1. Fork → 建分支（`feat/xxx`、`fix/xxx`）→ 改 → 跑验证 → 提 PR。
2. 提交前必须跑：

```bash
python3 tests/smoke_test.py
python3 求职罗盘/workspace.py --audit
git -c core.quotepath=false diff --cached --name-only   # 确认暂存清单里没有个人文件
```

> `--audit` 已直接检查 git 跟踪状态与暂存区；`scripts/package_release.py` 无论是否 `--skip-test` 都对发布内容强制跑隐私扫描。
3. 改动对应的文档要一起改（改了 `09`/`10` 规范就同步提示词里的要求；改了脚本行为就更新 `docs/工作原理.md` 的接口表）。
4. 新增/修改规则后，按 `求职罗盘/08_评测记录.md` 第三节核对回归项，并在第四节登记。
5. **不要在 PR 里带任何个人数据**：真实简历、真实岗位库、真实投递记录、带用户名的绝对路径都不要。贡献示例时统一用 `示例证券 / 示例咨询 / 示例科技` + `https://example.com/...`。原始简历请放在仓库目录之外；`examples/profiles/` 下除 4 套内置预设外的 `.json` 视为个人数据（已被 `.gitignore` 忽略、不进发行包）；提交前用 `git -c core.quotepath=false diff --cached --name-only` 看一眼实际暂存清单。
6. 一个 PR 做一件事。提交信息用一句话说清做了什么（中文或英文均可）。

## 适合新手的贡献

- 把你的赛道配置（如互联网非技术岗、后端开发、医疗器械销售…）整理成一份示例配置，放到 `examples/configs/` 并在 README 里列出来；
- 英文版 README；
- 更多日报版式（`templates/report.css` 里的配色/排版）；
- 更多评测用例（往 `08_评测记录.md` 的评测集里加）；
- 文档里的错别字、表述不清、命令跑不通。

## 约定

- 脚本只用 Python 标准库，不引入第三方依赖；
- 输出给用户看的文案保持简体中文；代码注释可以中英混用；
- 生成的 HTML 必须单文件自包含（禁止外链 CSS/JS/字体）——`build_report.py` 会检查这一条。

## 行为准则

讨论对事不对人；不欢迎任何歧视、骚扰或人身攻击。
