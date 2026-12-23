#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
求职罗盘 · 日报 HTML 生成器（v1.5）
把「每日 body 片段」套进统一样式模板，产出单文件可交互 HTML：日报/YYYY-MM-DD.html
v1.5：校验/统计新增「不感兴趣」按钮（.ignore-btn）与「已忽略」筛选视图（data-filter="ignored"）

用法（在任意目录执行均可，路径自动按脚本位置定位）：
  python3 求职罗盘/build_report.py --date 2026-12-17                # 生成日报/2026-12-17.html
  python3 求职罗盘/build_report.py --date 2026-12-17 --check        # 只校验 body 片段，不写文件
  python3 求职罗盘/build_report.py --date 2026-12-17 --body 路径 --out 路径

输入约定：
  1) 求职罗盘/templates/bodies/<date>.html   当日 body 片段（只写 .wrap 内的内容，不含 <html>/<style>/<script>）
  2) 求职罗盘/templates/shell.html           外壳（含 {{TITLE}} {{DESC}} {{CSS}} {{BODY}} {{JS}} 占位符）
  3) 求职罗盘/templates/report.css / report.js  统一样式与交互脚本（不随日期改动）

退出码：0 = 通过；1 = 校验失败（会列出全部错误，不写文件）。
"""
import argparse
import re
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

ROOT = Path(__file__).resolve().parent.parent
TPL = ROOT / "求职罗盘" / "templates"
OUT_DIR = ROOT / "日报"

REQUIRED_SECTIONS = ["jobs", "plan", "todo", "pool", "feedback"]
FORBIDDEN = [
    ("<link rel=\"stylesheet\"", "不允许外链样式表（必须单文件内联）"),
    ("<script src=", "不允许外链脚本（必须单文件内联）"),
    ("@import", "CSS 中出现 @import（必须单文件内联）"),
    ("url(http", "CSS 中出现外部 url()（必须单文件内联）"),
]


def validate_body(body: str):
    """返回 (errors, warnings, stats)"""
    errors, warnings = [], []
    stats = {}

    if "{{" in body or "}}" in body:
        errors.append("body 片段残留占位符 {{ }}")

    for sec in REQUIRED_SECTIONS:
        if f'id="{sec}"' not in body:
            errors.append(f'缺少必填区块：id="{sec}"')

    empty_day = 'data-empty="1"' in body
    jobs = re.findall(r'<article class="job [^"]*"[^>]*>', body)
    stats["jobs"] = len(jobs)
    stats["empty_day"] = empty_day

    if not empty_day:
        if not jobs:
            errors.append('未找到岗位卡 <article class="job ...">（若当日确为 0 岗的降级日报，请在 body 根层加 data-empty="1"）')
        for i, tag in enumerate(jobs, 1):
            if 'data-job-id="' not in tag:
                errors.append(f"第 {i} 张岗位卡缺少 data-job-id")
            if 'data-prio="' not in tag:
                errors.append(f"第 {i} 张岗位卡缺少 data-prio")

        # 每张岗位卡必须含：评分环、已投按钮、外链按钮
        blocks = re.split(r'(?=<article class="job )', body)
        for b in blocks[1:]:
            b = b.split("</article>")[0]
            name_m = re.search(r"<h3>(.*?)</h3>", b, re.S)
            name = re.sub(r"<[^>]+>", "", name_m.group(1)).strip()[:24] if name_m else "（无标题）"
            if 'class="score"' not in b:
                errors.append(f"岗位卡「{name}」缺少评分环 .score")
            if 'class="mark-btn"' not in b:
                errors.append(f"岗位卡「{name}」缺少「标记已投」按钮 .mark-btn")
            has_cta_link = any(
                re.search(r'class="btn[^"]*"', a_tag)
                and re.search(r'href="https?://[^"]+"', a_tag)
                and 'target="_blank"' in a_tag
                for a_tag in re.findall(r"<a\b[^>]*>", b)
            )
            if not has_cta_link:
                errors.append(f"岗位卡「{name}」缺少投递链接按钮（a.btn + 真实 http(s) 链接 + target=_blank）")

    if 'id="jobFilter"' not in body:
        errors.append('缺少筛选条 id="jobFilter"（含 3 个 class="filter-btn" 的 data-filter="all|todo|done" 按钮）')
    else:
        for f in ("all", "todo", "done"):
            if f'data-filter="{f}"' not in body:
                errors.append(f'筛选条缺少 data-filter="{f}" 按钮')
    if 'id="jobStat"' not in body:
        errors.append('缺少统计文字元素 id="jobStat"')

    plans = re.findall(r'<div class="plan(?:\s[^"]*)?">', body)
    stats["plans"] = len(plans)
    if not plans and not empty_day:
        errors.append('未找到学习任务卡 <div class="plan ...">（1–3 个任务）')
    if len(plans) > 3:
        errors.append(f"学习任务卡 {len(plans)} 个，超过 3 个上限")

    slashes = re.findall(r'class="slash"', body)
    stats["slashes"] = len(slashes)
    if not slashes:
        errors.append('缺少反馈口令元素 class="slash"（至少 1 个，点击复制）')

    stats["filter_btns"] = len(re.findall(r'class="filter-btn(?:"|\s)', body))
    stats["mark_btns"] = len(re.findall(r'class="mark-btn"', body))
    stats["ignore_btns"] = len(re.findall(r'class="ignore-btn"', body))
    stats["ignored_filter"] = 'data-filter="ignored"' in body
    stats["plans"] = len(plans)
    stats["links"] = len(re.findall(r'href="https?://', body))

    for pat, msg in FORBIDDEN:
        if pat in body:
            errors.append(msg)

    # 软性提醒
    if not re.search(r"\d{4}-\d{2}-\d{2}", body) and not empty_day:
        warnings.append("body 中未见 YYYY-MM-DD 日期字符串，请确认是否写了日期")
    if not re.search(r'截止|窗口', body):
        warnings.append("body 中未见「截止/窗口」字段")
    if not empty_day and stats["ignore_btns"] < stats["jobs"]:
        warnings.append(
            f"「不感兴趣」按钮 {stats['ignore_btns']} 个 < 岗位卡 {stats['jobs']} 张"
            "（v1.5 起每张岗位卡应含 1 个 .ignore-btn；旧版 body 可忽略本警告，脚本会自动补「已忽略」视图按钮）"
        )
    return errors, warnings, stats


def render(date: str, body: str) -> str:
    shell = (TPL / "shell.html").read_text(encoding="utf-8")
    css = (TPL / "report.css").read_text(encoding="utf-8")
    js = (TPL / "report.js").read_text(encoding="utf-8")
    title_m = re.search(r"<h1>(.*?)</h1>", body, re.S)
    h1 = re.sub(r"<[^>]+>", "", title_m.group(1)).strip() if title_m else date
    title = f"求职罗盘 · 每日实习日报｜{h1}"
    desc = f"求职罗盘 · {date} 每日实习日报：可投实习岗位推荐 + 当日学习计划 + 已剔除与观察池。"
    html = (shell
            .replace("{{TITLE}}", title)
            .replace("{{DESC}}", desc)
            .replace("{{CSS}}", css)
            .replace("{{BODY}}", body)
            .replace("{{JS}}", js))
    return html


def main():
    ap = argparse.ArgumentParser(description="求职罗盘日报 HTML 生成器")
    ap.add_argument("--date", required=True, help="YYYY-MM-DD")
    ap.add_argument("--body", default=None, help="body 片段路径（默认 求职罗盘/templates/bodies/<date>.html）")
    ap.add_argument("--out", default=None, help="输出路径（默认 日报/<date>.html）")
    ap.add_argument("--check", action="store_true", help="只校验，不写文件")
    args = ap.parse_args()

    date = args.date.strip()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        print("ERROR: --date 需为 YYYY-MM-DD"); sys.exit(1)

    body_path = Path(args.body) if args.body else (TPL / "bodies" / f"{date}.html")
    out_path = Path(args.out) if args.out else (OUT_DIR / f"{date}.html")

    if not body_path.exists():
        print(f"ERROR: 找不到 body 片段：{body_path}")
        print(f"  请先写 body 片段：{body_path}（结构见 求职罗盘/09_日报HTML规范.md）")
        sys.exit(1)

    body = body_path.read_text(encoding="utf-8").strip()
    errors, warnings, stats = validate_body(body)

    print(f"== 校验 {body_path.name} ==")
    print(f"  岗位卡 {stats['jobs']} 张 ｜ 学习任务卡 {stats['plans']} 个 ｜ 筛选按钮 {stats['filter_btns']} 个 ｜ "
          f"已投按钮 {stats['mark_btns']} 个 ｜ 不感兴趣按钮 {stats['ignore_btns']} 个 ｜ 口令 {stats['slashes']} 个 ｜ 链接 {stats['links']} 条"
          + (" ｜ 降级日报(0 岗)" if stats.get("empty_day") else ""))
    for w in warnings:
        print(f"  ⚠️ 警告：{w}")
    if errors:
        for e in errors:
            print(f"  ✗ 错误：{e}")
        print(f"校验失败：{len(errors)} 项错误，未写文件。")
        sys.exit(1)

    if args.check:
        print("校验通过（--check，不写文件）。")
        sys.exit(0)

    html = render(date, body)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")

    # 生成后再做一次成品自检
    # 注意：CSS/JS 内联代码中天然存在相邻花括号（如 "}}"? 或 "{{"），
    # 因此这里只精确匹配「未替换的模板占位符」形态：{{全大写标识符}}
    bad = []
    leftover = re.findall(r"\{\{[A-Z][A-Z0-9_]*\}\}", html)
    if leftover:
        bad.append("成品残留占位符：" + "、".join(sorted(set(leftover))[:5]))
    if "<script src=" in html or '<link rel="stylesheet"' in html:
        bad.append("成品含外部资源引用")
    if "</html>" not in html[-40:]:
        bad.append("成品未以 </html> 收尾")
    print(f"✅ 已生成：{out_path}（{len(html.encode('utf-8'))/1024:.1f} KB，单文件内联 CSS/JS）")
    if bad:
        print("  成品自检失败：" + "；".join(bad)); sys.exit(1)
    print("  成品自检：占位符已替换 ✓ ｜ 无外部依赖 ✓ ｜ HTML 收尾完整 ✓")


if __name__ == "__main__":
    main()
