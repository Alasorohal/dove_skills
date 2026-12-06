---
name: kr-dove-hero-stats-bulk-add
description: 给《王国保卫战 Dove 版》聚合型英雄数值插件（hero_stats_enhanced）批量补齐本体新增英雄的完整面板。当本体 registry.lua 新增英雄、插件 UI 缺卡片、或需要一次性补多位英雄的 apply/config/中英文映射/卡片时使用。
agent_created: true
---

# 批量补齐 hero_stats_enhanced 的新英雄

已实证：v1.48 → v1.49，一次补齐 15 位英雄、406 个配置键。

## 开工前必做：差距分析别只看函数名

本体权威列表：`KingdomRushDove/kr1/heroes/registry.lua` 的 `HEROES.module_names`。
插件覆盖列表：`hero_stats_enhanced_templates.lua` 的 `^local function apply_(\w+)`。

⚠️ **函数名与模板名会错位**：现存的 `apply_ashbite` 实际改的是 `hero_dragon`，本体新增的 `hero_ashbite` 才是没覆盖的英雄。按名字做差集会误判。做法：对每个 apply 读它内部 `E:get_template("hero_X")`，用**模板名**做覆盖判据，不能只看函数名。

再检查目标模板是否已有别的 apply 写它 —— 两个 apply 写同一模板会互相覆盖，后者把前者的用户配置冲掉。冲突时给新英雄独立前缀，例如 `ashbite_kr6_` + `apply_ashbite_kr6`。

## 六步流程（脚本在 scripts/）

1. **改 `gen_hero_stats_new.py`**：`NAMES` 填本次要补的英雄（本体 registry 名）；`PREFIX` 给需要独立前缀的英雄做映射；跑它产出 `gen_*.txt` / `gen_apply.lua` / `gen_register.txt`。
   - 只解析 `tt = RT("hero_<name>", "hero")` 到下一个 `tt = RT(` 之间的块，避免抓到 projectile/decal 等副模板的数值。
   - 技能中文名从 `_assets/kr1-desktop/strings/zh-Hans.lua` 取；`tag → skill key` 映射优先从该技能 `_DESC` 里的 `skills.<key>` 引用反推，剩余再按 `room_special_order` 顺序补位。
2. **改 `apply_generated.py` 的幂等 marker**，跑它插入四个文件（templates / config / config_en / settings_ui）。脚本自带备份和 table 深度计数定位表尾（不能用第一个 `},`，`key_group_map` 有子表）。
3. **中文/英文映射**：生成器同时产出 `key_label_map`、`key_desc_map`、`skill_desc_map`、`key_group_map` 及英文侧全部对应表，别漏 `hero_card_en` / `skill_group_en`。
4. **语法检查**：`lua_syntax_check.py`（用游戏目录 `lua51.dll` + ctypes `luaL_loadstring`，不要靠数 `end`）。
5. **离线压测**：`verify_runtime.py` —— 按本体值造空壳模板，pcall 跑每个 apply，断言「倍率 2.0 → HP 翻倍」和「连跑两次结果不变」。
   - stub 的 `get_template` 必须用 `function(self, n)`：apply 里是 `E:get_template(...)` 冒号调用，写成 `function(n)` 会收到 self 导致恒 nil。
   - stub 里 `melee`/`ranged` 不要被组件 cooldown 覆盖，否则 `attacks` nil 崩。
6. **收尾**：版本号 +1（dev 侧 config.lua），readme 英雄数和 changelog，卡片 desc 用中文技能名拼接（不要留英文名）；`sync_plugin.py` 同步 dev → AppData → `mods/商店修复版/`，再用工程 `.workbuddy/compare_plugin_sync.py` 校验 DIFF 0。

## 必踩的坑

- 插入脚本生成的 `.bak_<stamp>` 必须**移出插件目录**（dev / AppData / 投放目录都要移），塞进 `.workbuddy/backup/`；否则会被同步过去、打进包里。
- LuaJIT 的 ctypes 入口是 `lua_tolstring(L, idx, None)`（没有 `lua_tostring`）；`loadfile` 打不开中文路径，要把源码用 `[==[ ... ]==]` 注入后 `loadstring`。
- 数组型字段的倍率：整数数组用 `math.floor(base * factor)`，含小数的数组（如 slow_factor）直接乘，否则 0.7 会被 floor 成 0。
- 每个数组按自己的长度循环，别用 max 长度（技能等级数组长度不一）。
- UI 卡片 `prefix` 必须和 `key_group_map` 的 key 完全一致（去掉末尾下划线）。
- ⚠️ 版本号在插件元数据 **`config.lua`**，不在 `hero_stats_enhanced_config.lua`（后者是数值表，无 version 字段）。自动化脚本里别把版本替换写到数值表就以为完事——连犯两次，最后都得手改 `config.lua` 的 `version`；其 `name` 字段是「英雄数值配置」，无版本后缀。
- 补英雄前扫一遍**配置前缀冲突**：两个本体英雄用同一个 `xxx_` 前缀时，默认值区会出现同名键、Lua 表后者覆盖前者，两张 UI 卡片共用一个旋钮（实例：迪纳斯国王与王子都用了 `denas_*`）。按模板名做覆盖判据时，也要反向查「同一模板是否被多个 apply 写」。
- 拆分共用前缀时，除默认值/label/desc/group/apply 五处外，必须在 `load_settings()` 加旧键迁移（新键 nil 且旧键存在才继承），否则玩家存档丢失；迁移表写 21 项时逐项干跑校验每个键出现 1 次或 2 次，2 次取第二次（国王在前、王子在后）。
- 倍率键的中文 label 要写「冷却倍率/持续倍率」，别写「冷却(秒)」——数组型是倍率不是秒数。
- ⭐⭐⭐⭐⭐ **`hero_applies` 表必须在所有 `local function apply_xxx` 定义之后构造**：Lua 的 `local function` 是「先声明 local、再赋值」，`local hero_applies = { apply_x, ... }` 若写在函数定义前，表里存进去的是**全局 nil**（不是延迟引用）。症状：新加的英雄局内数值完全不生效、老英雄正常，面板存档却是对的，且没有任何报错。实测踩过一次：表在 7376 行、新 apply 在 8263 行，80/95 个条目是 nil。修法：把整张表移到 `apply_factors` 之前；验证手段是内存里把 `return { apply = apply_factors }` 改成同时导出 `list = hero_applies`，loadstring 后逐项 `type(fn) == "function"` 断言。
- ⭐⭐⭐ **聚合型 apply 必须逐个 pcall**：`apply_factors()` 里 `for i=1,#hero_applies do hero_applies[i]() end` 是致命写法——任何一个英雄抛错就中断后面全部。改成 `local ok,err = pcall(hero_applies[i])` + `log.error("apply #%d failed")`，并用全量压测确认每个都执行到。
- 生成器解析 `tt.hero.skills.X.field = {}` 时，`{}` 多为**结构体**（aura/silence 等含 duration/damage_min 子字段），不是数值数组。当成数组会生成 `s.aura = {}` 把本体技能清空。过滤条件加 `if v == "{}" then continue end`。
- 本体 `tt.motion.max_speed` 可能写成 `3 * FPS`（如墨尔古伦），解析时必须识别并乘 FPS(30)，否则插件默认移速变成 3（本体 90）。补英雄后务必逐位核对 level_stats / speed / dead_lifetime 与本体一致，别只信生成器。
- 本体 `E:Load()`（大写）每关从 `entities_backup` 恢复，有 backup 时不调小写 `E:load()` ⇒ 只挂 `HOOK(E,"load")` 的话后续关卡不触发。补一个 `HOOK(E,"Load",...)` 保底，配合 `ensure_template` 钩子。

## 面板一致性（批量补完英雄后必查）

新英雄靠生成器补齐时，`key_desc_map` / `skill_desc_map` 常是空的或占位文案，和老英雄面板差一大截。必查三件事：

1. **原值说明**：`key_desc_map` / `key_desc_map_en` 决定每行下方灰字（"生命值 242-478" / "HP 242-478"）。从 apply 函数反推原值：`orig_X[i] = ... * config.<key>` 对应的 `local orig_X = {...}` 就是倍率键的原数组（正则要限制单行，否则会串到前一个数组）；直接 `s.field = config.<key>` 的标量键用默认值。长数组写 min-max，3 元素数组写 a-b-c，全同值写单值。
2. **技能介绍**：`show_skill_info()` 先查 `SKILL_DESC[hero_key.."_"..grp_name]`，再查 `SKILL_DESC[grp_name]` ⇒ **一律用英雄前缀键**，否则与老英雄同名技能互相覆盖（"千本刃/地震/坚不可摧/奥术风暴/火球术/灭魂斩"都撞过）。真实文案取自 `HERO_ROOM_<HERO>_<TAG>_DESC`，把 `%$ ... %$` 表达式求值：`T('x')`/`E:get_template('x')` → 模板路径查值，`levels(skill)` = `xp_level_steps` 个数且数组下标从 1 开始，`fts(n)=n/30`，`damage_str/cooldown_str/armor_str` 等按 `HERO_ROOM_FMT_*` 格式化。中英文描述文件各跑一次。
   - ⚠️ **百分号陷阱**：游戏本体 `U.format_text_expr`（`all/utils.lua`）规定 `%$expr%$` 结束符后**紧跟 `%`** 时数值要 ×100 显示。求值正则必须写成 `r"%\$(.*?)%\$(%?)"` 并在捕获到 `%` 时 `fmt(v*100)+"%"`（只对 number 生效，`cooldown_str` 等字符串不乘）。漏了这条会系统性少算 100 倍（"低于0.5%"应为50%、"1%额外伤害"应为100%），v1.60 修过一次共 34 条。生成后扫一遍 `0.\d+%`/`造成1%` 这类残留。
3. **重复冷却**：本体的 `timed_attacks.list[i].cooldown` 常由 `upgrade_skill` 从 `hero.hero.skills.<skill>.cooldown` 派生（`a.cooldown = s.cooldown[...]` 等多种写法）。生成器把两处都做成旋钮 → 面板出现两个一样标签、且只改一个不生效。做法：从 `upgrade_skill(this,"X",function...end)` 里找 `timed_attacks.list[N]` 得到 idx→skill，再把 `timed_N_cooldown` 合并进主旋钮（同一 apply 里同时写 skills 与 timed，倍率键用 `math.floor(原timed值 * config.主旋钮)`），删掉默认值/中英 label/desc/group 四处，并加旧存档折算迁移。
   - 分组归属用「配置键前缀 + room_special_order 剩余名」反推，别只信生成器的 `skills` 映射（常缺 `ultimate`）。没有配置键的技能要新建分组。
   - 删「技能冷却」组时别整组丢掉：里面可能混有非 `timed_*` 的组件冷却键（奥赛尼尔的 `stampede`/`ulti` 曾因此变成不可见旋钮）。
   - 同一个 `tt.timed_attacks.list[i].cooldown` 可能在多个 `RT` 块里重复赋值（英雄本体 + 副实体），必须只取 `hero_block` 里的第一个，否则折算基准错。

4. **显示口径一致性**（面板填的值 ≠ 游戏殿堂显示的值，用户会当成 bug）：
   - **递减冷却数组**：若 apply 写 `sk.<skill>.cooldown = {cfg, cfg-a, cfg-b, ...}`，游戏殿堂描述用 `cooldown[levels(skill)]` 读的是**满级末级**，面板却填首级 ⇒ 填 50.5 显示 44。修法：把旋钮语义改成「满级冷却」，数组倒过来写 `{cfg+b, cfg+(b-a), cfg}`，默认值改原末级值，游戏曲线完全不变；`load_settings` 加一次性迁移（旧值减末级偏移）+ 布尔标记防重复，`save_settings` 持久化标记。迁移偏移从**实际数组求值**算，别手算（悟空是 6.5/3.5，不是 6.5/3）。**比例型**（如奥利昂 `{cfg, cfg*0.9, cfg*0.8, cfg*0.67}`）不能用固定偏移：新数组写 `{cfg/0.67, cfg*0.9/0.67, cfg*0.8/0.67, cfg}`，默认改 `24*0.67=16.08`，迁移用 `v*0.67`。**key_desc 原值说明不要动**（它描述本体数值，改了语义后仍正确）。
   - 中文 label 嵌在长行 `key = "XX冷却(秒)",` 里，单行 `^\s*key\s*=` 正则匹配不到；按 `key = "旧值"` token 精确替换，且**不要猜 label 文本**（"贯心追猎/叶片旋风/震撼冲击/战争献祭/强力勾拳/振臂一呼"都猜错过），先从源码 grep 出实际文本再替换，替换处加 count==1 断言。
   - **命中数 vs 段数**：殿堂公式常是 `loops[level] * #hit_times`（如琳恩妖咒连斩，`hit_times={fts(13),fts(21)}` 长度固定 2）⇒ 7 段显示 14 次。段数必须整数、命中数必偶数，**无法在不动本体判定机制下让 7 段显示 7 次**；这类只能改中英 label/desc/skill_desc 把口径说清（"连击段数×2"），不要动 apply。
   - **timed 标量写入要一起改**：v1.58 只改了 `sk.<skill>.cooldown` 数组，漏了 `hero.timed_attacks.list[N].cooldown = config.K`（还有 `hero.melee.attacks[N]` / `hero.ultimate` 形式，后者常写在同一行 `if hero.ultimate then ... end` 里，正则要覆盖）。这些标量也要改成首级值（`math.max(1, cfg+delta)` / 比例型 `cfg*(1/ratio)`）。虽然后续 `upgrade_skill` 会用 `s.cooldown[s.level]` 覆盖、实战无影响，但升级前状态要与 `sk.cooldown[1]` 一致。改数组时同步扫一遍 `config.K` 的所有写入点。
   - 排查脚本：`diag_abs_cd.py`（绝对秒数 `_cooldown` 旋钮首级/末级错位）、`diag_skill_cd.py`（`sk.<skill>.cooldown` 数组，22 个同类）、`extract_cd_arrays.py`（括号深度感知 split，精确取元素算偏移）、`audit_cd_fix.py`（列出每个键的所有写入点）。**注意 `len(set(keys))==1` 而非 `len(keys)==1`**——同一 config 键在数组里出现多次是正常的。
   - **旋钮下限设 0，不要设 1**：`StepperControl:new(val, step, 0, nil, cb)`。设 1 会顶高默认<1 的普攻冷却（ignus_kr6 近战=0、alleria 远程=0.4 等十几个）并锁死倍率键 `_factor` 的削弱能力。min=0 已能杜绝负数（`ready_to_use_skill` 里 `tick-ts > cooldown` 恒真会每帧放技能），0 是原版合法值要保留。Lua 里 `if self._min` 对 0 为真，clamp 正常生效。
   - 验证：从源码正则提取真实行注入自建 Lua chunk（config.lua 依赖 `lib.klua.log`/`all.constants`，整文件 load 会失败；LuaJIT 无 `lua_getglobal`，断言失败就 `error`）。

5. **安卓数值输入**：**不要用游戏内 `sm.numeric_keyboard`**，它随本体更新会被删/挪走（2026-12-05 `08b12d5e` 把 `screen_map:init()` 里的 `NumericKeyboardView:new` 删掉，改成启动器 `screen_settings.lua` 的 `ensure_numeric_keyboard()` 懒加载；局内 `sm.numeric_keyboard` 恒为 nil，插件 Android 分支 `if sm and sm.numeric_keyboard then ... end` 条件不成立直接吞掉点击）。正确做法是 gold_budget 那种**系统 IME**：直接 `window:set_responder(self)`，本体 `lib/klove/kui.lua:1662` 的 `KWindow:set_responder` 在 `view.on_textinput ~= nil and not view.is_virtual_keyboard` 时调 `love.keyboard.setTextInput(true)` 弹系统软键盘。StepperControl 已自带 `on_textinput`/`on_keypressed`，**不要设 `is_virtual_keyboard`**，安卓和电脑走同一条 `start_edit → focus_input → set_responder` 路径即可；事件链 `main.lua love.textinput → screen_map:textinput → KWindow:textinput → responder:on_textinput`。这样与游戏内键盘实现解耦，后续本体重构 UI 也不会坏。验证脚本：`verify_ime_path.py`（静态断言 + 三端 MD5 + LuaJIT loadstring）。

   附：更新站点的 diff 不在页面正文（SPA），懒加载 chunk `HistoryDiffPage-*.js` 里拼出 `GET /commits_history/<40位hash>/diff?branch=master` 返回 JSON；列表是 `GET /commits_history`。短 hash 会 400，必须用完整 40 位。

校验组合：`diag_panel_parity.py`（覆盖率/重复项）、`verify_cd_merge.py`（离线断言主旋钮同时写两处）、`verify_apply_list.py`、`verify_ime_path.py`、`lua_syntax_check.py`、`compare_plugin_sync.py`。

## 交付边界

版本号由用户定，默认只做末位 +1；zip 重打与发布归用户，只同步目录并提醒。
