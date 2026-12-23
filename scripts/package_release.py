#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""求职罗盘 · 发行包构建脚本（零第三方依赖）

自动读取 VERSION → 运行 tests/smoke_test.py → 打包为规范 UTF-8 ZIP（含 0x800 标志位与统一权限）→ 输出 SHA256。

用法：
  python3 scripts/package_release.py                       # 默认输出到上级目录 ../job-compass-v<VERSION>.zip
  python3 scripts/package_release.py --out dist/release.zip
  python3 scripts/package_release.py --skip-test
"""
import argparse
import hashlib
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
EXCLUDE_PARTS = {".git", "__pycache__", ".pytest_cache", ".DS_Store", ".idea", ".vscode", "backups", "dist", ".env"}
EXCLUDE_REL = {
    "求职罗盘/10_岗位库.csv",
    "求职罗盘/10_岗位库_流水.csv",
    "求职罗盘/10_岗位库看板.md",
    "求职罗盘/10_岗位库看板.html",
    "求职罗盘/每日运行提示词.local.md",
}


def should_include(path: Path) -> bool:
    rel = path.relative_to(REPO).as_posix()
    if any(part in EXCLUDE_PARTS for part in path.parts):
        return False
    if path.suffix in (".pyc", ".pyo"):
        return False
    if rel in EXCLUDE_REL:
        return False
    if rel.startswith("examples/sample_2026-12-18/"):
        return False
    if rel.startswith("求职罗盘/joblib_inbox/") and path.suffix == ".json":
        return False
    if rel.startswith("日报/") and path.name not in ("2026-12-18.md", "2026-12-18.html"):
        return False
    if rel.startswith("求职罗盘/templates/bodies/") and path.name != "2026-12-18.html":
        return False
    return True


def main():
    ap = argparse.ArgumentParser(description="求职罗盘 · 发行包构建脚本")
    ap.add_argument("--out", default=None, help="输出 ZIP 路径（默认 ../job-compass-v<VERSION>.zip）")
    ap.add_argument("--skip-test", action="store_true", help="跳过打包前冒烟测试")
    args = ap.parse_args()

    ver_file = REPO / "VERSION"
    version = ver_file.read_text(encoding="utf-8").strip() if ver_file.exists() else "0.1.0"

    if not args.skip_test:
        print(f"== 打包前冒烟校验（v{version}）==")
        r = subprocess.run([sys.executable, str(REPO / "tests" / "smoke_test.py")], cwd=REPO)
        if r.returncode != 0:
            print("✗ 冒烟测试未通过，已中止打包。")
            sys.exit(1)

    out_path = Path(args.out) if args.out else (REPO.parent / f"job-compass-v{version}.zip")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    files = sorted(p for p in REPO.rglob("*") if p.is_file() and should_include(p))
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            rel = "job-compass/" + f.relative_to(REPO).as_posix()
            zi = zipfile.ZipInfo(rel, date_time=(2026, 12, 22, 0, 0, 0))
            zi.flag_bits |= 0x800
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = (0o755 if f.suffix == ".py" else 0o644) << 16
            zf.writestr(zi, f.read_bytes())

    sha256 = hashlib.sha256(out_path.read_bytes()).hexdigest()
    print(f"✅ 已生成发行包：{out_path}（{out_path.stat().st_size / 1024:.1f} KB，共 {len(files)} 个文件）")
    print(f"   SHA256：{sha256}")


if __name__ == "__main__":
    main()
