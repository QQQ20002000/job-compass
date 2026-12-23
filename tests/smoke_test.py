#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""求职罗盘 · 快速验证（smoke test，14 项无跳过端到端检查）

在**临时副本**里跑一遍，不碰你的真实数据：
  1-4) build_report.py：重建样例交互日报、--check、坏 body 拦截、乱序属性 a.btn 兼容
  5-9) joblib.py：空库 --check、示例 inbox 合并、同日重跑幂等、看板生成、顶层数组格式 inbox
  10-14) workspace.py + 全专业建档流：
         - 识别未初始化示例状态（UNINITIALIZED）并拦截未替换示例的 --check-profile（无条件跳过）
         - --clean-examples 归档清理示例日报并重置 03/04/05/06
         - 隐私红线拦截：检测带分隔符 / +86 手机号（+86 138-0013-8000 / 139 0013 9000）与邮箱
         - 中文序号章节（## 一、硬筛条件 / ## 二、岗位方向权重）+ 跨专业自定义赛道（AI Agent / 后端开发）建档、POSIX 路径提示词渲染与动态看板
         - 安全护栏：已建档 READY 工作区误跑 --clean-examples 必须被拦截（退出 1 且不删数据），加 --force 才允许重置

用法：python3 tests/smoke_test.py      （退出码 0 = 全部通过）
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
DATE = "2026-12-18"

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("  ✓ " if ok else "  ✗ ") + name + (f" —— {detail}" if detail and not ok else ""))


def run(args, cwd):
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([PY] + args, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", env=env)


def main():
    print(f"== 求职罗盘 smoke test ==  仓库：{REPO}")
    with tempfile.TemporaryDirectory(prefix="jobcompass_smoke_") as td:
        work = Path(td) / "job-compass"
        shutil.copytree(REPO, work, ignore=shutil.ignore_patterns(".git", "__pycache__", ".DS_Store"))

        # 若用户在已跑过 --clean-examples 的本地目录执行 smoke_test，从归档目录恢复样例 body 以便测试构建器
        sample_body = work / f"求职罗盘/templates/bodies/{DATE}.html"
        archived_body = work / f"examples/sample_{DATE}/{DATE}.body.html"
        if not sample_body.exists() and archived_body.exists():
            sample_body.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(archived_body, sample_body)

        # 模拟「刚 clone 下来」：删掉可能残留的生成物
        for rel in ["求职罗盘/10_岗位库.csv", "求职罗盘/10_岗位库_流水.csv",
                    "求职罗盘/10_岗位库看板.md", "求职罗盘/10_岗位库看板.html",
                    "求职罗盘/每日运行提示词.local.md", f"日报/{DATE}.html"]:
            f = work / rel
            if f.exists():
                f.unlink()
        for f in (work / "求职罗盘/joblib_inbox").glob("*.json"):
            f.unlink()
        for f in (work / "求职罗盘/templates/bodies").glob("*.html"):
            if f.name != f"{DATE}.html":
                f.unlink()

        # 1) build_report.py 正常路径（含一键导出同步口令按钮脚本与样式）
        r = run(["求职罗盘/build_report.py", "--date", DATE], work)
        out_html = work / f"日报/{DATE}.html"
        html_txt = out_html.read_text(encoding="utf-8") if out_html.exists() else ""
        ok = (r.returncode == 0 and out_html.exists() and out_html.stat().st_size > 50_000
              and html_txt.rstrip().endswith("</html>")
              and "成品自检" in r.stdout and "已生成" in r.stdout
              and "syncCmdBtn" in html_txt and "buildSyncCommands" in html_txt and ".sync-btn" in html_txt)
        check("build_report.py 重建样例交互日报（含一键同步口令 + 成品自检通过）", ok, (r.stdout + r.stderr)[-300:])

        # 2) build_report.py --check
        r = run(["求职罗盘/build_report.py", "--date", DATE, "--check"], work)
        check("build_report.py --check 通过", r.returncode == 0 and "校验通过" in r.stdout, (r.stdout + r.stderr)[-300:])

        # 3) build_report.py 校验失败路径：坏 body 必须退出 1 且不写文件
        bad_body = work / f"求职罗盘/templates/bodies/{DATE}_bad.html"
        bad_body.write_text('<div class="wrap"><h1>坏样例</h1></div>', encoding="utf-8")
        bad_out = work / "日报/should_not_exist.html"
        r = run(["求职罗盘/build_report.py", "--date", DATE, "--body", str(bad_body), "--out", str(bad_out)], work)
        check("build_report.py 坏 body 被拦下（退出码 1 且不写文件）",
              r.returncode == 1 and not bad_out.exists() and "校验失败" in r.stdout, (r.stdout + r.stderr)[-300:])
        bad_body.unlink()

        # 4) build_report.py 支持 <a> 标签任意属性顺序（target="_blank" 在前）
        reordered_body = work / f"求职罗盘/templates/bodies/{DATE}_reordered.html"
        reordered_body.write_text(
            '<header class="hero"><h1>2026-12-22（周二）</h1></header>'
            '<section id="jobs"><div class="filterbar" id="jobFilter">'
            '<button class="filter-btn" data-filter="all">全部 1</button>'
            '<button class="filter-btn" data-filter="todo">未投</button>'
            '<button class="filter-btn" data-filter="done">已投</button>'
            '<button class="filter-btn filter-btn-ign" data-filter="ignored">已忽略 0</button>'
            '<span id="jobStat">0/1</span></div>'
            '<article class="job p1" data-job-id="2026-12-22-01" data-prio="P1">'
            '<h3>测试岗</h3><div class="score"><b>80</b></div>'
            '<button class="mark-btn">标记已投</button><button class="ignore-btn">不感兴趣</button>'
            '<p>截止 2026-12-31</p>'
            '<a target="_blank" rel="noopener noreferrer" class="btn btn-go" href="https://example.com/job/1">投递</a>'
            '</article></section>'
            '<section id="plan"><div class="plan">T1</div></section>'
            '<section id="todo"><ol><li>1</li></ol></section>'
            '<section id="pool"><p>无</p></section>'
            '<footer id="feedback"><span class="slash">投了 测试</span></footer>',
            encoding="utf-8",
        )
        r = run(["求职罗盘/build_report.py", "--date", "2026-12-22", "--body", str(reordered_body), "--check"], work)
        check("build_report.py 兼容 <a> 标签任意属性顺序",
              r.returncode == 0 and "校验通过" in r.stdout, (r.stdout + r.stderr)[-300:])
        reordered_body.unlink()

        # 5) joblib.py 空库校验
        r = run(["求职罗盘/joblib.py", "--check"], work)
        check("joblib.py 空库 --check 通过", r.returncode == 0 and "校验通过" in r.stdout, (r.stdout + r.stderr)[-300:])

        # 6) joblib.py 合并示例 inbox
        r = run(["求职罗盘/joblib.py", "--date", DATE, "--apply", "--inbox", "examples/inbox_示例.json"], work)
        log_csv = work / "求职罗盘/10_岗位库_流水.csv"
        main_csv = work / "求职罗盘/10_岗位库.csv"
        n_log1 = len(log_csv.read_text(encoding="utf-8-sig").strip().splitlines()) if log_csv.exists() else -1
        ok = (r.returncode == 0 and "✅ 已写入" in r.stdout and main_csv.exists() and n_log1 == 4
              and "在库 3" in r.stdout)
        check("joblib.py --apply 示例 inbox（进 3 条，流水 3 行 + 表头）", ok, (r.stdout + r.stderr)[-400:])

        # 7) 同一 inbox 再跑一遍：幂等
        r = run(["求职罗盘/joblib.py", "--date", DATE, "--apply", "--inbox", "examples/inbox_示例.json"], work)
        n_log2 = len(log_csv.read_text(encoding="utf-8-sig").strip().splitlines()) if log_csv.exists() else -1
        check("joblib.py 同日重跑幂等（流水行数不变）",
              r.returncode == 0 and n_log2 == n_log1 and "状态变更 0" in r.stdout, (r.stdout + r.stderr)[-400:])

        # 8) 合并后 --check 通过 + 看板已产出
        r = run(["求职罗盘/joblib.py", "--check"], work)
        board = work / "求职罗盘/10_岗位库看板.html"
        check("joblib.py 合并后 --check 通过 + 看板已生成",
              r.returncode == 0 and "校验通过" in r.stdout and board.exists() and board.stat().st_size > 1000,
              (r.stdout + r.stderr)[-300:])

        # 9) joblib.py 支持顶层 JSON 数组格式的 inbox
        arr_inbox = work / "求职罗盘/joblib_inbox/array_inbox.json"
        arr_inbox.write_text(
            json.dumps([
                {
                    "op": "add",
                    "company": "示例数组机构",
                    "title": "产业研究实习生（示例）",
                    "location": "深圳南山",
                    "direction": "行研",
                    "score": 82,
                    "prio": "P1",
                    "status": "推荐中",
                    "url": "https://example.com/jobs/2001",
                }
            ], ensure_ascii=False),
            encoding="utf-8",
        )
        r = run(["求职罗盘/joblib.py", "--date", DATE, "--apply", "--inbox", str(arr_inbox)], work)
        check("joblib.py 支持顶层数组格式 inbox（在库 4）",
              r.returncode == 0 and "在库 4" in r.stdout and "✅ 已写入" in r.stdout,
              (r.stdout + r.stderr)[-300:])

        # 10) workspace.py 识别未初始化示例状态并拦截直接校验（无条件跳过，若本地已建档则造临时示例标记测）
        pref_f = work / "求职罗盘/01_偏好配置.md"
        res_f = work / "求职罗盘/02_简历档案.md"
        if "PROFILE_STATUS: EXAMPLE" not in pref_f.read_text(encoding="utf-8"):
            pref_f.write_text("<!-- PROFILE_STATUS: EXAMPLE -->\n" + pref_f.read_text(encoding="utf-8"), encoding="utf-8")
            res_f.write_text("<!-- PROFILE_STATUS: EXAMPLE -->\n" + res_f.read_text(encoding="utf-8"), encoding="utf-8")
        r_st = run(["求职罗盘/workspace.py", "--status"], work)
        r_cp = run(["求职罗盘/workspace.py", "--check-profile"], work)
        check("workspace.py 识别未初始化模板（UNINITIALIZED）并拦截直接校验",
              r_st.returncode == 0 and "UNINITIALIZED" in r_st.stdout and r_cp.returncode == 1,
              (r_st.stdout + r_cp.stdout)[-300:])

        # 11) workspace.py --clean-examples 归档示例日报并重置 03/04/05/06
        r_cl = run(["求职罗盘/workspace.py", "--clean-examples"], work)
        learn_txt = (work / "求职罗盘/06_学习进度.md").read_text(encoding="utf-8")
        check("workspace.py --clean-examples 清理示例日报与旧产物（含重置 06）",
              r_cl.returncode == 0 and not (work / f"日报/{DATE}.html").exists()
              and not (work / "求职罗盘/10_岗位库.csv").exists()
              and "示例行" not in learn_txt,
              (r_cl.stdout + r_cl.stderr)[-300:])

        # 12) 隐私红线拦截：覆盖带连字符 / 空格 / +86 前缀的手机号变体
        cs_pref_cn = (
            "# 01 偏好配置\n<!-- PROFILE_STATUS: READY -->\n\n"
            "## 一、硬筛条件\n\n"
            "| 项 | 当前设置 | 说明 |\n|---|---|---|\n"
            "| 岗位类型 | 仅实习（日常/暑期） | 不推全职 |\n"
            "| 地点 | 上海 base（漕河泾/张江优先） | 可接受远程 |\n"
            "| 每周到岗 | ≥ 4 天 | 需核实 |\n"
            "| 实习时长 | ≥ 3 个月 | 需核实 |\n"
            "| 年级/届别 | 2028 届本科在读（计算机科学） | 仅在读 |\n\n"
            "## 二、岗位方向权重\n\n"
            "| 方向标签（入库用） | 权重 | 覆盖岗位 |\n|---|---|---|\n"
            "| AI Agent | **35** | LLM 应用开发、RAG、多智能体工程实习 |\n"
            "| 后端开发 | **30** | Go / Python / Java 服务端研发实习 |\n"
            "| 数据工程 | **20** | 数据管道、数仓与特征平台研发实习 |\n"
        )
        cs_resume_pii = (
            "# 02 简历档案\n<!-- PROFILE_STATUS: READY -->\n\n"
            "## 1. 基本信息\n- 姓名：陈同学 ｜ 2028 届本科 ｜ 电话：+86 138-0013-8000 ｜ 备用：139 0013 9000\n\n"
            "## 5. 检索关键词\n`AI Agent 实习生 上海`、`后端开发 实习生 上海 2028届`\n"
        )
        pref_f.write_text(cs_pref_cn, encoding="utf-8")
        res_f.write_text(cs_resume_pii, encoding="utf-8")
        r_pii = run(["求职罗盘/workspace.py", "--check-profile"], work)
        check("workspace.py --check-profile 拦截带 +86/连字符/空格的手机号变体",
              r_pii.returncode == 1 and "138-0013-8000" in r_pii.stdout and "139 0013 9000" in r_pii.stdout,
              (r_pii.stdout + r_pii.stderr)[-300:])

        # 13) 中文序号章节 + 跨专业自定义赛道建档 + POSIX 路径提示词渲染 + 动态看板全链路
        res_f.write_text(
            "# 02 简历档案\n<!-- PROFILE_STATUS: READY -->\n\n"
            "## 1. 基本信息\n- 姓名：陈同学 ｜ 2028 届本科 ｜ 计算机科学与技术\n\n"
            "## 5. 检索关键词\n`AI Agent 实习生 上海`、`后端开发 实习生 上海 2028届`\n",
            encoding="utf-8",
        )
        r_ok = run(["求职罗盘/workspace.py", "--check-profile"], work)
        r_rp = run(["求职罗盘/workspace.py", "--render-prompt"], work)
        r_st2 = run(["求职罗盘/workspace.py", "--status"], work)
        cs_inbox = work / "求职罗盘/joblib_inbox/2026-12-22.json"
        cs_inbox.write_text(
            json.dumps({
                "date": "2026-12-22",
                "items": [
                    {"op": "add", "company": "示例智能科技", "title": "AI Agent 研发实习生",
                     "location": "上海徐汇", "direction": "AI Agent", "score": 89, "prio": "P0",
                     "status": "推荐中", "url": "https://example.com/jobs/3001"},
                    {"op": "add", "company": "示例云服务", "title": "Go 后端开发实习生",
                     "location": "上海张江", "direction": "后端开发", "score": 81, "prio": "P1",
                     "status": "推荐中", "url": "https://example.com/jobs/3002"},
                ],
            }, ensure_ascii=False),
            encoding="utf-8",
        )
        r_jl = run(["求职罗盘/joblib.py", "--date", "2026-12-22", "--apply"], work)
        r_jc = run(["求职罗盘/joblib.py", "--check"], work)
        board_html = (work / "求职罗盘/10_岗位库看板.html").read_text(encoding="utf-8")
        local_prompt = (work / "求职罗盘/每日运行提示词.local.md")
        ok13 = (
            r_ok.returncode == 0
            and r_rp.returncode == 0
            and local_prompt.exists()
            and work.as_posix() in local_prompt.read_text(encoding="utf-8")
            and "READY" in r_st2.stdout
            and r_jl.returncode == 0
            and r_jc.returncode == 0
            and "<option>AI Agent</option>" in board_html
            and "<option>后端开发</option>" in board_html
        )
        check("中文序号 + 跨专业赛道（AI Agent / 后端开发）建档 + 提示词渲染 + 动态看板通过",
              ok13, (r_ok.stdout + r_rp.stdout + r_jl.stdout + r_jc.stdout)[-400:])

        # 14) 安全护栏：已建档 READY 状态误跑 --clean-examples 必须拒绝（不删岗位库），加 --force 才允许
        r_guard = run(["求职罗盘/workspace.py", "--clean-examples"], work)
        kept_after_guard = main_csv.exists()

        # 15) --backup 与 --restore：先备份已建档工作区，再强制重置破坏数据，最后完整还原
        bak_zip = work / "backups/test_backup.zip"
        r_bak = run(["求职罗盘/workspace.py", "--backup", "--out", str(bak_zip)], work)
        r_force = run(["求职罗盘/workspace.py", "--clean-examples", "--force"], work)
        check("安全护栏：已建档误跑 --clean-examples 被拦截（不删库），加 --force 放行",
              r_guard.returncode == 1 and "安全拦截" in r_guard.stdout and kept_after_guard
              and r_force.returncode == 0 and not main_csv.exists(),
              (r_guard.stdout + r_force.stdout)[-300:])

        # 破坏性重置后用 --restore 恢复个人画像与岗位库
        pref_f.write_text("<!-- PROFILE_STATUS: EXAMPLE -->\n", encoding="utf-8")
        r_res = run(["求职罗盘/workspace.py", "--restore", str(bak_zip)], work)
        check("workspace.py --backup 与 --restore 完整备份并还原画像与岗位库",
              r_bak.returncode == 0 and bak_zip.exists() and r_res.returncode == 0
              and main_csv.exists() and "AI Agent" in pref_f.read_text(encoding="utf-8"),
              (r_bak.stdout + r_res.stdout)[-300:])

        # 16) workspace.py --doctor 一键体检通过
        r_doc = run(["求职罗盘/workspace.py", "--doctor"], work)
        check("workspace.py --doctor 一键环境与工作区体检通过",
              r_doc.returncode == 0 and "体检通过" in r_doc.stdout,
              (r_doc.stdout + r_doc.stderr)[-300:])

        # 17) workspace.py --audit 开源隐私门禁：干净仓库通过 + 注入本机路径后拦截
        r_aud1 = run(["求职罗盘/workspace.py", "--audit"], work)
        (work / "求职罗盘/04_反馈日志.md").write_text("# 反馈\n本机路径 " + "/Users/" + "alice_real/secret\n", encoding="utf-8")
        r_aud2 = run(["求职罗盘/workspace.py", "--audit"], work)
        check("workspace.py --audit 干净状态通过且拦截本机绝对路径泄漏",
              r_aud1.returncode == 0 and r_aud2.returncode == 1 and "alice_real" in r_aud2.stdout,
              (r_aud1.stdout + r_aud2.stdout)[-300:])

    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    print(f"\n结果：{passed}/{total} 通过")
    if passed != total:
        print("SMOKE FAILED")
        sys.exit(1)
    print("SMOKE OK ✅")


if __name__ == "__main__":
    main()
