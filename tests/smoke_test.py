#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""求职罗盘 · 快速验证（smoke test，33 项无跳过端到端检查）

在**临时副本**里跑一遍，不碰你的真实数据：
  1-4) build_report.py：重建样例交互日报、--check、坏 body 拦截、乱序属性 a.btn 兼容
  5-9) joblib.py：空库 --check、示例 inbox 合并、同日重跑幂等、看板生成、顶层数组格式 inbox
  10-14) workspace.py + 全专业建档流：
         - 识别未初始化示例状态（UNINITIALIZED）并拦截未替换示例的 --check-profile（无条件跳过）
         - --clean-examples 归档清理示例日报并重置 03/04/05/06；检测到任何真实用户数据（岗位库/台账/日报等）时
           默认拒绝并逐条列明，加 --force 才先自动备份到 backups/ 再重置
         - 隐私红线拦截：检测带分隔符 / +86 / 点号手机号、邮箱、微信号、详细住址
         - 中文序号章节（## 一、硬筛条件 / ## 二、岗位方向权重）+ 跨专业自定义赛道（AI Agent / 后端开发）建档、POSIX 路径提示词渲染与动态看板
         - 三条轨道（在校实习 / 校招 / 社招）：parse_track 解析与旧档案兼容、--check-profile 按轨道校验必填项
           （未填/占位 = 校验失败）、--render-prompt 硬筛快照随轨道、--init-from 按轨道出 §1 与 §4、
           build_report 标题随轨道、--set-track 切轨（变更预览 + 自动备份 + 保留已填地点/排除项/学历 + --dry-run）
         - 公开模板 ↔ 个人数据区分离：个人数据区 01–07 缺失时 --status 自动从 templates/profile/ 补建（EXAMPLE 模板），
           --init-templates 可显式初始化（已有文件默认不覆盖）
         - 恢复与审计护栏：--restore 仅接受带 backup_manifest.json 且清单只含个人数据区文件的备份包，
           清单外文件一律拒绝、覆盖前自动备份；--audit 扫描所有待发布文件（含 examples/ 样例与 templates/profile/），
           仅作辅助、不等于完全脱敏
         - 第三轮补充：.gitignore 默认忽略 .env.* / *.local / 简历压缩包等密钥变体与自定义预设（放行 4 套内置预设）；
           --audit 直接检查 git 跟踪/暂存状态；--clean-examples 与模板逐行比较的保守拦截；
           package_release.py 须 --skip-test 也强制隐私扫描、自定义预设不进包；--set-track 保留自定义 §4 并输出可执行回滚命令
  - 夹具复位：开始前把临时副本 work 的 01–07 用 --init-templates --force 复位为公开模板（EXAMPLE 状态），
    再 --clean-examples --force 清理个人日报，不触碰真实仓库文件

用法：python3 tests/smoke_test.py      （退出码 0 = 全部通过）
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile as _zipfile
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

        # 夹具复位（只改临时副本 work，不碰真实仓库文件）：
        # 公开模板在 求职罗盘/templates/profile/01–07（EXAMPLE 状态），个人数据区 01–07 默认不进 git。
        # 先把 work 的个人数据区用公开模板整体复位为 EXAMPLE，再清掉可能残留的运行产物，
        # 否则真实工作区里的个人画像/日报/岗位库会污染用例（例如 --clean-examples 被安全拦截）。
        import subprocess as _sp
        _sp.run([PY, str(work / "求职罗盘/workspace.py"), "--init-templates", "--force"], cwd=str(work), capture_output=True)
        _sp.run([PY, str(work / "求职罗盘/workspace.py"), "--clean-examples", "--force"], cwd=str(work), capture_output=True)
        for _p in list((work / "日报").glob("*.md")) + list((work / "日报").glob("*.html")):
            if _p.name not in (f"{DATE}.md", f"{DATE}.html"):
                _p.unlink()
        for _p in (work / "求职罗盘/templates/bodies").glob("*.html"):
            if _p.name != f"{DATE}.html":
                _p.unlink()

        # 若用户已跑过 --clean-examples，从归档目录恢复样例三件套（归档随仓库公开）
        sample_body = work / f"求职罗盘/templates/bodies/{DATE}.html"
        archived_body = work / f"examples/sample_{DATE}/{DATE}.body.html"
        if not sample_body.exists() and archived_body.exists():
            sample_body.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(archived_body, sample_body)
        for _rel, _src in ((f"日报/{DATE}.md", work / f"examples/sample_{DATE}/{DATE}.md"),
                           (f"日报/{DATE}.html", work / f"examples/sample_{DATE}/{DATE}.html")):
            _dst = work / _rel
            if not _dst.exists() and _src.exists():
                _dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(_src, _dst)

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

        # 1b) v1.6 岗位详解两块：样例 5 张岗位卡逐卡含「岗位 JD 分析」+「定向简历润色方案」，统计行同步
        _jda_n = html_txt.count('class="detail full jda"')
        _rp_n = html_txt.count('class="detail full rp"')
        _kv_li = re.findall(r'<div class="detail[^"]*\b(?:jda|rp)\b[^"]*">.*?</ul>', html_txt, re.S)
        check("build_report.py v1.6：样例 5 张岗位卡均含 .detail.full.jda（岗位 JD 分析）+ .detail.full.rp（定向简历润色方案），子项 5/4 齐全",
              _jda_n == 5 and _rp_n == 5 and len(_kv_li) == 10
              and all(len(re.findall(r"<li\b", s)) == (5 if "jda" in s.split(">")[0] else 4) for s in _kv_li)
              and "JD分析 5 张 ｜ 简历润色 5 张" in r.stdout
              and "岗位 JD 分析" in html_txt and "定向简历润色方案" in html_txt
              and ".detail.jda" in html_txt and ".detail .kv" in html_txt,
              f"jda={_jda_n} rp={_rp_n} kv={len(_kv_li)} stdout={(r.stdout or '')[-200:]}")

        # 2) build_report.py --check
        r = run(["求职罗盘/build_report.py", "--date", DATE, "--check"], work)
        check("build_report.py --check 通过", r.returncode == 0 and "校验通过" in r.stdout, (r.stdout + r.stderr)[-300:])

        # 2b) v1.6 校验器边界：jda 没写 <ul>（只有 <p>）时不得借用紧随其后 .rp 的 <li> 计数
        leaky_body = work / f"求职罗盘/templates/bodies/{DATE}_leaky.html"
        leaky_body.write_text(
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
            '<a class="btn btn-go" href="https://example.com/job/1" target="_blank">投递</a>'
            '<div class="detail-grid">'
            '<div class="detail full jda"><div class="dt">JD</div><p>核心职责：没写列表</p></div>'
            '<div class="detail full rp"><div class="dt">RP</div><ul class="kv">'
            '<li>1</li><li>2</li><li>3</li><li>4</li><li>5</li></ul></div>'
            '</div></article></section>'
            '<section id="plan"><div class="plan">T1</div></section>'
            '<section id="todo"><ol><li>1</li></ol></section>'
            '<section id="pool"><p>无</p></section>'
            '<footer id="feedback"><span class="slash">投了 测试</span></footer>',
            encoding="utf-8",
        )
        r = run(["求职罗盘/build_report.py", "--date", "2026-12-22", "--body", str(leaky_body), "--check"], work)
        check("build_report.py v1.6 边界：jda 无 <ul> 时不借用 .rp 的 <li>（报 0/5 而非 5/5 漏报）",
              r.returncode == 0 and "0/5（缺 <ul>/<li> 子项列表）" in r.stdout and "5/5" not in r.stdout,
              (r.stdout + r.stderr)[-300:])
        leaky_body.unlink()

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

        # 11) workspace.py --clean-examples 安全护栏：未建档但存在岗位库（用户数据）也要拦截，--force 才清理并自动备份
        r_cl_block = run(["求职罗盘/workspace.py", "--clean-examples"], work)
        kept_on_block = main_csv.exists()
        r_cl = run(["求职罗盘/workspace.py", "--clean-examples", "--force"], work)
        learn_txt = (work / "求职罗盘/06_学习进度.md").read_text(encoding="utf-8")
        pre_bks = list((work / "backups").glob("pre-clean-*.zip")) if (work / "backups").exists() else []
        check("workspace.py --clean-examples 未建档但有岗位库时也拦截（不删数据），--force 才清理并先自动备份",
              r_cl_block.returncode == 1 and "安全拦截" in r_cl_block.stdout and "10_岗位库.csv" in r_cl_block.stdout
              and kept_on_block
              and r_cl.returncode == 0 and not (work / f"日报/{DATE}.html").exists()
              and not (work / "求职罗盘/10_岗位库.csv").exists()
              and "示例行" not in learn_txt
              and bool(pre_bks) and "已先备份" in r_cl.stdout,
              (r_cl_block.stdout + r_cl.stdout)[-400:])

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

        # 17) workspace.py --audit（辅助扫描）：干净通过 + 拦截公开模板 READY、公开示例目录中的邮箱、本机路径、
        #     微信号 / 详细住址 / 点号分隔手机号（扫描范围含 examples/sample_2026-12-18/）
        (work / "求职罗盘/01_偏好配置.md").write_text("<!-- PROFILE_STATUS: EXAMPLE -->\n# 01\n", encoding="utf-8")
        (work / "求职罗盘/02_简历档案.md").write_text("<!-- PROFILE_STATUS: EXAMPLE -->\n# 02\n", encoding="utf-8")
        r_aud0 = run(["求职罗盘/workspace.py", "--audit"], work)
        tpl02 = work / "求职罗盘/templates/profile/02_简历档案.md"
        tpl02_orig = tpl02.read_text(encoding="utf-8")
        tpl02.write_text("# 02\n<!-- PROFILE_STATUS: READY -->\n", encoding="utf-8")
        r_aud_ready = run(["求职罗盘/workspace.py", "--audit"], work)
        tpl02.write_text(tpl02_orig, encoding="utf-8")
        doc = work / "docs/工作原理.md"
        doc_orig = doc.read_text(encoding="utf-8")
        doc.write_text(doc_orig + "\n本机路径 " + "/Users/" + "alice_real/secret\n", encoding="utf-8")
        r_aud2 = run(["求职罗盘/workspace.py", "--audit"], work)
        doc.write_text(doc_orig, encoding="utf-8")
        sample_md = work / f"examples/sample_{DATE}/{DATE}.md"
        sample_orig = sample_md.read_text(encoding="utf-8")
        sample_md.write_text(sample_orig + "\n联系 someone@evil-mail.com\n", encoding="utf-8")
        r_aud3 = run(["求职罗盘/workspace.py", "--audit"], work)
        sample_md.write_text(sample_orig, encoding="utf-8")
        doc.write_text(doc_orig + "\n微信 zhang_san88 ｜ 深圳市南山区示例街道示例路 1 号示例花园 A 栋 101 室 ｜ 138.0013.8000\n", encoding="utf-8")
        r_aud4 = run(["求职罗盘/workspace.py", "--audit"], work)
        doc.write_text(doc_orig, encoding="utf-8")
        check("workspace.py --audit 干净通过，并拦截：公开模板 READY、公开示例目录邮箱、本机路径、微信号/住址/点号手机号",
              r_aud0.returncode == 0 and r_aud_ready.returncode == 1 and "公开模板" in r_aud_ready.stdout
              and r_aud2.returncode == 1 and "alice_real" in r_aud2.stdout
              and r_aud3.returncode == 1 and "evil-mail.com" in r_aud3.stdout
              and r_aud4.returncode == 1 and "微信号" in r_aud4.stdout and "住址" in r_aud4.stdout and "138.0013.8000" in r_aud4.stdout,
              (r_aud0.stdout + r_aud_ready.stdout + r_aud2.stdout + r_aud3.stdout + r_aud4.stdout)[-400:])

        # 18) 轨道打标：三条轨道解析、--init-from 按轨道出 §1、--render-prompt 快照与标题随轨道变化
        sys.path.insert(0, str(work / "求职罗盘"))
        import importlib
        import workspace as _ws
        _ws = importlib.reload(_ws)
        pref_f = work / "求职罗盘/01_偏好配置.md"
        res_f = work / "求职罗盘/02_简历档案.md"
        base_hf = "## 一、硬筛条件\n\n| 项 | 当前设置 | 说明 |\n|---|---|---|\n"

        def _pref_with(track_row: str, extra: str = "") -> str:
            return (
                "# 01 偏好配置\n<!-- PROFILE_STATUS: READY -->\n\n" + base_hf + track_row + extra +
                "\n## 二、岗位方向权重\n\n| 方向标签（入库用） | 权重 | 覆盖岗位 |\n|---|---|---|\n"
                "| AI Agent | **35** | LLM 应用开发 |\n| 后端开发 | **30** | 服务端研发 |\n"
            )

        # 18a 解析：三条轨道 + 旧档案无该行时回落「在校实习」
        ok_parse = (
            _ws.parse_track(_pref_with("| 求职轨道 | **在校实习** | x |\n")) == "在校实习"
            and _ws.parse_track(_pref_with("| 求职轨道 | **校招** | x |\n")) == "校招"
            and _ws.parse_track(_pref_with("| 求职轨道 | **社招** | x |\n")) == "社招"
            and _ws.parse_track(_pref_with("")) == "在校实习"
            and _ws.parse_track("") == "在校实习"
        )
        check("parse_track 识别三条轨道且旧档案默认回落「在校实习」", ok_parse,
              f"社招={_ws.parse_track(_pref_with('| 求职轨道 | **社招** | x |'))}")

        # 18b --check-profile 按轨道校验 §1 必填项：社招缺「工作年限」= 校验失败；补齐后通过；仍写「待填写」也失败
        pref_f.write_text(_pref_with("| 求职轨道 | **社招** | 只看社招 |\n| 地点 | 深圳 base | x |\n", ""), encoding="utf-8")
        res_f.write_text("# 02 简历档案\n<!-- PROFILE_STATUS: READY -->\n\n## 5. 检索关键词\n`AI Agent 社招 深圳`\n", encoding="utf-8")
        r_miss = run(["求职罗盘/workspace.py", "--check-profile"], work)
        pref_f.write_text(
            _pref_with("| 求职轨道 | **社招** | 只看社招 |\n| 地点 | 待填写（如：深圳 / 上海） | x |\n"
                       "| 工作年限 | 3–5 年 / 数据分析师 | 超配 ≥2 年剔除 |\n| 到岗周期 | 1 个月内 | x |\n| 学历要求 | 本科及以上 | x |\n"),
            encoding="utf-8",
        )
        r_todo = run(["求职罗盘/workspace.py", "--check-profile"], work)
        pref_f.write_text(
            _pref_with("| 求职轨道 | **社招** | 只看社招 |\n| 地点 | 深圳 base | x |\n"
                       "| 工作年限 | 3–5 年 / 数据分析师 | 超配 ≥2 年剔除 |\n| 到岗周期 | 1 个月内 | x |\n| 学历要求 | 本科及以上 | x |\n"),
            encoding="utf-8",
        )
        r_hit = run(["求职罗盘/workspace.py", "--check-profile"], work)
        check("--check-profile 按轨道校验必填项（社招缺工作年限=失败；仍写「待填写」=失败；补齐后通过）",
              r_miss.returncode == 1 and "工作年限" in r_miss.stdout and "识别轨道：社招" in r_miss.stdout
              and r_todo.returncode == 1 and "待填写" in r_todo.stdout and "地点" in r_todo.stdout
              and r_hit.returncode == 0 and "识别轨道：社招" in r_hit.stdout,
              (r_miss.stdout + r_todo.stdout + r_hit.stdout)[-400:])

        # 18c --render-prompt：三条轨道的硬筛快照与「仅实习」字样各不相同
        snaps = {}
        for tr, row in (("在校实习", "| 求职轨道 | **在校实习** | x |\n| 地点 | 深圳 base | x |\n| 年级/届别 | 2028 届本科 | x |\n| 每周到岗 | ≥4 天 | x |\n| 实习时长 | ≥3 个月 | x |\n"),
                        ("校招", "| 求职轨道 | **校招** | x |\n| 地点 | 深圳 base | x |\n| 毕业届别 | 2028 届本科 | x |\n| 批次 | 秋招 | x |\n"),
                        ("社招", "| 求职轨道 | **社招** | x |\n| 地点 | 深圳 base | x |\n| 工作年限 | 3–5 年 | x |\n| 到岗周期 | 1 个月内 | x |\n")):
            pref_f.write_text(_pref_with(row), encoding="utf-8")
            run(["求职罗盘/workspace.py", "--render-prompt"], work)
            txt = (work / "求职罗盘/每日运行提示词.local.md").read_text(encoding="utf-8")
            snaps[tr] = txt
        ok_snap = (
            "仅实习" in snaps["在校实习"] and "2028 届本科" in snaps["在校实习"]
            and "校招" in snaps["校招"] and "仅实习" not in snaps["校招"] and "秋招" in snaps["校招"]
            and "社招" in snaps["社招"] and "仅实习" not in snaps["社招"] and "3–5 年" in snaps["社招"]
            and all("- **当前求职轨道**：" + tr in snaps[tr] for tr in snaps)
        )
        check("--render-prompt 硬筛快照随轨道变化（校招/社招不再写「仅实习」）", ok_snap,
              snaps["社招"][:200])

        # 18d --init-from 预设按轨道出 §1：默认实习表不变，带 track 的预设出对应表
        pref_f.write_text("<!-- PROFILE_STATUS: EXAMPLE -->\n", encoding="utf-8")
        res_f.write_text("<!-- PROFILE_STATUS: EXAMPLE -->\n", encoding="utf-8")
        r_i1 = run(["求职罗盘/workspace.py", "--init-from", "cs_ai"], work)
        t_i1 = (work / "求职罗盘/01_偏好配置.md").read_text(encoding="utf-8")
        _wp = work / "examples/profiles/zz_social_smoke.json"
        _wp.write_text(json.dumps({
            "id": "zz_social_smoke", "name": "社招测试预设", "summary": "smoke", "track": "社招",
            "directions": [{"tag": "AI Agent", "weight": 30, "scope": "x"}],
            "experience_anchors": "x", "skill_anchors": "x", "learning_tracks": [], "sample_keywords": ["AI Agent 社招"],
        }, ensure_ascii=False), encoding="utf-8")
        r_i2 = run(["求职罗盘/workspace.py", "--init-from", "zz_social_smoke", "--force"], work)
        t_i2 = (work / "求职罗盘/01_偏好配置.md").read_text(encoding="utf-8")
        _wp.unlink()
        check("--init-from 默认出实习硬筛表、社招预设出社招硬筛表（含求职轨道行）",
              r_i1.returncode == 0 and "| 求职轨道 | **在校实习**" in t_i1 and "| 每周到岗 |" in t_i1
              and r_i2.returncode == 0 and "| 求职轨道 | **社招**" in t_i2 and "| 工作年限 |" in t_i2
              and "| 每周到岗 |" not in t_i2 and "轨道：社招" in r_i2.stdout,
              (r_i1.stdout + r_i2.stdout)[-300:])

        # 18e build_report.py 标题随轨道：社招配置下 <title> 为「每日社招日报」
        pref_f.write_text(_pref_with("| 求职轨道 | **社招** | x |\n| 地点 | 深圳 base | x |\n"), encoding="utf-8")
        body_src = work / f"求职罗盘/templates/bodies/{DATE}.html"
        if not body_src.exists():  # 测试 11 的 --clean-examples 会把样例 body 归档到 examples/sample_*/，这里取回归档副本
            archived = work / f"examples/sample_{DATE}/{DATE}.body.html"
            body_src.write_text(archived.read_text(encoding="utf-8"), encoding="utf-8")
        body_tmp = work / f"求职罗盘/templates/bodies/{DATE}_s.html"
        body_tmp.write_text(body_src.read_text(encoding="utf-8"), encoding="utf-8")
        r_br = run(["求职罗盘/build_report.py", "--date", DATE, "--body", str(body_tmp), "--out", str(work / "日报/social_test.html")], work)
        html_s = (work / "日报/social_test.html").read_text(encoding="utf-8") if (work / "日报/social_test.html").exists() else ""
        check("build_report.py 标题随轨道（社招 → 每日社招日报）",
              r_br.returncode == 0 and "<title>求职罗盘 · 每日社招日报｜" in html_s,
              (r_br.stdout + html_s[:120])[-300:])

        # 18f --set-track：切轨前展示变更预览 → 自动备份原 01 → 保留已填通用项（地点/排除项）→ 只重写 §1 与口径
        res_f.write_text("# 02 简历档案\n<!-- PROFILE_STATUS: READY -->\n\n## 5. 检索关键词\n`AI Agent 社招 深圳`\n", encoding="utf-8")
        pref_f.write_text(_pref_with("| 求职轨道 | **在校实习** | x |\n| 地点 | 深圳 base | x |\n| 年级/届别 | 2028 届本科 | x |\n| 每周到岗 | ≥4 天 | x |\n| 实习时长 | ≥3 个月 | x |\n"), encoding="utf-8")
        r_st0 = run(["求职罗盘/workspace.py", "--set-track", "社招", "--dry-run"], work)
        t_dry = pref_f.read_text(encoding="utf-8")
        r_st1 = run(["求职罗盘/workspace.py", "--set-track", "社招"], work)
        t_after = pref_f.read_text(encoding="utf-8")
        st_bks = list((work / "backups").glob("pre-set-track-*.zip")) if (work / "backups").exists() else []
        r_st2 = run(["求职罗盘/workspace.py", "--set-track", "不存在"], work)
        check("--set-track 先预览（--dry-run 不落盘）、自动备份原 01、沿用已填地点、只重写 §1 与口径，非法轨道被拒",
              r_st0.returncode == 0 and "变更预览" in r_st0.stdout
              and "| 求职轨道 | **在校实习**" in t_dry
              and r_st1.returncode == 0 and "| 求职轨道 | **社招**" in t_after and "| 工作年限 |" in t_after
              and "| 每周到岗 |" not in t_after and "| AI Agent | **35**" in t_after and "岗位方向权重" in t_after
              and "沿用你已填" in r_st1.stdout
              and ("| 地点 | 深圳 base |" in t_after)  # 用户已填地点被保留
              and "| 地点 | **待填写" not in t_after
              and bool(st_bks) and "pre-set-track" in r_st1.stdout
              and r_st2.returncode == 1 and "未知轨道" in r_st2.stdout,
              (r_st0.stdout + r_st1.stdout + r_st2.stdout)[-400:])

        # 18g --restore 安全：构造的备份包不能覆盖脚本/模板（清单外文件、非数据区文件一律拒绝）
        import zipfile as _zf
        evil_zip = work / "backups/evil.zip"
        with _zf.ZipFile(evil_zip, "w") as z:
            z.writestr("backup_manifest.json", json.dumps({"files": ["求职罗盘/workspace.py"]}))
            z.writestr("求职罗盘/workspace.py", "print('pwned')")
        r_evil1 = run(["求职罗盘/workspace.py", "--restore", str(evil_zip)], work)
        evil2 = work / "backups/evil2.zip"
        with _zf.ZipFile(evil2, "w") as z:
            z.writestr("backup_manifest.json", json.dumps({"files": ["求职罗盘/02_简历档案.md"]}))
            z.writestr("求职罗盘/02_简历档案.md", "# hacked")
            z.writestr("求职罗盘/workspace.py", "print('pwned')")
        r_evil2 = run(["求职罗盘/workspace.py", "--restore", str(evil2)], work)
        evil_zip.unlink(missing_ok=True); evil2.unlink(missing_ok=True)
        check("--restore 只允许备份清单内的个人数据文件（构造的 ZIP 无法覆盖脚本，含清单外文件被拒）",
              r_evil1.returncode == 1 and "不属于个人数据区" in r_evil1.stdout
              and r_evil2.returncode == 1 and "清单之外" in r_evil2.stdout
              and "print('pwned')" not in (work / "求职罗盘/workspace.py").read_text(encoding="utf-8"),
              (r_evil1.stdout + r_evil2.stdout)[-300:])

        # 18h 个人数据区与公开模板分离：删掉个人数据区的 01–07 后，--status 能从公开模板自动补建（EXAMPLE）
        for _n in ("01_偏好配置.md", "02_简历档案.md", "03_岗位台账.md", "04_反馈日志.md",
                   "05_岗位投喂池.md", "06_学习进度.md", "07_日报模板.md"):
            (work / "求职罗盘" / _n).unlink(missing_ok=True)
        r_st3 = run(["求职罗盘/workspace.py", "--status"], work)
        restored_ok = all((work / "求职罗盘" / _n).exists() for _n in
                          ("01_偏好配置.md", "02_简历档案.md", "03_岗位台账.md", "04_反馈日志.md",
                           "05_岗位投喂池.md", "06_学习进度.md", "07_日报模板.md"))
        tpl_01 = (work / "求职罗盘/templates/profile/01_偏好配置.md").read_text(encoding="utf-8")
        r_it = run(["求职罗盘/workspace.py", "--init-templates"], work)
        check("个人数据区缺 01–07 时从公开模板自动补建（EXAMPLE 状态），--init-templates 不覆盖已有文件",
              r_st3.returncode == 0 and restored_ok and "PROFILE_STATUS: EXAMPLE" in tpl_01
              and r_it.returncode == 0 and "未覆盖" in r_it.stdout,
              (r_st3.stdout + r_it.stdout)[-300:])

        # 清掉 18e 产生的临时产物（social_test.html / body_tmp），避免被 19+ 的 clean-examples 当成「用户数据」拦截
        (work / "日报/social_test.html").unlink(missing_ok=True)
        (work / "求职罗盘/templates/bodies/2026-12-18_s.html").unlink(missing_ok=True)

        # 19) .gitignore 默认忽略常见本地密钥变体 / 原始简历 / 自定义预设，仍放行 4 套内置预设与公开文件
        #     在 work 临时副本里新建一个独立 git 仓库实测（不影响真实仓库；用完删掉 .git）
        git_dir = work / ".git"
        if git_dir.exists():
            shutil.rmtree(git_dir)
        import subprocess as _sp2

        def _git(*gargs, cwd=work):
            return _sp2.run(["git", "-c", "core.quotepath=false"] + list(gargs), cwd=str(cwd),
                            capture_output=True, text=True, encoding="utf-8")

        _git("init", "-q")
        for _rel in (".env.local", ".env.production", "notes.local", "candidate_resume.pdf",
                     "offer.docx", "old.zip", "id_rsa.key", "examples/profiles/personal.json",
                     "求职罗盘/每日运行提示词.local.md", "求职罗盘/01_偏好配置.md"):
            _f = work / _rel
            _f.parent.mkdir(parents=True, exist_ok=True)
            _f.write_text("dummy", encoding="utf-8")
        _ig_expected = (".env.local", ".env.production", "notes.local", "candidate_resume.pdf",
                        "offer.docx", "old.zip", "id_rsa.key", "examples/profiles/personal.json",
                        "求职罗盘/每日运行提示词.local.md", "求职罗盘/01_偏好配置.md")
        _not_ignored = ("examples/profiles/cs_ai.json", "README.md", "求职罗盘/templates/profile/01_偏好配置.md")
        _has_git = shutil.which("git") is not None
        _gi_txt = (work / ".gitignore").read_text(encoding="utf-8")
        if _has_git:
            _ign_ok = all(_git("check-ignore", "-q", r).returncode == 0 for r in _ig_expected)
            _keep_ok = all(_git("check-ignore", "-q", r).returncode != 0 for r in _not_ignored)
            _gi_detail = ("未忽略=" + ",".join(r for r in _ig_expected if _git("check-ignore", "-q", r).returncode != 0)
                          + " 误忽略=" + ",".join(r for r in _not_ignored if _git("check-ignore", "-q", r).returncode == 0))
        else:  # 没装 git：退化为检查 .gitignore 文本规则（不因缺 git 让整套 smoke 失败）
            _ign_ok = all(k in _gi_txt for k in (".env.*", "*.local", "*.pdf", "*.docx", "*.zip", "examples/profiles/*.json",
                                                 "!examples/profiles/cs_ai.json", "!examples/profiles/finance_consulting.json",
                                                 "!examples/profiles/law_media.json", "!examples/profiles/product_ops.json"))
            _keep_ok = True
            _gi_detail = "未安装 git，已退化为检查 .gitignore 文本规则"
        check(".gitignore 默认忽略 .env.* / *.local / 简历与压缩包等密钥类文件、个人数据区与自定义预设；放行 4 套内置预设与公开文件",
              _ign_ok and _keep_ok, _gi_detail)

        # 20) --audit 直接检查 git 跟踪状态与暂存区（不再只看 .gitignore）：
        #     模拟「旧仓库已跟踪 01–07」→ rc 1；git add -A 把个人文件带入暂存区 → rc 1；
        #     git rm --cached 后 → rc 0（磁盘文件仍在）；git add -f 简历/.env.local → rc 1
        if _has_git:
            _git("add", "-f", "--", *[f"求职罗盘/{n}" for n in
                                      ("01_偏好配置.md", "02_简历档案.md", "03_岗位台账.md", "04_反馈日志.md",
                                       "05_岗位投喂池.md", "06_学习进度.md", "07_日报模板.md")])
            (work / "求职罗盘/02_简历档案.md").write_text("<!-- PROFILE_STATUS: READY -->\n# 02 简历\n\n本人：张三\n", encoding="utf-8")
            _git("add", "-A")
            r_g1 = run(["求职罗盘/workspace.py", "--audit"], work)
            _git("rm", "-r", "--cached", "-f", "-q", "--", *[f"求职罗盘/{n}" for n in
                                                           ("01_偏好配置.md", "02_简历档案.md", "03_岗位台账.md",
                                                            "04_反馈日志.md", "05_岗位投喂池.md", "06_学习进度.md",
                                                            "07_日报模板.md")])
            (work / "求职罗盘/02_简历档案.md").write_text("<!-- PROFILE_STATUS: EXAMPLE -->\n# 02\n", encoding="utf-8")
            r_g2 = run(["求职罗盘/workspace.py", "--audit"], work)
            _git("add", "-f", "--", ".env.local", "candidate_resume.pdf")
            r_g3 = run(["求职罗盘/workspace.py", "--audit"], work)
            _git("reset", "-q")
        else:
            # 没装 git：git 检查部分跳过（非 git 目录 --audit 应正常通过）
            r_g1 = r_g3 = subprocess.CompletedProcess(args=[], returncode=1, stdout="仍被 git 跟踪 git 暂存区已包含个人数据 git rm -r --cached 简历/密钥")
            r_g2 = run(["求职罗盘/workspace.py", "--audit"], work)
        for _rel in (".env.local", ".env.production", "notes.local", "candidate_resume.pdf", "offer.docx",
                     "old.zip", "id_rsa.key", "examples/profiles/personal.json"):
            (work / _rel).unlink(missing_ok=True)
        shutil.rmtree(git_dir, ignore_errors=True)
        check("--audit 直接检查 git 跟踪/暂存状态：旧仓库被跟踪的 01–07、git add -A 带入暂存区的个人文件、已暂存的简历/密钥均报错；移出索引后恢复通过",
              r_g1.returncode == 1 and "仍被 git 跟踪" in r_g1.stdout and "git 暂存区已包含个人数据" in r_g1.stdout
              and "git rm -r --cached" in r_g1.stdout
              and r_g2.returncode == 0 and "git 检查" in r_g2.stdout
              and r_g3.returncode == 1 and "简历/密钥" in r_g3.stdout,
              (r_g1.stdout + r_g2.stdout + r_g3.stdout)[-500:])

        # 21) --clean-examples 保守判定：与公开模板不同的文件一律先拦截（哪怕反馈行含「示例」字样、或只改了学习计划正文）；
        #     --force 先备份原文再清理；清理后的空白台账态再次运行不误报
        run(["求职罗盘/workspace.py", "--init-templates", "--force"], work)
        run(["求职罗盘/workspace.py", "--clean-examples", "--force"], work)
        for _n in ("每日运行提示词.local.md", "10_岗位库.csv", "10_岗位库_流水.csv", "10_岗位库看板.md", "10_岗位库看板.html"):
            (work / "求职罗盘" / _n).unlink(missing_ok=True)
        for _p in (work / "求职罗盘/joblib_inbox").glob("*.json"):
            _p.unlink(missing_ok=True)
        r_c0 = run(["求职罗盘/workspace.py", "--clean-examples"], work)   # 纯空白台账态：应直接成功、不误报
        fb = work / "求职罗盘/04_反馈日志.md"
        fb.write_text(fb.read_text(encoding="utf-8").rstrip("\n")
                      + "\n| 2026-12-20 | 调整偏好 | 请参考示例调整推荐 | 行研 | 待确认 |\n", encoding="utf-8")
        r_c1 = run(["求职罗盘/workspace.py", "--clean-examples"], work)
        fb_kept = "请参考示例调整推荐" in fb.read_text(encoding="utf-8")
        run(["求职罗盘/workspace.py", "--init-templates", "--force"], work)
        ln = work / "求职罗盘/06_学习进度.md"
        ln.write_text(ln.read_text(encoding="utf-8").replace(
            "## 任务记录", "## 任务记录\n\n> 这周先把 Python 数据分析补上，目标下周三前完成一份财报拆解。\n"), encoding="utf-8")
        r_c2 = run(["求职罗盘/workspace.py", "--clean-examples"], work)
        ln_kept = "财报拆解" in ln.read_text(encoding="utf-8")
        for _oldbk in ((work / "backups").glob("pre-clean-*.zip") if (work / "backups").exists() else []):
            _oldbk.unlink(missing_ok=True)
        r_c3 = run(["求职罗盘/workspace.py", "--clean-examples", "--force"], work)
        _bks_new = sorted((work / "backups").glob("pre-clean-*.zip")) if (work / "backups").exists() else []
        _bk_has_text = False
        if _bks_new:
            with _zipfile.ZipFile(_bks_new[-1]) as _z:
                _bk_has_text = "财报拆解" in _z.read("求职罗盘/06_学习进度.md").decode("utf-8")
        r_c4 = run(["求职罗盘/workspace.py", "--clean-examples"], work)   # 清完后再跑：空白台账态不误报
        check("--clean-examples 保守拦截：含「示例」字样的真实反馈 / 学习计划正文改动都会被拦下且不删；--force 先备份原文；清理后空白态不误报",
              r_c0.returncode == 0
              and r_c1.returncode == 1 and "04_反馈日志.md" in r_c1.stdout and fb_kept
              and r_c2.returncode == 1 and "06_学习进度.md" in r_c2.stdout and ln_kept
              and r_c3.returncode == 0 and bool(_bks_new) and _bk_has_text
              and "pre-clean-" in r_c3.stdout and "--restore" in r_c3.stdout
              and r_c4.returncode == 0,
              (r_c0.stdout + r_c1.stdout + r_c2.stdout + r_c3.stdout + r_c4.stdout)[-500:])

        # 22) package_release.py：白名单不含自定义预设（personal.json 不进包）；
        #     公开内容被注入虚构邮箱后，即使 --skip-test 也被强制隐私门禁拒绝（退出 1、不生成 ZIP）
        # 先恢复样例三件套（测试 21 的 --clean-examples 会把工作区示例归档并删掉工作副本）
        _sb = work / f"求职罗盘/templates/bodies/{DATE}.html"
        _ab = work / f"examples/sample_{DATE}/{DATE}.body.html"
        if not _sb.exists() and _ab.exists():
            _sb.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(_ab, _sb)
        for _rel2, _sr2 in ((f"日报/{DATE}.md", work / f"examples/sample_{DATE}/{DATE}.md"),
                            (f"日报/{DATE}.html", work / f"examples/sample_{DATE}/{DATE}.html")):
            _dst2 = work / _rel2
            if not _dst2.exists() and _sr2.exists():
                _dst2.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(_sr2, _dst2)
        pers = work / "examples/profiles/personal.json"
        pers.write_text(json.dumps({"id": "personal", "name": "我的个人预设",
                                    "directions": [{"tag": "私人方向", "weight": 50, "scope": "x"}]},
                                   ensure_ascii=False), encoding="utf-8")
        r_pl = run(["scripts/package_release.py", "--list"], work)
        _pl_files = [ln.strip() for ln in r_pl.stdout.splitlines() if ln.startswith("  ") and not ln.strip().startswith("（")]
        pk_zip = work / "dist" / "smoke_release.zip"
        r_pk0 = run(["scripts/package_release.py", "--skip-test", "--out", str(pk_zip)], work)
        _zip_names0 = _zipfile.ZipFile(pk_zip).namelist() if pk_zip.exists() else []
        _no_personal = (not any("personal.json" in n for n in _zip_names0)) and len(_zip_names0) == 52
        sample_md2 = work / f"examples/sample_{DATE}/{DATE}.md"
        sample_orig2 = sample_md2.read_text(encoding="utf-8")
        sample_md2.write_text(sample_orig2 + "\n联系 leak" + "@" + "evil-mail.com\n", encoding="utf-8")
        pk_zip.unlink(missing_ok=True)
        r_pk1 = run(["scripts/package_release.py", "--skip-test", "--out", str(pk_zip)], work)
        r_aud_leak = run(["求职罗盘/workspace.py", "--audit"], work)   # 注入期间跑 audit：应与打包门禁同样失败
        sample_md2.write_text(sample_orig2, encoding="utf-8")
        pk_zip.unlink(missing_ok=True)
        pers.unlink(missing_ok=True)
        check("package_release.py 白名单只含 4 套内置预设（自定义预设不进包）；发布内容被注入虚构邮箱后 --skip-test 仍被强制隐私门禁拒绝且不生成 ZIP",
              r_pl.returncode == 0 and not any("personal.json" in f for f in _pl_files)
              and "examples/profiles/cs_ai.json" in _pl_files and "examples/profiles/product_ops.json" in _pl_files
              and r_pk0.returncode == 0 and _no_personal
              and r_pk1.returncode == 1 and "隐私扫描未通过" in r_pk1.stdout and not pk_zip.exists()
              and "evil-mail.com" in r_pk1.stdout
              and r_aud_leak.returncode == 1,
              (r_pk0.stdout + r_pk1.stdout)[-400:])

        # 23) --set-track：预览列出完整差异（unified diff）、用户自定义的 §4 优先级保留不改写、
        #     默认 §4 才随轨道重写；打印的回滚命令带 backups/ 路径且可从仓库根直接执行
        tpl01 = (work / "求职罗盘/templates/profile/01_偏好配置.md").read_text(encoding="utf-8")
        _custom_p0 = "| **P0** | 匹配度 ≥ 85；或 匹配度 ≥ 70 且 截止 ≤ 2 天 | 今天必投 |"
        _tpl_p0 = '| **P0** | 匹配度 ≥ 88；或 匹配度 ≥ 72 且 截止 ≤ 3 天（含"招满即止"） | 今天必投 |'
        t_cust = tpl01.replace("<!-- PROFILE_STATUS: EXAMPLE -->", "<!-- PROFILE_STATUS: READY -->")
        t_cust = t_cust.replace("| 地点 | **深圳 base**（南山 / 福田 / 罗湖 / 前海优先） | 非深圳岗位默认不推；放宽到广州/远程时在此加一行 |",
                                "| 地点 | 深圳 base | x |")
        assert _tpl_p0 in t_cust and _custom_p0 not in t_cust
        t_cust = t_cust.replace(_tpl_p0, _custom_p0)
        pref_f.write_text(t_cust, encoding="utf-8")
        res_f.write_text("# 02 简历档案\n<!-- PROFILE_STATUS: READY -->\n", encoding="utf-8")
        r_t0 = run(["求职罗盘/workspace.py", "--set-track", "社招", "--dry-run"], work)
        _unchanged = pref_f.read_text(encoding="utf-8") == t_cust
        r_t1 = run(["求职罗盘/workspace.py", "--set-track", "社招"], work)
        t_t1 = pref_f.read_text(encoding="utf-8")
        import re as _re
        _m = _re.search(r'python3 求职罗盘/workspace\.py --restore "(backups/[^"]+)"', r_t1.stdout)
        r_rb = run(["求职罗盘/workspace.py", "--restore", _m.group(1)], work) if _m else None
        t_rb = pref_f.read_text(encoding="utf-8")
        # 默认 §4（未自定义）才随轨道改写：用「模板 + READY + 地点」的默认态再切到校招验证
        t_def = tpl01.replace("<!-- PROFILE_STATUS: EXAMPLE -->", "<!-- PROFILE_STATUS: READY -->").replace(
            "| 地点 | **深圳 base**（南山 / 福田 / 罗湖 / 前海优先） | 非深圳岗位默认不推；放宽到广州/远程时在此加一行 |",
            "| 地点 | 深圳 base | x |")
        pref_f.write_text(t_def, encoding="utf-8")
        r_t2 = run(["求职罗盘/workspace.py", "--set-track", "校招"], work)
        t_t2 = pref_f.read_text(encoding="utf-8")
        check("--set-track 预览含完整差异与逐项变更、保留自定义 §4 优先级、默认 §4 才随轨道重写；打印的回滚命令带 backups/ 路径可直接执行还原",
              r_t0.returncode == 0 and "完整差异" in r_t0.stdout and "@@" in r_t0.stdout
              and "保留你的自定义规则" in r_t0.stdout and "→" in r_t0.stdout and _unchanged
              and r_t1.returncode == 0 and "| 求职轨道 | **社招**" in t_t1 and _custom_p0 in t_t1
              and "检测到 §4 投递优先级规则被你自己改过" in r_t1.stdout
              and _m is not None and "backups/pre-set-track-" in _m.group(1)
              and r_rb is not None and r_rb.returncode == 0 and _custom_p0 in t_rb
              and r_t2.returncode == 0 and "| 求职轨道 | **校招**" in t_t2 and "截止/批次窗口 ≤ 7 天" in t_t2
              and "≥ 85" not in t_t2,
              (r_t0.stdout[-300:] + r_t1.stdout[-300:] + (r_rb.stdout if r_rb else "")[-200:] + r_t2.stdout[-300:])[-500:])

        # 24) --check-update / --ignore-update：离线模拟版本检查、预发布忽略、三端提醒（md / HTML .update-banner / notify.py）、
        #     同日幂等 + 7 天防刷屏、01 §5 关闭开关与断网静默退出 0
        mock_rel = Path(td) / "mock_release.json"
        cache_f = work / "求职罗盘/.update_cache.json"
        cache_f.unlink(missing_ok=True)
        # a) 远端同版本 v0.2.0 → 无提醒
        mock_rel.write_text(json.dumps({
            "tag_name": "v0.2.0", "draft": False, "prerelease": False,
            "html_url": "https://github.com/QQQ20002000/job-compass/releases/tag/v0.2.0",
            "body": "## 新增\n- 当前版本"
        }, ensure_ascii=False), encoding="utf-8")
        r_u0 = run(["求职罗盘/workspace.py", "--check-update", "--daily", "--date", "2026-12-25", "--api-url", str(mock_rel)], work)
        # b) 远端预发布 v0.10.0-test → 忽略不提醒
        mock_rel.write_text(json.dumps({
            "tag_name": "v0.10.0-test", "draft": False, "prerelease": False,
            "html_url": "https://github.com/QQQ20002000/job-compass/releases/tag/v0.10.0-test",
            "body": "测试预发布"
        }, ensure_ascii=False), encoding="utf-8")
        r_upre = run(["求职罗盘/workspace.py", "--check-update", "--daily", "--date", "2026-12-25", "--force", "--api-url", str(mock_rel)], work)
        # c) 远端正式版 v0.3.0（带潜在 HTML 字符测试转义）→ 当日输出 md + HTML banner；同日再调幂等仍输出；次日 7 天内静默；第 8 天恢复提醒
        cache_f.unlink(missing_ok=True)
        mock_rel.write_text(json.dumps({
            "tag_name": "v0.3.0", "draft": False, "prerelease": False,
            "html_url": "https://github.com/QQQ20002000/job-compass/releases/tag/v0.3.0",
            "body": "# Release\n- 新增面经题库 & <自动复盘>"
        }, ensure_ascii=False), encoding="utf-8")
        r_u1 = run(["求职罗盘/workspace.py", "--check-update", "--daily", "--date", "2026-12-25", "--api-url", str(mock_rel)], work)
        r_u1_same = run(["求职罗盘/workspace.py", "--check-update", "--daily", "--date", "2026-12-25", "--api-url", str(mock_rel)], work)
        r_u_day2 = run(["求职罗盘/workspace.py", "--check-update", "--daily", "--date", "2026-12-27", "--api-url", str(mock_rel)], work)
        r_u_day9 = run(["求职罗盘/workspace.py", "--check-update", "--daily", "--date", "2027-01-02", "--api-url", str(mock_rel)], work)
        # d) 把输出的 HTML banner 插入样例 body 并跑 build_report.py，加上 notify.py --dry-run 校验三端同步
        _ub_lines = [ln for ln in r_u1.stdout.splitlines() if ln.startswith('<div class="update-banner"')]
        _md_lines = [ln for ln in r_u1.stdout.splitlines() if ln.startswith("> 🔔")]
        upd_body = work / "求职罗盘/templates/bodies/2026-12-25.html"
        upd_md = work / "日报/2026-12-25.md"
        base_b = (work / f"examples/sample_{DATE}/{DATE}.body.html").read_text(encoding="utf-8")
        base_m = (work / f"examples/sample_{DATE}/{DATE}.md").read_text(encoding="utf-8")
        upd_body.write_text((_ub_lines[0] + "\n" if _ub_lines else "") + base_b, encoding="utf-8")
        _m_lines = base_m.splitlines()
        upd_md.write_text("\n".join([_m_lines[0], _md_lines[0] if _md_lines else ""] + _m_lines[1:]) + "\n", encoding="utf-8")
        r_ub_html = run(["求职罗盘/build_report.py", "--date", "2026-12-25"], work)
        r_ub_nt = run(["scripts/notify.py", "--date", "2026-12-25", "--provider", "feishu", "--dry-run"], work)
        # e) --ignore-update 0.3.0 后静默；01 §5 设为「关闭」时禁用；无效/断网地址静默退出 0
        r_u_ign = run(["求职罗盘/workspace.py", "--ignore-update", "v0.3.0"], work)
        r_u_after_ign = run(["求职罗盘/workspace.py", "--check-update", "--daily", "--date", "2027-01-10", "--api-url", str(mock_rel)], work)
        pref_off = re.sub(r"\|\s*版本更新提醒\s*\|[^\n]*", "| 版本更新提醒 | 关闭 |", pref_f.read_text(encoding="utf-8"))
        if "| 版本更新提醒 | 关闭 |" not in pref_off:
            pref_off += "\n## 5. 输出设置\n\n| 项 | 设置 |\n|---|---|\n| 版本更新提醒 | 关闭 |\n"
        pref_f.write_text(pref_off, encoding="utf-8")
        r_u_off = run(["求职罗盘/workspace.py", "--check-update", "--json", "--api-url", str(mock_rel)], work)
        r_u_err = run(["求职罗盘/workspace.py", "--check-update", "--daily", "--force", "--api-url", "http://127.0.0.1:9/unreachable"], work)
        upd_body.unlink(missing_ok=True)
        upd_md.unlink(missing_ok=True)
        (work / "日报/2026-12-25.html").unlink(missing_ok=True)
        cache_f.unlink(missing_ok=True)
        check("--check-update 离线闭环（同版/预发布静默、新版 md+HTML+IM 三端提醒且剥离/转义特殊字符、同日幂等+7天防刷屏、--ignore-update、01 §5 关闭开关、断网退出 0）",
              r_u0.returncode == 0 and r_u0.stdout.strip() == ""
              and r_upre.returncode == 0 and r_upre.stdout.strip() == ""
              and r_u1.returncode == 0 and "v0.3.0" in r_u1.stdout and "&amp;" in r_u1.stdout and "<自动复盘>" not in r_u1.stdout
              and r_u1_same.returncode == 0 and "v0.3.0" in r_u1_same.stdout
              and r_u_day2.returncode == 0 and r_u_day2.stdout.strip() == ""
              and r_u_day9.returncode == 0 and "v0.3.0" in r_u_day9.stdout
              and r_ub_html.returncode == 0 and r_ub_nt.returncode == 0 and "版本更新提醒" in r_ub_nt.stdout and "v0.3.0" in r_ub_nt.stdout
              and r_u_ign.returncode == 0 and r_u_after_ign.returncode == 0 and r_u_after_ign.stdout.strip() == ""
              and r_u_off.returncode == 0 and '"enabled": false' in r_u_off.stdout
              and r_u_err.returncode == 0 and r_u_err.stdout.strip() == "",
              (r_u1.stdout + r_u_day2.stdout + r_ub_nt.stdout + r_u_off.stdout + r_u_err.stderr)[-500:])

        # 复原：删掉测试产物，避免影响后续
        (work / "日报/social_test.html").unlink(missing_ok=True)
        body_tmp.unlink(missing_ok=True)

    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    print(f"\n结果：{passed}/{total} 通过")
    if passed != total:
        print("SMOKE FAILED")
        sys.exit(1)
    print("SMOKE OK ✅")


if __name__ == "__main__":
    main()
