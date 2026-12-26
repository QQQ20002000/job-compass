#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""求职罗盘 · 发行包构建脚本（零第三方依赖）

设计原则：**白名单打包**——只有本文件明确列出的公开文件才会进入发行包；仓库里出现的任何其他文件
（例如个人简历 PDF、.env.local、岗位库、日报、备份、临时脚本）一律默认不打包。

流程：读取 VERSION → 公开内容门禁（release_blockers：白名单/examples 预设/模板/示例/git 暂存区）→
      **强制隐私扫描**（privacy_blockers：与 `workspace.py --audit` 共用同一套扫描函数，即使 --skip-test 也照跑）→
      运行 tests/smoke_test.py（除非 --skip-test）→ 按白名单写规范 UTF-8 ZIP →
      打包后复查 ZIP 内容（post_zip_check，含隐私扫描）→ 输出 SHA256。

用法：
  python3 scripts/package_release.py                       # 默认输出到上级目录 ../job-compass-v<VERSION>.zip
  python3 scripts/package_release.py --out dist/release.zip
  python3 scripts/package_release.py --skip-test           # 只跳过功能测试；隐私扫描与门禁仍强制执行
  python3 scripts/package_release.py --list                # 只打印白名单命中文件（不打包）
"""
import argparse
import hashlib
import importlib.util
import re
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

REPO = Path(__file__).resolve().parent.parent
EXAMPLE_DATE = "2026-12-18"

# ── 白名单 1：逐条列出的公开文件 ─────────────────────────────────────────────
WHITELIST_FILES = (
    ".gitignore",
    "AGENTS.md",
    "CHANGELOG.md",
    "CLAUDE.md",
    "CONTRIBUTING.md",
    "LICENSE",
    "README.md",
    "VERSION",
    ".github/ISSUE_TEMPLATE/bug_report.md",
    ".github/ISSUE_TEMPLATE/config.yml",
    ".github/ISSUE_TEMPLATE/feature_request.md",
    ".github/PULL_REQUEST_TEMPLATE.md",
    ".github/workflows/release.yml",
    ".github/workflows/smoke.yml",
    "docs/工作原理.md",
    "docs/自动化提示词.md",
    "docs/隐私与合规.md",
    "docs/首次启动引导.md",
    "examples/README.md",
    "examples/inbox_示例.json",
    "examples/profiles/cs_ai.json",
    "examples/profiles/finance_consulting.json",
    "examples/profiles/law_media.json",
    "examples/profiles/product_ops.json",
    f"examples/sample_{EXAMPLE_DATE}/{EXAMPLE_DATE}.md",
    f"examples/sample_{EXAMPLE_DATE}/{EXAMPLE_DATE}.html",
    f"examples/sample_{EXAMPLE_DATE}/{EXAMPLE_DATE}.body.html",
    "scripts/notify.py",
    "scripts/package_release.py",
    "tests/smoke_test.py",
    "tests/eval_runner.py",
    f"日报/{EXAMPLE_DATE}.md",
    f"日报/{EXAMPLE_DATE}.html",
    "求职罗盘/00_使用说明.md",
    "求职罗盘/08_评测记录.md",
    "求职罗盘/09_日报HTML规范.md",
    "求职罗盘/10_岗位库说明.md",
    "求职罗盘/build_report.py",
    "求职罗盘/joblib.py",
    "求职罗盘/workspace.py",
    "求职罗盘/joblib_inbox/.gitkeep",
    f"求职罗盘/templates/bodies/{EXAMPLE_DATE}.html",
    "求职罗盘/templates/report.css",
    "求职罗盘/templates/report.js",
    "求职罗盘/templates/shell.html",
    # 公开模板（个人画像的空模板）：个人数据区（求职罗盘/01–07 工作副本）不打包
    "求职罗盘/templates/profile/01_偏好配置.md",
    "求职罗盘/templates/profile/02_简历档案.md",
    "求职罗盘/templates/profile/03_岗位台账.md",
    "求职罗盘/templates/profile/04_反馈日志.md",
    "求职罗盘/templates/profile/05_岗位投喂池.md",
    "求职罗盘/templates/profile/06_学习进度.md",
    "求职罗盘/templates/profile/07_日报模板.md",
)

# ── 内置赛道预设（白名单 1 的一部分）：**只**放这 4 套公开预设，逐条列出 ────────────────
# 不再用 examples/profiles/*.json 通配——用户自建的 examples/profiles/personal.json 等属个人数据，
# 默认被 .gitignore 忽略、不进发行包；这里的 4 套是唯一允许公开的预设。
BUILTIN_PRESET_RELS = (
    "examples/profiles/cs_ai.json",
    "examples/profiles/finance_consulting.json",
    "examples/profiles/law_media.json",
    "examples/profiles/product_ops.json",
)

# ── 个人数据区（绝不允许出现在发行包里；打包后复查会再次核对）─────────────────
PERSONAL_PATTERNS = (
    re.compile(r"^job-compass/求职罗盘/0[1-7]_"),
    re.compile(r"^job-compass/求职罗盘/10_岗位库(?:\.csv|_流水\.csv|看板\.md|看板\.html)$"),
    re.compile(r"^job-compass/求职罗盘/每日运行提示词\.local\.md$"),
    re.compile(r"^job-compass/求职罗盘/\.update_cache\.json$"),
    re.compile(r"^job-compass/求职罗盘/joblib_inbox/.+\.json$"),
    re.compile(r"^job-compass/日报/(?!" + re.escape(EXAMPLE_DATE) + r"\.(?:md|html)$)"),
    re.compile(r"^job-compass/求职罗盘/templates/bodies/(?!" + re.escape(EXAMPLE_DATE) + r"\.html$)"),
    re.compile(r"^job-compass/backups/"),
    re.compile(r"^job-compass/dist/"),
    re.compile(r"^job-compass/examples/profiles/(?!(?:cs_ai|finance_consulting|law_media|product_ops)\\.json$).+\\.json$"),
)
DANGEROUS_SUFFIXES = (
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".env", ".local", ".pem", ".key", ".p12", ".pfx", ".zip", ".sqlite", ".db",
)
ABS_PATH_RE = re.compile(
    r"(/Users/(?!you\b|你的名字)[A-Za-z0-9._-]+|/home/(?!you\b)[A-Za-z0-9._-]+|"
    r"[A-Z]:\\Users\\(?!you\b|你的名字)[A-Za-z0-9._-]+)"
)
TEXT_SUFFIXES = (".md", ".py", ".json", ".html", ".css", ".js", ".yml", ".yaml", ".txt", ".csv", ".gitignore")


def _load_workspace_module():
    """加载 求职罗盘/workspace.py（复用同一套隐私扫描 / git 检查函数，保证打包与 --audit 口径一致）。"""
    wp = REPO / "求职罗盘" / "workspace.py"
    spec = importlib.util.spec_from_file_location("jobcompass_workspace_for_release", wp)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _git_staged_and_tracked():
    """若 REPO 是 git 仓库根，返回 (tracked, staged) 相对路径列表；否则返回 ([], [])。"""
    try:
        r = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--show-toplevel"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    except Exception:
        return [], []
    if r.returncode != 0:
        return [], []
    try:
        top = Path(r.stdout.strip()).resolve()
    except Exception:
        return [], []
    if top != REPO.resolve():
        return [], []

    def _ls(args):
        q = subprocess.run(["git", "-C", str(REPO), "-c", "core.quotepath=false"] + args,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if q.returncode != 0:
            return []
        return [x for x in q.stdout.split("\0") if x]

    tracked = _ls(["ls-files", "-z"])
    staged = _ls(["diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR"])
    return tracked, staged


def _is_dangerous_path(rel: str) -> bool:
    """简历 / 密钥 / 备份类文件（不该被 git 暂存或提交）。"""
    low = rel.lower()
    name = rel.rsplit("/", 1)[-1].lower()
    return (
        name == ".env" or name.startswith(".env.") or name.endswith(".local") or name.endswith(".local.md")
        or any(low.endswith(sfx) for sfx in DANGEROUS_SUFFIXES)
    )


def git_staging_blockers():
    """发布前检查「实际暂存清单」：git 暂存区里若有个人数据区 / 简历密钥类文件，直接拦截。

    只读 git，不改任何东西；非 git 仓库返回空列表（并说明跳过）。
    """
    blockers = []
    tracked, staged = _git_staged_and_tracked()
    if not staged and not tracked:
        return blockers
    ws = _load_workspace_module()
    for rel in staged:
        if ws._is_personal_repo_path(rel):
            blockers.append(f"git 暂存区含个人数据区文件：{rel}（`git restore --staged -- {rel}` 撤出暂存区后再打包/提交）")
        elif _is_dangerous_path(rel) or ws._is_dangerous_commit_path(rel):
            blockers.append(f"git 暂存区含简历/密钥/备份类文件：{rel}（`git restore --staged -- {rel}`；原始简历请移到仓库目录之外）")
    return blockers


def privacy_blockers(rels=None):
    """**硬门禁**：对全部待发布文件做隐私扫描（与 `workspace.py --audit` 同一函数 public_privacy_findings）。

    无论是否 --skip-test 都会执行；发现手机号/邮箱/身份证号/微信号/住址/本机路径/READY 模板即拒绝打包。
    """
    ws = _load_workspace_module()
    rels = list(rels if rels is not None else whitelist_paths()[0])
    blockers = []
    for rel in rels:
        p = REPO / rel
        if not p.is_file():
            continue
        if not (p.suffix.lower() in (".md", ".py", ".json", ".html", ".css", ".js", ".yml", ".yaml", ".txt", ".csv", ".gitignore") or p.name.lower() == ".gitignore"):
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        for e in ws.public_privacy_findings(rel, txt):
            blockers.append(f"隐私扫描未通过 · {e}")
    return blockers


def whitelist_paths():
    """返回白名单命中的实际文件（相对仓库根 POSIX 路径，排序），并给出缺失项与未命中项。"""
    rels = []
    missing = []
    for rel in WHITELIST_FILES:
        if (REPO / rel).is_file():
            rels.append(rel)
        else:
            missing.append(rel)
    return sorted(set(rels)), missing


def extra_files_in_tree(whitelist_rel=None):
    """仓库内存在、但**不在**白名单里的文件（只用于提示，不打包）。"""
    wl = set(whitelist_rel if whitelist_rel is not None else whitelist_paths()[0])
    skip_parts = {".git", "__pycache__", ".pytest_cache", ".DS_Store", "backups", "dist"}
    extras = []
    for p in sorted(REPO.rglob("*")):
        if not p.is_file() or any(part in skip_parts for part in p.parts):
            continue
        rel = p.relative_to(REPO).as_posix()
        if rel not in wl:
            extras.append(rel)
    return extras


def release_blockers():
    """发行包硬门禁：检查公开模板 / 公开示例是否干净、完整。

    个人数据区（求职罗盘/01–07、10_岗位库*、用户日报、备份等）不在白名单里，不会被打包；
    这里只检查「要发出去的公开文件」本身没有残留个人内容或缺失。
    """
    blockers = []
    # 1) 公开画像模板：必须存在、为 EXAMPLE 状态、不得带 READY 标记或本机路径
    for rel in WHITELIST_FILES:
        if not rel.startswith("求职罗盘/templates/profile/"):
            continue
        p = REPO / rel
        if not p.is_file():
            blockers.append(f"缺少公开画像模板：{rel}")
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        if "PROFILE_STATUS: READY" in txt:
            blockers.append(f"{rel} 被写成了个人画像（PROFILE_STATUS: READY）—— 公开模板必须是 EXAMPLE")
        if "PROFILE_STATUS: EXAMPLE" not in txt and p.name.startswith(("01_", "02_")):
            blockers.append(f"{rel} 缺少 PROFILE_STATUS: EXAMPLE 标记")
        m = ABS_PATH_RE.search(txt)
        if m:
            blockers.append(f"{rel} 含本机绝对路径：{m.group(0)}")

    # 2) 公开示例三件套 + 归档目录必须齐全（解压后即可自测 build_report.py）
    for rel in (
        f"日报/{EXAMPLE_DATE}.md",
        f"日报/{EXAMPLE_DATE}.html",
        f"求职罗盘/templates/bodies/{EXAMPLE_DATE}.html",
        f"examples/sample_{EXAMPLE_DATE}/{EXAMPLE_DATE}.md",
        f"examples/sample_{EXAMPLE_DATE}/{EXAMPLE_DATE}.html",
        f"examples/sample_{EXAMPLE_DATE}/{EXAMPLE_DATE}.body.html",
    ):
        if not (REPO / rel).is_file():
            blockers.append(f"缺少示例日报文件：{rel}（请从 examples/sample_{EXAMPLE_DATE}/ 或 git 恢复）")

    # 3) 白名单内的其他文件必须存在（防止改名/误删导致发行包缺件）
    _rels, missing = whitelist_paths()
    for rel in missing:
        if rel.startswith("求职罗盘/templates/profile/") or rel in (
            f"日报/{EXAMPLE_DATE}.md", f"日报/{EXAMPLE_DATE}.html",
            f"求职罗盘/templates/bodies/{EXAMPLE_DATE}.html",
            f"examples/sample_{EXAMPLE_DATE}/{EXAMPLE_DATE}.md",
            f"examples/sample_{EXAMPLE_DATE}/{EXAMPLE_DATE}.html",
            f"examples/sample_{EXAMPLE_DATE}/{EXAMPLE_DATE}.body.html",
        ):
            continue  # 上面已单独报告
        blockers.append(f"缺少白名单文件：{rel}")
    # 4) git 暂存区：实际暂存清单里出现个人数据区 / 简历密钥类文件 → 拦截
    blockers.extend(git_staging_blockers())
    return blockers


def post_zip_check(zip_path, allowed_rels):
    """打包后复查最终 ZIP：任何不在白名单、属于个人数据区、含 READY 画像或本机路径的条目都判失败。"""
    problems = []
    allowed = {"job-compass/" + r for r in allowed_rels}
    _ws = _load_workspace_module()
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
        for name in names:
            if name.endswith("/"):
                problems.append(f"ZIP 内含目录条目：{name}")
                continue
            if not name.startswith("job-compass/"):
                problems.append(f"ZIP 条目不在 job-compass/ 根下：{name}")
                continue
            if name not in allowed:
                problems.append(f"ZIP 内含白名单之外的文件：{name}")
            for pat in PERSONAL_PATTERNS:
                if pat.search(name):
                    problems.append(f"ZIP 内含个人数据区文件：{name}")
            low = name.lower()
            if any(low.endswith(sfx) for sfx in DANGEROUS_SUFFIXES) or Path(name).name.startswith(".env"):
                problems.append(f"ZIP 内含高风险类型文件：{name}")
            if name.lower().endswith((".md", ".py", ".json", ".html", ".txt", ".yml", ".yaml")):
                txt = zf.read(name).decode("utf-8", errors="ignore")
                # 只有公开画像模板（01–07 空模板）才检查 READY 标记；文档/脚本里提到这个字样是正常的
                if "/templates/profile/" in name and "PROFILE_STATUS: READY" in txt:
                    problems.append(f"ZIP 内公开画像模板带个人画像标记（READY）：{name}")
                # 与 --audit 同一套隐私扫描（手机号/邮箱/身份证号/微信号/住址/本机路径/READY 模板）
                rel_no_root = name[len("job-compass/"):] if name.startswith("job-compass/") else name
                for e in _ws.public_privacy_findings(rel_no_root, txt):
                    problems.append(f"ZIP 内隐私风险 · {e}")
    if not any(n.endswith("/VERSION") for n in names):
        problems.append("ZIP 缺少 job-compass/VERSION")
    if not any(n.endswith("/求职罗盘/workspace.py") for n in names):
        problems.append("ZIP 缺少 job-compass/求职罗盘/workspace.py")
    return problems, names


def main():
    ap = argparse.ArgumentParser(description="求职罗盘 · 发行包构建脚本（白名单打包）")
    ap.add_argument("--out", default=None, help="输出 ZIP 路径（默认 ../job-compass-v<VERSION>.zip）")
    ap.add_argument("--skip-test", action="store_true", help="跳过打包前冒烟测试（隐私扫描与门禁仍强制执行）")
    ap.add_argument("--list", action="store_true", help="只打印白名单命中文件并退出（不打包）")
    args = ap.parse_args()

    ver_file = REPO / "VERSION"
    version = ver_file.read_text(encoding="utf-8").strip() if ver_file.exists() else "0.1.0"

    allowed_rels, missing = whitelist_paths()
    if args.list:
        print(f"== 发行包白名单（共 {len(allowed_rels)} 个文件，v{version}）==")
        for rel in allowed_rels:
            print("  " + rel)
        extras = extra_files_in_tree(allowed_rels)
        if extras:
            print(f"\n（另有 {len(extras)} 个不在白名单里的文件不会被打包，例如：{extras[0]}）")
        return

    blockers = release_blockers()
    if blockers:
        print("✗ 发行包门禁未通过，拒绝打包：")
        for b in blockers:
            print("  - " + b)
        sys.exit(1)

    # 强制隐私扫描：无论是否 --skip-test 都执行（与 --audit 共用 public_privacy_findings）
    pblocks = privacy_blockers(allowed_rels)
    if pblocks:
        print(f"✗ 发布内容隐私扫描未通过（共 {len(pblocks)} 项），拒绝打包：")
        for b in pblocks[:30]:
            print("  - " + b)
        if len(pblocks) > 30:
            print(f"  …（另有 {len(pblocks) - 30} 项）")
        sys.exit(1)
    print(f"  ✓ 发布内容隐私扫描通过（{len(allowed_rels)} 个待发布文件）")

    if not args.skip_test:
        print(f"== 打包前冒烟校验（v{version}）==")
        r = subprocess.run([sys.executable, str(REPO / "tests" / "smoke_test.py")], cwd=REPO)
        if r.returncode != 0:
            print("✗ 冒烟测试未通过，已中止打包。")
            sys.exit(1)

    out_path = Path(args.out) if args.out else (REPO.parent / f"job-compass-v{version}.zip")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    files = [REPO / rel for rel in allowed_rels]
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            rel = "job-compass/" + f.relative_to(REPO).as_posix()
            zi = zipfile.ZipInfo(rel, date_time=(2026, 12, 25, 0, 0, 0))
            zi.flag_bits |= 0x800
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = (0o755 if f.suffix == ".py" else 0o644) << 16
            with zf.open(zi, "w") as dst:
                dst.write(f.read_bytes())

    problems, names = post_zip_check(out_path, allowed_rels)
    if problems:
        out_path.unlink(missing_ok=True)
        print("✗ 打包后复查未通过，已删除产物：")
        for p in problems[:20]:
            print("  - " + p)
        sys.exit(1)

    skipped = extra_files_in_tree(allowed_rels)
    sha256 = hashlib.sha256(out_path.read_bytes()).hexdigest()
    print(f"✅ 已生成发行包：{out_path}（{out_path.stat().st_size / 1024:.1f} KB，共 {len(names)} 个文件，全部命中白名单）")
    print(f"   SHA256：{sha256}")
    if skipped:
        print(f"   已自动跳过 {len(skipped)} 个不在白名单里的文件（不打包），例如：{skipped[0]}")


if __name__ == "__main__":
    main()
