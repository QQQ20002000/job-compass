#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
求职罗盘 · 岗位库管理（v1.0）
把每日见到的每个岗位沉淀成一张「岗位库」——历史全量、一行一个岗位、状态随时间流转（有进有出）。

数据文件（都在 求职罗盘/ 下）：
  10_岗位库.csv        主库：一行 = 一个岗位（job_key 唯一，跨天复用不重复建行）
  10_岗位库_流水.csv   进出流水：每次 进库 / 状态变更 / 出库 / 恢复 记一行（日期, job_key, 动作, 原状态->新状态, 原因）
  10_岗位库看板.md     自动看板（统计 + 近 7 日进出 + 活跃清单），勿手改
  10_岗位库看板.html   自动看板（交互版：状态筛选 / 方向 / 搜索），勿手改
  joblib_inbox/<date>.json  当日增量（由每日运行写；脚本读它合并进主库）

用法（路径按脚本位置自动定位，任意目录可执行）：
  python3 求职罗盘/joblib.py --date 2026-12-18 --apply    # 合并 inbox → 过期扫描 → 写 CSV/流水 → 重出看板 → 校验
  python3 求职罗盘/joblib.py --date 2026-12-18 --expire   # 只做过期扫描（写回主库与流水）
  python3 求职罗盘/joblib.py --check                      # 只校验（不改任何文件）
  python3 求职罗盘/joblib.py --render                     # 只重出看板（md + html）
  python3 求职罗盘/joblib.py --date 2026-12-18 --apply --inbox 某个.json

inbox JSON 结构（items 两种 op）：
{
  "date": "2026-12-18",
  "items": [
    {"op": "add", "company": "普华永道", "title": "咨询-管理咨询 冬季实习生", "code": "", "location": "深圳/北京/上海",
     "direction": "银行/咨询/ESG", "score": 70, "prio": "P2", "status": "观察",
     "deadline": "未标明", "deadline_date": "", "salary": "", "cadence": "", "source": "锦鲤求职",
     "url": "https://...", "verify": "✅", "note": "P2 上沿"},
    {"op": "update", "key": "J2026-12-17-04", "status": "已投", "note": "12-18 投递"},
    {"op": "update", "company": "凯丰投资", "title": "全球宏观实习生", "status": "已忽略", "note": "不感兴趣"}
  ]
}
字段也可直接用中文列名（公司/岗位/状态…）。add 时同公司同岗位（归一化后）视为已存在 → 自动按 update 合并。

退出码：0 = 通过；1 = 校验失败 / 数据错误（打印全部错误）。
"""
import argparse
import csv
import datetime
import html as _html
import json
import os
import re
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

HERE = Path(__file__).resolve().parent          # .../求职罗盘
ROOT = HERE.parent                              # 工作区根
MAIN = HERE / "10_岗位库.csv"
LOG = HERE / "10_岗位库_流水.csv"
BOARD_MD = HERE / "10_岗位库看板.md"
BOARD_HTML = HERE / "10_岗位库看板.html"
INBOX_DIR = HERE / "joblib_inbox"

COLS = ["job_key", "首次入库", "最近更新", "公司", "岗位", "岗位编号", "地点", "方向", "匹配度", "优先级",
        "状态", "状态变更日", "截止/窗口", "截止日期", "薪资", "节奏", "来源", "链接", "核实", "备注"]
LOG_COLS = ["日期", "job_key", "公司", "岗位", "动作", "原状态", "新状态", "原因"]

STATUSES = ["推荐中", "已投", "观察", "已忽略", "已过期", "已下线", "已剔除"]
ACTIVE = ("推荐中", "观察")            # 活跃 = 还在候选/待投视野里
OUT = ("已忽略", "已过期", "已下线", "已剔除")   # 出库 = 离开活跃
PRIOS = ("P0", "P1", "P2", "P3", "")
PREF_MD = HERE / "01_偏好配置.md"

if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from workspace import load_configured_directions as _load_cfg_dirs  # noqa: E402


def load_configured_directions():
    """复用 workspace.py 的单一方向解析入口（兼容阿拉伯/中文序号与跨专业赛道）"""
    return _load_cfg_dirs(PREF_MD)


def active_directions(rows=None):
    """返回看板展示用的有序方向列表：配置方向 + 库内已有方向 + 其他"""
    dirs = []
    for d in load_configured_directions():
        if d and d != "其他" and d not in dirs:
            dirs.append(d)
    for r in (rows or []):
        d = (r.get("方向") or "").strip()
        if d and d != "其他" and d not in dirs:
            dirs.append(d)
    dirs.append("其他")
    return dirs

FIELD = {  # inbox 英文字段 → 中文列名
    "company": "公司", "title": "岗位", "code": "岗位编号", "location": "地点", "direction": "方向",
    "score": "匹配度", "prio": "优先级", "status": "状态", "deadline": "截止/窗口",
    "deadline_date": "截止日期", "salary": "薪资", "cadence": "节奏", "source": "来源",
    "url": "链接", "verify": "核实", "note": "备注", "first_seen": "首次入库", "date": "首次入库",
}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
KEY_RE = re.compile(r"^J\d{4}-\d{2}-\d{2}-\d{2,}$")


# ---------------------------------------------------------------- IO
def read_csv(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return [dict(r) for r in csv.DictReader(f)]


def write_csv(path, cols, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else str(r.get(k))) for k in cols})
    os.replace(tmp, path)


def norm(s):
    """归一化：去空白/标点/括号，用于同公司同岗位判重"""
    return re.sub(r"[\s·（）()【】\[\]\-—–_/|，,、\"'“”‘’]+", "", (s or "")).lower()


def dkey(r):
    return norm(r.get("公司", "")) + "|" + norm(r.get("岗位", ""))


def next_key(rows, day):
    pre = "J" + day + "-"
    seq = []
    for r in rows:
        k = r.get("job_key", "")
        if k.startswith(pre):
            try:
                seq.append(int(k[len(pre):]))
            except ValueError:
                pass
    return "%s%02d" % (pre, (max(seq) + 1) if seq else 1)


# ---------------------------------------------------------------- 合并与流水
def add_log(logs, day, r, action, old, new, reason):
    row = {"日期": day, "job_key": r.get("job_key", ""), "公司": r.get("公司", ""), "岗位": r.get("岗位", ""),
           "动作": action, "原状态": old, "新状态": new, "原因": reason}
    # 同日同 key 同动作同新状态 → 幂等去重
    for x in logs:
        if all(x.get(c) == row[c] for c in ("日期", "job_key", "动作", "原状态", "新状态")):
            if reason and reason not in (x.get("原因") or ""):
                x["原因"] = ((x.get("原因") or "") + "；" + reason).strip("；")
            return
    logs.append(row)


def action_of(old, new):
    if old in ACTIVE and new in OUT:
        return "出库"
    if old in OUT and new in ACTIVE:
        return "恢复"
    return "状态变更"


def already_logged(logs, day, key, new_status):
    return any(x.get("日期") == day and x.get("job_key") == key and x.get("新状态") == new_status
               for x in logs)


def apply_item(rows, logs, it, day, errs):
    """处理一条 inbox item，返回 (动作说明, 是否新增)"""
    op = (it.get("op") or "").strip().lower()
    if op not in ("add", "update"):
        errs.append("inbox 条目 op 只能是 add / update：%r" % (it,))
        return None, False
    # 字段映射（英文或中文列名均可）
    vals = {}
    for k, v in it.items():
        col = FIELD.get(k, k if k in COLS else None)
        if col and col not in ("job_key", "首次入库", "最近更新", "状态变更日"):
            vals[col] = "" if v is None else str(v).strip()

    # 定位已有行
    idx = None
    if it.get("key"):
        idx = next((i for i, r in enumerate(rows) if r.get("job_key") == str(it["key"]).strip()), None)
        if idx is None:
            errs.append("update：找不到 job_key=%s" % it["key"])
            return None, False
    else:
        co, ti = it.get("company") or it.get("公司") or "", it.get("title") or it.get("岗位") or ""
        if not co or not ti:
            errs.append("inbox 条目缺少定位信息（key 或 company+title）：%r" % (it,))
            return None, False
        k = norm(co) + "|" + norm(ti)
        idx = next((i for i, r in enumerate(rows) if dkey(r) == k), None)
        if idx is None and op == "update":
            # 模糊兜底（仅 update）：同公司 + 标题互相包含（唯一命中才算，多个命中报歧义）
            nt = norm(ti)
            cand = [i for i, r in enumerate(rows)
                    if norm(r.get("公司", "")) == norm(co)
                    and nt and (nt in norm(r.get("岗位", "")) or norm(r.get("岗位", "")) in nt)]
            if len(cand) == 1:
                idx = cand[0]
            elif len(cand) > 1:
                errs.append("update：%s / %s 命中多行（%s），请改用 key 或写全标题"
                            % (co, ti, "、".join(rows[i]["job_key"] for i in cand)))
                return None, False

    # ---------- 新增
    if idx is None:
        if op != "add":
            errs.append("update：主库找不到岗位 %s / %s" % (it.get("company", ""), it.get("title", "")))
            return None, False
        new = {c: "" for c in COLS}
        new["job_key"] = it.get("key") or next_key(rows, day)
        first = it.get("first_seen") or it.get("date") or day
        new["首次入库"] = first
        new["最近更新"] = day
        for c in COLS:
            if c in vals:
                new[c] = vals[c]
        if not new["公司"] or not new["岗位"]:
            errs.append("add：缺少 company / title")
            return None, False
        if new["状态"] not in STATUSES:
            errs.append("add：状态非法 %r（允许：%s）" % (new["状态"], "/".join(STATUSES)))
            return None, False
        if not new["状态变更日"]:
            new["状态变更日"] = day
        rows.append(new)
        add_log(logs, day, new, "进库", "", new["状态"], new.get("备注", "") or ("入库（%s）" % first))
        return "add", True

    # ---------- 合并更新（含同岗多来源合并：保留双来源与备用链接）
    cur = rows[idx]
    old_status = cur.get("状态", "")
    want_status = vals.get("状态", "")
    changed_fields = []
    for c, v in vals.items():
        if c == "状态" or v == "":
            continue
        if c == "来源" and cur.get("来源"):
            existing_srcs = [x.strip() for x in re.split(r"[/｜|]", cur["来源"]) if x.strip()]
            new_srcs = [x.strip() for x in re.split(r"[/｜|]", v) if x.strip()]
            merged = list(existing_srcs)
            for ns in new_srcs:
                if ns not in merged:
                    merged.append(ns)
            merged_str = " / ".join(merged)
            if merged_str != cur["来源"]:
                cur["来源"] = merged_str
                changed_fields.append("来源")
            continue
        if c == "链接" and cur.get("链接") and cur["链接"] != v:
            note_cur = cur.get("备注") or ""
            alt_tag = "备用链接：" + v
            if v not in note_cur:
                cur["备注"] = (note_cur + "；" + alt_tag).strip("；")
                changed_fields.append("备用链接")
            continue
        if cur.get(c, "") != v:
            cur[c] = v
            changed_fields.append(c)
    cur["最近更新"] = day
    if want_status and want_status not in STATUSES:
        errs.append("update：状态非法 %r（job_key=%s）" % (want_status, cur.get("job_key")))
        return None, False
    # 幂等：同一天同 key 已经记过「→该状态」的流水 → 不再重复改状态（避免重跑把已过期/已投改回去）
    if want_status and want_status != cur.get("状态", ""):
        if already_logged(logs, day, cur.get("job_key", ""), want_status):
            pass
        else:
            cur["状态"] = want_status
            cur["状态变更日"] = day
            add_log(logs, day, cur, action_of(old_status, want_status), old_status, want_status,
                    it.get("note") or it.get("备注") or "")
            return "update(" + old_status + "→" + want_status + ")", False
    if changed_fields:
        # 非状态字段变化（分数/备注/链接…）：记一条轻量流水（同日同 key 幂等）
        add_log(logs, day, cur, "状态变更", cur.get("状态", ""), cur.get("状态", ""),
                "更新字段：" + "、".join(changed_fields))
    return "update", False


def expire_scan(rows, logs, day):
    """截止日期 < day 且仍活跃（推荐中/观察）→ 已过期（出库）"""
    n = 0
    for r in rows:
        dd = (r.get("截止日期") or "").strip()
        if r.get("状态") in ACTIVE and dd and DATE_RE.match(dd) and dd < day:
            old = r["状态"]
            r["状态"] = "已过期"
            r["状态变更日"] = day
            r["最近更新"] = day
            note = ("；自动过期（截止 %s）" % dd)
            if "自动过期" not in (r.get("备注") or ""):
                r["备注"] = (r.get("备注") or "") + note
            add_log(logs, day, r, "出库", old, "已过期", "截止日 %s 已过（自动过期）" % dd)
            n += 1
    return n


# ---------------------------------------------------------------- 校验
def validate(rows, logs, day=None):
    errs, warns = [], []
    seen = set()
    cfg_dirs = set(load_configured_directions()) | {"其他", ""}
    for i, r in enumerate(rows, 1):
        k = r.get("job_key", "")
        tag = "第 %d 行（%s）" % (i, k or "无 key")
        if not KEY_RE.match(k):
            errs.append("%s：job_key 格式应为 JYYYY-MM-DD-NN" % tag)
        if k in seen:
            errs.append("%s：job_key 重复" % tag)
        seen.add(k)
        if r.get("状态") not in STATUSES:
            errs.append("%s：状态非法 %r" % (tag, r.get("状态")))
        if r.get("优先级", "") not in PRIOS:
            errs.append("%s：优先级非法 %r（P0/P1/P2/P3/空）" % (tag, r.get("优先级")))
        d_val = (r.get("方向") or "").strip()
        if d_val:
            if d_val in STATUSES or d_val in ("P0", "P1", "P2", "P3") or re.match(r"^\d+(\.\d+)?$", d_val) or len(d_val) > 30 or "\n" in d_val:
                errs.append("%s：方向非法 %r（疑似填错列或长度超限）" % (tag, d_val))
            elif d_val not in cfg_dirs:
                warns.append("%s：方向 %r 未在 01_偏好配置.md §2 中登记（已按自定义方向保留）" % (tag, d_val))
        for c in ("首次入库", "最近更新", "状态变更日", "截止日期"):
            v = (r.get(c) or "").strip()
            if v and not DATE_RE.match(v):
                errs.append("%s：%s 日期格式应为 YYYY-MM-DD：%r" % (tag, c, v))
        sc = (r.get("匹配度") or "").strip()
        if sc and not re.match(r"^\d{1,3}(\.\d+)?$", sc):
            errs.append("%s：匹配度应为数字或空：%r" % (tag, sc))
        elif sc and not (0 <= float(sc) <= 100):
            errs.append("%s：匹配度超出 0–100：%r" % (tag, sc))
        u = (r.get("链接") or "").strip()
        if u and not u.startswith("http"):
            errs.append("%s：链接应为 http(s) URL：%r" % (tag, u))
    for j, x in enumerate(logs, 1):
        if x.get("job_key") not in seen and not str(x.get("job_key", "")).startswith("J"):
            warns.append("流水第 %d 行 job_key 不在主库：%r" % (j, x.get("job_key")))
    if not rows:
        warns.append("主库为空")
    if day and not DATE_RE.match(day):
        errs.append("--date 应为 YYYY-MM-DD：%r" % day)
    # 重复岗位提醒
    dk = {}
    for r in rows:
        dk.setdefault(dkey(r), []).append(r.get("job_key", ""))
    for k, v in dk.items():
        if len(v) > 1:
            warns.append("疑似同岗位多行：%s（%s）" % (k.replace("|", " / "), "、".join(v)))
    return errs, warns


# ---------------------------------------------------------------- 统计
def stats(rows):
    s = {x: 0 for x in STATUSES}
    for r in rows:
        s[r.get("状态", "")] = s.get(r.get("状态", ""), 0) + 1
    active = s["推荐中"] + s["观察"]
    out = s["已忽略"] + s["已过期"] + s["已下线"] + s["已剔除"]
    return {"total": len(rows), "active": active, "out": out, **s}


def day_moves(logs, day):
    ins = sum(1 for x in logs if x.get("日期") == day and x.get("动作") == "进库")
    outs = sum(1 for x in logs if x.get("日期") == day and x.get("动作") == "出库")
    back = sum(1 for x in logs if x.get("日期") == day and x.get("动作") == "恢复")
    chg = sum(1 for x in logs if x.get("日期") == day and x.get("动作") == "状态变更")
    return ins, outs, back, chg


def recent_days(logs, n=7):
    days = sorted({x.get("日期", "") for x in logs if x.get("日期")}, reverse=True)[:n]
    out = []
    for d in days:
        ins, outs, back, chg = day_moves(logs, d)
        out.append({"日期": d, "进库": ins, "出库": outs, "恢复": back, "状态变更": chg})
    return out


def source_health(rows):
    """按来源平台统计总见岗数与失效/剔除率（辅助识别低质量渠道）"""
    buckets = {}
    for r in rows:
        raw_src = (r.get("来源") or "").strip() or "未标明"
        srcs = [x.strip() for x in re.split(r"[/｜|]", raw_src) if x.strip()] or ["未标明"]
        st = r.get("状态", "")
        for s in srcs:
            b = buckets.setdefault(s, {"来源": s, "总计": 0, "有效": 0, "已下线": 0, "已剔除": 0})
            b["总计"] += 1
            if st in ACTIVE or st == "已投":
                b["有效"] += 1
            elif st == "已下线":
                b["已下线"] += 1
            elif st == "已剔除":
                b["已剔除"] += 1
    res = []
    for b in buckets.values():
        bad = b["已下线"] + b["已剔除"]
        b["失效剔除率"] = round(bad * 100.0 / b["总计"], 1) if b["总计"] else 0.0
        b["预警"] = "⚠️ 建议降权" if (b["总计"] >= 3 and b["失效剔除率"] >= 50.0) else "正常"
        res.append(b)
    return sorted(res, key=lambda x: (-x["总计"], x["来源"]))


# ---------------------------------------------------------------- 看板（md）
def _cell(s):
    return (s or "").replace("|", "／").replace("\n", " ").strip()


def render_md(rows, logs, day):
    st = stats(rows)
    L = []
    L.append("# 10 岗位库看板（自动生成，勿手改）")
    L.append("")
    L.append("> 数据日期：%s ｜ 由 `joblib.py` 自动重出（`--apply` / `--render`）｜ 规则见 `10_岗位库说明.md`" % day)
    L.append("")
    L.append("**在库 %d 条** ｜ 活跃 **%d**（推荐中 %d / 观察 %d）｜ 已投 %d ｜ 出库 **%d**（已过期 %d · 已下线 %d · 已剔除 %d · 已忽略 %d）"
             % (st["total"], st["active"], st["推荐中"], st["观察"], st["已投"],
                st["out"], st["已过期"], st["已下线"], st["已剔除"], st["已忽略"]))
    L.append("")
    ins, outs, back, chg = day_moves(logs, day)
    L.append("**%s 当日进出**：进 %d ｜ 出 %d ｜ 恢复 %d ｜ 状态变更 %d" % (day, ins, outs, back, chg))
    L.append("")

    L.append("## 状态分布")
    L.append("")
    L.append("| 状态 | 数量 | 含义 |")
    L.append("|---|---|---|")
    meaning = {"推荐中": "在推荐表 / 待投", "观察": "观察池（P2 或待核实）", "已投": "已投递、追踪中",
               "已忽略": "对话标记不感兴趣", "已过期": "截止日已过", "已下线": "页面下线/停招", "已剔除": "硬筛/红线/不符"}
    for s in STATUSES:
        L.append("| %s | %d | %s |" % (s, st[s], meaning[s]))
    L.append("")

    # 方向分布（活跃）
    L.append("## 活跃岗位方向分布（推荐中 + 观察）")
    L.append("")
    L.append("| 方向 | 活跃 | 推荐中 | 观察 |")
    L.append("|---|---|---|---|")
    for d in active_directions(rows):
        a = [r for r in rows if r.get("方向") == d and r.get("状态") in ACTIVE]
        L.append("| %s | %d | %d | %d |" % (d, len(a),
                                           sum(1 for r in a if r.get("状态") == "推荐中"),
                                           sum(1 for r in a if r.get("状态") == "观察")))
    L.append("")

    # 近 7 日进出
    L.append("## 近 7 个有变动的日期：进出流水")
    L.append("")
    L.append("| 日期 | 进库 | 出库 | 恢复 | 状态变更 |")
    L.append("|---|---|---|---|---|")
    for d in recent_days(logs, 7):
        L.append("| %s | %d | %d | %d | %d |" % (d["日期"], d["进库"], d["出库"], d["恢复"], d["状态变更"]))
    L.append("")
    today_logs = [x for x in logs if x.get("日期") == day]
    if today_logs:
        L.append("**%s 流水明细**（最多列 40 条）" % day)
        L.append("")
        L.append("| 动作 | 公司 | 岗位 | 原→新 | 原因 |")
        L.append("|---|---|---|---|---|")
        for x in today_logs[-40:]:
            L.append("| %s | %s | %s | %s→%s | %s |" % (
                x.get("动作", ""), _cell(x.get("公司")), _cell(x.get("岗位")),
                x.get("原状态", "") or "—", x.get("新状态", ""), _cell(x.get("原因"))[:80]))
        L.append("")

    # 推荐中清单
    L.append("## 推荐中（待投）")
    L.append("")
    if any(r.get("状态") == "推荐中" for r in rows):
        L.append("| job_key | 公司 | 岗位 | 方向 | 匹配度 | 优先级 | 截止/窗口 | 最近更新 | 备注 |")
        L.append("|---|---|---|---|---|---|---|---|---|")
        for r in sorted([r for r in rows if r.get("状态") == "推荐中"],
                        key=lambda x: (-(float(x["匹配度"]) if x.get("匹配度") else 0))):
            L.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                r["job_key"], _cell(r["公司"]), _cell(r["岗位"]), r["方向"], r["匹配度"], r["优先级"],
                _cell(r["截止/窗口"])[:28], r["最近更新"], _cell(r["备注"])[:60]))
    else:
        L.append("（无）")
    L.append("")

    # 观察池清单
    L.append("## 观察池（按分数降序）")
    L.append("")
    watch = [r for r in rows if r.get("状态") == "观察"]
    if watch:
        L.append("| job_key | 公司 | 岗位 | 方向 | 匹配度 | 截止/窗口 | 备注 |")
        L.append("|---|---|---|---|---|---|---|")
        for r in sorted(watch, key=lambda x: (-(float(x["匹配度"]) if x.get("匹配度") else -1))):
            L.append("| %s | %s | %s | %s | %s | %s | %s |" % (
                r["job_key"], _cell(r["公司"]), _cell(r["岗位"])[:40], r["方向"], r["匹配度"] or "—",
                _cell(r["截止/窗口"])[:24], _cell(r["备注"])[:70]))
    else:
        L.append("（无）")
    L.append("")
    L.append("## 已投（追踪中）")
    L.append("")
    ap = [r for r in rows if r.get("状态") == "已投"]
    if ap:
        L.append("| job_key | 公司 | 岗位 | 匹配度 | 状态变更日 | 备注 |")
        L.append("|---|---|---|---|---|---|")
        for r in ap:
            L.append("| %s | %s | %s | %s | %s | %s |" % (r["job_key"], _cell(r["公司"]), _cell(r["岗位"]),
                                                         r["匹配度"], r["状态变更日"], _cell(r["备注"])[:70]))
    else:
        L.append("（暂无）")
    L.append("")
    L.append("## 已出库（近期 20 条，全量见 CSV）")
    L.append("")
    outs_rows = [r for r in rows if r.get("状态") in OUT]
    if outs_rows:
        outs_rows = sorted(outs_rows, key=lambda x: (x.get("状态变更日") or "", x["job_key"]), reverse=True)[:20]
        L.append("| 状态 | 公司 | 岗位 | 状态变更日 | 原因/备注 |")
        L.append("|---|---|---|---|---|")
        for r in outs_rows:
            L.append("| %s | %s | %s | %s | %s |" % (r["状态"], _cell(r["公司"]), _cell(r["岗位"])[:36],
                                                   r["状态变更日"], _cell(r["备注"])[:70]))
    L.append("")
    sh = source_health(rows)
    if sh:
        L.append("## 来源平台健康度")
        L.append("")
        L.append("| 来源平台 | 累计见岗 | 活跃/已投 | 已下线 | 已剔除 | 失效/剔除率 | 状态 |")
        L.append("|---|---|---|---|---|---|---|")
        for b in sh:
            L.append("| %s | %d | %d | %d | %d | %.1f%% | %s |" % (
                _cell(b["来源"]), b["总计"], b["有效"], b["已下线"], b["已剔除"], b["失效剔除率"], b["预警"]))
        L.append("")
    L.append("---")
    L.append("")
    L.append("命令：`python3 求职罗盘/joblib.py --date %s --apply` ｜ 校验：`--check` ｜ 重出看板：`--render`" % day)
    L.append("")
    BOARD_MD.write_text("\n".join(L), encoding="utf-8")


# ---------------------------------------------------------------- 看板（html）
BOARD_SHELL = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>求职罗盘 · 岗位库看板</title>
<style>
  :root{--bg:#f3f6fc;--card:#fff;--ink:#18213a;--muted:#5d6a86;--line:#e3e9f5;--brand:#2f5fe0;--teal:#0e8a7d;--amber:#b86a09;--red:#c2304a}
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.6 -apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif}
  .wrap{max-width:1180px;margin:0 auto;padding:26px 18px 60px}
  header.hero{background:linear-gradient(135deg,#1c2b56,#2e4a94);color:#fff;border-radius:20px;padding:26px 28px;margin-bottom:16px}
  header.hero h1{margin:0 0 4px;font-size:24px;letter-spacing:-.01em}
  header.hero p{margin:0;color:#c9d6f6;font-size:13px}
  .kpis{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}
  .kpi{background:rgba(255,255,255,.12);border:1px solid rgba(255,255,255,.22);border-radius:12px;padding:8px 14px;min-width:92px}
  .kpi b{display:block;font-size:20px;line-height:1.2}
  .kpi span{font-size:11.5px;color:#c9d6f6}
  .kpi.hl{background:rgba(96,165,250,.28)}
  .bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:14px 0 10px}
  .fbtn{font:inherit;font-size:12.5px;font-weight:700;color:#3b4a6b;background:#fff;border:1px solid var(--line);border-radius:999px;padding:7px 14px;cursor:pointer}
  .fbtn[aria-pressed="true"]{background:var(--brand);border-color:var(--brand);color:#fff}
  select,input[type=search]{font:inherit;font-size:12.5px;padding:7px 10px;border:1px solid var(--line);border-radius:10px;background:#fff;color:var(--ink)}
  input[type=search]{min-width:180px;flex:1}
  .stat{margin-left:auto;font-size:12.5px;color:var(--muted);font-weight:600}
  .tablewrap{background:var(--card);border:1px solid var(--line);border-radius:16px;overflow:auto;box-shadow:0 10px 30px rgba(20,27,45,.05)}
  table{border-collapse:collapse;width:100%;font-size:12.5px}
  th,td{padding:9px 10px;text-align:left;vertical-align:top;border-bottom:1px solid #eef2fa}
  th{position:sticky;top:0;background:#f7f9fe;color:#4a5876;font-weight:700;white-space:nowrap;z-index:1}
  td.title{min-width:200px;font-weight:600}
  td.note{color:var(--muted);min-width:220px;max-width:360px}
  td.mono{white-space:nowrap;color:#6b7890;font-size:11.5px}
  tr:hover td{background:#fafcff}
  .pill{display:inline-block;padding:1px 9px;border-radius:999px;font-size:11.5px;font-weight:700;white-space:nowrap}
  .st-推荐中{background:#e7efff;color:#2348b8}
  .st-观察{background:#fff3df;color:#9a5b05}
  .st-已投{background:#e2f7f3;color:#0b7c70}
  .st-已忽略,.st-已过期,.st-已下线,.st-已剔除{background:#f1f3f8;color:#7a859a}
  .st-已过期{background:#fdecef;color:#b02a44}
  a{color:var(--brand);text-decoration:none}
  a:hover{text-decoration:underline}
  footer{margin-top:16px;color:var(--muted);font-size:12px}
  .moves{background:#fff;border:1px solid var(--line);border-radius:16px;padding:14px 18px;margin-top:16px}
  .moves h3{margin:0 0 6px;font-size:14px}
  .moves table{font-size:12px}
  @media(max-width:680px){header.hero{padding:20px}.wrap{padding:14px 10px 40px}}
</style>
</head>
<body>
<div class="wrap">
  <header class="hero">
    <h1>求职罗盘 · 岗位库看板</h1>
    <p>历史全量岗位库（有进有出）｜ 数据日期 __DAY__ ｜ 自动生成，勿手改（规则见 10_岗位库说明.md）</p>
    <div class="kpis">
      <div class="kpi"><b>__TOTAL__</b><span>在库岗位</span></div>
      <div class="kpi hl"><b>__ACTIVE__</b><span>活跃（推荐中+观察）</span></div>
      <div class="kpi"><b>__REC__</b><span>推荐中</span></div>
      <div class="kpi"><b>__WATCH__</b><span>观察</span></div>
      <div class="kpi"><b>__APPLIED__</b><span>已投</span></div>
      <div class="kpi"><b>__OUT__</b><span>出库</span></div>
      <div class="kpi"><b>__OUT_TODAY__</b><span>今日进 · 出</span></div>
    </div>
  </header>

  <div class="bar" id="bar" role="group" aria-label="状态筛选">
    <button class="fbtn" type="button" data-f="all" aria-pressed="true">全部 __TOTAL__</button>
    <button class="fbtn" type="button" data-f="推荐中" aria-pressed="false">推荐中 __REC__</button>
    <button class="fbtn" type="button" data-f="观察" aria-pressed="false">观察 __WATCH__</button>
    <button class="fbtn" type="button" data-f="已投" aria-pressed="false">已投 __APPLIED__</button>
    <button class="fbtn" type="button" data-f="out" aria-pressed="false">出库 __OUT__</button>
    <select id="dirSel" aria-label="方向筛选">
      <option value="">全部方向</option>
      __DIR_OPTIONS__
    </select>
    <input type="search" id="q" placeholder="搜公司 / 岗位 / 备注…" aria-label="搜索">
    <span class="stat" id="stat">显示 __TOTAL__ / __TOTAL__ 条</span>
  </div>

  <div class="tablewrap">
    <table id="tbl">
      <thead><tr>
        <th>job_key</th><th>公司</th><th>岗位</th><th>方向</th><th>匹配度</th><th>优先级</th>
        <th>状态</th><th>截止/窗口</th><th>首次入库</th><th>最近更新</th><th>备注</th><th>链接</th>
      </tr></thead>
      <tbody>
__ROWS__
      </tbody>
    </table>
  </div>

  <div class="moves">
    <h3>近 7 个有变动的日期 · 进出流水</h3>
    <table>
      <thead><tr><th>日期</th><th>进库</th><th>出库</th><th>恢复</th><th>状态变更</th></tr></thead>
      <tbody>
__MOVES__
      </tbody>
    </table>
  </div>

  <footer>求职罗盘 · 岗位库（求职罗盘/10_岗位库.csv + 10_岗位库_流水.csv）｜ 每日 08:05 自动更新 ｜ 状态：推荐中 / 观察 / 已投 / 已忽略 / 已过期 / 已下线 / 已剔除</footer>
</div>
<script>
(function(){
  var rows = Array.prototype.slice.call(document.querySelectorAll('#tbl tbody tr'));
  var bar = document.getElementById('bar');
  var q = document.getElementById('q');
  var dirSel = document.getElementById('dirSel');
  var stat = document.getElementById('stat');
  var OUT = ['已忽略','已过期','已下线','已剔除'];
  var active = 'all';
  function refresh(){
    var kw = (q && q.value || '').trim().toLowerCase();
    var dir = dirSel ? dirSel.value : '';
    var shown = 0;
    rows.forEach(function(tr){
      var st = tr.getAttribute('data-status') || '';
      var d = tr.getAttribute('data-dir') || '';
      var text = (tr.getAttribute('data-text') || '').toLowerCase();
      var okState = active === 'all' ? true :
        (active === 'out' ? OUT.indexOf(st) >= 0 : st === active);
      var okDir = !dir || d === dir;
      var okKw = !kw || text.indexOf(kw) >= 0;
      var show = okState && okDir && okKw;
      tr.style.display = show ? '' : 'none';
      if (show) shown++;
    });
    if (stat) stat.textContent = '显示 ' + shown + ' / ' + rows.length + ' 条';
  }
  if (bar) bar.addEventListener('click', function(e){
    var b = e.target.closest ? e.target.closest('.fbtn') : null;
    if (!b) return;
    Array.prototype.forEach.call(bar.querySelectorAll('.fbtn'), function(x){
      x.setAttribute('aria-pressed', x === b ? 'true' : 'false');
    });
    active = b.getAttribute('data-f') || 'all';
    refresh();
  });
  document.addEventListener('click', function(e){
    if (!e.target.closest || !e.target.closest('#tbl')) return;
    var tr = e.target.closest('tr');
    if (tr && e.target.classList && e.target.classList.contains('sc-ign')) {
      /* 占位：看板只读，改状态请用对话口令或 inbox */
    }
  });
  if (q) q.addEventListener('input', refresh);
  if (dirSel) dirSel.addEventListener('change', refresh);
  refresh();
})();
</script>
</body>
</html>
"""


def render_html(rows, logs, day):
    st = stats(rows)
    ins, outs, _, _ = day_moves(logs, day)
    order = {"推荐中": 0, "已投": 1, "观察": 2, "已忽略": 3, "已过期": 4, "已下线": 5, "已剔除": 6}
    srows = sorted(rows, key=lambda r: (order.get(r.get("状态", ""), 9),
                                        -(float(r["匹配度"]) if r.get("匹配度") else -1),
                                        r.get("job_key", "")))
    tb = []
    for r in srows:
        stt = r.get("状态", "")
        link = r.get("链接", "")
        a = ('<a href="%s" target="_blank" rel="noopener noreferrer">打开 ↗</a>' % _html.escape(link, quote=True)) if link else ""
        txt = " ".join([r.get("job_key", ""), r.get("公司", ""), r.get("岗位", ""), r.get("方向", ""),
                        r.get("备注", ""), r.get("地点", ""), r.get("截止/窗口", "")]).lower()
        tb.append(
            '<tr data-status="%s" data-dir="%s" data-text="%s">'
            '<td class="mono">%s</td><td>%s</td><td class="title">%s</td><td>%s</td>'
            '<td>%s</td><td>%s</td><td><span class="pill st-%s">%s</span></td>'
            '<td class="mono">%s</td><td class="mono">%s</td><td class="mono">%s</td>'
            '<td class="note">%s</td><td>%s</td></tr>' % (
                _html.escape(stt), _html.escape(r.get("方向", "")), _html.escape(txt),
                _html.escape(r.get("job_key", "")), _html.escape(r.get("公司", "")),
                _html.escape(r.get("岗位", "")), _html.escape(r.get("方向", "")),
                _html.escape(r.get("匹配度", "")), _html.escape(r.get("优先级", "")),
                _html.escape(stt), _html.escape(stt),
                _html.escape((r.get("截止/窗口") or "")[:30]), _html.escape(r.get("首次入库", "")),
                _html.escape(r.get("最近更新", "")), _html.escape((r.get("备注") or "")[:160]), a))
    mv = []
    for d in recent_days(logs, 7):
        mv.append("<tr><td>%s</td><td>%d</td><td>%d</td><td>%d</td><td>%d</td></tr>" % (
            d["日期"], d["进库"], d["出库"], d["恢复"], d["状态变更"]))
    dir_opts = "".join("<option>%s</option>" % _html.escape(d) for d in active_directions(rows))
    out = (BOARD_SHELL
           .replace("__DAY__", day)
           .replace("__TOTAL__", str(st["total"]))
           .replace("__ACTIVE__", str(st["active"]))
           .replace("__REC__", str(st["推荐中"]))
           .replace("__WATCH__", str(st["观察"]))
           .replace("__APPLIED__", str(st["已投"]))
           .replace("__OUT__", str(st["out"]))
           .replace("__OUT_TODAY__", "进 %d · 出 %d" % (ins, outs))
           .replace("__DIR_OPTIONS__", dir_opts)
           .replace("__ROWS__", "\n".join("        " + x for x in tb))
           .replace("__MOVES__", "\n".join("        " + x for x in mv)))
    BOARD_HTML.write_text(out, encoding="utf-8")


# ---------------------------------------------------------------- 周报 / 日历导出 / 台账同步
def _parse_learning_stats(start_day: str, end_day: str):
    learn_md = HERE / "06_学习进度.md"
    if not learn_md.exists():
        return {"total": 0, "done": 0, "doing": 0, "todo": 0}
    total = done = doing = todo = 0
    for line in learn_md.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) >= 6 and DATE_RE.match(cells[0]) and start_day <= cells[0] <= end_day:
            total += 1
            st = cells[5]
            if "已完成" in st:
                done += 1
            elif "进行中" in st:
                doing += 1
            else:
                todo += 1
    return {"total": total, "done": done, "doing": doing, "todo": todo}


def render_weekly(rows, logs, day: str) -> Path:
    d_end = datetime.date.fromisoformat(day)
    d_start = d_end - datetime.timedelta(days=6)
    s_day, e_day = d_start.isoformat(), d_end.isoformat()
    iso_y, iso_w, _ = d_end.isocalendar()
    out_path = ROOT / "日报" / f"周报_{iso_y}-W{iso_w:02d}.md"

    w_logs = [x for x in logs if s_day <= (x.get("日期") or "") <= e_day]
    w_in = sum(1 for x in w_logs if x.get("动作") == "进库")
    w_out = sum(1 for x in w_logs if x.get("动作") == "出库")
    w_applied = sum(1 for x in w_logs if x.get("新状态") == "已投")
    w_ignored = sum(1 for x in w_logs if x.get("新状态") == "已忽略")
    w_expired = sum(1 for x in w_logs if x.get("新状态") == "已过期")

    st = stats(rows)
    apply_rate = (w_applied * 100.0 / w_in) if w_in else 0.0
    lstat = _parse_learning_stats(s_day, e_day)
    l_rate = (lstat["done"] * 100.0 / lstat["total"]) if lstat["total"] else 0.0

    L = [
        f"# 求职罗盘 · 每周复盘周报｜{iso_y}-W{iso_w:02d}（{s_day} ~ {e_day}）",
        "",
        f"> 生成日期：{day} ｜ 由 `joblib.py --weekly` 自动聚合（数据来源：`10_岗位库.csv` + `10_岗位库_流水.csv` + `06_学习进度.md`）",
        "",
        "## 一、本周求职漏斗",
        "",
        "| 指标 | 本周数值 | 说明 |",
        "|---|---|---|",
        f"| 本周新进库岗位 | **{w_in}** 条 | 公开检索 + 投喂池合计 |",
        f"| 本周标记已投 | **{w_applied}** 条 | 投递转化率 **{apply_rate:.1f}%**（已投 / 新进库） |",
        f"| 本周出库 | **{w_out}** 条 | 其中已过期 {w_expired} 条、已忽略 {w_ignored} 条 |",
        f"| 当前全库在途 | 活跃 **{st['active']}** 条 / 累计已投 **{st['已投']}** 条 | 推荐中 {st['推荐中']} · 观察 {st['观察']} · 出库 {st['out']} |",
        "",
        "## 二、各赛道活跃与投递表现",
        "",
        "| 方向 | 累计见岗 | 推荐中 | 观察 | 已投 | 出库 | 投递占比 |",
        "|---|---|---|---|---|---|---|",
    ]
    for d in active_directions(rows):
        sub = [r for r in rows if r.get("方向") == d]
        n_tot = len(sub)
        n_rec = sum(1 for r in sub if r.get("状态") == "推荐中")
        n_wat = sum(1 for r in sub if r.get("状态") == "观察")
        n_app = sum(1 for r in sub if r.get("状态") == "已投")
        n_out = sum(1 for r in sub if r.get("状态") in OUT)
        pct = (n_app * 100.0 / n_tot) if n_tot else 0.0
        L.append(f"| {d} | {n_tot} | {n_rec} | {n_wat} | {n_app} | {n_out} | {pct:.1f}% |")

    L.extend([
        "",
        "## 三、本周学习计划执行率",
        "",
        f"- 本周登记任务：**{lstat['total']}** 个 ｜ 已完成 **{lstat['done']}** ｜ 进行中 **{lstat['doing']}** ｜ 待完成 **{lstat['todo']}** ｜ 完成率 **{l_rate:.1f}%**",
        "",
        "## 四、来源平台健康度",
        "",
        "| 来源平台 | 累计见岗 | 活跃/已投 | 已下线 | 已剔除 | 失效/剔除率 | 建议 |",
        "|---|---|---|---|---|---|---|",
    ])
    for b in source_health(rows):
        L.append(f"| {_cell(b['来源'])} | {b['总计']} | {b['有效']} | {b['已下线']} | {b['已剔除']} | {b['失效剔除率']:.1f}% | {b['预警']} |")

    L.extend([
        "",
        "## 五、下周调整建议（自动规则触发）",
        "",
    ])
    tips = []
    if w_in < 5:
        tips.append("本周新进库岗位偏少（<5 条），建议适当放宽城市/远程口径，或增加 1–2 个相邻细分赛道权重。")
    if st["推荐中"] >= 5 and w_applied == 0:
        tips.append(f"当前「推荐中」积压 {st['推荐中']} 条但本周已投为 0，建议优先清理 P0/P1 投递并回对话说 `投了 XX`。")
    if w_expired > 0:
        tips.append(f"本周有 {w_expired} 条活跃岗位过期出库，建议运行 `joblib.py --export-ics` 导入系统日历提前提醒截止日期。")
    bad_srcs = [b["来源"] for b in source_health(rows) if "降权" in b["预警"]]
    if bad_srcs:
        tips.append("以下来源平台失效/剔除率偏高，建议在后续检索中降权：" + "、".join(bad_srcs) + "。")
    if not tips:
        tips.append("本周求职节奏健康，继续保持 P0 优先投递与学习任务闭环即可。")
    for i, t in enumerate(tips, 1):
        L.append(f"{i}. {t}")
    L.append("")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(L), encoding="utf-8")
    return out_path


def _ics_escape(s: str) -> str:
    return (s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def export_ics(rows, day: str, within_days: int = 7):
    d0 = datetime.date.fromisoformat(day)
    d1 = d0 + datetime.timedelta(days=within_days)
    out_path = ROOT / "日报" / f"截止提醒_{day}.ics"
    now_stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    events = []
    for r in rows:
        if r.get("状态") not in ACTIVE:
            continue
        dd = (r.get("截止日期") or "").strip()
        if not dd or not DATE_RE.match(dd):
            continue
        dt = datetime.date.fromisoformat(dd)
        if d0 <= dt <= d1:
            dt_next = dt + datetime.timedelta(days=1)
            prio = r.get("优先级") or "活跃"
            summary = f"[{prio} 截止] {r.get('公司', '')} · {r.get('岗位', '')}"
            desc = (
                f"方向：{r.get('方向', '')}\\n"
                f"匹配度：{r.get('匹配度', '')} ｜ 地点：{r.get('地点', '')}\\n"
                f"节奏：{r.get('节奏', '')} ｜ 薪资：{r.get('薪资', '')}\\n"
                f"链接：{r.get('链接', '')}"
            )
            uid = f"{r.get('job_key', 'job')}-{dd}@job-compass"
            events.append("\r\n".join([
                "BEGIN:VEVENT",
                f"UID:{uid}",
                f"DTSTAMP:{now_stamp}",
                f"DTSTART;VALUE=DATE:{dt.strftime('%Y%m%d')}",
                f"DTEND;VALUE=DATE:{dt_next.strftime('%Y%m%d')}",
                f"SUMMARY:{_ics_escape(summary)}",
                f"DESCRIPTION:{_ics_escape(desc)}",
                "BEGIN:VALARM",
                "TRIGGER:-P1D",
                "ACTION:DISPLAY",
                f"DESCRIPTION:{_ics_escape('明天截止：' + summary)}",
                "END:VALARM",
                "END:VEVENT",
            ]))

    cal = "\r\n".join([
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//job-compass//Deadline Calendar//ZH",
        "CALSCALE:GREGORIAN",
        "X-WR-CALNAME:求职罗盘 · 投递截止提醒",
    ] + events + ["END:VCALENDAR", ""])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(cal, encoding="utf-8")
    return out_path, len(events)


def sync_ledger(rows, day: str) -> Path:
    """单账本视图：从 10_岗位库.csv 自动生成 03_岗位台账.md，消除双账本状态漂移"""
    ledger = HERE / "03_岗位台账.md"
    d0 = datetime.date.fromisoformat(day)
    cutoff_7d = (d0 - datetime.timedelta(days=7)).isoformat()

    pushed = [r for r in rows if r.get("状态") in ("推荐中", "已投") or (r.get("最近更新", "") >= cutoff_7d and r.get("状态") in ("推荐中", "已投"))]
    pushed = sorted(pushed, key=lambda r: (r.get("最近更新", ""), float(r["匹配度"]) if r.get("匹配度") else 0), reverse=True)
    rejected = [r for r in rows if r.get("状态") in ("已剔除", "已下线", "已过期", "已忽略")]
    rejected = sorted(rejected, key=lambda r: (r.get("状态变更日", ""), r.get("job_key", "")), reverse=True)[:30]
    watch = [r for r in rows if r.get("状态") == "观察"]
    watch = sorted(watch, key=lambda r: -(float(r["匹配度"]) if r.get("匹配度") else -1))

    st_map = {"推荐中": "待投", "已投": "已投"}
    L = [
        "# 03 岗位台账（已推岗位登记 · 由岗位库同步视图）",
        "",
        f"> 同步日期：{day} ｜ 由 `joblib.py --sync-ledger` 基于 `10_岗位库.csv` 自动生成（单账本模式，彻底消除 03 与 10 状态漂移）。",
        "> 规则：近 7 天已登记岗位不重复推荐（临近截止 ≤3 天可作\"截止提醒\"重提并标\"已推过\"）。",
        "",
        "## 一、已推岗位",
        "",
        "| 推荐日期 | 公司 | 岗位 | 地点 | 匹配度 | 优先级 | 截止 | 链接 | 状态 | 备注 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in pushed:
        L.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r.get("首次入库", ""), _cell(r.get("公司")), _cell(r.get("岗位")), _cell(r.get("地点")),
            r.get("匹配度", ""), r.get("优先级", ""), _cell(r.get("截止/窗口")), r.get("链接", ""),
            st_map.get(r.get("状态", ""), r.get("状态", "")), _cell(r.get("备注"))[:80]))
    L.extend([
        "",
        "## 二、已剔除 / 已出库（近期 30 条）",
        "",
        "| 日期 | 公司 | 岗位 | 剔除/出库原因 | 来源 |",
        "|---|---|---|---|---|",
    ])
    for r in rejected:
        L.append("| %s | %s | %s | %s：%s | %s |" % (
            r.get("状态变更日", ""), _cell(r.get("公司")), _cell(r.get("岗位")),
            r.get("状态", ""), _cell(r.get("备注"))[:70], _cell(r.get("来源"))))
    L.extend([
        "",
        "## 三、观察池（P2 / 待核实 / 差一点没进推荐）",
        "",
        "| 公司 | 岗位 | 匹配度 | 窗口 | 未进推荐原因 | 更新日期 |",
        "|---|---|---|---|---|---|",
    ])
    for r in watch:
        L.append("| %s | %s | %s | %s | %s | %s |" % (
            _cell(r.get("公司")), _cell(r.get("岗位")), r.get("匹配度", ""),
            _cell(r.get("截止/窗口")), _cell(r.get("备注"))[:70], r.get("最近更新", "")))
    L.append("")
    ledger.write_text("\n".join(L), encoding="utf-8")
    return ledger


# ---------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser(description="求职罗盘 · 岗位库管理")
    ap.add_argument("--date", default=None, help="数据日期 YYYY-MM-DD（默认取系统当天日期）")
    ap.add_argument("--apply", action="store_true", help="合并 inbox（若有）→ 过期扫描 → 写 CSV/流水 → 重出看板 → 校验")
    ap.add_argument("--expire", action="store_true", help="只做过期扫描（写回主库+流水）")
    ap.add_argument("--check", action="store_true", help="只校验，不写文件")
    ap.add_argument("--render", action="store_true", help="只重出看板（md + html）")
    ap.add_argument("--weekly", action="store_true", help="生成本周求职复盘周报（日报/周报_YYYY-Www.md）")
    ap.add_argument("--export-ics", action="store_true", help="导出临期活跃岗位的日历提醒文件（日报/截止提醒_YYYY-MM-DD.ics）")
    ap.add_argument("--ics-days", type=int, default=7, help="与 --export-ics 配合，导出未来 N 天内截止的岗位（默认 7）")
    ap.add_argument("--sync-ledger", action="store_true", help="从 10_岗位库.csv 自动同步生成 03_岗位台账.md（单账本防漂移）")
    ap.add_argument("--inbox", default=None, help="inbox JSON 路径（默认 求职罗盘/joblib_inbox/<date>.json）")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    day = args.date
    if not day:
        from datetime import date as _date
        day = _date.today().strftime("%Y-%m-%d")
    if not DATE_RE.match(day):
        print("ERROR: --date 应为 YYYY-MM-DD"); sys.exit(1)

    rows = read_csv(MAIN)
    logs = read_csv(LOG)

    if args.check:
        errs, warns = validate(rows, logs, day)
        st = stats(rows)
        print("== 岗位库校验 ==")
        print("  在库 %d ｜ 活跃 %d（推荐中 %d / 观察 %d）｜ 已投 %d ｜ 出库 %d ｜ 流水 %d 行"
              % (st["total"], st["active"], st["推荐中"], st["观察"], st["已投"], st["out"], len(logs)))
        for w in warns:
            print("  ⚠️ " + w)
        for e in errs:
            print("  ✗ " + e)
        if errs:
            print("校验失败：%d 项错误。" % len(errs)); sys.exit(1)
        print("校验通过 ✓")
        sys.exit(0)

    if args.render:
        render_md(rows, logs, day)
        render_html(rows, logs, day)
        print("✅ 看板已重出：%s（%d 条岗位）" % (BOARD_MD, len(rows)))
        sys.exit(0)

    if args.weekly:
        wp = render_weekly(rows, logs, day)
        print("✅ 已生成每周复盘周报：%s" % wp)
        sys.exit(0)

    if args.export_ics:
        ip, cnt = export_ics(rows, day, within_days=args.ics_days)
        print("✅ 已导出截止日历：%s（未来 %d 天内临期岗位 %d 条）" % (ip, args.ics_days, cnt))
        sys.exit(0)

    if args.sync_ledger:
        lp = sync_ledger(rows, day)
        print("✅ 已从岗位库同步台账视图：%s（共 %d 条主库记录）" % (lp, len(rows)))
        sys.exit(0)

    if args.apply or args.expire:
        errs = []
        n_add = n_upd = 0
        if args.apply:
            inbox = Path(args.inbox) if args.inbox else (INBOX_DIR / ("%s.json" % day))
            if inbox.exists():
                try:
                    data = json.loads(inbox.read_text(encoding="utf-8"))
                except Exception as e:
                    print("ERROR: inbox JSON 解析失败：%s（%s）" % (inbox, e)); sys.exit(1)
                if isinstance(data, list):
                    items = data
                elif isinstance(data, dict):
                    items = data.get("items") or []
                else:
                    print("ERROR: inbox JSON 顶层应为对象或数组：%s" % inbox); sys.exit(1)
                for it in items:
                    act, is_new = apply_item(rows, logs, it, day, errs)
                    if act == "add":
                        n_add += 1
                    elif act:
                        n_upd += 1
                    elif is_new:
                        n_add += 1
                print("  inbox：%s（条目 %d；新增 %d / 更新 %d）" % (inbox.name, len(items), n_add, n_upd))
                if errs:
                    for e in errs:
                        print("  ✗ " + e)
                    print("inbox 处理有错误，未写入。"); sys.exit(1)
            else:
                print("  （未找到 inbox：%s，跳过合并）" % inbox)

        n_exp = expire_scan(rows, logs, day)
        if n_exp:
            print("  自动过期出库：%d 条" % n_exp)

        errs, warns = validate(rows, logs, day)
        if errs:
            for e in errs:
                print("  ✗ " + e)
            print("校验失败：%d 项错误，未写入。" % len(errs)); sys.exit(1)

        write_csv(MAIN, COLS, rows)
        write_csv(LOG, LOG_COLS, logs)
        render_md(rows, logs, day)
        render_html(rows, logs, day)

        st = stats(rows)
        ins, outs, back, chg = day_moves(logs, day)
        print("== 岗位库 --" + ("apply" if args.apply else "expire") + " " + day + " ==")
        print("  进 %d ｜ 出 %d ｜ 恢复 %d ｜ 状态变更 %d" % (ins, outs, back, chg))
        print("  在库 %d ｜ 活跃 %d（推荐中 %d / 观察 %d）｜ 已投 %d ｜ 出库 %d（已过期 %d · 已下线 %d · 已剔除 %d · 已忽略 %d）"
              % (st["total"], st["active"], st["推荐中"], st["观察"], st["已投"], st["out"],
                 st["已过期"], st["已下线"], st["已剔除"], st["已忽略"]))
        for w in warns:
            print("  ⚠️ " + w)
        print("✅ 已写入：%s ｜ %s ｜ %s ｜ %s" % (MAIN.name, LOG.name, BOARD_MD.name, BOARD_HTML.name))
        sys.exit(0)

    ap.print_help()


if __name__ == "__main__":
    main()
