"""把生成片段插入 hero_stats_enhanced 插件文件（带备份 + 幂等检查）。"""
import re
import shutil
from datetime import date
from pathlib import Path

BASE = Path("C:/Users/29140/Desktop/qwe/王国保卫战Dove版/mods/local/hero_stats_enhanced")
GEN = Path(__file__).parent
STAMP = date.today().strftime("%Y%m%d")


def read(p):
    return p.read_text(encoding="utf-8")


def write(p, text):
    p.write_text(text, encoding="utf-8")


def backup(p):
    dst = p.with_suffix(p.suffix + f".bak_v149_{STAMP}")
    if not dst.exists():
        shutil.copy2(p, dst)
        print("backup:", dst.name)


def find_line(lines, pattern, start=0):
    rx = re.compile(pattern)
    for i in range(start, len(lines)):
        if rx.search(lines[i]):
            return i
    raise RuntimeError(f"not found: {pattern}")


def table_end(lines, start):
    depth = 0
    for i in range(start, len(lines)):
        line = re.sub(r'"(?:[^"\\]|\\.)*"', '""', lines[i])
        depth += line.count("{") - line.count("}")
        if depth == 0 and i > start:
            return i
    raise RuntimeError("unbalanced table")


def insert_lines(lines, at, snippet, marker):
    if any(marker in l for l in lines):
        print("  skip (already present):", marker[:50])
        return lines
    block = snippet.rstrip("\n").split("\n")
    return lines[:at] + block + lines[at:]


def patch_templates():
    p = BASE / "hero_stats_enhanced_templates.lua"
    lines = read(p).splitlines()
    snippet = read(GEN / "gen_apply.lua")
    # apply 函数插在 apply_factors 注释前
    at = find_line(lines, r"^-- 幂等：每个 apply_xxx")
    lines = insert_lines(lines, at, snippet + "\n", "local function apply_ashbite_kr6()")
    # 注册进 hero_applies
    at = find_line(lines, r"^local hero_applies = \{")
    end = table_end(lines, at)
    reg = read(GEN / "gen_register.txt")
    lines = insert_lines(lines, end, reg, "\tapply_osnir,")
    backup(p)
    write(p, "\n".join(lines) + "\n")
    print("templates.lua updated, lines:", len(lines))


def patch_config():
    p = BASE / "hero_stats_enhanced_config.lua"
    lines = read(p).splitlines()

    def insert_into(map_start_rx, snippet, marker, where="before_end"):
        nonlocal lines
        at = find_line(lines, map_start_rx)
        if where == "before_start":
            idx = at
        else:
            idx = table_end(lines, at)
        lines = insert_lines(lines, idx, snippet, marker)

    insert_into(r"^\tkey_label_map = \{", read(GEN / "gen_config.txt") + "\n",
                "\tashbite_kr6_hp_max_factor =", "before_start")
    insert_into(r"^\tkey_label_map = \{", read(GEN / "gen_zh_label.txt"),
                "\t\tashbite_kr6_hp_max_factor =")
    insert_into(r"^\tskill_desc_map = \{", read(GEN / "gen_zh_skill_desc.txt"),
                '\t["普攻伤害"] =')
    insert_into(r"^\tkey_group_map = \{", read(GEN / "gen_group.txt"),
                '\t["osnir"] = {')
    # 版本号
    lines = [l.replace('name = "英雄数值配置（开发测试版 v1.48）"',
                       'name = "英雄数值配置（开发测试版 v1.49）"')
              .replace("version = \"1.48\"", "version = \"1.49\"") for l in lines]
    backup(p)
    write(p, "\n".join(lines) + "\n")
    print("config.lua updated, lines:", len(lines))


def patch_config_en():
    p = BASE / "hero_stats_enhanced_config_en.lua"
    lines = read(p).splitlines()

    def insert_into(map_start_rx, snippet, marker):
        nonlocal lines
        at = find_line(lines, map_start_rx)
        idx = table_end(lines, at)
        lines = insert_lines(lines, idx, snippet, marker)

    insert_into(r"^key_label_map_en = \{", read(GEN / "gen_en_label.txt"),
                '\t["ashbite_kr6_hp_max_factor"] =')
    insert_into(r"^skill_desc_map_en = \{", read(GEN / "gen_en_skill_desc.txt"),
                '\t["普攻伤害"] = "Adjust')
    insert_into(r"^hero_card_en = \{", read(GEN / "gen_en_card.txt"),
                '\t["奥赛尼尔"] =')
    insert_into(r"^skill_group_en = \{", read(GEN / "gen_en_group.txt"),
                '\t["普攻伤害"] = "普攻伤害"')
    backup(p)
    write(p, "\n".join(lines) + "\n")
    print("config_en.lua updated, lines:", len(lines))


def patch_ui():
    p = BASE / "hero_stats_settings_ui.lua"
    lines = read(p).splitlines()
    at = find_line(lines, r"^local HERO_CARDS = \{")
    end = table_end(lines, at)
    lines = insert_lines(lines, end, read(GEN / "gen_cards.txt"), '\t\tprefix = "osnir_",')
    backup(p)
    write(p, "\n".join(lines) + "\n")
    print("settings_ui.lua updated, lines:", len(lines))


if __name__ == "__main__":
    patch_templates()
    patch_config()
    patch_config_en()
    patch_ui()
