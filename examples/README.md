# examples

| 文件 | 说明 |
|---|---|
| `inbox_示例.json` | 岗位库「当日增量」的格式示例：3 条 `add`（推荐中 / 观察 / 已剔除），公司名与链接都是虚构的（`示例证券`、`https://example.com/...`） |
| `profiles/*.json` | 4 套全专业赛道预设（`cs_ai` 计算机/AI、`product_ops` 产品/运营、`finance_consulting` 金融/咨询、`law_media` 法务/政策/传播），可用 `python3 求职罗盘/workspace.py --list-presets` 查看并用 `--init-from <ID>` 套用 |

## 试跑

在仓库根目录执行（生成物 `10_岗位库.csv`、流水、看板都已被 `.gitignore` 忽略，不会污染提交）：

```bash
python3 求职罗盘/joblib.py --date 2026-12-18 --apply --inbox examples/inbox_示例.json
```

预期输出含：

```text
  inbox：inbox_示例.json（条目 3；新增 3 / 更新 0）
== 岗位库 --apply 2026-12-18 ==
  进 3 ｜ 出 0 ｜ 恢复 0 ｜ 状态变更 0
  在库 3 ｜ 活跃 2（推荐中 1 / 观察 1）｜ 已投 0 ｜ 出库 1（已过期 0 · 已下线 0 · 已剔除 1 · 已忽略 0）
✅ 已写入：10_岗位库.csv ｜ 10_岗位库_流水.csv ｜ 10_岗位库看板.md ｜ 10_岗位库看板.html
```

再跑一遍同一条命令，流水不会增加（幂等）。`update` 的写法（改状态、改备注）见 `求职罗盘/10_岗位库说明.md` 第五节：

```json
{"op": "update", "key": "J2026-12-18-01", "status": "已投", "note": "12-19 投递"}
```

## 其它示例在哪

- 一天的完整日报（Markdown + 交互 HTML）：`日报/2026-12-18.md`、`日报/2026-12-18.html`
- 该日 HTML 的内容片段：`求职罗盘/templates/bodies/2026-12-18.html`
- 评测用例：`求职罗盘/08_评测记录.md`
- 自动化提示词：`docs/自动化提示词.md`
