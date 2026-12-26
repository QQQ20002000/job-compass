#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""求职罗盘 · 可选消息推送适配器（零第三方依赖，默认关闭）

把当日日报（日报/YYYY-MM-DD.md）的核心摘要（标题 + 漏斗 + P0/P1 岗位列表）推送到飞书 / 企业微信 / 钉钉 / 通用 Webhook。
安全原则：Webhook URL 只通过环境变量 JOB_COMPASS_WEBHOOK_URL（或 --webhook-url）传入，严禁写入仓库文件。

用法：
  JOB_COMPASS_WEBHOOK_URL="https://..." python3 scripts/notify.py --date 2026-12-18 --provider feishu
  python3 scripts/notify.py --date 2026-12-18 --provider wecom --dry-run    # 仅打印推送内容，不发请求
"""
import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

REPO = Path(__file__).resolve().parent.parent


def _extract_update_line(lines, date_str: str) -> str:
    """提取当日日报或本地更新缓存中的新版本提醒（无更新时返回空串）。"""
    for l in lines[:15]:
        if "版本更新提醒" in l:
            s = l.lstrip("> ").strip()
            s = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1 \2", s)
            s = s.replace("**", "")
            return s
    cache_p = REPO / "求职罗盘" / ".update_cache.json"
    if cache_p.is_file():
        try:
            c = json.loads(cache_p.read_text(encoding="utf-8"))
            lat = (c.get("latest_version") or "").strip()
            cur = (REPO / "VERSION").read_text(encoding="utf-8").strip() if (REPO / "VERSION").is_file() else ""
            if (
                lat
                and c.get("notified_date") == date_str
                and c.get("notified_version") == lat
                and c.get("ignored_version") != lat
                and lat != cur
            ):
                url = c.get("html_url") or "https://github.com/QQQ20002000/job-compass/releases"
                return f"🔔 版本更新提醒：发现新版本 v{lat}（当前 v{cur}）→ {url}（升级前请先运行 --backup）"
        except Exception:
            pass
    return ""


def extract_digest(md_path: Path) -> str:
    txt = md_path.read_text(encoding="utf-8")
    lines = txt.splitlines()
    title = next((l.lstrip("# ").strip() for l in lines if l.startswith("# ")), f"求职罗盘 · {md_path.stem}")
    funnel = next((l.lstrip("> ").strip() for l in lines if "今日数据" in l), "")
    update_line = _extract_update_line(lines, md_path.stem)

    # 提取推荐表里的 P0 / P1 行
    jobs = []
    for l in lines:
        s = l.strip()
        if s.startswith("| P0 ") or s.startswith("| P1 "):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if len(cells) >= 8:
                prio, role, co, loc, _, score, _, ddl = cells[:8]
                jobs.append(f"- [{prio}｜{score}分] {co} · {role}（{loc}｜截止：{ddl}）")

    parts = [title]
    if funnel:
        parts.append(funnel)
    if jobs:
        parts.append("\n今日重点岗位：")
        parts.extend(jobs[:8])
    else:
        parts.append("\n今日无 P0/P1 新增推荐，请查看完整日报与观察池。")
    parts.append(f"\n完整交互版：日报/{md_path.stem}.html")
    if update_line:
        parts.append(f"\n{update_line}")
    return "\n".join(parts)


def build_payload(provider: str, title: str, digest: str) -> dict:
    p = provider.lower()
    if p == "feishu":
        return {"msg_type": "text", "content": {"text": digest}}
    if p == "wecom":
        return {"msgtype": "markdown", "markdown": {"content": digest}}
    if p == "dingtalk":
        return {"msgtype": "markdown", "markdown": {"title": title, "text": digest}}
    return {"title": title, "text": digest}


def main():
    ap = argparse.ArgumentParser(description="求职罗盘 · 可选 Webhook 推送")
    ap.add_argument("--date", required=True, help="日报日期 YYYY-MM-DD")
    ap.add_argument("--provider", choices=("feishu", "wecom", "dingtalk", "generic"), default="feishu")
    ap.add_argument("--webhook-url", default=None, help="Webhook 地址（默认读取环境变量 JOB_COMPASS_WEBHOOK_URL）")
    ap.add_argument("--dry-run", action="store_true", help="仅预览 payload，不发出网络请求")
    args = ap.parse_args()

    md_path = REPO / "日报" / f"{args.date}.md"
    if not md_path.exists():
        print(f"✗ 找不到日报文件：{md_path}")
        sys.exit(1)

    digest = extract_digest(md_path)
    title = digest.splitlines()[0]
    payload = build_payload(args.provider, title, digest)

    if args.dry_run:
        print("== DRY-RUN 推送预览 ==")
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        sys.exit(0)

    url = args.webhook_url or os.environ.get("JOB_COMPASS_WEBHOOK_URL", "").strip()
    if not url or not url.startswith("http"):
        print("✗ 未配置有效 Webhook 地址（请设置环境变量 JOB_COMPASS_WEBHOOK_URL 或传 --webhook-url）。")
        sys.exit(1)

    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
            print(f"✅ 推送成功（HTTP {resp.status}）：{body[:160]}")
    except Exception as e:
        print(f"✗ 推送失败：{e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
