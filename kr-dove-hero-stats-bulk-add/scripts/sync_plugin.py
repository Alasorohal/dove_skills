"""hero_stats_enhanced dev -> AppData / 商店修复版 目录同步（备份 + MD5 校验）。"""
import hashlib
import shutil
from datetime import date
from pathlib import Path

ROOT = Path("C:/Users/29140/Desktop/qwe/王国保卫战Dove版")
DEV = ROOT / "mods/local/hero_stats_enhanced"
TARGETS = [
    Path("C:/Users/29140/AppData/Roaming/LOVE/kingdom_rush_dove/plugins/hero_stats_enhanced"),
    ROOT / "mods/商店修复版/hero_stats_enhanced",
]
STAMP = date.today().strftime("%Y%m%d")
BK = ROOT / ".workbuddy"
SKIP_SUFFIX = (".zip",)


def md5(p):
    return hashlib.md5(p.read_bytes()).hexdigest()


def main():
    dev_files = {p.name: p for p in DEV.iterdir() if p.is_file() and not p.name.endswith(SKIP_SUFFIX)}
    for target in TARGETS:
        if not target.exists():
            print("SKIP missing target:", target)
            continue
        backup = BK / f"backup/hero_stats_enhanced_{'appdata' if 'AppData' in str(target) else 'shop'}_{STAMP}"
        backup.mkdir(parents=True, exist_ok=True)
        for p in target.iterdir():
            if p.is_file():
                shutil.copy2(p, backup / p.name)
        print("backup:", backup)

        copied = []
        for name, src in dev_files.items():
            dst = target / name
            if not dst.exists() or md5(src) != md5(dst):
                shutil.copy2(src, dst)
                copied.append(name)
        print("synced ->", target, ":", len(copied), "files")
        for n in copied:
            print("  ", n)

        bad = [n for n, s in dev_files.items() if md5(s) != md5(target / n)]
        print("MD5 mismatch:", bad if bad else "none")


if __name__ == "__main__":
    main()
