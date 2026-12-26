#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
求职罗盘 · 工作区状态扫描、画像校验与初始化工具（零第三方依赖）

供 AI 智能体在「收到项目压缩包 / 首次打开工作区 / 完成 3 轮画像访谈后 / 版本升级与开源前」调用：
  python3 求职罗盘/workspace.py --status          # 扫描工作区文件、判断是否已完成个人画像初始化
  python3 求职罗盘/workspace.py --clean-examples  # 归档并清理内置示例日报与残留测试数据（已建档或存在任何用户数据时默认拒绝，需加 --force）
  python3 求职罗盘/workspace.py --check-profile   # 校验个人画像完整性 + 隐私脱敏红线（含带分隔符/+86 手机号拦截；必填项仍为「待填写」= 失败）
  python3 求职罗盘/workspace.py --render-prompt   # 生成填好本机 ROOT 路径与画像摘要的《每日运行提示词.local.md》
  python3 求职罗盘/workspace.py --backup          # 备份全部个人配置、台账、日报与岗位库到 backups/*.zip（升级/换机前用）
  python3 求职罗盘/workspace.py --restore <zip>   # 仅恢复备份清单内的个人数据（覆盖前自动备份原件；含防路径穿越校验）
  python3 求职罗盘/workspace.py --doctor          # 一键环境与工作区全检（Python 版本、写权限、脚本/模板、画像、岗位库、提示词路径）
  python3 求职罗盘/workspace.py --audit           # 开源发布前全仓隐私与绝对路径辅助扫描（不是脱敏保证，仍需人工复核）
  python3 求职罗盘/workspace.py --set-track 校招  # 切换求职轨道（先预览完整差异 → 确认 → 自动备份 → 保留已填通用项与自定义 §4 → 重写 §1/§3；--dry-run 只看不改）
  python3 求职罗盘/workspace.py --init-templates  # 从公开模板 求职罗盘/templates/profile/ 初始化个人数据区（个人数据默认不进 git，升级/新克隆后需先跑一次）
  python3 求职罗盘/workspace.py --check-update    # 匿名检查 GitHub 是否有新正式版 Release（--daily 供每日日报调用：3s 超时静默降级 + 7 天防刷屏）

退出码：0 = 正常 / 校验通过；1 = 校验未通过或安全拦截（打印全部具体原因）。
"""
import argparse
import datetime
import difflib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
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
F_UPDATE_CACHE = HERE / ".update_cache.json"
DEFAULT_GITHUB_REPO = "QQQ20002000/job-compass"
F_PROMPT_DOC = ROOT / "docs" / "自动化提示词.md"
F_VERSION = ROOT / "VERSION"
PRESETS_DIR = ROOT / "examples" / "profiles"
# 随仓库公开的内置预设（固定 4 套）；用户自建的其它 examples/profiles/*.json 视为个人数据（.gitignore 忽略、不进发行包）
BUILTIN_PRESET_IDS = ("cs_ai", "finance_consulting", "law_media", "product_ops")
BUILTIN_PRESET_RELS = tuple(f"examples/profiles/{i}.json" for i in BUILTIN_PRESET_IDS)

# 公开模板 ↔ 个人数据区分离：
#   公开模板（进 git、进发行包）：求职罗盘/templates/profile/01–07（EXAMPLE 状态、无任何个人内容）
#   个人数据区（.gitignore 忽略、不进发行包）：求职罗盘/01–07（用户真实画像/台账/反馈/学习记录）
# 新克隆或从旧版升级后若个人数据区缺文件，跑 `--init-templates`（或由 --status 自动补）从模板初始化。
PROFILE_TPL_DIR = HERE / "templates" / "profile"
PROFILE_FILES = (
    "01_偏好配置.md",
    "02_简历档案.md",
    "03_岗位台账.md",
    "04_反馈日志.md",
    "05_岗位投喂池.md",
    "06_学习进度.md",
    "07_日报模板.md",
)
# 三条轨道 §1 必填项（`--check-profile` 用：缺行或仍写「待填写」= 校验失败）
# 元组内多个名字表示「任一存在且已填写即可」（如「年级/届别」与旧档的「届别」同义）。
TRACK_REQUIRED_KEYS = {
    "在校实习": (("地点",), ("每周到岗",), ("实习时长",), ("年级/届别", "届别")),
    "校招": (("地点",), ("毕业届别",), ("批次",), ("学历要求",)),
    "社招": (("地点",), ("工作年限", "年限"), ("到岗周期",), ("学历要求",)),
}
# 切轨时可沿用的轨道无关字段（其余轨道专属字段按新轨道模板重置为待填写）
CARRYOVER_KEYS = ("地点", "排除项", "学历要求")

EXAMPLE_DATE = "2026-12-18"
ARCHIVE_DIR = ROOT / "examples" / f"sample_{EXAMPLE_DATE}"
DEFAULT_DIRECTIONS = ("行研", "商业分析", "银行/咨询/ESG", "投行", "金融科技")

# 身份轨道：首次建档第 0 轮打标得出，写入 01_偏好配置.md §1「求职轨道」行。
# 旧档案没有该行时按「在校实习」兼容（v0.1.0 之前的全部用户都是实习场景）。
TRACKS = ("在校实习", "校招", "社招")
DEFAULT_TRACK = "在校实习"
# 每条轨道在第 1 轮要问清的「身份类」硬筛行（`--check-profile` 用来提示缺项）
TRACK_IDENTITY_KEYS = {
    "在校实习": ("年级/届别", "届别"),
    "校招": ("毕业届别", "年级/届别"),
    "社招": ("工作年限", "年限"),
}

# 支持纯 11 位、带连字符/空格/点号分隔以及 +86 / 86 前缀（点号分隔如 138.0013.8000 也拦截）
PHONE_RE = re.compile(r"(?<!\d)(?:\+?86[\s\-.]?)?1[3-9]\d[\s\-.]?\d{4}[\s\-.]?\d{4}(?!\d)")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
IDCARD_RE = re.compile(r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)")
# 微信 / WeChat / 威信 号：关键字后紧跟的字母数字下划线串（5–20 位），或微信号：wxid_xxx
WECHAT_RE = re.compile(r"(?:微信号?|weixin|wechat|威信)\s*[:：]?\s*([A-Za-z][A-Za-z0-9_-]{4,19}|[1-9]\d{8,10})", re.I)
# 中文邮寄住址：省/市/区/县 + 路/街/道/巷/号/小区/栋/单元/室 等（含区级片段也算）
ADDRESS_RE = re.compile(r"(?:[省市自治区]{0,2}[\u4e00-\u9fa5]{2,8}(?:区|县|镇|街道|路|街|大道|巷))[\u4e00-\u9fa5A-Za-z0-9\-\s]{0,30}?(?:小区|花园|公寓|栋|幢|单元|号楼|号院|室|层|座|弄)")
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


def ensure_profile_files():
    """若个人数据区缺 01–07（例如新克隆的公开仓库：01–07 已被 .gitignore 排除），从公开模板补一份 EXAMPLE 初始文件。

    返回本次补建的相对路径列表（只补缺失的，绝不覆盖已有个人数据）。模板缺失时静默跳过（--check-profile 会报缺文件）。
    """
    created = []
    for name in PROFILE_FILES:
        dst = HERE / name
        src = PROFILE_TPL_DIR / name
        if not dst.exists() and src.exists():
            dst.write_bytes(src.read_bytes())
            created.append(f"求职罗盘/{name}")
    return created


def _section_table_rows(text: str, num_pat: str, kw_pat: str):
    """解析某节表格为 {项: (原始整行, 当前设置, 说明)}（保留行原文便于回写）。"""
    rows = {}
    for line in _extract_section_lines(text, num_pat, kw_pat):
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [strip_md(c) for c in s.strip("|").split("|")]
        if len(cells) < 3:
            continue
        k = cells[0]
        if not k or set(k) <= {"-", ":", " "} or k == "项":
            continue
        rows[k] = (line, cells[1], cells[2])
    return rows


def _is_placeholder(val: str) -> bool:
    """判断硬筛表某格是否仍为占位/未填写（含「待填写」「示例」「{{…}}」）。"""
    v = strip_md(val or "")
    return (not v) or ("待填写" in v) or ("示例" in v) or ("{{" in v)


def _normalized_lines(text: str):
    """把文本行去掉首尾空白后返回（忽略纯空行差异，用于和公开模板做保守比较）。"""
    return [ln.strip() for ln in text.replace("\r\n", "\n").splitlines() if ln.strip()]


# --clean-examples 重置 03–06 时写入的「空白台账」文本（与公开模板不同：模板里带示例行，这里不带）。
# 它们同样是「没有任何用户内容」的洁净态，user_data_report() 会把它们与公开模板一起视为基线。
CLEAN_FILE_TEXTS = {
    "03_岗位台账.md": (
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
        "|---|---|---|---|---|---|\n"
    ),
    "04_反馈日志.md": (
        "# 04 反馈日志（持续调整的唯一依据）\n\n"
        "> 每次反馈记一行；\"处理结果\"一列写清**改了哪个文件的哪一项**，未生效的写\"待确认\"。\n"
        "> 智能体每天读本文件最后 5 行，确认是否有需要生效的配置变更（已生效的会在 `01_偏好配置.md` 里体现）。\n\n"
        "## 反馈记录\n\n"
        "| 日期 | 类型 | 反馈原文（摘要） | 涉及岗位/方向 | 处理结果 |\n"
        "|---|---|---|---|---|\n"
    ),
    "05_岗位投喂池.md": (
        "# 05 岗位投喂池（你粘贴的岗位 · 次日优先评估）\n\n"
        "> 用法一：在对话里直接粘贴岗位链接或截图文字。\n"
        "> 用法二：往下面表格加一行，状态填 `待评估`，下次运行自动最高优先评估并标「你投喂」。\n\n"
        "| 投喂日期 | 公司 | 岗位 | 地点 | 链接 / 截图要点 | 状态 | 处理结果 |\n"
        "|---|---|---|---|---|---|---|\n\n"
        "## 待评估队列\n\n"
        "（当前为空）\n"
    ),
    "06_学习进度.md": (
        "# 06 学习进度（每日学习计划锚点 · 防重复出题）\n\n"
        "> 规则：每天 1–3 个任务，**优先推进\"进行中\"**（前一天没做完的顺延），近 3 天不重复同类任务；工作日总耗时 ≤150 分钟、周末 ≤210 分钟。\n"
        "> 每个任务必须有**可验收产出物**，并写清\"对应哪个岗位的哪条 JD 要求\"。\n"
        "> 状态：待完成 / 进行中 / 已完成 / 已放弃。用户回复\"T1 做完了 / 没做\"后由智能体更新。\n\n"
        "## 学习主线（由智能体按你的简历短板定制）\n\n"
        "| 主线 | 解决哪条短板（见 `02_简历档案.md` §4） | 对应岗位 | 建议任务示例 |\n"
        "|---|---|---|---|\n\n"
        "## 任务记录\n\n"
        "| 日期 | 编号 | 任务 | 主线 | 预计耗时 | 状态 | 备注 / 产出物 |\n"
        "|---|---|---|---|---|---|---|\n"
    ),
}


def _profile_file_is_pristine(name: str, cur_text: str) -> bool:
    """个人数据区某文件是否仍处于「无任何用户内容」的基线（公开模板，或 --clean-examples 写出的空白台账）。

    比较整份文件（去首尾空白后逐行比），**不做任何关键词跳过**：哪怕只是往 04 加了一行含「示例」字样的
    真实反馈，或往 06 正文写了一句学习计划，都算「与模板不同」。
    """
    tpl = PROFILE_TPL_DIR / name
    if not tpl.exists():
        return "PROFILE_STATUS: EXAMPLE" in cur_text
    if _normalized_lines(cur_text) == _normalized_lines(tpl.read_text(encoding="utf-8", errors="ignore")):
        return True
    if name in CLEAN_FILE_TEXTS and _normalized_lines(cur_text) == _normalized_lines(CLEAN_FILE_TEXTS[name]):
        return True
    return False


def user_data_report():
    """保守扫描「与公开模板不同的个人内容」，供 `--clean-examples` 安全护栏与 `--restore` 覆盖前备份使用。

    返回 (real_files, notes)：
      real_files —— 证据列表（相对路径 + 原因）。**判定采取保守原则：只要个人数据区的某个文件
                    与公开模板（求职罗盘/templates/profile/）或空白模板不一致，就算「可能有真实记录」**，
                    不再靠关键词（如「示例」字样）去猜表格行是不是真数据——那会漏掉
                    「请参考示例调整推荐」这类真实反馈，或写在学习计划正文里的个人内容。
      notes —— 需要提示但不阻止的补充说明。
    只读扫描，不修改任何文件。
    """
    real = []

    # 1) 01–07 逐个与公开模板 / 空白台账基线比较（最保守：差异即视为个人内容）
    for name in PROFILE_FILES:
        p = HERE / name
        if not p.exists():
            continue
        cur = p.read_text(encoding="utf-8", errors="ignore")
        if not _profile_file_is_pristine(name, cur):
            if name in ("01_偏好配置.md", "02_简历档案.md"):
                real.append(f"求职罗盘/{name}（已填写或改写过，与公开模板不同" + ("" if is_example_profile() else "；个人画像非示例状态") + "）")
            else:
                real.append(f"求职罗盘/{name}（与公开模板不同：已有你写的记录 / 正文或改写过）")

    # 2) 岗位库 CSV：有数据行（除表头外）
    for rel, label in (("求职罗盘/10_岗位库.csv", "岗位库"), ("求职罗盘/10_岗位库_流水.csv", "岗位库流水")):
        p = ROOT / rel
        if p.exists():
            lines = [x for x in p.read_text(encoding="utf-8-sig", errors="ignore").splitlines() if x.strip()]
            if len(lines) > 1:
                real.append(f"{rel}（{label}，{len(lines) - 1} 条）")
    for rel in ("求职罗盘/10_岗位库看板.md", "求职罗盘/10_岗位库看板.html"):
        if (ROOT / rel).exists():
            real.append(f"{rel}（岗位库看板）")

    # 3) joblib_inbox 下的 JSON
    inbox = list((HERE / "joblib_inbox").glob("*.json")) if (HERE / "joblib_inbox").exists() else []
    if inbox:
        real.append("求职罗盘/joblib_inbox/*.json（" + "、".join(p.name for p in inbox[:3]) + ("…" if len(inbox) > 3 else "") + "）")

    # 4) 非样例日报与 body
    if (ROOT / "日报").exists():
        extra_rep = sorted(p.name for p in (ROOT / "日报").glob("*.md")
                           if re.match(r"^\d{4}-\d{2}-\d{2}\.md$", p.name) and p.stem != EXAMPLE_DATE)
        if extra_rep:
            real.append("日报/ 下用户日报（" + "、".join(extra_rep[:3]) + ("…" if len(extra_rep) > 3 else "") + "）")
        extra_any = sorted(p.name for p in (ROOT / "日报").glob("*") if p.suffix in (".html", ".ics") and p.stem != EXAMPLE_DATE)
        if extra_any:
            real.append("日报/ 下导出文件（" + "、".join(extra_any[:3]) + ("…" if len(extra_any) > 3 else "") + "）")
    bodies = sorted(p.name for p in (HERE / "templates" / "bodies").glob("*.html") if p.stem != EXAMPLE_DATE) if (HERE / "templates" / "bodies").exists() else []
    if bodies:
        real.append("求职罗盘/templates/bodies/ 下用户日报片段（" + "、".join(bodies[:3]) + "）")
    if F_LOCAL_PROMPT.exists():
        real.append("求职罗盘/每日运行提示词.local.md（本机专属定时提示词）")

    # 5) 个人数据目录里的自定义预设（非内置的 examples/profiles/*.json 已被 .gitignore 忽略）
    if PRESETS_DIR.exists():
        custom = sorted(p.name for p in PRESETS_DIR.glob("*.json") if p.stem not in BUILTIN_PRESET_IDS)
        if custom:
            real.append("examples/profiles/ 下自定义预设（" + "、".join(custom[:3]) + ("…" if len(custom) > 3 else "") + "）")

    return real, []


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


def _strip_negated_text(s: str) -> str:
    """去掉括号补充说明与否定子句（如「（不含社招 / 校招）」「秋招岗不推」），避免被误判成目标轨道。"""
    s = re.sub(r"[（(][^）)]*[）)]", " ", s or "")
    parts = re.split(r"[，,。;；]", s)
    keep = [p for p in parts if p.strip() and not re.search(r"不|别|非|无|勿", p)]
    return " ".join(keep)


def _classify_track_text(s: str) -> str:
    if "社招" in s:
        return "社招"
    if any(k in s for k in ("校招", "秋招", "春招", "提前批", "应届")):
        return "校招"
    if "实习" in s:
        return "在校实习"
    return DEFAULT_TRACK


def parse_track(pref_text: str) -> str:
    """从 01_偏好配置.md §1 解析「求职轨道」：在校实习 / 校招 / 社招。

    优先读显式 `求职轨道` / `轨道` 行；旧档案（无该行）才回落到 `岗位类型` 行——
    回落时先剥掉括号与否定子句，且「仅实习」语义优先判「在校实习」，
    避免「仅实习（不含社招 / 校招）」被误判成社招。缺失或无法识别时回落「在校实习」，
    保证 v0.1.0 旧档案行为不变。
    """
    kv = parse_hard_filters(pref_text or "")
    raw = ""
    for k in ("求职轨道", "轨道"):
        if kv.get(k):
            raw = kv[k]
            break
    if raw:
        return _classify_track_text(raw)
    legacy = kv.get("岗位类型", "")
    if legacy:
        cleaned = _strip_negated_text(legacy)
        if "实习" in cleaned:
            return "在校实习"
        return _classify_track_text(cleaned)
    return DEFAULT_TRACK


def filter_table(track: str) -> str:
    """按轨道生成 01 偏好配置 §1 的硬筛表行（`--init-from` 与文档模板共用一套口径）。

    三条轨道只换 §1 的硬筛行，§2 方向权重 / §3 前四维 / §4–§6 完全一致。
    """
    t = track if track in TRACKS else DEFAULT_TRACK
    if t == "社招":
        rows = [
            "| 求职轨道 | **社招** | 只找全职社招（不走校招通道、不看实习） |",
            "| 地点 | **待填写（如：深圳 / 上海 / 北京 / 远程）** | 目标城市 base |",
            "| 工作年限 | **待填写（如：3–5 年 / 现任 XX 岗）** | 岗位要求年限超配 ≥2 年 → 剔除；差 1 年 → 进观察池不剔除 |",
            "| 到岗周期 | **待填写（如：1 个月内 / 需交接 1 个月）** | 写明时间冲突的降权或剔除 |",
            "| 学历要求 | **待填写（如：本科及以上）** | 硬性门槛高于学历 → 剔除；\"优先\"类 → 保留并标注 |",
            "| 排除项 | 劳务派遣、外包驻场、纯销售/电销、需缴押金或培训费、要求行业内持证而你没有 | 命中任一条直接剔除 |",
        ]
    elif t == "校招":
        rows = [
            "| 求职轨道 | **校招** | 只找校招正式岗（提前批 / 秋招 / 春招 / 管培生），不看实习、不看社招 |",
            "| 地点 | **待填写（如：深圳 / 上海 / 北京 / 远程）** | 目标城市 base |",
            "| 毕业届别 | **待填写（如：2028 届本科 / 2027 届硕士）** | 写明其他届别 → 剔除；\"优秀可放宽\" → 保留并标\"可争取\" |",
            "| 批次 | **待填写（提前批 / 秋招 / 春招）** | 与目标批次不符 → 剔除；未写明 → 保留并标\"需核实\" |",
            "| 学历要求 | **待填写（如：本科及以上）** | 硬性门槛高于学历 → 剔除；\"优先\"类 → 保留并标注 |",
            "| 排除项 | 劳务派遣、外包驻场、纯销售/电销、付费内推、押金/培训贷 | 命中任一条直接剔除 |",
        ]
    else:
        rows = [
            "| 求职轨道 | **在校实习** | 仅实习（日常实习 / 寒假实习 / 暑期实习均可），秋招/校招正式岗/全职一律不推 |",
            "| 地点 | **待填写（如：上海 / 深圳 / 北京 / 远程）** | 请在建档第 1 轮替换为你的目标城市 |",
            "| 每周到岗 | **≥ 4 天** | 写明不满足的剔除；未写明的保留并标\"需核实\" |",
            "| 实习时长 | **≥ 3 个月** | 写明不满足的剔除；未写明的保留并标\"需核实\" |",
            "| 到岗时间 | **尽快 / 待填写** | 写明时间冲突的降权或剔除 |",
            "| 年级/届别 | **在校本科/硕士（待填写届别）** | 硬性学历不符的剔除；\"研究生优先可放宽\"保留并标注 |",
            "| 排除项 | 付费内推、押金/培训贷、纯销售/电销、全职社招 | 命中任一条直接剔除 |",
        ]
    return "\n".join(rows)


def identity_name(track: str) -> str:
    """§3 第 5 维「身份分」在三条轨道下的显示名（统一满分 10 分，只换口径）。"""
    return {"社招": "年限/职级分", "校招": "应届身份分"}.get(track, "届别分")


def identity_rule(track: str) -> str:
    """§3 第 5 维评分口径的一句话（与 docs/首次启动引导.md §6.1 表一致）。"""
    return {
        "社招": "要求年限与你完全相当、职级平级 → 10；未写明年限 → 6；要求高 1 级（差 1 年）→ 4；要求年限超配 ≥2 年 → 0（同步剔除）",
        "校招": "明确招你这一届 / 毕业年份匹配 → 10；未标注届别 → 6；「优秀可放宽」→ 4；写明其他届别 → 0（同步剔除）",
    }.get(track, "明确 2027/2028 届或「本科在读可投」→ 10；未标注 → 6；硕士优先可放宽 → 4；硬性硕士 → 0（同步剔除）")


def priority_table(track: str) -> str:
    """§4 投递优先级规则表：P0 时间信号按轨道取（实习 ≤3 天截止 / 校招 ≤7 天批次 / 社招 ≥80 且发布 ≤7 天）。"""
    t = track if track in TRACKS else DEFAULT_TRACK
    if t == "社招":
        p0 = "匹配度 ≥ 88；或 匹配度 ≥ 80 且 发布 ≤ 7 天（发布 > 45 天老岗降权）"
        p1 = "匹配度 72–87（发布 > 7 天或信息不足）"
    elif t == "校招":
        p0 = "匹配度 ≥ 88；或 匹配度 ≥ 72 且 截止/批次窗口 ≤ 7 天"
        p1 = "匹配度 72–87（窗口 > 7 天）"
    else:
        p0 = "匹配度 ≥ 88；或 匹配度 ≥ 72 且 截止 ≤ 3 天（含\"招满即止\"）"
        p1 = "匹配度 72–87（窗口 > 3 天）"
    return (
        "| 优先级 | 规则 | 含义 |\n|---|---|---|\n"
        f"| **P0** | {p0} | 今天必投 |\n"
        f"| **P1** | {p1} | 本周内投 |\n"
        "| **P2** | 匹配度 55–71 | 备选 / 观察池 |\n"
        "| **P3** | 匹配度 < 55 或信息存疑 | 不推，仅登记 |\n"
    )


def is_example_profile() -> bool:
    t1 = F_PREF.read_text(encoding="utf-8") if F_PREF.exists() else ""
    t2 = F_RESUME.read_text(encoding="utf-8") if F_RESUME.exists() else ""
    if "PROFILE_STATUS: EXAMPLE" in t1 or "PROFILE_STATUS: EXAMPLE" in t2:
        return True
    if "林晓（示例）" in t2 or "院校：示例大学" in t2:
        return True
    return False


def detect_pii(text: str):
    """辅助性正则扫描：手机号 / 邮箱 / 身份证号 / 微信号 / 详细住址。

    注意：正则只能覆盖常见形态，**不能把「没检出」当成「已完全脱敏」**——公开前仍需人工复核。
    """
    hits = []
    for m in PHONE_RE.finditer(text):
        hits.append(f"疑似手机号 {m.group(0).strip()}")
    for m in EMAIL_RE.finditer(text):
        mail = m.group(0)
        if not mail.endswith("@example.com"):
            hits.append(f"疑似邮箱 {mail}")
    for m in IDCARD_RE.finditer(text):
        hits.append(f"疑似身份证号 {m.group(0)[:6]}********")
    for m in WECHAT_RE.finditer(text):
        hits.append(f"疑似微信号 {m.group(1)}")
    for m in ADDRESS_RE.finditer(text):
        hits.append(f"疑似详细住址 {m.group(0).strip()[:24]}")
    return hits


def cmd_status() -> int:
    created = ensure_profile_files()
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
    if created:
        print("  （个人数据区缺文件，已从公开模板 求职罗盘/templates/profile/ 补建：" + "、".join(created) + "）")
    if uninit:
        print("  画像状态：UNINITIALIZED（当前为内置虚构示例「林晓」，尚未建立用户个人画像）")
        print("  下一步动作：请按 AGENTS.md / docs/首次启动引导.md 进行 3 轮渐进式访谈收集用户画像，切勿直接按示例配置跑日报。")
    else:
        dir_str = " / ".join(f"{d}({w})" if w else d for d, w in dirs[:5]) or "未解析到方向"
        city = hf.get("地点", "未配置")
        track = parse_track(pref_txt)
        id_key = next((k for k in TRACK_IDENTITY_KEYS.get(track, ()) if hf.get(k)), None)
        grade = hf.get(id_key, "未配置") if id_key else "未配置"
        print(f"  画像状态：READY（候选人：{cand_name} ｜ 轨道：{track} ｜ 地点：{city} ｜ {id_key or '届别'}：{grade}）")
        print(f"  配置方向：{dir_str}")
        print(f"  历史日报：{len(reports)} 份" + (f"（最新：{reports[-1]}）" if reports else "（尚无日报，可立即生成首份今日日报）"))
        print(f"  岗位库在库：{n_lib} 条 ｜ 本地定制提示词：{'已生成' if F_LOCAL_PROMPT.exists() else '未生成（可跑 --render-prompt）'}")
    return 0


def cmd_clean_examples(force: bool = False) -> int:
    # 安全护栏：扫描**全部**用户数据（画像 / 台账 / 反馈 / 投喂池 / 学习进度 / 岗位库 / 流水 / 看板 /
    # inbox / 用户日报 / 本机提示词）。只要存在任何一项真实用户数据且未加 --force → 拒绝并逐条列明。
    ensure_profile_files()
    main_csv = HERE / "10_岗位库.csv"
    real_files, _ = user_data_report()

    if real_files and not force:
        print("✗ 安全拦截：检测到以下文件与公开模板不同（可能有你的真实记录），拒绝执行 --clean-examples。")
        print("  本命令会清空岗位库、inbox，并把 03–06 重置为空白台账（不可撤销，除非有备份）：")
        for r in real_files:
            print("   - " + r)
        print("  ✓ 判定规则很保守：只要文件与公开模板/空白模板有任何不同就算有数据（哪怕只是加了一行含「示例」的反馈、")
        print("    或写在学习计划正文里的一句话）。确认都不是要保留的内容，再显式追加 --force —— 加 --force 后会先自动备份到 backups/ 再清理。")
        return 1

    # 强制清理前先自动备份全部用户数据（升级/误操作可回滚）
    backup_note = ""
    if real_files and force:
        bdir = ROOT / "backups"
        bdir.mkdir(parents=True, exist_ok=True)
        bpath = bdir / f"pre-clean-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}.zip"
        _write_backup(bpath)
        backup_note = bpath.relative_to(ROOT).as_posix()

    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    archived = []
    pairs = [
        (ROOT / "日报" / f"{EXAMPLE_DATE}.md", ARCHIVE_DIR / f"{EXAMPLE_DATE}.md"),
        (ROOT / "日报" / f"{EXAMPLE_DATE}.html", ARCHIVE_DIR / f"{EXAMPLE_DATE}.html"),
        (HERE / "templates" / "bodies" / f"{EXAMPLE_DATE}.html", ARCHIVE_DIR / f"{EXAMPLE_DATE}.body.html"),
    ]
    # 先 copy 归档（副本永久留在 examples/sample_2026-12-18/，随仓库公开），再删工作区示例
    for src, dst in pairs:
        if src.exists():
            if not dst.exists():
                shutil.copy2(str(src), str(dst))
            src.unlink()
            archived.append(str(src.relative_to(ROOT)))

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
    if backup_note:
        print("  已先备份原用户数据到：" + backup_note)
        print("  回滚命令（从仓库根直接执行）：" + _restore_cmd(ROOT / backup_note))
    print("  已归档示例日报至 examples/sample_2026-12-18/：" + ("、".join(archived) if archived else "（此前已归档）"))
    if removed:
        print("  已清空旧运行产物：" + "、".join(removed))
    print("  已重置干净台账：03_岗位台账.md ｜ 04_反馈日志.md ｜ 05_岗位投喂池.md ｜ 06_学习进度.md")
    print("✅ 工作区已就绪，可写入用户专属配置。")
    return 0


def cmd_check_profile() -> int:
    errs, warns = [], []
    ensure_profile_files()
    required_files = [F_PREF, F_RESUME, F_LEDGER, F_FEEDBACK, F_POOL, F_LEARN, F_TPL]
    for f in required_files:
        if not f.exists():
            errs.append(f"缺少核心配置文件：{f.relative_to(ROOT)}（可先运行 --init-templates 从公开模板初始化）")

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
    track = parse_track(t1)
    track_identity = TRACK_IDENTITY_KEYS.get(track, ())
    if "求职轨道" not in hf:
        warns.append(f"01_偏好配置.md §1 未找到「求职轨道」行（按「{track}」兼容处理；建议补一行 `| 求职轨道 | {track} |` 便于日检识别）")
    # 三条轨道的 §1 必填项：缺行、空值、仍写「待填写」/「示例」都直接判校验失败（errors），不再放行
    for key_group in TRACK_REQUIRED_KEYS.get(track, ()):
        present = [k for k in key_group if k in hf]
        if not present:
            errs.append(f"01_偏好配置.md §1 缺少本轨道（{track}）必填项：{' / '.join(key_group)}")
            continue
        val = hf[present[0]]
        if _is_placeholder(val):
            errs.append(f"01_偏好配置.md §1 必填项「{present[0]}」仍为未填写（当前值：{val or '空'}）—— 请填成你的真实条件后重跑 --check-profile")
    # 其余轨道专属 §1 行若仍是「待填写」也给提醒（不阻断通过，方便用户渐进补全）
    for k, v in hf.items():
        if k in ("求职轨道", "排除项") or any(k in g for g in TRACK_REQUIRED_KEYS.get(track, ())):
            continue
        if _is_placeholder(v):
            warns.append(f"01_偏好配置.md §1「{k}」仍为待填写（{v}），建议尽快补齐")

    # 隐私红线扫描：01–06 严禁落盘手机号（含 -/空格/点号/+86）、邮箱、身份证号、微信号、详细住址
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
    print(f"  识别轨道：{track}" + ("" if "求职轨道" in hf else "（§1 未写「求职轨道」行，按默认兼容）"))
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
    ensure_profile_files()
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
    track = parse_track(pref_txt)
    # 硬筛快照按轨道拼装：只有「在校实习」才写「仅实习」；校招/社招读各自的身份行与节奏行
    if track == "在校实习":
        id_key = next((k for k in TRACK_IDENTITY_KEYS["在校实习"] if hf.get(k)), "年级/届别")
        cadence = f"{hf.get('每周到岗', '')} · {hf.get('实习时长', '')}".strip(" ·") or "按 01_偏好配置.md §1"
        snapshot = f"{city} ｜ {hf.get(id_key, '按 01_偏好配置.md §1')} ｜ {cadence} ｜ 仅实习"
    else:
        id_key = next((k for k in TRACK_IDENTITY_KEYS[track] if hf.get(k)), "身份")
        cadence = (hf.get("到岗周期") or hf.get("到岗时间") or "").strip() or "按 01_偏好配置.md §1"
        snapshot = f"{city} ｜ {hf.get(id_key, '按 01_偏好配置.md §1')} ｜ {cadence} ｜ {track}"

    out = (
        "# 每日运行提示词（本机专属生成版 · 请勿提交至公开仓库）\n\n"
        f"> 版本：v{get_version()} ｜ 已自动填入本机工作区路径 `ROOT = {root_posix}` 与当前画像摘要。\n"
        "> 用法：将下方代码块全文粘贴到你的 AI 客户端「每日定时任务」（建议每天 08:05），或直接对智能体说：`按 求职罗盘/每日运行提示词.local.md 跑一次今日日报`。\n\n"
        f"- **当前求职轨道**：{track}\n"
        f"- **当前重点方向（Top 3）**：{top3}\n"
        f"- **当前硬筛快照**：{snapshot}\n\n"
        "```text\n"
        f"{prompt_body}\n"
        "```\n"
    )
    F_LOCAL_PROMPT.write_text(out, encoding="utf-8")
    print(f"✅ 已生成本机专属定时提示词：{F_LOCAL_PROMPT}（轨道：{track}）")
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


def _backup_allowed_rels():
    """备份/恢复允许触碰的文件白名单（只限个人数据区，绝不含脚本/模板/文档）。"""
    pats = []
    for rel in USER_DATA_FIXED:
        pats.append(re.compile("^" + re.escape(rel) + "$"))
    for g in USER_DATA_GLOBS:
        pats.append(re.compile("^" + re.escape(g).replace(r"\*", "[^/]+") + "$"))
    return pats


def _is_backup_allowed(rel: str) -> bool:
    if rel.startswith("/") or ".." in Path(rel).parts or "\\" in rel:
        return False
    return any(p.match(rel) for p in _backup_allowed_rels())


def _write_backup(out_path: Path):
    """写备份 ZIP（含 backup_manifest.json）。返回 (file_count, files)。"""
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
    return len(files), files


def _rel_display(path: Path) -> str:
    """优先输出相对仓库根的路径（如 backups/pre-xxx.zip），便于从仓库根直接照抄执行。"""
    try:
        return path.resolve().relative_to(ROOT.resolve()).as_posix()
    except Exception:
        return path.as_posix()


def _restore_cmd(zip_path: Path) -> str:
    """可直接从仓库根照抄执行的回滚命令（带 backups/ 路径）。"""
    rel = _rel_display(zip_path)
    return f'python3 求职罗盘/workspace.py --restore "{rel}"'


def _resolve_user_path(arg: str) -> Path:
    """解析用户传入的备份文件路径：绝对路径 / 相对当前目录 / 相对仓库根（backups/xxx.zip）/ 仅文件名（backups/ 下唯一则命中）。"""
    p = Path(arg).expanduser()
    if p.is_absolute():
        return p
    if p.exists():
        return p
    if (ROOT / p).exists():
        return ROOT / p
    name = p.name
    if name and "/" not in arg and "\\" not in arg:
        bdir = ROOT / "backups"
        if bdir.exists():
            hits = sorted(bdir.glob(name))
            if len(hits) == 1:
                return hits[0]
    return p


def cmd_backup(out_arg: str = None) -> int:
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = Path(out_arg) if out_arg else (ROOT / "backups" / f"job-compass-backup-{ts}.zip")
    n, _files = _write_backup(out_path)
    print(f"✅ 已备份个人数据：{out_path}（{n} 个文件，{out_path.stat().st_size / 1024:.1f} KB）")
    print(f"   回滚命令（从仓库根执行）：{_restore_cmd(out_path)}")
    return 0


def cmd_restore(zip_arg: str) -> int:
    """只从备份包恢复 backup_manifest.json 清单内、且属于个人数据区的文件；覆盖前先自动备份现有数据。

    路径解析兼容：绝对路径 / 相对仓库根（backups/xxx.zip）/ 相对当前目录 / 仅文件名（backups/ 下唯一匹配）。
    """
    zp = _resolve_user_path(zip_arg)
    if not zp.exists():
        print(f"✗ 找不到备份文件：{zip_arg}（当前目录：{Path.cwd()}；可写相对仓库根的路径，如 backups/xxx.zip）")
        return 1
    root_resolved = ROOT.resolve()
    try:
        zf = zipfile.ZipFile(zp, "r")
    except Exception as e:
        print(f"✗ 无法读取备份文件（不是合法 ZIP）：{e}")
        return 1
    with zf:
        names = zf.namelist()
        # 1) 必须带备份清单（无清单 = 来源不明，拒绝）
        if "backup_manifest.json" not in names:
            print("✗ 安全拦截：备份包缺少 backup_manifest.json（无清单的来源不明 ZIP 一律拒绝恢复）。")
            return 1
        try:
            manifest = json.loads(zf.read("backup_manifest.json").decode("utf-8"))
            listed = manifest.get("files") or []
            if not isinstance(listed, list):
                raise ValueError("files 不是数组")
        except Exception as e:
            print(f"✗ 安全拦截：backup_manifest.json 解析失败（{e}），已中止恢复。")
            return 1

        allowed_zips = {"backup_manifest.json"}
        allowed_set = set()
        for item in listed:
            if not isinstance(item, str):
                print("✗ 安全拦截：backup_manifest.json 内含非字符串路径，已中止恢复。")
                return 1
            if item.startswith("/") or ".." in Path(item).parts or "\\" in item:
                print(f"✗ 安全拦截：清单内含非法路径 {item!r}，已中止恢复。")
                return 1
            if not _is_backup_allowed(item):
                print(f"✗ 安全拦截：清单内文件不属于个人数据区，拒绝恢复：{item!r}")
                return 1
            if item not in names:
                print(f"✗ 安全拦截：清单列出的文件在 ZIP 中不存在：{item!r}，已中止恢复。")
                return 1
            allowed_zips.add(item)
            allowed_set.add(item)

        # 2) ZIP 内任何不在「清单 ∩ 个人数据区」里的文件都拒绝（构造的备份包无法覆盖脚本/模板）
        extras = [n for n in names if n != "backup_manifest.json" and not n.endswith("/") and n not in allowed_zips]
        if extras:
            print("✗ 安全拦截：备份包内含清单之外的文件，拒绝恢复：")
            for n in extras[:10]:
                print("   - " + n)
            return 1

        # 3) 路径穿越校验（双保险）
        for name in allowed_zips:
            if name == "backup_manifest.json":
                continue
            dest = (ROOT / name).resolve()
            if root_resolved not in dest.parents:
                print(f"✗ 安全拦截：目标路径越出工作区 {name!r}，已中止恢复。")
                return 1

        # 4) 覆盖前自动备份当前个人数据（仅当当前确有数据）
        pre_backup = None
        current, _ = user_data_report()
        if current:
            bdir = ROOT / "backups"
            bpath = bdir / f"pre-restore-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}.zip"
            _write_backup(bpath)
            pre_backup = bpath.relative_to(ROOT).as_posix()

        # 5) 只写清单内的个人数据文件
        restored = 0
        for name in sorted(allowed_set):
            dest = ROOT / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(name))
            restored += 1
    print(f"✅ 已从 {_rel_display(zp)} 恢复 {restored} 个个人数据文件（仅限备份清单内的数据文件）。")
    if pre_backup:
        print(f"   （覆盖前已自动备份原有数据到 {pre_backup}，如需回滚：{_restore_cmd(ROOT / pre_backup)}）")
    print("   建议运行 --status 与 --render-prompt 刷新本机路径。")
    return 0


def cmd_doctor() -> int:
    errs, warns = [], []
    ensure_profile_files()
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
        # READY 状态下确认 01 §1 写有「求职轨道」行（缺失会让后续按在校实习兼容）
        hf_doc = parse_hard_filters(F_PREF.read_text(encoding="utf-8") if F_PREF.exists() else "")
        if "求职轨道" not in hf_doc:
            print("  ⚠️ READY 画像的 01 §1 未写「求职轨道」行，后续将按「在校实习」兼容处理")
            warns.append("01 缺少求职轨道行")
        else:
            print(f"  ✓ 求职轨道：{parse_track(F_PREF.read_text(encoding='utf-8'))}")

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


# 不该进入版本库 / 暂存区的文件类型（原始简历、本地密钥、备份、数据库等）
DANGEROUS_COMMIT_SUFFIXES = (
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".pem", ".key", ".p12", ".pfx", ".zip", ".sqlite", ".db",
)


def _is_dangerous_commit_path(rel: str) -> bool:
    low = rel.lower()
    name = rel.rsplit("/", 1)[-1].lower()
    return (
        name == ".env" or name.startswith(".env.") or name.endswith(".local") or name.endswith(".local.md")
        or any(low.endswith(sfx) for sfx in DANGEROUS_COMMIT_SUFFIXES)
    )


def _is_personal_repo_path(rel: str) -> bool:
    """相对仓库根路径是否属于「个人数据区」（不该被 git 跟踪/暂存、不该进发行包）。"""
    if re.match(r"^求职罗盘/0[1-7]_[^/]+\.md$", rel):
        return True
    if rel in ("求职罗盘/10_岗位库.csv", "求职罗盘/10_岗位库_流水.csv",
               "求职罗盘/10_岗位库看板.md", "求职罗盘/10_岗位库看板.html",
               "求职罗盘/每日运行提示词.local.md", "求职罗盘/.update_cache.json"):
        return True
    if rel.startswith("求职罗盘/joblib_inbox/") and rel.endswith(".json"):
        return True
    if rel.startswith("日报/") and rel not in (f"日报/{EXAMPLE_DATE}.md", f"日报/{EXAMPLE_DATE}.html"):
        return True
    if rel.startswith("求职罗盘/templates/bodies/") and rel != f"求职罗盘/templates/bodies/{EXAMPLE_DATE}.html":
        return True
    if rel.startswith("examples/profiles/") and rel.endswith(".json") and rel not in BUILTIN_PRESET_RELS:
        return True
    return False


def _git_audit_errors():
    """直接问 git：个人数据区是否仍被跟踪 / 是否已进入暂存区 / 是否跟踪了简历密钥类文件。

    只有当前目录确实是 git 仓库根（或 .git 存在）时才检查；非 git 目录返回空列表。
    """
    try:
        r = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--show-toplevel"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    except Exception:
        return [], []
    if r.returncode != 0:
        return [], []
    try:
        top = Path(r.stdout.strip()).resolve()
    except Exception:
        top = None
    if top != ROOT.resolve():
        return [], []  # 不是本仓库根：跳过 git 检查（不误伤打包解压目录）

    def _ls(args):
        p = subprocess.run(["git", "-C", str(ROOT), "-c", "core.quotepath=false"] + args,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if p.returncode != 0:
            return []
        return [x for x in p.stdout.split("\0") if x]

    tracked = _ls(["ls-files", "-z"])
    staged = _ls(["diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR"])

    errs, notes = [], []
    tracked_personal = sorted(p for p in tracked if _is_personal_repo_path(p))
    if tracked_personal:
        errs.append("个人数据区仍被 git 跟踪（旧版仓库升级后 .gitignore 不会自动停止跟踪）——"
                    "普通 git commit / git push 会把个人内容带出去；已跟踪 " + str(len(tracked_personal)) + " 个："
                    + "、".join(tracked_personal))
        errs.append("修复：在仓库根执行 `git rm -r --cached -- " + " ".join(tracked_personal)
                    + "`（只移出版本控制，磁盘文件保留；若提示暂存区内容与 HEAD/工作区不一致，加 -f 重跑）后提交；确认命令："
                    "`git -c core.quotepath=false ls-files -- '求职罗盘/0[1-7]_*.md'` 应无输出")
    staged_personal = sorted(p for p in staged if _is_personal_repo_path(p))
    if staged_personal:
        errs.append("git 暂存区已包含个人数据（git add -A 会把它们提交出去）：" + "、".join(staged_personal)
                    + " —— 请 `git restore --staged -- <文件>` 撤出暂存区")
    tracked_bad = sorted(p for p in tracked if _is_dangerous_commit_path(p))
    if tracked_bad:
        errs.append("git 已跟踪简历/密钥/备份类文件（不应进版本库）：" + "、".join(tracked_bad)
                    + " —— 请 `git rm --cached -- <文件>`，原始简历请移到仓库目录之外，泄露过的密钥立即轮换")
    staged_bad = sorted(p for p in staged if _is_dangerous_commit_path(p))
    if staged_bad:
        errs.append("git 暂存区含简历/密钥/备份类文件：" + "、".join(staged_bad)
                    + " —— 请 `git restore --staged -- <文件>`，原始简历请放在仓库目录之外")
    notes.append(f"git 检查：已跟踪 {len(tracked)} 个文件，暂存区 {len(staged)} 个文件")
    return errs, notes


# 公开示例文件允许出现的「公开招聘联系方式」白名单（**精确值**，不是整套文件豁免）：
# 样例日报里的 HR 投递邮箱来自公开招聘页（已过期、仅格式演示），不是候选人隐私；手机/身份证仍须拦截
PUBLIC_SAMPLE_FILES = (
    f"日报/{EXAMPLE_DATE}.md",
    f"日报/{EXAMPLE_DATE}.html",
    f"求职罗盘/templates/bodies/{EXAMPLE_DATE}.html",
    f"examples/sample_{EXAMPLE_DATE}/{EXAMPLE_DATE}.md",
    f"examples/sample_{EXAMPLE_DATE}/{EXAMPLE_DATE}.html",
    f"examples/sample_{EXAMPLE_DATE}/{EXAMPLE_DATE}.body.html",
)
PUBLIC_EXAMPLE_CONTACTS = ("hr@apsat.com",)
# 文档/脚本里用于说明正则或构造测试数据的示例字符串（不是真实数据）；发布脚本也复用这份清单
PUBLIC_DOC_EXEMPT = {
    "求职罗盘/workspace.py": ("138.0013.8000", "wxid_xxx", "hr@apsat.com"),
    # smoke_test.py 里用字符串拼接构造的虚拟测试数据（复用号码/虚构地址，不是真实个人信息）
    "tests/smoke_test.py": ("138.0013.8000", "zhang_san88", "evil-mail.com", "示例街道示例路"),
}


def public_privacy_findings(rel: str, txt: str):
    """检查「会公开」的单个文件是否含隐私/路径风险；返回问题描述列表（空 = 通过）。

    供 `workspace.py --audit` 与 `scripts/package_release.py` 的发布内容扫描共用，保证两处口径一致。
    只覆盖常见正则可识别的形态，不能替代人工复核。
    """
    errs = []
    if "PROFILE_STATUS: READY" in txt and rel.startswith("求职罗盘/templates/profile/"):
        errs.append(f"公开模板 {rel} 带个人画像标记（PROFILE_STATUS: READY）——必须保持 EXAMPLE 状态")
    for m in ABS_USER_PATH_RE.finditer(txt):
        errs.append(f"{rel} 含本机绝对路径：{m.group(0)}")
    for h in detect_pii(txt):
        if rel in PUBLIC_SAMPLE_FILES and any((" " + c) in h for c in PUBLIC_EXAMPLE_CONTACTS):
            continue
        # smoke_test.py 里构造的虚拟测试号码（字符串拼接，不是真实号码）
        if rel == "tests/smoke_test.py" and ("0013-8000" in h or "139 0013" in h or "138-0013" in h):
            continue
        ex = PUBLIC_DOC_EXEMPT.get(rel, ())
        if any(x in h for x in ex):
            continue
        errs.append(f"{rel} 检测到敏感信息：{h}")
    return errs


def cmd_audit() -> int:
    """全仓隐私与绝对路径扫描（开源发布或提 PR 前执行）。

    ⚠️ 定位：这是**辅助工具**，只覆盖常见形态（手机号/邮箱/身份证号/微信号/住址/本机路径/READY 标记），
    不能把「通过」理解为已完全脱敏——发布前仍须按 docs/隐私与合规.md §4 自检清单**人工复核**。
    扫描范围：仓库内所有文本文件（含 examples/sample_2026-12-18/ 公开示例与 templates/profile/ 公开模板）；
    若当前目录是 git 仓库，还会直接检查 git 跟踪状态与暂存区（旧版被跟踪的 01–07、已 git add 的简历/密钥）。
    """
    errs, warns = [], []
    skip_dirs = {".git", "__pycache__", ".pytest_cache", "backups", "dist"}
    extensions = (".md", ".py", ".json", ".html", ".css", ".js", ".yml", ".yaml", ".txt", ".csv", ".gitignore")

    scanned = 0
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file():
            continue
        if any(part in skip_dirs for part in p.parts):
            continue
        rel = p.relative_to(ROOT).as_posix()
        low = p.name.lower()
        if not (p.suffix.lower() in extensions or low == ".gitignore"):
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")

        # 个人数据区（求职罗盘/01–07、10_岗位库*、本地提示词、inbox、用户日报/片段、自建预设）不进公开仓库：
        # 只检查「绝不该带进公开仓库」的致命项（READY 标记 / 本机路径 / PII），不把它们当作待发布文件
        is_personal_dir = _is_personal_repo_path(rel)
        if is_personal_dir:
            if rel.startswith("求职罗盘/0") and "PROFILE_STATUS: READY" in txt:
                warns.append(f"个人数据区 {rel}：含 READY 个人画像（仅提醒：不该提交到公开仓库）")
            for m in ABS_USER_PATH_RE.finditer(txt):
                warns.append(f"个人数据区 {rel} 含本机路径 {m.group(0)}（正常，仅提醒勿提交）")
                break
            for h in detect_pii(txt):
                warns.append(f"个人数据区 {rel} 含{h}（正常，仅提醒勿提交）")
                break
            continue

        # 下面都是「会公开」的文件：逐项扫描（含 examples/sample_* 公开示例与 templates/profile 公开模板）
        scanned += 1
        errs.extend(public_privacy_findings(rel, txt))

    # git 跟踪 / 暂存状态：.gitignore 只管「未跟踪」文件，旧版已跟踪的 01–07 仍会被普通 git add/commit 带出去
    git_errs, git_notes = _git_audit_errors()
    errs.extend(git_errs)

    print(f"== 求职罗盘 · 公开隐私扫描（辅助工具，共扫描 {scanned} 个待发布文件）==")
    print("  说明：自动化只查常见形态，不能替代人工复核；发布前请按 docs/隐私与合规.md §4 逐项人工检查。")
    for n in git_notes:
        print("  · " + n)
    for w in warns[:20]:
        print("  ⚠️ " + w)
    if len(warns) > 20:
        print(f"  ⚠️ …（另有 {len(warns) - 20} 条个人数据区提醒）")
    for e in errs:
        print("  ✗ " + e)
    if errs:
        print(f"隐私扫描未通过：{len(errs)} 项风险，请脱敏后再公开提交。")
        return 1
    print("自动扫描未发现明显风险 ✓（未检出手机号 / 邮箱 / 身份证号 / 微信号 / 住址 / 本机路径；公开示例已纳入扫描）")
    print("  ⚠️ 这是辅助检查，≠ 完全脱敏：仍需人工复核姓名、学校、单位、实习细节等非正则可识别的信息。")
    return 0


def cmd_init_templates(force: bool = False) -> int:
    """从公开模板 求职罗盘/templates/profile/ 初始化个人数据区 01–07。

    公开仓库只跟踪「公开模板」，个人数据区 01–07 默认被 .gitignore 排除。
    新克隆 / 从旧版升级 / 误删个人文件后，先跑本命令把 01–07 补成 EXAMPLE 空模板（已有文件默认不覆盖，需 --force）。
    """
    if not PROFILE_TPL_DIR.exists():
        print(f"✗ 找不到公开模板目录：{PROFILE_TPL_DIR.relative_to(ROOT)}")
        return 1
    created, skipped = [], []
    for name in PROFILE_FILES:
        src = PROFILE_TPL_DIR / name
        dst = HERE / name
        if not src.exists():
            continue
        if dst.exists() and not force:
            skipped.append(name)
            continue
        dst.write_bytes(src.read_bytes())
        created.append(name)
    print("== 从公开模板初始化个人数据区 ==")
    if created:
        print("  已写入/复位：" + "、".join("求职罗盘/" + n for n in created))
    if skipped:
        print("  已存在、未覆盖：" + "、".join("求职罗盘/" + n for n in skipped) + "（需覆盖请加 --force）")
    if not created and not skipped:
        print("  没有可用的模板文件（请检查 求职罗盘/templates/profile/）")
        return 1
    print("  下一步：读取 01_偏好配置.md / 02_简历档案.md 完成建档，或跑 --status 查看当前状态。")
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
    ensure_profile_files()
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

    track = d.get("track") if d.get("track") in TRACKS else DEFAULT_TRACK
    pref_md = (
        f"# 01 偏好配置（求职罗盘 · 唯一配置入口｜预设：{d.get('name', preset_id)}）\n"
        "<!-- PROFILE_STATUS: EXAMPLE -->\n\n"
        f"> 已套用赛道预设 `{preset_id}`（{d.get('summary', '')}）。请补全下方 §1 硬筛条件与 `02_简历档案.md` 后将顶部标记改为 `READY`。\n\n"
        "## 1. 硬筛条件（不满足 → 不进推荐列表）\n\n"
        "| 项 | 当前设置 | 说明 |\n|---|---|---|\n"
        f"{filter_table(track)}\n\n"
        "## 2. 岗位方向权重（第一列「方向标签」同步作为岗位库与看板的分类标签）\n\n"
        "| 方向标签（入库用） | 权重 | 覆盖岗位 |\n|---|---|---|\n"
        f"{dir_rows}\n\n"
        "## 3. 匹配度打分模型（0–100）\n\n"
        f"`匹配度 = 方向分 + 硬条件分 + 经历分 + 技能分 + {identity_name(track)}`\n\n"
        "| 维度 | 满分 | 评分口径 |\n|---|---|---|\n"
        f"| 方向分 | 40 | `40 × 该方向权重 ÷ 最高权重`（四舍五入）。当前映射：{map_str} |\n"
        "| 硬条件分 | 20 | 起评 20。核心区不扣；非核心区 −2；多城名额未写明 −2；天数/时长不满足每项 −5；未写明标\"需核实\" |\n"
        f"| 经历分 | 15 | {d.get('experience_anchors', '')} |\n"
        f"| 技能分 | 15 | {d.get('skill_anchors', '')} |\n"
        f"| {identity_name(track)} | 10 | 见 docs/首次启动引导.md §6.1 该轨道口径（身份分统称，满分 10） |\n\n"
        "## 4. 投递优先级规则\n\n"
        f"{priority_table(track)}\n"
        "## 5. 输出设置\n\n"
        "| 项 | 设置 |\n|---|---|\n"
        "| 推送时间 | 每天 08:05（北京时间） |\n"
        "| 每日推荐条数 | 5–8 条（投喂池优先） |\n"
        "| 去重 | 近 7 天已推岗位不重复推荐 |\n"
        "| 学习计划 | 每天 1–3 个任务；工作日 ≤150 分钟、周末 ≤210 分钟 |\n"
        "| 版本更新提醒 | 开启（每天匿名检查一次 GitHub Release 新版并随日报提醒；填「关闭」则不联网检查） |\n\n"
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
    print(f"✅ 已套用赛道预设：{preset_id}（{d.get('name', '')}）｜ 轨道：{track}")
    print("  已更新：求职罗盘/01_偏好配置.md ｜ 求职罗盘/06_学习进度.md")
    print(f"  参考检索关键词：{kws}")
    print("  ⚠️ 下一步（尚未完成建档）：请继续填写 01_偏好配置.md §1 硬筛条件与 02_简历档案.md 脱敏简历，将两份文件顶部的 PROFILE_STATUS 改为 READY，再运行 --check-profile 与 --render-prompt。")
    return 0


def _section4_rows(lines):
    """把 §4 段落里的表格行规范化成 [(优先级, 规则, 含义)]（只看内容，不受星号/空白写法影响）。"""
    rows = []
    for ln in lines:
        s = ln.strip()
        if not s.startswith("|"):
            continue
        cells = [strip_md(c) for c in s.strip("|").split("|")]
        if len(cells) < 3:
            continue
        key = cells[0].replace("*", "").strip()
        if key in ("优先级", "") or set(key) <= {"-", ":", " "}:
            continue
        rule = cells[1].strip()
        if key == "P3" and rule.startswith("匹配度 < 55"):
            rule = "匹配度 < 55"  # P3 的说明文字长短不一（公开模板多一句来源说明），归一后再比
        rows.append((key, rule, cells[2].strip()))
    return rows


def _section4_is_default(sec_text: str, track: str) -> bool:
    """§4 优先级表是否仍等于该轨道的默认表（未被用户改过阈值/规则）。"""
    cur = _section4_rows(sec_text.splitlines())
    return bool(cur) and cur == _section4_rows(priority_table(track).splitlines())


def _build_track_rewrite(txt: str, track: str):
    """把 01_偏好配置.md 改写为指定轨道，返回 (new_txt, report, notes)。

    - §1 换成新轨道硬筛表：沿用已填的轨道无关字段（CARRYOVER_KEYS：地点 / 排除项 / 学历要求），
      轨道专属字段（到岗/届别/年限等）按新轨道模板写「待填写」；旧轨道独有的行被移除；
    - §3 第 5 维（身份分）名称与口径换成新轨道；
    - §4 投递优先级规则：**旧 §4 若与该轨道默认表不同（说明用户自定义过阈值），原样保留、绝不覆盖**；
      只有旧 §4 就是默认表时，才改写为新轨道默认表；
    - §2 方向权重及其余内容原样保留。
    report / notes 为逐项说明（供预览）；txt 结构不完整时返回 (None, [原因], [])。
    """
    m1 = re.search(r"^##\s*(?:1|一)[\.、\s].*硬筛条件", txt, re.M)
    m2 = re.search(r"^##\s*(?:2|二)[\.、\s].*", txt, re.M)
    if not m1 or not m2 or m2.start() < m1.start():
        return None, ["01_偏好配置.md 结构不完整：未找到 §1 硬筛条件 与 §2 两节标题，无法安全改写 §1。"], []
    old_track = parse_track(txt)
    head, tail = txt[:m1.start()], txt[m2.start():]
    old_rows = _section_table_rows(txt, r"1|一", r"硬筛条件")

    report, notes = [], []
    new_table = filter_table(track)
    out_rows, new_keys = [], []
    for line in new_table.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [strip_md(c) for c in line.strip().strip("|").split("|")]
        is_row = len(cells) >= 3 and cells[0] != "项" and not set(cells[0]) <= {"-", ":", " "}
        key = cells[0] if is_row else None
        if key:
            new_keys.append(key)
        if key and key in CARRYOVER_KEYS and key in old_rows:
            old_val = old_rows[key][1]
            if old_val and not _is_placeholder(old_val):
                out_rows.append(old_rows[key][0])
                report.append(f"= {key}：沿用你已填的「{old_val}」")
                continue
        out_rows.append(line)
        if key:
            old_line, old_val = old_rows.get(key, (None, "", ""))[:2]
            new_val = cells[1]
            if old_line is None:
                report.append(f"+ 新增 {key}：「{new_val}」")
            elif strip_md(old_val) != new_val:
                report.append(f"~ {key}：「{old_val}」→「{new_val}」")
    for k, (old_line, old_val, _) in old_rows.items():
        if k not in new_keys and old_val and not _is_placeholder(old_val):
            report.append(f"- 移除旧行 {k}（原值「{old_val}」，目标轨道「{track}」无此项）")

    new_sec = (
        "## 1. 硬筛条件（不满足 → 不进推荐列表）\n\n"
        "| 项 | 当前设置 | 说明 |\n|---|---|---|\n"
        + "\n".join(out_rows) + "\n\n"
    )
    # 头部旧自述引用块整块重写
    head_lines = [ln for ln in head.splitlines() if not ln.lstrip().startswith(">")]
    head = "\n".join(head_lines).rstrip() + "\n\n"
    head += (
        f"> 版本：v1.2（用户个人配置 · {track}轨道）｜ 最近切轨：{datetime.date.today().isoformat()}。\n"
        "> **本文件是唯一配置入口**：改完保存即可，下次运行按新配置执行。\n"
        f"> **求职轨道**（§1 第一行）：`{track}`。§1 用{track}硬筛表，§3 第 5 维叫「{identity_name(track)}」，P0 时间信号按该轨道口径。\n\n"
    )

    # §3 第 5 维：名称 + 评分口径整行替换（记录旧名 → 新名）
    m_old_id = re.search(r"^\|\s*(届别分|应届身份分|年限/职级分)\s*\|.*$", tail, re.M)
    old_id_name = m_old_id.group(1) if m_old_id else "(未找到)"
    tail = re.sub(
        r"^\|\s*(?:届别分|应届身份分|年限/职级分)\s*\|.*$",
        f"| {identity_name(track)} | 10 | {identity_rule(track)} |",
        tail, flags=re.M,
    )
    report.append(f"§3 第 5 维：{old_id_name} → {identity_name(track)}（评分口径同步换成该轨道版本）")

    # §4 投递优先级规则：仅当旧 §4 是默认表时才重写；自定义过的原样保留
    m4 = re.search(r"^##\s*(?:4|四)[\.、\s].*$", tail, re.M)
    m5 = re.search(r"^##\s*(?:5|五)[\.、\s].*$", tail, re.M)
    if m4 and m5 and m5.start() > m4.start():
        old_sec4 = tail[m4.end():m5.start()]
        if _section4_is_default(old_sec4, old_track):
            old_r4 = _section4_rows(old_sec4.splitlines())
            new_r4 = _section4_rows(priority_table(track).splitlines())
            tail = tail[:m4.start()] + "## 4. 投递优先级规则\n\n" + priority_table(track) + "\n" + tail[m5.start():]
            changed = [(a, b) for a, b in zip(old_r4, new_r4) if a != b]
            if changed:
                for a, b in changed:
                    report.append(f"§4 {a[0]}：「{a[1]}」→「{b[1]}」")
            else:
                report.append("§4 投递优先级规则：与新轨道默认表一致，无需改动")
        else:
            notes.append("检测到 §4 投递优先级规则被你自己改过（与当前轨道默认表不同）——已原样保留，未替换为新轨道默认阈值；"
                         "如需改成新轨道默认口径，请手动对照 `priority_table`/docs/首次启动引导.md §6 或重新 --init-from。")
            report.append("§4 投递优先级规则：保留你的自定义规则（未改写）")
    else:
        notes.append("未找到 §4 投递优先级规则 与 §5 标题，§4 未做任何改动。")
    return head + new_sec + tail, report, notes


def cmd_set_track(track: str, force: bool = False, dry_run: bool = False, yes: bool = False) -> int:
    """切换当前画像的求职轨道：先展示变更预览（含完整差异）→ 确认 → 自动备份 → 再落盘。

    用法：`--set-track 校招` / `--set-track 社招` / `--set-track 在校实习`；
    加 `--dry-run` 只预览变更、不落盘不备份；加 `--yes` 跳过交互确认（非交互环境如管道/CI 自动跳过确认）。
    保留 §2 方向权重及以下内容；§1 换新轨道硬筛表但沿用你已填的通用项（地点 / 排除项 / 学历要求）；
    自定义过的 §4 优先级规则原样保留（仅在 §4 仍为默认表时才随轨道重写）。
    原 01 自动备份到 backups/pre-set-track-<时间>.zip，打印的回滚命令带 backups/ 路径、可从仓库根直接执行。
    """
    if track not in TRACKS:
        print(f"✗ 未知轨道：{track}（可选：{' / '.join(TRACKS)}）")
        return 1
    ensure_profile_files()
    if not F_PREF.exists():
        print("✗ 找不到 01_偏好配置.md（可先运行 --init-templates 从公开模板初始化）")
        return 1
    txt = F_PREF.read_text(encoding="utf-8")
    if is_example_profile() and not force:
        print("✗ 安全拦截：当前为未初始化示例档案，请先完成首次建档；若只测轨道可加 --force。")
        return 1
    old_track = parse_track(txt)
    new_txt, report, notes = _build_track_rewrite(txt, track)
    if new_txt is None:
        print("✗ " + "；".join(report))
        return 1
    if new_txt == txt:
        print(f"ℹ️ 当前已是「{track}」轨道，且 §1 / §3 / §4 无需改动——未写入任何文件。")
        return 0

    # 1) 变更预览：摘要 + 完整差异（unified diff）
    print(f"== 切换求职轨道：{old_track} → {track}（变更预览，尚未写入）==")
    print("  【摘要】")
    for r in report:
        print("    " + r)
    print("  §2 方向权重及以下其余内容：原样保留（§3 第 5 维 / §4 除外，见上）")
    for n in notes:
        print("  ⚠️ " + n)
    diff = list(difflib.unified_diff(
        txt.splitlines(), new_txt.splitlines(),
        fromfile=f"01_偏好配置.md（当前 · {old_track}）",
        tofile=f"01_偏好配置.md（切换后 · {track}）", lineterm="", n=1,
    ))
    if diff:
        print("  【完整差异】（- 为当前内容，+ 为切换后内容）")
        for ln in diff[:150]:
            print("    " + ln)
        if len(diff) > 150:
            print(f"    …（差异较长，共 {len(diff)} 行，仅显示前 150 行；可用 --dry-run 单独预览）")
    if dry_run:
        print("（--dry-run：仅预览，未备份、未写入任何文件。）")
        return 0

    # 2) 交互式确认（终端下必须明确确认；管道/CI 且未传 --yes 时打印提示后继续）
    if not yes:
        if sys.stdin.isatty() and sys.stdout.isatty():
            try:
                ans = input("确认写入以上变更？[y/N] ").strip().lower()
            except EOFError:
                ans = ""
            if ans not in ("y", "yes", "是"):
                print("已取消：未备份、未写入任何文件。")
                return 1
        else:
            print("（非交互环境：已视为确认并继续写入；之后可用 --dry-run 只看不改，或加 --yes 跳过本提示。）")

    # 3) 落盘前自动备份（全部个人数据，便于整体回滚）
    bdir = ROOT / "backups"
    bpath = bdir / f"pre-set-track-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}.zip"
    _write_backup(bpath)
    # 4) 落盘
    F_PREF.write_text(new_txt, encoding="utf-8")
    print(f"✅ 已切换求职轨道为「{track}」。原配置已备份到 {_rel_display(bpath)}")
    print(f"   回滚命令（从仓库根直接执行）：{_restore_cmd(bpath)}")
    print("  下一步：补齐 §1 中仍为「待填写」的必填项（--check-profile 会拦截未填项）→ 跑 --check-profile 与 --render-prompt。")
    return 0


# ── 版本更新检查（每日随日报轻量推送，3 秒短超时静默降级 + 本地缓存 7 天防刷屏）───────
def _parse_semver(ver_str: str):
    """解析语义化版本号 `vMAJOR.MINOR.PATCH[-PRERELEASE]`，返回 (major, minor, patch, prerelease) 或 None。"""
    s = (ver_str or "").strip()
    if s.startswith(("v", "V")):
        s = s[1:].strip()
    m = re.match(r"^(\d+)\.(\d+)(?:\.(\d+))?(?:-([A-Za-z0-9._-]+))?$", s)
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0), m.group(4) or "")


def is_update_check_enabled(pref_txt: str = None) -> bool:
    """检查用户是否开启版本更新提醒（默认开启；环境变量 JOB_COMPASS_NO_UPDATE_CHECK=1 或 01 §5 填「关闭」即关闭）。"""
    env_off = os.environ.get("JOB_COMPASS_NO_UPDATE_CHECK", "").strip().lower()
    if env_off in ("1", "true", "yes", "on"):
        return False
    if pref_txt is None:
        pref_txt = F_PREF.read_text(encoding="utf-8") if F_PREF.exists() else ""
    if pref_txt:
        for line in _extract_section_lines(pref_txt, r"5|五", r"输出设置"):
            s = line.strip()
            if not s.startswith("|"):
                continue
            cells = [strip_md(c) for c in s.strip("|").split("|")]
            if len(cells) >= 2 and cells[0] == "版本更新提醒":
                head = re.split(r"[（(｜|，,；;\s]", cells[1])[0].strip().lower()
                if head in ("关闭", "关", "否", "禁用", "off", "false", "no", "disable", "0"):
                    return False
    return True


def _load_update_cache() -> dict:
    if not F_UPDATE_CACHE.is_file():
        return {}
    try:
        d = json.loads(F_UPDATE_CACHE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_update_cache(cache: dict) -> None:
    try:
        F_UPDATE_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception:
        pass


def _clean_release_summary(name: str, body: str) -> str:
    """从 Release 正文或标题提炼一行简短纯文本摘要（剥离 HTML/Markdown 标签，防注入与折行）。"""
    candidates = []
    for ln in (body or "").splitlines():
        s = ln.strip()
        if not s or s.startswith(("#", "```", "---", "<!--", "|")):
            continue
        s = re.sub(r"^[-*+•\d.)\s]+", "", s).strip()
        if s:
            candidates.append(s)
            break
    if not candidates and name:
        n = name.strip()
        if not re.match(r"^(?:job-compass\s*)?v?\d+\.\d+", n, re.I):
            candidates.append(n)
    if not candidates:
        return ""
    s = candidates[0]
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = s.replace("**", "").replace("`", "").replace("|", " ").replace("\r", " ").replace("\n", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return (s[:64] + "…") if len(s) > 65 else s


def _fetch_latest_release(repo: str, api_url: str = None, timeout: float = 3.0) -> dict:
    """匿名获取 GitHub 最新正式版 Release 元数据（支持本地 JSON 文件路径或 JOB_COMPASS_UPDATE_URL 供离线测试）。"""
    target = (api_url or os.environ.get("JOB_COMPASS_UPDATE_URL", "")).strip()
    if not target:
        target = f"https://api.github.com/repos/{repo}/releases/latest"
    if target.startswith("https://"):
        req = urllib.request.Request(
            target,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"job-compass/{get_version()}",
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except Exception as e:
            # macOS 官方 Python 安装包常见未运行 Install Certificates.command 导致本地 CA 缺失；
            # 在不关闭 TLS 证书校验的前提下（绝不用 -k / --insecure），回退调用系统 curl 走系统根证书库
            curl_bin = shutil.which("curl")
            if curl_bin and "CERTIFICATE_VERIFY_FAILED" in str(e):
                cp = subprocess.run(
                    [
                        curl_bin, "-fsSL",
                        "--max-time", str(max(1, int(round(timeout)))),
                        "-H", "Accept: application/vnd.github+json",
                        "-A", f"job-compass/{get_version()}",
                        target,
                    ],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                )
                if cp.returncode != 0:
                    raise RuntimeError(cp.stderr.strip() or f"curl exited {cp.returncode}") from e
                raw = cp.stdout
            else:
                raise
    elif Path(target).is_file():
        raw = Path(target).read_text(encoding="utf-8")
    elif target.startswith("file://"):
        with urllib.request.urlopen(target, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    else:
        req = urllib.request.Request(
            target,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"job-compass/{get_version()}",
            },
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Release 响应不是 JSON 对象")
    tag = str(data.get("tag_name") or "").strip()
    html_url = str(data.get("html_url") or "").strip()
    if not html_url.startswith("https://"):
        html_url = f"https://github.com/{repo}/releases"
    return {
        "tag_name": tag,
        "draft": bool(data.get("draft")),
        "prerelease": bool(data.get("prerelease")),
        "html_url": html_url,
        "summary": _clean_release_summary(str(data.get("name") or ""), str(data.get("body") or "")),
        "published_at": str(data.get("published_at") or "")[:10],
    }


def _build_update_notices(current_ver: str, latest_ver: str, html_url: str, summary: str) -> dict:
    sum_md = f"（{summary}）" if summary else ""
    md_notice = (
        f"> 🔔 **版本更新提醒**：发现新版本 **v{latest_ver}**（当前 v{current_ver}）{sum_md} → "
        f"[查看更新说明与下载]({html_url}) ｜ 升级前请先执行 `python3 求职罗盘/workspace.py --backup`"
        f"（切勿整包覆盖个人数据区；不想再提醒可回 `忽略 v{latest_ver} 更新`）"
    )
    e_lat = html.escape(latest_ver)
    e_cur = html.escape(current_ver)
    e_sum = f" · {html.escape(summary)}" if summary else ""
    e_url = html.escape(html_url, quote=True)
    html_notice = (
        f'<div class="update-banner" role="status">'
        f'<span class="ub-tag">🔔 发现新版本 v{e_lat}</span>'
        f'<span class="ub-text">当前 v{e_cur}{e_sum} ｜ 升级前请先运行 '
        f'<code>python3 求职罗盘/workspace.py --backup</code>，切勿整包覆盖个人数据区</span>'
        f'<a class="ub-link" href="{e_url}" target="_blank" rel="noopener noreferrer">查看更新 →</a>'
        f'</div>'
    )
    text_notice = f"🔔 版本更新提醒：发现新版本 v{latest_ver}（当前 v{current_ver}）{sum_md} → {html_url}（升级前请先运行 --backup）"
    return {"md_notice": md_notice, "html_notice": html_notice, "text_notice": text_notice}


def check_update_info(
    date_str: str = None,
    repo: str = DEFAULT_GITHUB_REPO,
    api_url: str = None,
    force: bool = False,
    daily_mode: bool = False,
) -> dict:
    """执行版本更新检查并返回结构化结果（任何网络/解析异常均捕获降级，绝不抛错阻塞日报）。"""
    cur_ver = get_version()
    cur_sem = _parse_semver(cur_ver) or (0, 0, 0, "")
    today = (date_str or datetime.date.today().isoformat()).strip()

    if not force and not is_update_check_enabled():
        return {
            "enabled": False,
            "ok": True,
            "current": cur_ver,
            "latest": "",
            "has_update": False,
            "should_notify": False,
            "reason": "disabled",
            "url": "",
            "summary": "",
            "md_notice": "",
            "html_notice": "",
            "text_notice": "",
        }

    cache = _load_update_cache()
    effective_source = (api_url or os.environ.get("JOB_COMPASS_UPDATE_URL", "")).strip() or repo
    use_cached = (
        not force
        and cache.get("checked_date") == today
        and cache.get("source") == effective_source
        and "latest_version" in cache
    )

    if use_cached:
        latest_ver = str(cache.get("latest_version") or "")
        html_url = str(cache.get("html_url") or f"https://github.com/{repo}/releases")
        summary = str(cache.get("summary") or "")
        is_pre = bool(cache.get("is_prerelease", False))
    else:
        try:
            rel = _fetch_latest_release(repo=repo, api_url=api_url, timeout=3.0)
        except Exception as e:
            return {
                "enabled": True,
                "ok": False,
                "error": str(e),
                "current": cur_ver,
                "latest": "",
                "has_update": False,
                "should_notify": False,
                "reason": "network_error",
                "url": "",
                "summary": "",
                "md_notice": "",
                "html_notice": "",
                "text_notice": "",
            }
        rem_sem = _parse_semver(rel["tag_name"])
        is_pre = rel["draft"] or rel["prerelease"] or (rem_sem is not None and bool(rem_sem[3]))
        latest_ver = f"{rem_sem[0]}.{rem_sem[1]}.{rem_sem[2]}" if (rem_sem and not is_pre) else ""
        html_url = rel["html_url"]
        summary = rel["summary"]
        cache["checked_date"] = today
        cache["source"] = effective_source
        cache["latest_version"] = latest_ver
        cache["html_url"] = html_url
        cache["summary"] = summary
        cache["is_prerelease"] = is_pre
        _save_update_cache(cache)

    rem_sem = _parse_semver(latest_ver)
    has_update = bool(rem_sem and not is_pre and rem_sem[:3] > cur_sem[:3])
    if not has_update:
        return {
            "enabled": True,
            "ok": True,
            "current": cur_ver,
            "latest": latest_ver or cur_ver,
            "has_update": False,
            "should_notify": False,
            "reason": "up_to_date",
            "url": html_url,
            "summary": summary,
            "md_notice": "",
            "html_notice": "",
            "text_notice": "",
        }

    notices = _build_update_notices(cur_ver, latest_ver, html_url, summary)
    should_notify = True
    reason = "new_version"

    if daily_mode:
        if cache.get("ignored_version") == latest_ver and not force:
            should_notify = False
            reason = "ignored"
        elif cache.get("notified_version") == latest_ver and cache.get("notified_date") and not force:
            prev_dt_str = str(cache.get("notified_date"))
            if prev_dt_str == today:
                should_notify = True
                reason = "same_day_repeat"
            else:
                try:
                    d_now = datetime.date.fromisoformat(today)
                    d_prev = datetime.date.fromisoformat(prev_dt_str)
                    gap = (d_now - d_prev).days
                except Exception:
                    gap = 999
                if 0 < gap < 7:
                    should_notify = False
                    reason = "throttled_7d"
                else:
                    should_notify = True
                    reason = "weekly_reminder"
        if should_notify:
            cache["notified_version"] = latest_ver
            cache["notified_date"] = today
            _save_update_cache(cache)

    return {
        "enabled": True,
        "ok": True,
        "current": cur_ver,
        "latest": latest_ver,
        "has_update": True,
        "should_notify": should_notify,
        "reason": reason,
        "url": html_url,
        "summary": summary,
        **(notices if should_notify or not daily_mode else {"md_notice": "", "html_notice": "", "text_notice": ""}),
    }


def cmd_check_update(
    daily: bool = False,
    as_json: bool = False,
    repo: str = DEFAULT_GITHUB_REPO,
    api_url: str = None,
    date_str: str = None,
    force: bool = False,
) -> int:
    """检查 GitHub 新版本；任何网络异常都返回退出码 0，绝不阻塞每日日报运行。"""
    info = check_update_info(date_str=date_str, repo=repo, api_url=api_url, force=force, daily_mode=daily)
    if as_json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0
    if daily:
        if info.get("should_notify"):
            print("【Markdown 日报头部插入行】")
            print(info["md_notice"])
            print("【HTML body 片段顶部插入块（放在 <header class=\"hero\"> 之前）】")
            print(info["html_notice"])
        return 0

    if not info.get("enabled"):
        print("ℹ️ 版本更新提醒当前已关闭（可在 01_偏好配置.md §5 改为「开启」，或加 --force 立即检查一次）。")
        return 0
    if not info.get("ok"):
        print(f"ℹ️ 暂无法连接 GitHub 检查版本更新（已静默跳过，不影响本地使用）：{info.get('error', '')}")
        return 0
    if not info.get("has_update"):
        print(f"✓ 当前已是最新版本：v{info['current']}")
        return 0
    print(f"🔔 发现新版本：v{info['latest']}（当前版本：v{info['current']}）")
    if info.get("summary"):
        print(f"  更新摘要：{info['summary']}")
    print(f"  Release 地址：{info['url']}")
    print("  安全升级步骤：先运行 `python3 求职罗盘/workspace.py --backup` 备份个人数据，再只更新脚本与文档（切勿整包覆盖个人数据区）。")
    print(f"  若暂不升级、不想在日报中收到本版提醒：`python3 求职罗盘/workspace.py --ignore-update {info['latest']}`")
    return 0


def cmd_ignore_update(ver_arg: str) -> int:
    cache = _load_update_cache()
    raw = (ver_arg or "").strip()
    if raw.lower() in ("latest", "current", "auto", ""):
        target = str(cache.get("latest_version") or "").strip()
        if not target:
            print("✗ 当前本地缓存中没有待提醒的新版本号，请显式指定版本号（例：--ignore-update 0.3.0）。")
            return 1
    else:
        sem = _parse_semver(raw)
        if not sem:
            print(f"✗ 版本号格式无效：{raw}（示例：0.3.0 或 v0.3.0）")
            return 1
        target = f"{sem[0]}.{sem[1]}.{sem[2]}"
    cache["ignored_version"] = target
    _save_update_cache(cache)
    print(f"✅ 已忽略 v{target} 的每日版本更新提醒（后续如有更高版本仍会正常提醒）。")
    return 0


def main():
    ap = argparse.ArgumentParser(description="求职罗盘 · 工作区状态与画像初始化工具")
    ap.add_argument("--status", action="store_true", help="扫描工作区并输出画像初始化状态")
    ap.add_argument("--clean-examples", action="store_true", help="归档示例日报并重置空白台账（已建档时需加 --force）")
    ap.add_argument("--force", action="store_true", help="与 --clean-examples / --init-templates / --init-from / --set-track 配合：跳过安全拦截（--clean-examples 会先自动备份）")
    ap.add_argument("--check-profile", action="store_true", help="校验画像完整性与隐私脱敏红线")
    ap.add_argument("--render-prompt", action="store_true", help="生成填好本机 ROOT 路径的每日运行提示词")
    ap.add_argument("--backup", action="store_true", help="备份个人配置、台账、日报与岗位库到 ZIP")
    ap.add_argument("--out", default=None, help="与 --backup 配合使用，指定备份 ZIP 输出路径")
    ap.add_argument("--restore", default=None, metavar="ZIP", help="从备份 ZIP 恢复个人数据")
    ap.add_argument("--doctor", action="store_true", help="一键环境与工作区全检")
    ap.add_argument("--audit", action="store_true", help="开源发布前全仓隐私与绝对路径扫描")
    ap.add_argument("--list-presets", action="store_true", help="列出内置全专业赛道预设")
    ap.add_argument("--init-from", default=None, metavar="PRESET", help="套用内置专业赛道预设（如 cs_ai / product_ops / finance_consulting / law_media）")
    ap.add_argument("--set-track", default=None, metavar="TRACK", help="切换求职轨道（先预览完整差异 → 确认 → 自动备份 → 保留已填通用项与自定义 §4 → 重写 01 §1/§3）")
    ap.add_argument("--dry-run", action="store_true", help="与 --set-track 配合使用：只预览变更，不备份不落盘")
    ap.add_argument("--yes", "-y", action="store_true", help="与 --set-track 配合使用：跳过交互确认（非交互环境自动跳过）")
    ap.add_argument("--init-templates", action="store_true", help="从公开模板 求职罗盘/templates/profile/ 初始化个人数据区 01–07（已有文件保留，需 --force 覆盖）")
    ap.add_argument("--check-update", action="store_true", help="匿名检查 GitHub 是否有新正式版 Release（网络失败静默退出 0，不阻塞日报）")
    ap.add_argument("--daily", action="store_true", help="与 --check-update 配合：启用同日缓存与 7 天防刷屏，仅在当日需提醒时输出日报横幅片段")
    ap.add_argument("--json", dest="as_json", action="store_true", help="与 --check-update 配合：输出结构化 JSON")
    ap.add_argument("--repo", default=DEFAULT_GITHUB_REPO, help=f"与 --check-update 配合：目标 GitHub 仓库（默认 {DEFAULT_GITHUB_REPO}）")
    ap.add_argument("--api-url", default=None, help="与 --check-update 配合：自定义 Release JSON 地址或本地文件路径（供镜像/测试）")
    ap.add_argument("--date", default=None, help="与 --check-update 配合：指定当日日期 YYYY-MM-DD（默认今天）")
    ap.add_argument("--ignore-update", default=None, metavar="VER", help="忽略指定版本的每日更新提醒（如 0.3.0 或 latest）")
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
    if args.set_track:
        sys.exit(cmd_set_track(args.set_track, force=args.force, dry_run=args.dry_run, yes=args.yes))
    if args.init_templates:
        sys.exit(cmd_init_templates(force=args.force))
    if args.check_update:
        sys.exit(cmd_check_update(daily=args.daily, as_json=args.as_json, repo=args.repo, api_url=args.api_url, date_str=args.date, force=args.force))
    if args.ignore_update is not None:
        sys.exit(cmd_ignore_update(args.ignore_update))
    ap.print_help()


if __name__ == "__main__":
    main()
