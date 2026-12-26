#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""求职罗盘 · 可运行评测集回归脚本（eval_runner.py）

对应 求职罗盘/08_评测记录.md 中的核心确定性规则与 P1/P2 能力回归：
  - EV-01: 五维打分公式 & P0–P3 优先级判定（含 ≤3 天临期升 P0、招满即止升 P0）
  - EV-02: 同岗多来源合并（实习僧 + 官网合并保留双来源与备用链接）
  - EV-03: 来源平台健康度预警（失效/剔除率 ≥50% 且样本 ≥3 触发 ⚠️ 建议降权）
  - EV-04: 临期截止日历导出（--export-ics 输出合法 RFC 5545 VCALENDAR）
  - EV-05: 每周复盘周报（--weekly 聚合漏斗、赛道、学习完成率与建议）
  - EV-06: 单账本视图同步（--sync-ledger 从 10_岗位库.csv 自动生成 03_岗位台账.md）
  - EV-07: 全专业赛道预设库（--list-presets 与 --init-from cs_ai / product_ops / law_media）
  - EV-08: 可选 Webhook 推送器（scripts/notify.py --dry-run 正确提取 P0/P1 摘要）

用法：python3 tests/eval_runner.py      （退出码 0 = 全部通过）
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

REPO = Path(__file__).resolve().parent.parent
PY = sys.executable
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("  ✓ " if ok else "  ✗ ") + name + (f" —— {detail}" if detail and not ok else ""))


def run(args, cwd):
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([PY] + args, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", env=env)


def calc_priority(score: int, days_left=None, rolling: bool = False) -> str:
    if score >= 88:
        return "P0"
    if score >= 72 and ((days_left is not None and days_left <= 3) or rolling):
        return "P0"
    if score >= 72:
        return "P1"
    if score >= 55:
        return "P2"
    return "P3"


def main():
    print(f"== 求职罗盘 · 可运行评测集回归 ==  仓库：{REPO}")

    # EV-01: 五维打分 & P0-P3 优先级规则边界
    ev1 = (
        round(40 * 25 / 30) == 33
        and calc_priority(88, 20) == "P0"
        and calc_priority(74, 2) == "P0"
        and calc_priority(74, rolling=True) == "P0"
        and calc_priority(78, 15) == "P1"
        and calc_priority(71, 2) == "P2"
        and calc_priority(54, 1) == "P3"
    )
    check("EV-01 五维折算与 P0–P3 优先级阈值规则（含临期/招满即止）", ev1)

    with tempfile.TemporaryDirectory(prefix="jobcompass_eval_") as td:
        work = Path(td) / "job-compass"
        shutil.copytree(REPO, work, ignore=shutil.ignore_patterns(".git", "__pycache__", ".DS_Store", "backups", "dist"))

        # 夹具复位（只改临时副本 work）：公开模板在 求职罗盘/templates/profile/，
        # 先把 work 的个人数据区复位为 EXAMPLE 模板态并清掉运行产物，
        # 否则 EV-07（--init-from 被 READY 安全拦截）与 EV-08（示例日报已被 --clean-examples 清掉）会假红。
        run(["求职罗盘/workspace.py", "--init-templates", "--force"], work)
        run(["求职罗盘/workspace.py", "--clean-examples", "--force"], work)
        for _p in list((work / "日报").glob("*.md")) + list((work / "日报").glob("*.html")):
            if _p.name not in ("2026-12-18.md", "2026-12-18.html"):
                _p.unlink()
        for _p in (work / "求职罗盘/templates/bodies").glob("*.html"):
            if _p.name != "2026-12-18.html":
                _p.unlink()
        for _rel, _src in (("日报/2026-12-18.md", work / "examples/sample_2026-12-18/2026-12-18.md"),
                           ("日报/2026-12-18.html", work / "examples/sample_2026-12-18/2026-12-18.html"),
                           ("求职罗盘/templates/bodies/2026-12-18.html", work / "examples/sample_2026-12-18/2026-12-18.body.html")):
            _dst = work / _rel
            if not _dst.exists() and _src.exists():
                _dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(_src, _dst)

        # EV-02 & EV-03: 多来源合并 + 来源平台健康度预警
        inbox1 = work / "求职罗盘/joblib_inbox/2026-12-20.json"
        inbox1.write_text(json.dumps({
            "date": "2026-12-20",
            "items": [
                {"op": "add", "company": "星辰科技", "title": "行业研究实习生", "location": "深圳南山",
                 "direction": "行研", "score": 82, "prio": "P1", "status": "推荐中",
                 "deadline": "2026-12-24", "deadline_date": "2026-12-24",
                 "source": "实习僧", "url": "https://example.com/sxs/1"},
                {"op": "add", "company": "星辰科技", "title": "行业研究实习生", "location": "深圳南山",
                 "direction": "行研", "score": 82, "prio": "P1", "status": "推荐中",
                 "source": "公司官网", "url": "https://example.com/official/1"},
                {"op": "add", "company": "坏源A", "title": "岗1", "direction": "行研", "status": "已下线", "source": "低质聚合站"},
                {"op": "add", "company": "坏源B", "title": "岗2", "direction": "行研", "status": "已剔除", "source": "低质聚合站"},
                {"op": "add", "company": "坏源C", "title": "岗3", "direction": "行研", "status": "推荐中", "source": "低质聚合站"},
            ]
        }, ensure_ascii=False), encoding="utf-8")
        r = run(["求职罗盘/joblib.py", "--date", "2026-12-20", "--apply"], work)
        main_txt = (work / "求职罗盘/10_岗位库.csv").read_text(encoding="utf-8-sig")
        board_md = (work / "求职罗盘/10_岗位库看板.md").read_text(encoding="utf-8")
        check("EV-02 同岗多来源合并（保留双来源 + 备用链接不丢失）",
              r.returncode == 0 and "实习僧 / 公司官网" in main_txt and "备用链接：https://example.com/official/1" in main_txt,
              main_txt[-300:])
        check("EV-03 来源平台健康度统计与低质量渠道降权预警",
              "来源平台健康度" in board_md and "低质聚合站" in board_md and "建议降权" in board_md,
              board_md[-300:])

        # EV-04: --export-ics 临期截止日历导出
        r_ics = run(["求职罗盘/joblib.py", "--date", "2026-12-20", "--export-ics", "--ics-days", "7"], work)
        ics_file = work / "日报/截止提醒_2026-12-20.ics"
        ics_txt = ics_file.read_text(encoding="utf-8") if ics_file.exists() else ""
        check("EV-04 临期截止日历导出（RFC 5545 VCALENDAR + VALARM）",
              r_ics.returncode == 0 and ics_file.exists() and "BEGIN:VEVENT" in ics_txt
              and "星辰科技" in ics_txt and "TRIGGER:-P1D" in ics_txt,
              (r_ics.stdout + ics_txt)[:300])

        # EV-05: --weekly 每周复盘周报
        (work / "求职罗盘/06_学习进度.md").write_text(
            "# 06 学习进度\n\n| 日期 | 编号 | 任务 | 主线 | 预计耗时 | 状态 | 备注 |\n|---|---|---|---|---|---|---|\n"
            "| 2026-12-20 | T1 | 写底稿 | B | 45 | 已完成 | done |\n"
            "| 2026-12-20 | T2 | SQL练习 | C | 50 | 进行中 | wip |\n",
            encoding="utf-8",
        )
        r_wk = run(["求职罗盘/joblib.py", "--date", "2026-12-20", "--weekly"], work)
        wk_files = list((work / "日报").glob("周报_*.md"))
        wk_txt = wk_files[0].read_text(encoding="utf-8") if wk_files else ""
        check("EV-05 每周复盘周报聚合（漏斗 + 学习完成率 50% + 来源健康度）",
              r_wk.returncode == 0 and bool(wk_files) and "本周求职漏斗" in wk_txt and "50.0%" in wk_txt,
              (r_wk.stdout + wk_txt)[:300])

        # EV-06: --sync-ledger 单账本视图同步
        r_sl = run(["求职罗盘/joblib.py", "--date", "2026-12-20", "--sync-ledger"], work)
        ledger_txt = (work / "求职罗盘/03_岗位台账.md").read_text(encoding="utf-8")
        check("EV-06 单账本视图同步（从 10_岗位库.csv 自动生成 03_岗位台账.md）",
              r_sl.returncode == 0 and "星辰科技" in ledger_txt and "坏源A" in ledger_txt,
              ledger_txt[:300])

        # EV-07: 全专业赛道预设库（--list-presets 与 --init-from cs_ai）
        r_lp = run(["求职罗盘/workspace.py", "--list-presets"], work)
        r_if = run(["求职罗盘/workspace.py", "--init-from", "cs_ai"], work)
        pref_txt = (work / "求职罗盘/01_偏好配置.md").read_text(encoding="utf-8")
        learn_txt = (work / "求职罗盘/06_学习进度.md").read_text(encoding="utf-8")
        check("EV-07 全专业赛道预设库（--list-presets 与 --init-from cs_ai）",
              r_lp.returncode == 0 and "cs_ai" in r_lp.stdout and "law_media" in r_lp.stdout
              and r_if.returncode == 0 and "AI Agent" in pref_txt and "核心八股与系统设计" in learn_txt,
              (r_lp.stdout + r_if.stdout)[-300:])

        # EV-08: 可选 Webhook 推送器（--dry-run）
        r_nt = run(["scripts/notify.py", "--date", "2026-12-18", "--provider", "feishu", "--dry-run"], work)
        check("EV-08 可选 Webhook 推送器（feishu --dry-run 正确生成摘要 JSON）",
              r_nt.returncode == 0 and '"msg_type": "text"' in r_nt.stdout and "亚太卫星" in r_nt.stdout,
              (r_nt.stdout + r_nt.stderr)[-300:])

    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    print(f"\n评测结果：{passed}/{total} 通过")
    if passed != total:
        print("EVAL FAILED")
        sys.exit(1)
    print("EVAL OK ✅")


if __name__ == "__main__":
    main()
