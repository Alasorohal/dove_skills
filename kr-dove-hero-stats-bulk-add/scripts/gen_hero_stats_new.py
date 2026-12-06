"""为 hero_stats_enhanced 生成 15 位新英雄的 apply / config / UI 片段。"""
import re
from pathlib import Path

ROOT = Path("C:/Users/29140/Desktop/qwe/王国保卫战Dove版")
GAME = ROOT / "KingdomRushDove"
HEROES = GAME / "kr1/heroes"
PLUGIN = ROOT / "mods/local/hero_stats_enhanced"
OUT = Path(__file__).parent

NAMES = [
    "ashbite", "gerald_kr6", "zefira", "bolin_kr6", "connor", "myriath",
    "malik_kr6", "rhodes", "drakkan", "ignus_kr6", "oni_kr6", "illiana",
    "osnir", "princess", "murglun",
]

# 现有 apply_ashbite 实际改的是 hero_dragon（初代火龙）；本体 hero_ashbite 是另一位英雄，
# 用独立前缀避免与既有 ashbite_* 配置键冲突。
PREFIX = {"ashbite": "ashbite_kr6_"}

STRINGS = (GAME / "_assets/kr1-desktop/strings/zh-Hans.lua").read_text(encoding="utf-8")
STRINGS_EN = (GAME / "_assets/kr1-desktop/strings/en.lua").read_text(encoding="utf-8")
NUM = r"-?\d+(?:\.\d+)?"
ARR = r"\{[^{}]*\}"


def arr_val(s):
    nums = re.findall(NUM, s)
    return [int(x) if "." not in x else float(x) for x in nums]


def is_int_array(v):
    return all(float(x).is_integer() for x in v)


def lua_arr(v):
    def f(x):
        if float(x).is_integer():
            return str(int(x))
        s = f"{x:.4f}".rstrip("0").rstrip(".")
        return s
    return "{" + ", ".join(f(x) for x in v) + "}"


def i18n_name(hero, suffix="NAME", en=False):
    up = hero.upper()
    src = STRINGS_EN if en else STRINGS
    for key in (f"HERO_{up}_{suffix}", f"HERO_{up.replace('_KR6','')}_{suffix}"):
        m = re.search(rf"^\s*{re.escape(key)}\s*=\s*\"([^\"]+)\"", src, re.M)
        if m:
            return m.group(1)
    return hero.replace("_", " ").title()


def hero_meta(hero):
    p = HEROES / f"hero_{hero}" / "init.lua"
    t = p.read_text(encoding="utf-8")
    thumb = re.search(r'thumb_image\s*=\s*"([^"]+)"', t)
    order = re.search(r"room_special_order\s*=\s*\{([^}]*)\}", t)
    tags = re.findall(r'"([^"]+)"', order.group(1)) if order else []
    return thumb.group(1) if thumb else "", tags


def skill_names(hero, tags):
    """返回 tag -> (中文名, 本体 skill key)。skill key 从 DESC 的 skills.<key> 引用反推。"""
    up = hero.upper()
    out = {}
    for tag in tags:
        for prefix in (f"HERO_ROOM_{up}_{tag}", f"HERO_ROOM_{up.replace('_KR6','')}_{tag}"):
            m = re.search(rf"^\s*{re.escape(prefix)}_NAME\s*=\s*\"([^\"]+)\"", STRINGS, re.M)
            if not m:
                continue
            name = m.group(1)
            en_name = tag.replace("_", " ").title()
            for en_prefix in (f"HERO_ROOM_{up}_{tag}", f"HERO_ROOM_{up.replace('_KR6','')}_{tag}"):
                em = re.search(rf"^\s*{re.escape(en_prefix)}_NAME\s*=\s*\"([^\"]+)\"", STRINGS_EN, re.M)
                if em:
                    en_name = em.group(1)
                    break
            desc = re.search(rf"^\s*{re.escape(prefix)}_DESC\s*=\s*\"([^\"]+)\"", STRINGS, re.M)
            refs = re.findall(r"skills\.(\w+)", desc.group(1)) if desc else []
            out[tag.lower()] = (name, refs[0] if refs else None, en_name)
            break
    return out


def hero_block(hero):
    text = (HEROES / f"hero_{hero}/templates.lua").read_text(encoding="utf-8")
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines)
                  if re.match(rf'\s*tt\s*=\s*RT\("hero_{re.escape(hero)}"', l)), None)
    if start is None:
        raise RuntimeError(f"hero template block not found: {hero}")
    end = next((i for i in range(start + 1, len(lines)) if "tt = RT(" in lines[i]), len(lines))
    return "\n".join(lines[start:end])


def parse_hero(hero):
    b = hero_block(hero)
    data = {"ls": {}, "skills": {}, "attacks": [], "timed": [], "comps": {}, "speed": 90, "dead": 15}
    for m in re.finditer(rf"tt\.hero\.level_stats\.(\w+)\s*=\s*({ARR})", b):
        data["ls"][m.group(1)] = arr_val(m.group(2))
    for m in re.finditer(rf"tt\.hero\.skills\.(\w+)\.(\w+)\s*=\s*({ARR}|{NUM})", b):
        k, f, v = m.group(1), m.group(2), m.group(3)
        if f in {"xp_gain", "xp_level_steps", "disabled", "active", "level", "damage_type"}:
            continue
        data["skills"].setdefault(k, {})[f] = arr_val(v) if v.startswith("{") else (
            int(v) if "." not in v else float(v))
    for m in re.finditer(rf"tt\.(melee|ranged)\.attacks\[(\d+)\]\.(cooldown|min_range|max_range)\s*=\s*({NUM})", b):
        kind, idx, f, v = m.group(1), int(m.group(2)), m.group(3), m.group(4)
        if idx == 1:
            data["attacks"].append((kind, f, float(v) if "." in v else int(v)))
    for m in re.finditer(rf"tt\.timed_attacks\.list\[(\d+)\]\.cooldown\s*=\s*({NUM})", b):
        data["timed"].append((int(m.group(1)), float(m.group(2)) if "." in m.group(2) else int(m.group(2))))
    for m in re.finditer(rf"tt\.(\w+)\.cooldown\s*=\s*({NUM})", b):
        data["comps"][m.group(1)] = float(m.group(2)) if "." in m.group(2) else int(m.group(2))
    for m in re.finditer(rf"tt\.motion\.max_speed\s*=\s*({NUM})", b):
        data["speed"] = float(m.group(1)) if "." in m.group(1) else int(m.group(1))
    for m in re.finditer(rf"tt\.health\.dead_lifetime\s*=\s*({NUM})", b):
        data["dead"] = float(m.group(1)) if "." in m.group(1) else int(m.group(1))
    return data


LABELS = {
    "hp_max": "生命值倍率", "armor": "护甲倍率", "speed": "移动速度", "dead_lifetime": "复活时间(秒)",
    "melee_damage_min": "近战最低伤害倍率", "melee_damage_max": "近战最高伤害倍率",
    "ranged_damage_min": "远程最低伤害倍率", "ranged_damage_max": "远程最高伤害倍率",
    "melee_cooldown": "近战冷却(秒)", "ranged_cooldown": "远程冷却(秒)",
    "ranged_min_range": "远程最小射程", "ranged_max_range": "远程最大射程",
}
EN_LABELS = {
    "hp_max": "HP Multiplier", "armor": "Armor Multiplier", "speed": "Move Speed",
    "dead_lifetime": "Revive Time (s)", "melee_damage_min": "Melee Min Damage %",
    "melee_damage_max": "Melee Max Damage %", "ranged_damage_min": "Ranged Min Damage %",
    "ranged_damage_max": "Ranged Max Damage %", "melee_cooldown": "Melee Cooldown (s)",
    "ranged_cooldown": "Ranged Cooldown (s)", "ranged_min_range": "Ranged Min Range",
    "ranged_max_range": "Ranged Max Range", "cooldown": "Cooldown (s)",
    "damage_min": "Min Damage %", "damage_max": "Max Damage %", "damage": "Damage %",
    "duration": "Duration %", "stun_duration": "Stun Duration %", "dps": "DPS %",
    "slow_factor": "Slow Factor %", "count": "Count", "extra_count": "Extra Count",
}
FIELD_ZH = {
    "damage_min": "最低伤害倍率", "damage_max": "最高伤害倍率", "damage": "伤害倍率",
    "dps": "每秒伤害倍率", "duration": "持续倍率", "stun_duration": "眩晕时长倍率",
    "cooldown": "冷却(秒)", "slow_factor": "减速倍率", "count": "数量", "extra_count": "额外数量",
    "shot_count": "发射数", "explosions": "爆炸数", "min_targets": "最小目标数",
    "max_targets": "最大目标数", "radius": "范围", "damage_radius": "伤害范围",
    "heal_ptg": "治疗比例", "hp_pctg": "生命比例", "armor_inc": "护甲加成倍率",
    "chance": "触发概率", "damage_factor": "伤害倍率", "speed": "速度",
    "range": "射程", "shot_count": "射击数", "duration": "持续(秒)",
    "devour_chance": "吞噬概率", "bonus": "加成倍率", "damage_cap": "伤害上限倍率",
    "health_inc": "生命加成", "duration_inc": "持续加成", "splash_damage_min": "溅射最低伤害倍率",
    "splash_damage_max": "溅射最高伤害倍率", "initial_stun_radius": "初始眩晕范围",
    "splash_radius": "溅射范围", "area_damage": "范围伤害", "area_damage_radius": "范围伤害半径",
    "area_cooldown": "范围伤害间隔(秒)", "area_min_count": "范围最小数量",
    "hp_ptg": "生命比例", "spiked_armor": "反伤倍率", "armor_inc": "护甲加成倍率",
}


def fmt_num(v):
    if isinstance(v, int) or float(v).is_integer():
        return str(int(v))
    return f"{v:.4f}".rstrip("0").rstrip(".")


def gen_hero(hero):
    d = parse_hero(hero)
    p = PREFIX.get(hero, hero + "_")
    fname = p[:-1]
    thumb, tags = hero_meta(hero)
    names = skill_names(hero, tags)
    zh = i18n_name(hero) + ("（6代）" if hero == "ashbite" else "")
    en = i18n_name(hero, en=True) + (" (KR6)" if hero == "ashbite" else "")
    skill_keys = list(d["skills"].keys())
    skill_group, skill_group_en = {}, {}
    # 优先用 DESC 里的 skills.<key> 引用精确定位；剩下的按 room_special_order 顺序补位
    used = set()
    used_tags = set()
    for tag, (name, ref, en_name) in names.items():
        if ref in skill_keys and ref not in used:
            skill_group[ref] = name
            skill_group_en[name] = en_name
            used.add(ref)
            used_tags.add(tag)
    unused_tags = [(name, ref, en_name) for tag, (name, ref, en_name) in names.items() if tag not in used_tags]
    for k in skill_keys:
        if k in skill_group:
            continue
        if unused_tags:
            name, _, en_name = unused_tags.pop(0)
            skill_group[k] = name
            skill_group_en[name] = en_name
        else:
            skill_group[k] = k.replace("_", " ").title()
            skill_group_en[skill_group[k]] = k.replace("_", " ").title()

    cfg, zh_label, zh_desc, zh_group, en_label, en_desc = [], [], [], [], [], []
    lua = [f"\n-- ======== {zh} ========", f"local function apply_{fname}()",
           f'\tlocal hero = E:get_template("hero_{hero}")',
           "\tif not hero then return end"]

    # level stats
    ls_fields = ["hp_max", "armor", "melee_damage_min", "melee_damage_max", "ranged_damage_min", "ranged_damage_max"]
    for f in ls_fields:
        if f not in d["ls"]:
            continue
        v = d["ls"][f]
        key = p + f + "_factor"
        cfg.append(f"\t{key} = 1.0,")
        zh_label.append(f'\t\t{key} = "{LABELS[f]}",')
        en_label.append(f'\t["{key}"] = "{EN_LABELS[f]}",')
        lua.append(f"\tlocal orig_{f} = {lua_arr(v)}")

    loops = [f for f in ls_fields if f in d["ls"]]
    if loops:
        lua.append("\tfor i = 1, 10 do")
        for f in loops:
            floor = "math.floor(" if is_int_array(d["ls"][f]) else ""
            close = ")" if floor else ""
            lua.append(f"\t\torig_{f}[i] = {floor}orig_{f}[i] * config.{p}{f}_factor{close}")
        lua.append("\tend")
        lua.append("\tif hero.hero and hero.hero.level_stats then")
        for f in loops:
            lua.append(f"\t\thero.hero.level_stats.{f} = orig_{f}")
        lua.append("\tend")

    # basic scalar
    for f, val in (("speed", d["speed"]), ("dead_lifetime", d["dead"])):
        key = p + f
        cfg.append(f"\t{key} = {fmt_num(val)},")
        zh_label.append(f'\t\t{key} = "{LABELS[f]}",')
        en_label.append(f'\t["{key}"] = "{EN_LABELS[f]}",')
    lua.append(f"\tif hero.motion then hero.motion.max_speed = config.{p}speed end")
    lua.append(f"\tif hero.health then hero.health.dead_lifetime = config.{p}dead_lifetime end")

    groups = [("\t\t{ \"基础属性\", { " + ", ".join(f'"{p}{f}_factor"' for f in ["hp_max", "armor"] if f in d["ls"])
               + (f', "{p}speed", "{p}dead_lifetime"' if True else "") + " } },")]

    # attacks
    atk_keys = []
    for kind, f, v in d["attacks"]:
        key = p + kind + "_" + f
        cfg.append(f"\t{key} = {fmt_num(v)},")
        zh_label.append(f'\t\t{key} = "{LABELS[kind + "_" + f]}",')
        en_label.append(f'\t["{key}"] = "{EN_LABELS.get(kind + "_" + f, f.replace("_", " ").title())}",')
        atk_keys.append(key)
        idx = 1
        lua.append(f"\tif hero.{kind} and hero.{kind}.attacks[{idx}] then")
        lua.append(f"\t\thero.{kind}.attacks[{idx}].{f} = config.{key}")
        lua.append("\tend")
    if atk_keys:
        groups.append("\t\t{ \"普攻\", { " + ", ".join(f'"{k}"' for k in atk_keys) + " } },")

    damage_keys = [p + f + "_factor" for f in ["melee_damage_min", "melee_damage_max", "ranged_damage_min", "ranged_damage_max"] if f in d["ls"]]
    if damage_keys:
        groups.append("\t\t{ \"普攻伤害\", { " + ", ".join(f'"{k}"' for k in damage_keys) + " } },")

    # skills
    for sk, fields in d["skills"].items():
        gname = skill_group.get(sk, sk)
        keys = []
        for f, v in fields.items():
            is_arr = isinstance(v, list)
            suffix = "_factor" if is_arr else ""
            key = p + sk + "_" + f + suffix
            cfg.append(f"\t{key} = {fmt_num(1.0) if is_arr else fmt_num(v)},")
            zh_field = FIELD_ZH.get(f, f.replace("_", " "))
            if is_arr and "倍率" not in zh_field:
                if f == "cooldown":
                    zh_field = "冷却倍率"
                elif f == "duration":
                    zh_field = "持续倍率"
                else:
                    zh_field = zh_field + "倍率"
            zh_label.append(f'\t\t{key} = "{gname}·{zh_field}",')
            en_label.append(f'\t["{key}"] = "{gname} {EN_LABELS.get(f, f.replace("_", " ").title())}{" %" if is_arr else ""}",')
            keys.append(key)
            if is_arr:
                lua.append(f"\tlocal orig_{sk}_{f} = {lua_arr(v)}")
        arr_fields = [f for f, v in fields.items() if isinstance(v, list)]
        if arr_fields:
            lua.append("\tif hero.hero and hero.hero.skills." + sk + " then")
            lua.append("\t\tlocal s = hero.hero.skills." + sk)
            for f in arr_fields:
                floor = "math.floor(" if is_int_array(fields[f]) else ""
                close = ")" if floor else ""
                lua.append(f"\t\tfor i = 1, {len(fields[f])} do")
                lua.append(f"\t\t\torig_{sk}_{f}[i] = {floor}orig_{sk}_{f}[i] * config.{p}{sk}_{f}_factor{close}")
                lua.append("\t\tend")
            for f in arr_fields:
                lua.append(f"\t\ts.{f} = orig_{sk}_{f}")
            for f, v in fields.items():
                if not isinstance(v, list):
                    lua.append(f"\t\ts.{f} = config.{p}{sk}_{f}")
            lua.append("\tend")
        else:
            lua.append("\tif hero.hero and hero.hero.skills." + sk + " then")
            lua.append("\t\tlocal s = hero.hero.skills." + sk)
            for f, v in fields.items():
                lua.append(f"\t\ts.{f} = config.{p}{sk}_{f}")
            lua.append("\tend")
        if keys:
            groups.append(f'\t\t{{ "{gname}", {{ ' + ", ".join(f'"{k}"' for k in keys) + " } },")
        zh_group.append(f'\t["{hero}"] = {{')  # placeholder, rebuilt below

    # timed / component cooldowns
    cd_keys = []
    for idx, v in d["timed"]:
        key = p + f"timed_{idx}_cooldown"
        cfg.append(f"\t{key} = {fmt_num(v)},")
        zh_label.append(f'\t\t{key} = "技能{idx}冷却(秒)",')
        en_label.append(f'\t["{key}"] = "Skill {idx} Cooldown (s)",')
        cd_keys.append(key)
        lua.append(f"\tif hero.timed_attacks and hero.timed_attacks.list[{idx}] then")
        lua.append(f"\t\thero.timed_attacks.list[{idx}].cooldown = config.{key}")
        lua.append("\tend")
    for comp, v in d["comps"].items():
        if comp in {"regen", "dodge", "idle_flip", "melee", "ranged"}:
            continue
        key = p + comp + "_cooldown"
        cfg.append(f"\t{key} = {fmt_num(v)},")
        zh_label.append(f'\t\t{key} = "{comp}冷却(秒)",')
        en_label.append(f'\t["{key}"] = "{comp} Cooldown (s)",')
        cd_keys.append(key)
        lua.append(f"\tif hero.{comp} then hero.{comp}.cooldown = config.{key} end")
    if cd_keys:
        groups.append('\t\t{ "技能冷却", { ' + ", ".join(f'"{k}"' for k in cd_keys) + " } },")

    lua.append("end")

    group_lines = [f'\t["{fname}"] = {{'] + groups + ["\t},"]

    card = ["\t{", f'\t\tprefix = "{p}",', f'\t\tportrait = "{thumb}",',
            f'\t\tname = "{zh}",', f'\t\tdesc = "{en}",', "\t},"]

    groups_zh = ["普攻伤害"] + list(skill_group.values()) + ["技能冷却"]
    zh_skill_desc = [f'\t["{g}"] = "调整「{g}」相关的伤害、冷却、持续等数值。",' for g in groups_zh]
    en_skill_desc = [f'\t["{g}"] = "Adjust {skill_group_en.get(g, g)} values.",' for g in groups_zh]
    en_group = [f'\t["{g}"] = "{skill_group_en.get(g, g)}",' for g in groups_zh]

    return {
        "name": hero, "fname": fname, "prefix": p, "zh": zh, "en": en,
        "lua": "\n".join(lua), "cfg": cfg,
        "zh_label": zh_label, "en_label": en_label, "group": group_lines,
        "card": card, "keys": [l.strip().split(" =")[0] for l in cfg],
        "skills": skill_group, "en_card": [f'\t["{zh}"] = "{en}",'],
        "zh_skill_desc": zh_skill_desc, "en_skill_desc": en_skill_desc,
        "en_group": en_group,
    }


def main():
    results = [gen_hero(n) for n in NAMES]
    parts = {
        "gen_apply.lua": "\n".join(r["lua"] for r in results),
        "gen_config.txt": "\n".join("\n".join(r["cfg"]) for r in results),
        "gen_zh_label.txt": "\n".join("\n".join(r["zh_label"]) for r in results),
        "gen_en_label.txt": "\n".join("\n".join(r["en_label"]) for r in results),
        "gen_group.txt": "\n".join("\n".join(r["group"]) for r in results),
        "gen_cards.txt": "\n".join("\n".join(r["card"]) for r in results),
        "gen_register.txt": "\n".join(f"\tapply_{r['fname']}," for r in results),
        "gen_en_card.txt": "\n".join("\n".join(r["en_card"]) for r in results),
        "gen_zh_skill_desc.txt": "\n".join("\n".join(r["zh_skill_desc"]) for r in results),
        "gen_en_skill_desc.txt": "\n".join("\n".join(r["en_skill_desc"]) for r in results),
        "gen_en_group.txt": "\n".join("\n".join(r["en_group"]) for r in results),
    }
    for fn, txt in parts.items():
        (OUT / fn).write_text(txt, encoding="utf-8")
    summary = "\n".join(
        f"{r['name']:14s} {r['zh']:10s} {len(r['keys']):3d} keys  skills={r['skills']}" for r in results)
    (OUT / "gen_summary.txt").write_text(summary, encoding="utf-8")
    print(summary)
    print("\nkeys total:", sum(len(r["keys"]) for r in results))


if __name__ == "__main__":
    main()
