#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
求职罗盘 · 工作区状态扫描、画像校验与初始化工具（零第三方依赖）

供 AI 智能体在「收到项目压缩包 / 首次打开工作区 / 完成 3 轮画像访谈后 / 版本升级与开源前」调用：
  python3 求职罗盘/workspace.py --status          # 扫描工作区文件、判断是否已完成个人画像初始化
  python3 求职罗盘/workspace.py --clean-examples  # 归档并清理内置示例日报与残留测试数据（已建档时默认拒绝，需加 --force）
  python3 求职罗盘/workspace.py --check-profile   # 校验个人画像完整性 + 隐私脱敏红线（含带分隔符/+86 手机号拦截）
  python3 求职罗盘/workspace.py --render-prompt   # 生成填好本机 ROOT 路径与画像摘要的《每日运行提示词.local.md》
  python3 求职罗盘/workspace.py --backup          # 备份全部个人配置、台账、日报与岗位库到 backups/*.zip（升级/换机前用）
  python3 求职罗盘/workspace.py --restore <zip>   # 从备份包恢复个人数据（含防路径穿越校验）
  python3 求职罗盘/workspace.py --doctor          # 一键环境与工作区全检（Python 版本、写权限、脚本/模板、画像、岗位库、提示词路径）
  python3 求职罗盘/workspace.py --audit           # 开源发布前全仓隐私与绝对路径门禁扫描

退出码：0 = 正常 / 校验通过；1 = 校验未通过或安全拦截（打印全部具体原因）。
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

HERE = Path(__file__).resolve().parent          # .../求职罗盘
ROOT = HERE.parent                              # 仓库根目录

F_PREF = HERE / "01_偏好配置.md"
F_RESUME = HERE / "02_简历档案.md"
F_LEDGER = HERE / "03_岗位台账.md"
F_FEEDBACK = HERE / "04_反馈日志.md"
F_POOL = HERE / "05_岗位投喂池.md"
F_LEARN = HERE / "06_学习进度.md"
F_TPL = HERE / "07_日报模板.md"
F_LOCAL_PROMPT = HERE / "每日运行提示词.local.md"
F_PROMPT_DOC = ROOT / "docs" / "自动化提示词.md"
F_VERSION = ROOT / "VERSION"
PRESETS_DIR = ROOT / "examples" / "profiles"

EXAMPLE_DATE = "2026-12-18"
ARCHIVE_DIR = ROOT / "examples" / f"sample_{EXAMPLE_DATE}"
DEFAULT_DIRECTIONS = ("行研", "商业分析", "银行/咨询/ESG", "投行", "金融科技")

# 支持纯 11 位、带连字符/空格分隔以及 +86 / 86 前缀
PHONE_RE = re.compile(r"(?<!\d)(?:\+?86[\s\-]?)?1[3-9]\d[\s\-]?\d{4}[\s\-]?\d{4}(?!\d)")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
IDCARD_RE = re.compile(r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)")
ABS_USER_PATH_RE = re.compile(r"(/Users/(?!you\b|你的名字)[A-Za-z0-9._-]+|/home/(?!you\b)[A-Za-z0-9._-]+|[A-Z]:\\Users\\(?!you\b|你的名字)[A-Za-z0-9._-]+)")

USER_DATA_FIXED = [
    "求职罗盘/01_偏好配置.md",
    "求职罗盘/02_简历档案.md",
    "求职罗盘/03_岗位台账.md",
    "求职罗盘/04_反馈日志.md",
    "求职罗盘/05_岗位投喂池.md",
    "求职罗盘/06_学习进度.md",
    "求职罗盘/07_日报模板.md",
    "求职罗盘/10_岗位库.csv",
    "求职罗盘/10_岗位库_流水.csv",
    "求职罗盘/10_岗位库看板.md",
    "求职罗盘/10_岗位库看板.html",
    "求职罗盘/每日运行提示词.local.md",
]
USER_DATA_GLOBS = [
    "求职罗盘/joblib_inbox/*.json",
    "日报/*.md",
    "日报/*.html",
    "求职罗盘/templates/bodies/*.html",
]


def get_version() -> str:
    if F_VERSION.exists():
        return F_VERSION.read_text(encoding="utf-8").strip() or "0.1.0"
    return "0.1.0"


def strip_md(s: str) -> str:
    s = re.sub(r"`([^`]*)`", r"\1", s or "")
    s = re.sub(r"\*\*([^*]*)\*\*", r"\1", s)
    s = re.sub(r"\*([^*]*)\*", r"\1", s)
    return s.strip()


def _extract_section_lines(text: str, num_pat: str, kw_pat: str):
    """兼容阿拉伯数字（## 2.）、中文数字（## 二、）与标题关键词匹配"""
    lines = text.splitlines()
    in_sec = False
    out = []
    start_re = re.compile(rf"^##\s*(?:(?:{num_pat})[\.、\s]|.*(?:{kw_pat}))")
    next_re = re.compile(r"^##\s+")
    for line in lines:
        s = line.strip()
        if not in_sec:
            if start_re.match(s):
                in_sec = True
            continue
        if next_re.match(s):
            break
        out.append(line)
    return out


def parse_directions(pref_text: str):
    """从 01_偏好配置.md §2 表格解析 [(方向标签, 权重字符串), ...]（去重保序，兼容中英文编号）"""
    sec_lines = _extract_section_lines(pref_text, r"2|二", r"方向权重|岗位方向|目标赛道")
    items = []
    seen = set()
    for line in sec_lines:
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [strip_md(c) for c in s.strip("|").split("|")]
        if len(cells) < 2:
            continue
        c0 = cells[0]
        if not c0 or set(c0) <= {"-", ":", " "} or c0 in ("方向", "方向标签", "方向标签（入库用）", "赛道"):
            continue
        weight = ""
        for c in cells[1:]:
            if re.match(r"^\d+(\.\d+)?$", c):
                weight = c
                break
        tag = c0.split(" / ")[0].strip() if " / " in c0 and len(c0) > 12 else c0
        if tag and tag not in seen:
            seen.add(tag)
            items.append((tag, weight))
    return items


def load_configured_directions(pref_path: Path = None):
    """供 joblib.py 与 workspace.py 共用的单一方向标签读取入口"""
    p = pref_path or F_PREF
    if not p.exists():
        return list(DEFAULT_DIRECTIONS)
    dirs = [d for d, _ in parse_directions(p.read_text(encoding="utf-8", errors="ignore"))]
    return dirs or list(DEFAULT_DIRECTIONS)


def parse_hard_filters(pref_text: str):
    """从 01_偏好配置.md §1 提取硬筛快照字典（兼容中英文编号）"""
    sec_lines = _extract_section_lines(pref_text, r"1|一", r"硬筛条件")
    kv = {}
    for line in sec_lines:
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [strip_md(c) for c in s.strip("|").split("|")]
        if len(cells) < 2:
            continue
        k, v = cells[0], cells[1]
        if not k or set(k) <= {"-", ":", " "} or k == "项":
            continue
        kv[k] = v
    return kv


def is_example_profile() -> bool:
    t1 = F_PREF.read_text(encoding="utf-8") if F_PREF.exists() else ""
    t2 = F_RESUME.read_text(encoding="utf-8") if F_RESUME.exists() else ""
    if "PROFILE_STATUS: EXAMPLE" in t1 or "PROFILE_STATUS: EXAMPLE" in t2:
        return True
    if "林晓（示例）" in t2 or "院校：示例大学" in t2:
        return True
    return False


def detect_pii(text: str):
    hits = []
    for m in PHONE_RE.finditer(text):
        hits.append(f"疑似手机号 {m.group(0).strip()}")
    for m in EMAIL_RE.finditer(text):
        mail = m.group(0)
        if not mail.endswith("@example.com"):
            hits.append(f"疑似邮箱 {mail}")
    for m in IDCARD_RE.finditer(text):
        hits.append(f"疑似身份证号 {m.group(0)[:6]}********")
    return hits


def cmd_status() -> int:
    uninit = is_example_profile()
    pref_txt = F_PREF.read_text(encoding="utf-8") if F_PREF.exists() else ""
    res_txt = F_RESUME.read_text(encoding="utf-8") if F_RESUME.exists() else ""
    dirs = parse_directions(pref_txt)
    hf = parse_hard_filters(pref_txt)

    name_m = re.search(r"姓名[：:]\s*([^｜|\n]+)", res_txt)
    cand_name = strip_md(name_m.group(1)) if name_m else "未填写"

    reports = sorted(
        p.stem for p in (ROOT / "日报").glob("*.md")
        if re.match(r"^\d{4}-\d{2}-\d{2}$", p.stem)
    ) if (ROOT / "日报").exists() else []

    main_csv = HERE / "10_岗位库.csv"
    n_lib = max(0, len(main_csv.read_text(encoding="utf-8-sig").splitlines()) - 1) if main_csv.exists() else 0

    print(f"== 求职罗盘 · 工作区扫描（v{get_version()}）==")
    print(f"  ROOT 路径：{ROOT.as_posix()}")
    if uninit:
        print("  画像状态：UNINITIALIZED（当前为内置虚构示例「林晓」，尚未建立用户个人画像）")
        print("  下一步动作：请按 AGENTS.md / docs/首次启动引导.md 进行 3 轮渐进式访谈收集用户画像，切勿直接按示例配置跑日报。")
    else:
        dir_str = " / ".join(f"{d}({w})" if w else d for d, w in dirs[:5]) or "未解析到方向"
        city = hf.get("地点", "未配置")
        grade = hf.get("年级/届别", "未配置")
        print(f"  画像状态：READY（候选人：{cand_name} ｜ 地点：{city} ｜ 届别：{grade}）")
        print(f"  配置方向：{dir_str}")
        print(f"  历史日报：{len(reports)} 份" + (f"（最新：{reports[-1]}）" if reports else "（尚无日报，可立即生成首份今日日报）"))
        print(f"  岗位库在库：{n_lib} 条 ｜ 本地定制提示词：{'已生成' if F_LOCAL_PROMPT.exists() else '未生成（可跑 --render-prompt）'}")
    return 0


def cmd_clean_examples(force: bool = False) -> int:
    # 安全护栏：已建档（READY）或存在真实用户数据时默认拒绝执行，防止误清空历史岗位库
    main_csv = HERE / "10_岗位库.csv"
    has_real_profile = not is_example_profile()
    user_reports = [
        p.name for p in (ROOT / "日报").glob("*.md")
        if re.match(r"^\d{4}-\d{2}-\d{2}\.md$", p.name) and p.stem != EXAMPLE_DATE
    ] if (ROOT / "日报").exists() else []

    if (has_real_profile or user_reports) and not force:
        print("✗ 安全拦截：当前工作区已完成个人画像初始化或存在用户日报，拒绝执行 --clean-examples 以免误删真实历史数据。")
        print("  若确认要强制重置示例与运行产物，请显式追加参数：--clean-examples --force")
        return 1

    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    moved = []
    pairs = [
        (ROOT / "日报" / f"{EXAMPLE_DATE}.md", ARCHIVE_DIR / f"{EXAMPLE_DATE}.md"),
        (ROOT / "日报" / f"{EXAMPLE_DATE}.html", ARCHIVE_DIR / f"{EXAMPLE_DATE}.html"),
        (HERE / "templates" / "bodies" / f"{EXAMPLE_DATE}.html", ARCHIVE_DIR / f"{EXAMPLE_DATE}.body.html"),
    ]
    for src, dst in pairs:
        if src.exists():
            shutil.move(str(src), str(dst))
            moved.append(str(src.relative_to(ROOT)))

    removed = []
    for p in [main_csv, HERE / "10_岗位库_流水.csv",
              HERE / "10_岗位库看板.md", HERE / "10_岗位库看板.html"]:
        if p.exists():
            p.unlink()
            removed.append(str(p.relative_to(ROOT)))
    if (HERE / "joblib_inbox").exists():
        for f in (HERE / "joblib_inbox").glob("*.json"):
            f.unlink()
            removed.append(str(f.relative_to(ROOT)))

    F_LEDGER.write_text(
        "# 03 岗位台账（已推岗位登记 · 去重 + 投递追踪）\n\n"
        "> 规则：每天日报写完后追加当日推荐岗位（状态＝待投）；**近 7 天已登记岗位不重复推荐**（临近截止 ≤3 天可作\"截止提醒\"重提并标\"已推过\"）。\n"
        "> 状态取值：待投 / 已投 / 已反馈 / 已面试 / 已拒 / 已下线 / 已放弃\n"
        "> 由每日自动运行读写；同一天重跑会先删当日旧行再追加（幂等）。你只需在投递后回一句 `投了 某某`。\n\n"
        "## 一、已推岗位\n\n"
        "| 推荐日期 | 公司 | 岗位 | 地点 | 匹配度 | 优先级 | 截止 | 链接 | 状态 | 备注 |\n"
        "|---|---|---|---|---|---|---|---|---|---|\n\n"
        "## 二、已剔除（核实后）\n\n"
        "| 日期 | 公司 | 岗位 | 剔除原因 | 来源 |\n"
        "|---|---|---|---|---|\n\n"
        "## 三、观察池（P2 / 待核实 / 差一点没进推荐）\n\n"
        "| 公司 | 岗位 | 匹配度 | 窗口 | 未进推荐原因 | 更新日期 |\n"
        "|---|---|---|---|---|---|\n",
        encoding="utf-8",
    )
    F_FEEDBACK.write_text(
        "# 04 反馈日志（持续调整的唯一依据）\n\n"
        "> 每次反馈记一行；\"处理结果\"一列写清**改了哪个文件的哪一项**，未生效的写\"待确认\"。\n"
        "> 智能体每天读本文件最后 5 行，确认是否有需要生效的配置变更（已生效的会在 `01_偏好配置.md` 里体现）。\n\n"
        "## 反馈记录\n\n"
        "| 日期 | 类型 | 反馈原文（摘要） | 涉及岗位/方向 | 处理结果 |\n"
        "|---|---|---|---|---|\n",
        encoding="utf-8",
    )
    F_POOL.write_text(
        "# 05 岗位投喂池（你粘贴的岗位 · 次日优先评估）\n\n"
        "> 用法一：在对话里直接粘贴岗位链接或截图文字。\n"
        "> 用法二：往下面表格加一行，状态填 `待评估`，下次运行自动最高优先评估并标「你投喂」。\n\n"
        "| 投喂日期 | 公司 | 岗位 | 地点 | 链接 / 截图要点 | 状态 | 处理结果 |\n"
        "|---|---|---|---|---|---|---|\n\n"
        "## 待评估队列\n\n"
        "（当前为空）\n",
        encoding="utf-8",
    )
    F_LEARN.write_text(
        "# 06 学习进度（每日学习计划锚点 · 防重复出题）\n\n"
        "> 规则：每天 1–3 个任务，**优先推进\"进行中\"**（前一天没做完的顺延），近 3 天不重复同类任务；工作日总耗时 ≤150 分钟、周末 ≤210 分钟。\n"
        "> 每个任务必须有**可验收产出物**，并写清\"对应哪个岗位的哪条 JD 要求\"。\n"
        "> 状态：待完成 / 进行中 / 已完成 / 已放弃。用户回复\"T1 做完了 / 没做\"后由智能体更新。\n\n"
        "## 学习主线（由智能体按你的简历短板定制）\n\n"
        "| 主线 | 解决哪条短板（见 `02_简历档案.md` §4） | 对应岗位 | 建议任务示例 |\n"
        "|---|---|---|---|\n\n"
        "## 任务记录\n\n"
        "| 日期 | 编号 | 任务 | 主线 | 预计耗时 | 状态 | 备注 / 产出物 |\n"
        "|---|---|---|---|---|---|---|\n",
        encoding="utf-8",
    )

    print("== 已清理示例数据 ==")
    print("  已归档示例日报至 examples/sample_2026-12-18/：" + ("、".join(moved) if moved else "（此前已归档）"))
    if removed:
        print("  已清空旧运行产物：" + "、".join(removed))
    print("  已重置干净台账：03_岗位台账.md ｜ 04_反馈日志.md ｜ 05_岗位投喂池.md ｜ 06_学习进度.md")
    print("✅ 工作区已就绪，可写入用户专属配置。")
    return 0


def cmd_check_profile() -> int:
    errs, warns = [], []
    required_files = [F_PREF, F_RESUME, F_LEDGER, F_FEEDBACK, F_POOL, F_LEARN, F_TPL]
    for f in required_files:
        if not f.exists():
            errs.append(f"缺少核心配置文件：{f.relative_to(ROOT)}")

    if errs:
        for e in errs:
            print("  ✗ " + e)
        return 1

    t1 = F_PREF.read_text(encoding="utf-8")
    t2 = F_RESUME.read_text(encoding="utf-8")
    t3 = F_LEDGER.read_text(encoding="utf-8")
    t4 = F_FEEDBACK.read_text(encoding="utf-8")
    t5 = F_POOL.read_text(encoding="utf-8")
    t6 = F_LEARN.read_text(encoding="utf-8")
    t7 = F_TPL.read_text(encoding="utf-8")

    if "PROFILE_STATUS: EXAMPLE" in t1:
        errs.append("01_偏好配置.md 仍带有 PROFILE_STATUS: EXAMPLE 示例标记（请更新为 <!-- PROFILE_STATUS: READY --> 并写入用户配置）")
    if "PROFILE_STATUS: EXAMPLE" in t2 or "林晓（示例）" in t2 or "院校：示例大学" in t2:
        errs.append("02_简历档案.md 仍为示例候选人「林晓 / 示例大学」，尚未替换为用户真实脱敏画像")

    dirs = parse_directions(t1)
    if not dirs:
        errs.append("01_偏好配置.md §2 未解析到任何有效的岗位方向行（需保留 Markdown 表格并填写至少 1 个方向与权重）")
    else:
        pos_weights = [float(w) for _, w in dirs if w and float(w) > 0]
        if not pos_weights:
            errs.append("01_偏好配置.md §2 至少需要 1 个权重 > 0 的岗位方向")

    hf = parse_hard_filters(t1)
    for key in ("地点", "年级/届别"):
        if key not in hf or not hf[key]:
            warns.append(f"01_偏好配置.md §1 未找到「{key}」行，建议保留以便提示词自动对齐")

    # 隐私红线扫描：01–06 严禁落盘手机号（含 -/空格/+86）、邮箱、身份证号
    for f, txt in ((F_PREF, t1), (F_RESUME, t2), (F_LEDGER, t3), (F_FEEDBACK, t4), (F_POOL, t5), (F_LEARN, t6)):
        hits = detect_pii(txt)
        for h in hits:
            errs.append(f"{f.name} 触发隐私最小化红线（检测到{h}）—— 请移除联系方式后再保存")

    if "检索关键词" not in t2:
        warns.append("02_简历档案.md 未见「检索关键词」小节，建议保留 §5 供每日检索直接复用")

    for must in ("筛选快照", "方向权重", "## 一、岗位推荐列表", "## 三、当日学习计划"):
        if must not in t7:
            errs.append(f"07_日报模板.md 缺少固定结构标识：{must}")

    print("== 个人画像配置校验 ==")
    if dirs:
        print("  已识别赛道方向：" + " ｜ ".join(f"{d}（权重 {w or '?'}）" for d, w in dirs))
    for w in warns:
        print("  ⚠️ " + w)
    for e in errs:
        print("  ✗ " + e)
    if errs:
        print(f"画像校验未通过：{len(errs)} 项问题。")
        return 1
    print("画像校验通过 ✓（隐私脱敏合格 · 方向权重有效 · 模板结构完整）")
    return 0


def cmd_render_prompt() -> int:
    if not F_PROMPT_DOC.exists():
        print(f"ERROR: 找不到 {F_PROMPT_DOC}")
        return 1
    raw = F_PROMPT_DOC.read_text(encoding="utf-8")
    m = re.search(r"```text\n(.*?)```", raw, re.S)
    if not m:
        print("ERROR: docs/自动化提示词.md 中未找到 ```text 提示词代码块")
        return 1
    # 统一使用 POSIX 斜杠（macOS / Linux / Windows Python 与主流 Shell 均兼容，避免混用 \ 与 /）
    root_posix = ROOT.as_posix()
    prompt_body = m.group(1).strip().replace("/path/to/job-compass", root_posix)

    pref_txt = F_PREF.read_text(encoding="utf-8") if F_PREF.exists() else ""
    dirs = parse_directions(pref_txt)
    hf = parse_hard_filters(pref_txt)
    top3 = "、".join(d for d, _ in sorted(dirs, key=lambda x: -(float(x[1]) if x[1] else 0))[:3]) or "按 01_偏好配置.md §2"
    city = hf.get("地点", "按 01_偏好配置.md §1")
    grade = hf.get("年级/届别", "按 01_偏好配置.md §1")
    cadence = f"{hf.get('每周到岗', '')} · {hf.get('实习时长', '')}".strip(" ·") or "按 01_偏好配置.md §1"

    out = (
        "# 每日运行提示词（本机专属生成版 · 请勿提交至公开仓库）\n\n"
        f"> 版本：v{get_version()} ｜ 已自动填入本机工作区路径 `ROOT = {root_posix}` 与当前画像摘要。\n"
        "> 用法：将下方代码块全文粘贴到你的 AI 客户端「每日定时任务」（建议每天 08:05），或直接对智能体说：`按 求职罗盘/每日运行提示词.local.md 跑一次今日日报`。\n\n"
        f"- **当前重点方向（Top 3）**：{top3}\n"
        f"- **当前硬筛快照**：{city} ｜ {grade} ｜ {cadence} ｜ 仅实习\n\n"
        "```text\n"
        f"{prompt_body}\n"
        "```\n"
    )
    F_LOCAL_PROMPT.write_text(out, encoding="utf-8")
    print(f"✅ 已生成本机专属定时提示词：{F_LOCAL_PROMPT}")
    return 0


def _collect_user_data_files():
    files = []
    seen = set()
    for rel in USER_DATA_FIXED:
        p = ROOT / rel
        if p.is_file() and rel not in seen:
            seen.add(rel)
            files.append((rel, p))
    for pat in USER_DATA_GLOBS:
        for p in sorted(ROOT.glob(pat)):
            if p.is_file():
                rel = p.relative_to(ROOT).as_posix()
                if rel not in seen:
                    seen.add(rel)
                    files.append((rel, p))
    return files


def cmd_backup(out_arg: str = None) -> int:
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = Path(out_arg) if out_arg else (ROOT / "backups" / f"job-compass-backup-{ts}.zip")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    files = _collect_user_data_files()
    manifest = {
        "version": get_version(),
        "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "file_count": len(files),
        "files": [rel for rel, _ in files],
    }
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        mi = zipfile.ZipInfo("backup_manifest.json", date_time=datetime.datetime.now().timetuple()[:6])
        mi.flag_bits |= 0x800
        zf.writestr(mi, json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
        for rel, p in files:
            zi = zipfile.ZipInfo(rel, date_time=datetime.datetime.now().timetuple()[:6])
            zi.flag_bits |= 0x800
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, p.read_bytes())
    print(f"✅ 已备份个人数据：{out_path}（{len(files)} 个文件，{out_path.stat().st_size / 1024:.1f} KB）")
    return 0


def cmd_restore(zip_arg: str) -> int:
    zp = Path(zip_arg)
    if not zp.exists():
        print(f"✗ 找不到备份文件：{zp}")
        return 1
    restored = 0
    root_resolved = ROOT.resolve()
    with zipfile.ZipFile(zp, "r") as zf:
        names = zf.namelist()
        # 先做全量路径穿越安全校验，通过后再落盘
        for name in names:
            if name == "backup_manifest.json" or name.endswith("/"):
                continue
            if name.startswith("/") or ".." in Path(name).parts:
                print(f"✗ 安全拦截：备份包内含非法路径 {name!r}，已中止恢复。")
                return 1
            dest = (ROOT / name).resolve()
            if root_resolved not in dest.parents:
                print(f"✗ 安全拦截：目标路径越出工作区 {name!r}，已中止恢复。")
                return 1
        for name in names:
            if name == "backup_manifest.json" or name.endswith("/"):
                continue
            dest = ROOT / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(name))
            restored += 1
    print(f"✅ 已从 {zp.name} 恢复 {restored} 个个人数据文件。建议运行 --status 与 --render-prompt 刷新本机路径。")
    return 0


def cmd_doctor() -> int:
    errs, warns = [], []
    print(f"== 求职罗盘 · 环境与工作区体检（v{get_version()}）==")

    # 1) Python 版本
    py_ok = sys.version_info >= (3, 9)
    print(("  ✓ " if py_ok else "  ✗ ") + f"Python 版本：{sys.version.split()[0]}（要求 3.9+）")
    if not py_ok:
        errs.append("Python 版本低于 3.9")

    # 2) 工作区读写权限
    try:
        probe = HERE / ".doctor_write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        print(f"  ✓ 工作区读写权限正常：{ROOT.as_posix()}")
    except Exception as e:
        print(f"  ✗ 工作区不可写：{e}")
        errs.append(f"工作区不可写：{e}")

    # 3) 核心脚本与模板文件完整
    core_assets = [
        HERE / "workspace.py",
        HERE / "build_report.py",
        HERE / "joblib.py",
        HERE / "templates" / "shell.html",
        HERE / "templates" / "report.css",
        HERE / "templates" / "report.js",
        ROOT / "AGENTS.md",
        ROOT / "VERSION",
    ]
    missing = [str(p.relative_to(ROOT)) for p in core_assets if not p.exists()]
    if missing:
        print("  ✗ 缺少核心文件：" + "、".join(missing))
        errs.append("缺少核心文件：" + "、".join(missing))
    else:
        print(f"  ✓ 核心脚本与模板齐全（{len(core_assets)} 项）")

    # 4) 岗位库 --check
    rj = subprocess.run([sys.executable, str(HERE / "joblib.py"), "--check"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if rj.returncode == 0:
        print("  ✓ joblib.py --check 校验通过")
    else:
        print("  ✗ joblib.py --check 校验失败")
        errs.append("joblib.py --check 失败")

    # 5) 画像状态
    if is_example_profile():
        print("  ⚠️ 画像状态：UNINITIALIZED（尚未完成 3 轮个人建档，当前为内置示例）")
        warns.append("画像尚未初始化")
    else:
        rcp = subprocess.run([sys.executable, str(HERE / "workspace.py"), "--check-profile"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        if rcp.returncode == 0:
            print("  ✓ 个人画像校验通过（隐私脱敏合格）")
        else:
            print("  ✗ 个人画像校验未通过（请运行 --check-profile 查看详情）")
            errs.append("个人画像校验未通过")

    # 6) 本机定制提示词与路径一致性
    if F_LOCAL_PROMPT.exists():
        pt = F_LOCAL_PROMPT.read_text(encoding="utf-8", errors="ignore")
        if ROOT.as_posix() in pt:
            print("  ✓ 本机定制提示词（每日运行提示词.local.md）路径与当前目录一致")
        else:
            print("  ⚠️ 本机定制提示词路径与当前目录不一致（可能移动过文件夹，建议重跑 --render-prompt）")
            warns.append("本机提示词路径过期")
    else:
        print("  ⚠️ 尚未生成本机定制提示词（建档后可跑 --render-prompt 自动生成）")
        warns.append("未生成本机定制提示词")

    if errs:
        print(f"体检未通过：{len(errs)} 项错误，{len(warns)} 项提醒。")
        return 1
    print(f"体检通过 ✓（0 项错误，{len(warns)} 项提醒）")
    return 0


def cmd_audit() -> int:
    """全仓隐私与绝对路径门禁扫描（开源发布或提 PR 前执行）"""
    errs, warns = [], []
    skip_dirs = {".git", "__pycache__", ".pytest_cache", "backups"}
    runtime_rel = {
        "求职罗盘/10_岗位库.csv",
        "求职罗盘/10_岗位库_流水.csv",
        "求职罗盘/10_岗位库看板.md",
        "求职罗盘/10_岗位库看板.html",
        "求职罗盘/每日运行提示词.local.md",
    }
    sample_public_files = {
        f"日报/{EXAMPLE_DATE}.md",
        f"日报/{EXAMPLE_DATE}.html",
        f"求职罗盘/templates/bodies/{EXAMPLE_DATE}.html",
    }

    scanned = 0
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file():
            continue
        if any(part in skip_dirs for part in p.parts):
            continue
        rel = p.relative_to(ROOT).as_posix()
        if rel.startswith(f"examples/sample_{EXAMPLE_DATE}/"):
            continue
        if rel in runtime_rel or (rel.startswith("求职罗盘/joblib_inbox/") and p.suffix == ".json"):
            warns.append(f"存在本机运行产物（已被 .gitignore 忽略，注意勿 git add -f）：{rel}")
            continue
        if p.suffix.lower() not in (".md", ".py", ".json", ".html", ".css", ".js", ".yml", ".yaml", ".txt", ".csv"):
            continue

        scanned += 1
        txt = p.read_text(encoding="utf-8", errors="ignore")
        # 1) 本机用户绝对路径扫描
        for m in ABS_USER_PATH_RE.finditer(txt):
            errs.append(f"{rel} 含本机绝对路径：{m.group(0)}")
        # 2) PII 扫描（样例公开日报允许公开招聘 HR 邮箱，但依然禁止个人手机/身份证）
        for h in detect_pii(txt):
            if rel in sample_public_files and "疑似邮箱 hr@" in h:
                continue
            # 跳过 smoke_test.py 中的虚拟测试手机号字面量
            if rel == "tests/smoke_test.py" and ("0013-8000" in h or "0013 9000" in h):
                continue
            errs.append(f"{rel} 检测到敏感信息：{h}")

    print(f"== 求职罗盘 · 开源隐私审计（共扫描 {scanned} 个文件）==")
    for w in warns:
        print("  ⚠️ " + w)
    for e in errs:
        print("  ✗ " + e)
    if errs:
        print(f"隐私审计未通过：{len(errs)} 项风险，请脱敏后再公开提交。")
        return 1
    print("隐私审计通过 ✓（未检出个人手机号 / 邮箱 / 身份证号 / 本机用户路径）")
    return 0


def cmd_list_presets() -> int:
    if not PRESETS_DIR.exists():
        print("（未找到 presets 目录：examples/profiles/）")
        return 1
    files = sorted(PRESETS_DIR.glob("*.json"))
    print("== 求职罗盘 · 内置专业赛道预设库 ==")
    for f in files:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        tags = " / ".join(x["tag"] for x in d.get("directions", []))
        print(f"  - {d.get('id', f.stem):20s} ｜ {d.get('name', '')}（{tags}）")
        print(f"    {d.get('summary', '')}")
    print("\n用法：python3 求职罗盘/workspace.py --init-from <预设ID>（例：--init-from cs_ai）")
    return 0


def cmd_init_from(preset_id: str, force: bool = False) -> int:
    pf = PRESETS_DIR / f"{preset_id}.json"
    if not pf.exists():
        print(f"✗ 找不到赛道预设：{preset_id}（可用 --list-presets 查看全部预设）")
        return 1
    if not is_example_profile() and not force:
        print("✗ 安全拦截：当前工作区已完成个人画像初始化，拒绝覆盖 01/06 配置。若确认要套用新预设请加 --force。")
        return 1
    d = json.loads(pf.read_text(encoding="utf-8"))
    dirs = d.get("directions") or []
    max_w = max((float(x["weight"]) for x in dirs), default=30.0) or 30.0
    dir_rows = "\n".join(f"| {x['tag']} | **{x['weight']}** | {x['scope']} |" for x in dirs)
    map_str = " ｜ ".join(f"{x['tag']} {x['weight']}→{round(40 * float(x['weight']) / max_w)}" for x in dirs)

    pref_md = (
        f"# 01 偏好配置（求职罗盘 · 唯一配置入口｜预设：{d.get('name', preset_id)}）\n"
        "<!-- PROFILE_STATUS: EXAMPLE -->\n\n"
        f"> 已套用赛道预设 `{preset_id}`（{d.get('summary', '')}）。请补全下方 §1 硬筛条件与 `02_简历档案.md` 后将顶部标记改为 `READY`。\n\n"
        "## 1. 硬筛条件（不满足 → 不进推荐列表）\n\n"
        "| 项 | 当前设置 | 说明 |\n|---|---|---|\n"
        "| 岗位类型 | **仅实习**（日常实习 / 寒假实习 / 暑期实习均可） | 秋招、校招正式岗、全职岗一律不推 |\n"
        "| 地点 | **待填写（如：上海 / 深圳 / 北京 / 远程）** | 请在建档第 1 轮替换为你的目标城市 |\n"
        "| 每周到岗 | **≥ 4 天** | 写明不满足的剔除；未写明的保留并标\"需核实\" |\n"
        "| 实习时长 | **≥ 3 个月** | 写明不满足的剔除；未写明的保留并标\"需核实\" |\n"
        "| 到岗时间 | **尽快 / 待填写** | 写明时间冲突的降权或剔除 |\n"
        "| 年级/届别 | **在校本科/硕士（待填写届别）** | 硬性学历不符的剔除；\"研究生优先可放宽\"保留并标注 |\n"
        "| 排除项 | 付费内推、押金/培训贷、纯销售/电销、全职社招 | 命中任一条直接剔除 |\n\n"
        "## 2. 岗位方向权重（第一列「方向标签」同步作为岗位库与看板的分类标签）\n\n"
        "| 方向标签（入库用） | 权重 | 覆盖岗位 |\n|---|---|---|\n"
        f"{dir_rows}\n\n"
        "## 3. 匹配度打分模型（0–100）\n\n"
        "`匹配度 = 方向分 + 硬条件分 + 经历分 + 技能分 + 届别分`\n\n"
        "| 维度 | 满分 | 评分口径 |\n|---|---|---|\n"
        f"| 方向分 | 40 | `40 × 该方向权重 ÷ 最高权重`（四舍五入）。当前映射：{map_str} |\n"
        "| 硬条件分 | 20 | 起评 20。核心区不扣；非核心区 −2；多城名额未写明 −2；天数/时长不满足每项 −5；未写明标\"需核实\" |\n"
        f"| 经历分 | 15 | {d.get('experience_anchors', '')} |\n"
        f"| 技能分 | 15 | {d.get('skill_anchors', '')} |\n"
        "| 届别分 | 10 | 明确匹配所在届别/学历 → 10；未标注 → 6；更高学历优先可放宽 → 4；硬性不符 → 0（剔除） |\n\n"
        "## 4. 投递优先级规则\n\n"
        "| 优先级 | 规则 | 含义 |\n|---|---|---|\n"
        "| **P0** | 匹配度 ≥ 88；或 匹配度 ≥ 72 且 截止 ≤ 3 天（含\"招满即止\"） | 今天必投 |\n"
        "| **P1** | 匹配度 72–87（窗口 > 3 天） | 本周内投 |\n"
        "| **P2** | 匹配度 55–71 | 备选 / 观察池 |\n"
        "| **P3** | 匹配度 < 55 或信息存疑 | 不推，仅登记 |\n\n"
        "## 5. 输出设置\n\n"
        "| 项 | 设置 |\n|---|---|\n"
        "| 推送时间 | 每天 08:05（北京时间） |\n"
        "| 每日推荐条数 | 5–8 条（投喂池优先） |\n"
        "| 去重 | 近 7 天已推岗位不重复推荐 |\n"
        "| 学习计划 | 每天 1–3 个任务；工作日 ≤150 分钟、周末 ≤210 分钟 |\n\n"
        "## 6. 红线（智能体必须遵守）\n\n"
        "1. 不编造公司、岗位、截止日期、链接、薪资。\n"
        "2. 只收录公开渠道可见信息，不绕过登录墙/付费墙。\n"
        "3. 简历档案不放手机号/邮箱/身份证号。\n"
        "4. 不代替用户投递或给招聘方发消息。\n"
    )
    F_PREF.write_text(pref_md, encoding="utf-8")

    track_rows = "\n".join(
        f"| {t['track']} | {t['gap']} | {t['target']} | {t['example']} |"
        for t in (d.get("learning_tracks") or [])
    )
    learn_md = (
        f"# 06 学习进度（每日学习计划锚点｜预设：{d.get('name', preset_id)}）\n\n"
        "> 规则：每天 1–3 个任务，**优先推进\"进行中\"**，近 3 天不重复同类任务；工作日 ≤150 分钟、周末 ≤210 分钟。\n\n"
        "## 学习主线（按所选专业赛道预置）\n\n"
        "| 主线 | 解决哪条短板 | 对应岗位 | 建议任务示例 |\n|---|---|---|---|\n"
        f"{track_rows}\n\n"
        "## 任务记录\n\n"
        "| 日期 | 编号 | 任务 | 主线 | 预计耗时 | 状态 | 备注 / 产出物 |\n|---|---|---|---|---|---|---|\n"
    )
    F_LEARN.write_text(learn_md, encoding="utf-8")

    kws = "、".join(f"`{k}`" for k in (d.get("sample_keywords") or []))
    print(f"✅ 已套用赛道预设：{preset_id}（{d.get('name', '')}）")
    print("  已更新：求职罗盘/01_偏好配置.md ｜ 求职罗盘/06_学习进度.md")
    print(f"  参考检索关键词：{kws}")
    print("  ⚠️ 下一步（尚未完成建档）：请继续填写 01_偏好配置.md §1 硬筛条件与 02_简历档案.md 脱敏简历，将两份文件顶部的 PROFILE_STATUS 改为 READY，再运行 --check-profile 与 --render-prompt。")
    return 0


def main():
    ap = argparse.ArgumentParser(description="求职罗盘 · 工作区状态与画像初始化工具")
    ap.add_argument("--status", action="store_true", help="扫描工作区并输出画像初始化状态")
    ap.add_argument("--clean-examples", action="store_true", help="归档示例日报并重置空白台账（已建档时需加 --force）")
    ap.add_argument("--force", action="store_true", help="与 --clean-examples 配合使用，强制重置已建档工作区")
    ap.add_argument("--check-profile", action="store_true", help="校验画像完整性与隐私脱敏红线")
    ap.add_argument("--render-prompt", action="store_true", help="生成填好本机 ROOT 路径的每日运行提示词")
    ap.add_argument("--backup", action="store_true", help="备份个人配置、台账、日报与岗位库到 ZIP")
    ap.add_argument("--out", default=None, help="与 --backup 配合使用，指定备份 ZIP 输出路径")
    ap.add_argument("--restore", default=None, metavar="ZIP", help="从备份 ZIP 恢复个人数据")
    ap.add_argument("--doctor", action="store_true", help="一键环境与工作区全检")
    ap.add_argument("--audit", action="store_true", help="开源发布前全仓隐私与绝对路径扫描")
    ap.add_argument("--list-presets", action="store_true", help="列出内置全专业赛道预设")
    ap.add_argument("--init-from", default=None, metavar="PRESET", help="套用内置专业赛道预设（如 cs_ai / product_ops / finance_consulting / law_media）")
    args = ap.parse_args()

    if args.status:
        sys.exit(cmd_status())
    if args.clean_examples:
        sys.exit(cmd_clean_examples(force=args.force))
    if args.check_profile:
        sys.exit(cmd_check_profile())
    if args.render_prompt:
        sys.exit(cmd_render_prompt())
    if args.backup:
        sys.exit(cmd_backup(out_arg=args.out))
    if args.restore:
        sys.exit(cmd_restore(args.restore))
    if args.doctor:
        sys.exit(cmd_doctor())
    if args.audit:
        sys.exit(cmd_audit())
    if args.list_presets:
        sys.exit(cmd_list_presets())
    if args.init_from:
        sys.exit(cmd_init_from(args.init_from, force=args.force))
    ap.print_help()


if __name__ == "__main__":
    main()
