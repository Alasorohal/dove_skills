---
name: kr-dove-tower-port
description: 王国保卫战Dove版插件塔移植/调试要点：FL写法陷阱（animation_start第5参数是loop）、找目标API签名核对（refind_foremost_enemy无store、注释不可信）、子弹伤害结算与 damage_hooks 条件加伤、本体天赋 mod 四件套（漏 source_damage 则放血/附魔静默失效）、塔菜单网格收纳（tower_menu_grid是工厂函数）、图标槽位排满时单开一页小图集（scale须与主图集一致）、伤害公式（damage_inc×等级）、技能 max_level 降级与「源版蓄力 + 差额转存 / 多目标齐射」状态机（charge_tick 要乘 cooldown_factor、蓄力时长上限做成配置键、U.predict_damage 需五字段、蓄力期临时实体存对象不存 id 否则 id 复用崩、间隔=max(冷却,蓄力)、三技能 place=5/6/7）、跨插件搬特效（必重烘小图集、Dove 无 use_head_offset、多图集探针必合并查找否则假绿）、特技面板i18n键规则（百科「特技」栏用容器名前缀、技能名用 i18n_key）与描述随配置自动生成、瞄准期目标死亡当帧改锁（slots 按格存、死亡三判据、视觉实体禁自删）、AppData同步与语法校验流程。移植新塔或排查塔动画/伤害/文本/目标选择问题时使用。
agent_created: true
---

# KR Dove 版塔插件移植与调试

适用：把 FL7.5（KR联盟改版）的塔移植为 Dove 版独立插件，或排查塔的动画/伤害/文本问题。

## 硬性规则（踩过的坑）

1. **`U.animation_start(entity, name, flip_x, ts, loop, idx)` 第5参数是 loop**（all/utils.lua:372）。射击动画必须单次播放：
   - 启动：`U.animation_start_once_specific(this, an, af, ts, ssid)`
   - 射完等待：`U.y_animation_wait_specific(this, ssid)` 后用 `animation_start_once_specific` 切回 idle（`shot_animation` 返回对朝向 idle 名，参照 kr1/tower_scripts.lua `tower_archer`）
   - 循环待机：`U.animation_start_loop_specific`
   - **禁止 FL 的 `animation_start(..., 1, ssid)`**——真值 loop 会让射击动画无限循环且 ts/runs 不重置
2. **复用原版脚本函数前必查字段依赖**：如 `scripts.aura_arcane_burst.update` 依赖奥术塔专属 `this.sleep_chance`（nil 即崩）。非奥术塔要自写 update（FL 源逻辑 + Dove API）。
3. **子弹伤害结算**：`SU.create_bullet_damage`（all/script_utils.lua L571+）= `min/max + damage_inc × bullet.level`（level=技能等级，普攻传 0）；光环 = `level × damage_inc`。写技能描述按此逐级算。
4. **特技面板 i18n 键**：按 `{i18n_key}_{powers表键}_NAME/DESCRIPTION_{等级}` 动态查找（如 `TOWER_X_BURST_NAME_1`、`TOWER_X_SLUMBER_DESCRIPTION_2`）。键前缀必须与 powers 表键一致，自命名会显示原始键名。
5. **插件环境**：`queue_damage` 是各 scripts 文件的 local（手推 `store.damage_queue[#store.damage_queue+1]=d`）；`random`→`math.random`；`tpos`/`apply_precision` 需自己实现；发射必中用 `U.refind_foremost_enemy(enemy, flags, bans)` —— ⚠ **只有 3 个参数，别传 store**（FL 写法在这条上会崩，详见下文「找目标 API 的签名」一节）。
6. ⚠⚠ **require 引擎模块时，模块名必须与「引擎侧写的名字」完全一致，否则你拿到的是另一张表**（2026-09-30 实战踩坑，功能整体静默失效）：
   - 机制：`main.lua:110-169` 的 `search_roots` = `{"", "lib", "all", "all-<target>", "<game>", …}`，同一个文件常能由两个模块名命中；而 Lua 的 `require` 按**名字字符串**缓存 `package.loaded` → 同文件两个名字 = **执行两次 = 两张表**（已实证 `A == B → false`）。插件的钩子/注册挂在另一张表上，引擎永远看不见，**而且不报错**（那张表上函数同名，`hook_utils.HOOK` 检查通过）。
   - 判别：**别按"前缀规矩"猜，直接看引擎怎么写的**。实证对照：`image_db` → `lib.klove.image_db`（引擎 32 处 + 全部插件统一，共享实例）；`kui_db` → `klove.kui_db`（**无 `lib.` 前缀**，`all/director.lua:13`、`all-desktop/screen_map.lua:31` 等 5 处）；`vector` → `lib.klua.vector`（在 `lib/klua/`；`lib/klove/vector.lua` **不存在**）；`log` → `lib.klua.log`。
   - 次生坑：**`pcall(require, "<不存在的名>")` 只静默返回 false**。若代码后续写 `if not ok_x then return end`，整个功能变 no-op 且零日志 —— 排查"功能像没接上"时，先看这几个 `ok_*` 是不是 false。
   - 自检工具：`.workbuddy/probe_deadeye_module_names.py`（按模块短名比对"插件写法 vs 引擎主流写法"，含负向用例；把 PLUGIN 换成你的插件目录即可复用）。
7. ⭐⭐ **`hook_utils.HOOK` 不去重 —— 重复安装会叠加 handler**（2026-10-02 reinforcement_more_choice 踩到）：
   - `plugin/all/hook_utils.lua:96-97` 是**无条件 `table.insert`**，同一个 `(obj, fn_name, handler)` 装两次 = 链上挂两份。
   - 危险点：`plugin:reload` / `on_config_change` 里再调一次 `init()`（很多插件这么写）⇒ `E.Load` 钩子叠多层 ⇒ `register_base_template` 等被重复执行。
   - **修法**：把挂钩子单独抽成方法，**先 `UNHOOK` 再 `HOOK`**（`UNHOOK` 为同一函数引用删除所有匹配项并重建链，`hook_utils.lua:136-162`）：
     ```lua
     function plugin:hook_engine()
         hook_utils.UNHOOK(E, "Load", E_Load_hook)
         hook_utils.UNHOOK(UP, "patch_templates", UP_patch_templates)
         hook_utils.HOOK(E, "Load", E_Load_hook)
         hook_utils.HOOK(UP, "patch_templates", UP_patch_templates)
     end
     ```
   - ⚠ 注意 `HOOK` 链的**责任链语义**：预编译链里重复调用 `next` 会**再执行同一个后续 handler**（不是推进到下一环）⇒ handler 内 `next(...)` **必须恰好调用一次**。
8. ⭐⭐⭐ **跨版本搬美术素材：插件图集的 `ref_scale` 必须按两边设计分辨率差补，传 `1` 会整体放大 1.4 倍**（2026-10-23 `Redcap_Dwelling` 实证）。
   - Dove 世界坐标基准 = `ipad`(768)（`all/game.lua:34`）；本体 `fullhd`(1080) 图集加载时用 `all/director.lua:163` 的 `ref_res / TEXTURE_SIZE_ALIAS[texture_size] = 768/1080 = 0.7111`。
   - 从别的重制版裁出的像素（KR Genesis、Conquest 等，只要其 `fullhd` 同为 1080 基准）**必须**给 `I:load_atlas` 传同一个 `0.7111`：
     ```lua
     local TEXTURE_SCALE = TEXTURE_SIZE_ALIAS.ipad / TEXTURE_SIZE_ALIAS.fullhd   -- 0.7111
     I:load_atlas(TEXTURE_SCALE, images_path, CUSTOM_ATLAS)
     ```
     （`exo` 那条 `×1.40625` 是同一个系数的反向 —— 1080 素材缩到 768 用 0.7111，768 素材放到 1080 用 1.40625。）
   - **自烘焙图集必须用 `.lua`**（`I:load_atlas`；`load_atlas_new` 才读 `.bin`/`.abin`）：`image_db:preload_atlas` 直接执行文件，字段 `{a_name, size, trim, f_quad, a_size, alias, ref_scale?}`，`trim` **只有前两位被消费**（绘制偏移），`alias` 空表安全，逐帧 `ref_scale` 可再乘。
   - **从别的版本搬帧不用转格式**：dict 格式 `["name"]={a_name,size,trim,a_size,f_quad,alias}` 直接能读，只改 `a_name`/`a_size`/`f_quad`、展开 `alias`（`alias` 指向的帧没有自己的 `f_quad`，必须复制被引用帧的像素矩形）。
   - 原版帧若分散在多个图集组，`game.required_textures` + `HOOK(director,"load_texture_groups")` 双保险常驻，否则在没加载那组的关卡里 `Sprite not found`。查帧属于哪组：`grep -l <帧名> _assets/kr1-<target>/images/fullhd/*.bin`（`.bin` 里能直接搜到帧名字符串）。


## ⭐⭐ 找目标 API 的签名：注释会骗你，**永远信函数定义行**

同一批 `find_foremost_enemy*` API 签名各不相同，且 `---@param` 注释常从别的函数抄过来没删干净。
错传一个参数 → 后续位置参数整体错位 → 崩在 `all/seek.lua:46: bad argument #2 to 'band' (number expected, got table)`（拿 table 当掩码）。

**真实签名（2026-10 核对，`all/utils.lua`）**：

| 函数 | 签名 | 参 |
|---|---|---|
| `U.refind_foremost_enemy` | `(last_enemy, flags, bans)` | **3** —— **没有 store** |
| `U.find_foremost_enemy` | `(store, origin, min_range, max_range, prediction_time, flags, bans, filter_func, min_override_flags)` | 9（后两个可选） |
| `U.find_foremost_enemy_with_flying_preference` | `(store, origin, min_range, max_range, prediction_time, flags, bans, filter_func, min_override_flags)` | 9 |
| `U.find_foremost_enemy_with_max_coverage` | 同上 + `cover_range` | 10 |
| `seek.find_foremost_enemy_in_range_filter_off` | `(origin, range, prediction_time, flags, bans)` | 5（返回 3 值） |
| `seek.find_foremost_enemy_with_flying_preference_in_range_filter_off` | `(origin, range, flags, bans)` | **4** —— 少 `prediction_time` |

**最坑的一条**：`U.refind_foremost_enemy` **上方有 `---@param store table` 注释，但函数体只有 3 个形参**。
（`utils.lua:1481-1488`：注释残留了 `store`/`filter_func`/`min_override_flags`，是从 `find_foremost_enemy*` 系列复制来的。）
照注释写 `refind_foremost_enemy(enemy, store, flags, bans)` → `flags = store`(table)、`bans = flags`、
真正的 `bans` 被丢弃 → `enemy_filter_simple` 里 `band(e.vis.flags, bans)` 收 table 直接崩。

**⭐⭐⭐ `flags` / `bans` 两个参数的方向是反的**（`all/seek.lua:45`）：

```lua
enemy_filter_simple(e, flags, bans) =
    band(e.vis.bans, flags) == 0 and band(e.vis.flags, bans) == 0
```

- 形参 `flags` → 与敌人的 **`vis.bans`** 求交 ⇒ 它是「**排除**那些『免疫 X』的敌人」；
- 形参 `bans` → 与敌人的 **`vis.flags`** 求交 ⇒ 它是「**排除**带 X 标记的敌人」。

所以模板里 `vis_flags = bor(F_MOD, F_STUN)` **不是**「只挑会施法 / 带这类标记的敌人」，而是
「跳过 bans 里含 F_MOD/F_STUN 的敌人（打了也无效）」；真正限定目标类型的是 `vis_bans`
（如 `bor(F_BOSS, F_MINIBOSS, F_FLYING)` = 排除 BOSS/小BOSS/飞行）。

**把它改成「对所有敌人释放」要动三处，少一处就白改**：
1. 攻击模板 `attacks.list[n].vis_bans = 0`（选目标时不再排除）；
2. 效果模板（`mod_*`）的 `modifier.vis_bans = 0`（否则弹打中了也挂不上，`U.flags_pass` 直接拒）；
3. 脚本里那个 `filter_func`（`is_caster_target` 之类）改回只判存活。
`vis_flags` 里的「免疫控制」位通常要保留 —— 去掉只会让技能白烧一次 CD。

**判别手法**（照做，别靠猜）：
```bash
# 1. 直接看定义行，这是唯一事实
grep -rn "^function U\.\(find\|refind\)_foremost" all/utils.lua
grep -rn "^function seek\..*foremost" all/seek.lua
# 2. 判断某个参数是不是「死参数」：数它在函数体里出现的次数
#    只出现 1 次 = 只有签名里那一次 = 死参数
```
实证：`store` 在 `all/seek.lua` 出现 9 次，**全部是 `---@param store any` 注释**，正文零使用。
同一文件里注释与签名冲突时，**信签名**。

⚠ 迁移自 FL 的插件最容易在这条上翻车：FL 那套确实传 `store`，Dove 版不传。
一次性自查全工程：
```bash
grep -rn "refind_foremost_enemy(\|find_foremost_enemy(" mods/local --include=*.lua | grep -v "^.*--"
```
逐个对照上表数实参个数。

## ⭐⭐ 塔菜单网格收纳（本体 2026-10 起，插件**别再自己分页**）

本体已把这套接口改过三轮（places 9→24、表→函数、收纳白名单→黑名单），每次插件都崩在加载期。
现在是这个样子，照这个写，不要再自建分页：

**1. `data.tower_menu_grid` 是工厂函数，不是表**（`kr1-desktop/data/game_gui_data.lua`）

```lua
tower_menu_grid = function(ui_settings)
    local cols = math.max(1, math.floor(ui_settings.tower_menu_grid_cols))
    local rows = math.max(1, math.floor(ui_settings.tower_menu_grid_rows))
    ...  return {cols, rows, x_unit=56, y_unit=62, view_pos, view_size,
                 page_button_size=v(60,60), page_prev_pos, page_next_pos,
                 background_color={47,34,6,100}, background_radius=10, background_padding=6, ...}
end
```

行列数是**玩家可配**的：`patches/ui_settings_template.lua` 默认 `cols=7 / rows=4`，
玩家存档 `AppData/Roaming/LOVE/kingdom_rush_dove/ui_settings.lua` 里没有这两个字段，
靠 `Configer.get_all` 的 `merge_defaults` 补默认。**插件必须这么取**：

```lua
local ok, configer = pcall(require, "dove_modules.configer")
local grid = ggd.tower_menu_grid(ok and configer.ui_settings() or {tower_menu_grid_cols=7, tower_menu_grid_rows=4})
```

⚠ 写成 `local grid = ggd.tower_menu_grid` 再取 `grid.cols` → `attempt to index local 'grid' (a function value)`，
崩在 `E:load`（菜单模块体末尾就会调 setup）→ 整个插件被**自动禁用**。

**2. 收纳是黑名单：除 4 种之外全进网格**（`all-desktop/game_gui.lua:8389-8402`）

```lua
local non_grid_actions = {"tw_sell", "tw_rally", "tw_point", "tw_change_mode"}
local function is_grid_item(item) return not table.arraycontains(non_grid_actions, item.action) end
local use_grid = #grid_items > math.min(grid_config.cols * grid_config.rows, 15)
```

⇒ `tw_buy_attack` / `tw_unblock` / 自定义 action **都会进网格**。插件要做的事只剩"提供按钮"：
滚轮（`TowerMenu:scroll_grid` → `grid_list:scroll_by`）、翻页箭头、深色圆角底板、`image_ss = nil`
全是本体做的。**自己再分页会和本体打架**：每页只交 N 个 → 若 N ≤ 15 则 `use_grid=false` 退回环形平铺，
且 `scroll_grid` 钩子会吃掉滚轮（`game_gui.lua:875` 那条 `return true`），本体网格收不到。

**3. 但 `item.place` 仍然必须有效** —— 这是最容易以为"网格模式下不用 place"的地方：
`TowerMenu:show` 末尾的"统一处理菜单可视性"（`game_gui.lua:8573` 附近）对**所有非 `tw_upgrade`** 项读
`data.tower_menu_button_places[item.place].x`，nil 就 `attempt to index` 崩（和当年 `V.vclone(nil)` 同源）。
所以要在 places **末尾 append** 自己的槽位（绝不要覆盖本体已有的 1..N，那是全局共享表）：

```lua
local base = ggd._<plugin>_slot_base
if base and #places < (ggd._<plugin>_places_len or 0) then base = nil end  -- 本体截短就重申请
if not base then base = #places; ggd._<plugin>_slot_base = base end
for i = 1, count do
    if not places[base+i] then
        local idx, row, col = i-1, math.floor((i-1)/grid.cols), (i-1) % grid.cols
        places[base+i] = v(grid.view_pos.x+(col+0.5)*grid.x_unit, grid.view_pos.y+(row+0.5)*grid.y_unit)
    end
end
```

槽位键必须带插件前缀，否则两个同类插件（`mercenary_tavern` / `mercenary_tavern_basic`）会抢同一段。
参考实现：`mods/local/mercenary_tavern/mercenary_tavern_menu_layout.lua`（26 按钮 → place 25..50）。

**3b. 不进网格时（≤15 项），`place` 是槽位号，不是排序号**（2026-10-23 `Redcap_Dwelling` 实证）

`tower_menu_button_places` 是 **24 个固定坐标**，`game_gui.lua:8482` 直接拿 `place` 当下标取值。
槽位语义（`kr1-desktop/data/game_gui_data.lua`；`tower_menu_button_pos(x,y) = v(74 + x*56, (x%2==0 and 130 or 98) - y*62)`）：

| 槽位 | 坐标 | 用途 |
|---|---|---|
| 1–4 | (24,20) (124,20) (24,120) (124,120) | **四技能**塔的方阵槽 |
| 5 | `pos(0,2)` = (74,6) | 三技能弧·中下 |
| 6 | `pos(-1,1)` = (18,36) | 三技能弧·左 |
| 7 | `pos(1,1)` = (130,36) | 三技能弧·右 |
| 8 | (128,118) | `tpl.rally` 集结 |
| 9 | (74,140) | `tpl.sell` 出售 |
| 10–24 | 外圈弧形 | 技能更多的塔 |

⚠⚠ **三个技能必须写 5 / 6 / 7**（`weird_archer` 用 7/6/5）。写 1/2/3 会落到四技能方阵槽，
其中 `place=3` = (24,120) 与出售槽 (74,140) 只差 **54px** ⇒ 按钮（~76px）直接叠在"出售"上，
**引擎零报错**，只是点不到 / 看不清。
本体 `upgrade_power` 的 place 分布可自证：5/6/7 共 193 处，1/2 各 24 处（都是四技能塔）。

⚠ `clever_add`（`kr1/data/tower_menus_data_scripts.lua`）会按 strong-item 个数重排
（3 个 ⇒ `i+4` = 5/6/7；4 个 ⇒ 1/2/3/4），但**只有 `clever_remove` 调它，而 Dove 里 `clever_remove` 无调用点**
⇒ 写死的 place 就是最终值，别指望引擎自动纠正。

⚠ 同一页里 `place` 必须唯一；`8`/`9` 已被 rally/sell 占用，技能不要碰。

**4. 自查清单**（改完跑一遍，都不用进游戏）
- `#items > min(cols*rows, 15)` 成不成立？不成立就**不会**进网格（按钮会回到 `place` 定位的环形布局）。
- 不进网格时：技能 `place` 是不是 5/6/7（三技能）／1–4（四技能方阵）？有没有撞 8（rally）/9（sell）？
- `places[每个召唤项的 place]` 是否全非 nil？
- 有没有残留的自建分页钩子（`button_callback` / `scroll_grid`）？有就删。
- 两版共存时各自的 `_slot_base` 是否错开（local 25..50 / basic 51..67）？

## 伤害结算与条件加伤（damage_hooks）

1. 结算链：`SU.create_bullet_damage` 把 `bullet.damage_hooks` 挂到 `d.hooks`（script_utils.lua:607）→ `U.predict_damage`（utils.lua:2000）在**算护甲减伤之前**遍历 `damage.hooks[i](entity, damage, protection)`，钩子可直接改 `damage.value` 实现条件加伤。
2. 护甲字段：`health.armor`（物理，0~1 比例）/ `health.magic_armor`（components.lua:34-35）；物免判定 `band(health.immune_to, DAMAGE_PHYSICAL) ~= 0` 视作满甲。`health.armor` 会被 `SU.armor_dec` 永久削减。
3. DAMAGE_ARMOR / DAMAGE_MAGICAL_ARMOR 走 `armor_dec` 分支，不进 hooks。
4. 条件加伤模板：
   ```lua
   local factor = 1.2
   local function hook(entity, damage)
       local h = entity.health
       if not h or band(h.immune_to or 0, DAMAGE_PHYSICAL) ~= 0 then return end
       if (h.armor or 0) - (damage.reduce_armor or 0) <= 0 then
           damage.value = damage.value * factor
       end
   end
   tt.bullet.damage_hooks = { hook }
   ```
   子模板 `RT(name, 父)` 会继承 `damage_hooks`（父模板挂一次即可）；自写光环/AoE 用 `E.assign_damage` 时需手动 `d.hooks = HOOKS`（默认 `hooks={}`）。钩子按"命中的每一跳"判定，多段箭/克隆箭/AoE 各自独立。
5. 运行时改倍率：scripts 模块 `return scripts`，主入口 `require` 后调暴露的 setter 改闭包 upvalue（模板每次 `E:Load` 重新注册，闭包同步刷新）。
6. **想要"命中后范围伤害 / 转真实伤害 / 落地印记"** → 基模板（如 `scripts.shotgun.update`）**不消费 `bullet.damage_radius`**，别改引擎；用「薄包装模板 `main_script.update`」范式，详见技能 **`kr-dove-bullet-aoe-fx`**（含 `SU.create_bullet_damage_without_pops` 入队口径、暴击污染坑、常驻图集查帧法、离线断言配方）。
6-bis. ⭐⭐ **近战"每次结算加伤/暴击"用 `attack.fn_damage`，别包 `update`、更别换全局函数**（2026-10-02 reinforcement_more_choice 定稿）：
   - **原生挂点**：`attack.fn_damage(this, store, attack, target)` → 返回值**直接作为最终伤害**。两条路径都支持：
     loopable 非 area 分支 `all/script_utils.lua:2261`、单目标分支 `:2382`。
     ⚠ **area 分支（`:2211`）不支持** `fn_damage`，只认 `damage_min/max`。
   - ⚠⚠ **返回值口径**：引擎**不再**乘 `unit.damage_factor`、**不再**加 `unit.damage_buff`（对比 `:2264` 原路径 `damage_factor * (random + damage_buff)`）⇒ 自定义函数里必须**自己补齐**，否则伤害会少一截：
     ```lua
     atk.fn_damage = function(this, store, attack, target)
         local v = math.random(d_min, d_max)
         if math.random() < crit_chance then v = v * crit_mult end
         return this.unit.damage_factor * (v + this.unit.damage_buff)
     end
     ```
   - **多段攻击（`hit_times = {…}`）每段各调一次 `fn_damage`** ⇒ 天然实现"每段独立掷骰"，正好符合直觉。
   - ❌ **不要包 `update` 做临时改值**：`scripts.soldier_reinforcement.update` / `hero_*` 这类 update 是**协程体**（内部 `coroutine.yield`）。在外部 `pcall(update_orig, ...)` 后还原伤害字段，会在 yield 挂起期间**一直保持放大**（且每帧重掷），变成"整段存活期全程暴击"。同 `kr-dove-tower-port` 第 12 条 buff 冻结坑同源。
   - ❌ **不要替换全局 `SU.y_soldier_melee_block_and_attacks`**（2026-10-02 之前 reinforcement_more_choice 就这么干）：即便用 `this._flag` 守卫限定本单位，仍是对**全局函数**动刀 —— 其他插件/单位一旦也动它就会互相撕；且 `plugin:unload` 不还原。改成挂在本单位模板的 `attack.fn_damage` 上，零污染。
     （附注：插件里写 `SU.xxx` **不需要**自己 require —— `plugin/plugin_globals.lua:41` 注入了全局 `SU`。别因为"没看到 require"就误判成 bug。）
   - ⚠⚠ **但「注入的全局」是双刃剑：与引擎同名模块撞车**（2026-10-03 sorcerer_split_shot 定稿）。
     `plugin_globals.lua` 往全局塞了一批 helper：`AC(name,...)`=`E:add_comps`（`:74`）、`RT`、`CC`、`T`、`E`、`U`、`SU`、`fts`、`d2r`…
     而引擎里**同名 local** 常是**完全不同的东西** —— 最典型 `AC`：
     | 场合 | `AC` 是什么 | 定义 |
     |---|---|---|
     | 引擎各文件 | `achievements` 模块（`A:inc_check(id,value)`） | 每个文件自己 `local AC = require("achievements")` |
     | 插件全局 | 模板 helper 函数 `E:add_comps` | `plugin/plugin_globals.lua:74` |
     ⇒ 插件里想用**引擎语义**的 `AC`（如 `AC:inc_check("SHEEP_KILLER")`），**必须文件级 `local AC = require("achievements")` 遮蔽**；
     否则命中的是 helper 函数 ⇒ `attempt to index global 'AC' (a function value)`（index a function 立即崩）。
     ⚠ **不能全局改名** —— 插件主入口用 `AC(tt,"render","dps")` 调 helper 的地方不能动（`sorcerer_split_shot.lua:235/:385` 实证）。
     ⚠ **照抄原版函数体时，文件顶部的 local require 区必须一并抄**（`:1247-1263` 逐行抄了 `kr1/game_scripts.lua:1360-1371`，
       唯独漏抄第 4 行 `local AC = require("achievements")` ⇒ 崩）。这是「抄代码漏开头」类 bug 的通用形态。
     ⚠ `require("achievements")` 在插件环境可行：`main.lua:114 search_roots` 含 `"all"` ⇒ `all/?.lua` 命中；
       `plugin_main.lua:7` 是把插件路径**前置追加**到 `FS.getRequirePath()`，不自建独立路径。
     排查口令：见 `attempt to index global 'X' (a function value)` / `attempt to call global 'X' (a table value)`
       ⇒ 先 `grep -n "function X\|X =" plugin/plugin_globals.lua` 看是不是被注入占了。

7. ⭐⭐ **回血优先 `U.heal`**（**2026-10-31 更正**：本体 `all/utils.lua:3256` **确有** `U.heal(target, amt)`，`:3282` 有 `U.heal_with_overflow(target, amt, factor)`；此前「不存在」的结论作废）。它 clamp 到 `hp_max`、返回实际治疗量、触发治疗数字 `hnum`。
   只在**不想播治疗数字**或**按 `hp_max` 比例回血**时才手写「直改 hp + clamp」（`all/scripts.lua:5343`，`scripts.mod_hps.update`）：
   ```lua
   local hp_start = target.health.hp
   target.health.hp = target.health.hp + amount
   target.health.hp = km.clamp(0, target.health.hp_max, target.health.hp)
   target.health.hp_healed = (target.health.hp_healed or 0) + (target.health.hp - hp_start)
   ```
   - ⚠ `signal.emit("entity-healed", this, target, heal_amount)`（`:5350`）**全库没有任何监听者**；
     `health.hp_healed` 也**无消费点** ⇒ **回血不会有飘字**。想要飘字得自己造。
   - ⚠ **满血时通常直接 return / 不回**（`mod_hps.insert` 就这么早退），免得白刷 `hp_healed`。
   - 按**最大生命值比例**回血：`amount = target.health.hp_max * ratio`
     （`hp_max` 就是实战上限，血条分母直接用它，`systems.lua:3273`；无额外乘算层）。
   - ⭐ **按比例「削减」最大生命**（debuff / 侵蚀类被动 —— `weird_archer` 灵魂印记 · `hero_zezitra` 黑魔侵蚀同款）：
     **不是直接掉血**，而是**按当前血量比例缩放**：
     ```lua
     local hp = (type(target.health.hp) == "number") and target.health.hp or hp_max
     local ratio = hp / hp_max
     target.health.hp_max = hp_max * (1 - cut)      -- 永久压低上限
     target.health.hp     = target.health.hp_max * ratio
     ```
     ⇒ 血条**百分比不变**、上限被永久压低、**可乘算叠加**（打 N 次剩 `(1-cut)^N`）。
     ⚠ 只能对 `hp_max` 是**数值**的实体做（个别敌人 `hp_max` 是**数组**，按等级/难度取 ⇒ 乘法崩，
     必须先 `type(hp_max) ~= "number" ⇒ 跳过`）。触发点两处：近战命中挂 `melee.attacks[n].side_effect`
     （签名 `(this, store, damage, target)`，`all/script_utils.lua:2391` 调）；远程命中在弹丸/射线**伤害结算段**手动调。
     （范式实现在 `hero_zezitra/scripts/hero_scripts.lua` 的 `erode_target` / `erode_side_effect`。）
8. ⭐⭐ **短时减伤/增伤 buff —— 用「每帧幂等同步」而不是 mod 实体**（2026-10-01 ember 业火减伤实战定型）：
   - 字段是 **`health.damage_factor`（默认 1，`all/components.lua:39`）= 承受**伤害倍率；消费点 `all/utils.lua:2051`：
     `dvalue = dvalue * entity.health.damage_factor * (1 - protection) + against_extra`
     ⇒ 减伤 8% ⇔ 设 `0.92`。⚠ 与 **`unit.damage_factor`（输出**伤害倍率，攻击方）**完全两回事**，`damage_hooks` 里那个是输出侧。
   - 原版范式（`kr1/hero_scripts.lua:31002` `mod_hero_dragon_arb_ultimate`）是 mod 实体 insert 时 `*= f`、remove 时 `/= f`。**但短暂 buff 别照抄**：
     `modifier` 组件默认 `replaces_lower=true` / `resets_same=true`（`components.lua:877-878`），
     `all/systems/mod_lifecycle.lua:63-99` 里 `resets_same` 只重置 `m.modifier.ts`；**`replaces_lower` 走 `queue_remove_entity`（延迟到 `simulation.lua:200-212` 帧末批处理）**
     ⇒ 旧 mod 的 remove（除法还原）**晚于**新 mod 的 insert（乘法）⇒ 升档算出错值（实测 8%→12% 得 `0.88/0.92 ≈ 0.9565` = **约 4.3%**）。
     且 `game.simulation_systems` 里 `mod_lifecycle` 排在 `main_script` **之前**、`insert_entity` **任一 system 返回 false 就 return**（`simulation.lua:250-254`），时机更难控。
   - **正解**：触发时只**记字段**，由实体自己的 `update` 循环**每帧幂等写**：
     ```lua
     -- 触发点（任意次数/任意顺序都对）
     h.dr_ratio = arr[skill_lvl] / 100
     h.dr_until = store.tick_ts + dur            -- ⚠ tick_ts 单位是【秒】，不换算帧
     -- 每帧（放在主循环汇合点、yield 之前）
     local r, base = h.dr_ratio, h.dr_base
     if r and r > 0 and h.dr_until and store.tick_ts < h.dr_until then
         if base == nil then base = h.damage_factor; h.dr_base = base end   -- 首次进入快照
         local want = base * (1 - r)
         if h.damage_factor ~= want then h.damage_factor = want end          -- 值相等不写，避免无谓标脏
     elseif base ~= nil then
         h.damage_factor = base; h.dr_base = nil; h.dr_ratio = nil; h.dr_until = nil
     end
     ```
     - **`dr_base` 快照**是关键：保住外部在创建期写进去的倍率（`all/level_utils.lua:416` 的 `hero_health_damage_multiplier`、`script_utils.lua:4830` 的缩放），直接 `= 0.92` 会把它们抹平回 1。
     - 幂等 ⇒ **刷新时长 / 取最高档 / 叠加** 全变成改字段策略，与触发次数和顺序彻底解耦；不会出现"乘了几次"。
   - **字段挂 `health`（`h = this.health`）而非 `this.attr`**：英雄死亡重生会重建 health ⇒ buff 不跨命残留。
   - 组合增益想**相乘**时：`base * (1-r1) * (1-r2)`（各部分独立快照），不要写成 `base - r1 - r2`。
9. ⭐⭐ **固定点数加伤 —— 用 `unit.damage_buff`（累加 + 截断），不要用 `damage_factor` 硬凑**（2026-10-01 ember 硬化拳定稿）：
   - 字段 **`unit.damage_buff`（默认 `0`，`all/components.lua:391`）**，语义 = 在 min/max 上**加一个固定点数**。
     官方 API `SU.damage_inc(this, v)` / `SU.damage_dec(this, v)`（`all/script_utils.lua:346/355`）
     实质就是 `this.unit.damage_buff = this.unit.damage_buff ± value`。
   - **消费点**（各攻击路径都要自己确认一遍）：近战 `all/scripts.lua:530`
     `min, max = a.damage_min + this.unit.damage_buff, a.damage_max + this.unit.damage_buff`；
     远程弹丸 `script_utils.lua:1532/1678`，`E.assign_damage` 类在 `:707/:1097/:1400/:2047/:2211/:2264/:2383` 等。
   - ⚠ **别和 `health.damage_factor` 混**（第 8 条）：`health.damage_factor` 是**承受**侧倍率（乘法），
     `unit.damage_buff` 是**输出**侧点数（加法）；`unit.damage_factor` 则是输出**倍率**。三者互不相同。
   - ⚠ **`unit` 组件在死亡重生时不会被重建**：`SU.y_hero_die`（`script_utils.lua:1156-1205`）只重置
     `health.hp` / 位置 / 动画 / `health_bar` ⇒ `damage_buff` **跨死亡保留**。
     想做"死亡清零"得自己在重生钩子里手动 `SU.damage_dec(this, cur_value)`。
   - **capped 叠加的写法 = 增量 + 截断**（原版范例：熊猫鑫「驭体于灵」`kr1/hero_scripts.lua:15757/15804/15905-15907`，
     另存 `mind_over_body_damage_buff_max`，进入 `+`、退出精确 `-`）：
     ```lua
     local cur = this.hero.<skill>_bonus or 0
     if cur >= cap then return end
     local add = per
     if cur + add > cap then add = cap - cur end   -- 最后一段只加差额
     this.hero.<skill>_bonus = cur + add
     SU.damage_inc(this, add)
     ```
     - ⚠ **别写"幂等重算到目标值"**（如 `SU.damage_inc(this, cap - cur)` 一次性拉满）：
       会把**外部光环对 `damage_buff` 的贡献**一起算进 `cur`，或反过来把它抹掉。
       增量 + 自存 `*_bonus` 计数器 ⇒ 只在**自己**那一份上做加法，外部加成原样保留（探针里有专项断言）。
     - ⚠ 探针算期望时注意**截断**：`cap=12`、已有 `8`、每次 `+3` ⇒ 第 1 次得 11、第 2 次得 **12**（不是 14）。
       这一条我自己写错过一次（是探针错，不是代码错）。
10. ⭐⭐ **一个 hook 字段只能挂一个函数 —— 多机制必须串「总入口」**（2026-10-01 ember 实测）：
   - `tt.melee.attacks[1].side_effect` 这类字段是**单值**，第二次赋值 = **覆盖第一次**，不报错、不警告。
     给英雄加第二个"普攻命中触发"的机制时，若直接改这个字段，**旧机制会静默消失**。
   - 正解：改成一个**总入口**分发函数，各机制是它内部的子函数：
     ```lua
     function scripts.<entry>_melee_side_effect(this, store, d, target)
         scripts.<entry>_<mechanism_a>(this, store, d)
         scripts.<entry>_<mechanism_b>(this, store, d, target)
     end
     -- 模板侧只写一次：tt.melee.attacks[1].side_effect = scripts.<entry>_melee_side_effect
     ```
   - ⚠ **参数按最宽的那个传**（有的子函数要 `target`、有的不要），别按窄的那个省参数。
   - ⚠ 落在 `scripts` 全局表上的函数（引擎脚本文件常无 `return`），**必须在 `E.Load` 之后取**；
     校验脚本要断言"模板字段 == 总入口名" **且** "总入口体内同时调用了 A 和 B" —— 只断言字段名会漏掉覆盖回归。
11. ⭐⭐ **「限时的固定点数 buff」= 计数器 + 到期清零 + 刷新**（2026-10-01/02 ember 硬化拳定型）：
   需求形如"每次命中 +N 点，上限 M，**只保留 X 秒**，每次命中刷新"。
   - **叠：增量 + 截断**（同第 9 条）：`add = min(per, cap - cur)`；`cur` 用**自存计数器**，别重算。
   - **刷新窗口**：命中时 `until = store.tick_ts + duration`。
     ⚠⚠ **必须写在"已到上限就 return"的早退之前**，否则叠满后继续攻击不再续窗
     ⇒ 停手前最后一次命中不算数 ⇒ **满层加成提前掉光**（很容易漏，且只在满层+边缘时刻才显形）。
   - **到期清零**：`SU.damage_dec(this, 计数器值)` —— **精确收回自己加过的那一份**。
     ⚠⚠ **绝不能**写"把 `damage_buff` 归零"：那会把**外部光环写进同字段的加成一起抹掉**。
     清完把计数器置 0、`until` 置 nil ⇒ 这是**一次性事件**，重复同步不会二次扣。
   - **判断用 `>=`**（`tick_ts >= until` ⇒ 到期），与"刚好等于"的边界保持确定性。
   - `duration <= 0` 留作"关闭限时"档（退化成永久叠加），描述里也要跟着**不拼**"持续X秒"。
12. ⭐⭐ **buff 计时别只挂在主循环末尾的汇合点 —— 内层等待路径会把它冻住**（2026-10-02 ember 踩到）：
   一个挂着"每帧同步"的短时 buff（减伤 / 限时叠攻）如果只在 `while true` 循环**末尾**同步，
   那么主循环里**所有内层等待路径**（技能动画等待、引导期 cast/shoot/开火循环）`yield` 之后
   **都不会经过那个汇合点** ⇒ 计时在这些路径里**完全冻结**。
   症状极隐蔽：短暂动画里看不出来，一旦引导时长（数秒）≫ buff 时长（几秒），
   就表现为"buff 打不散 / 时间到了还挂着"。
   - **正解**：把本协程里**所有**等待收敛成一个局部闭包，同步动作和 `yield` 绑在一起：
     ```lua
     local function wait_frame()
         ember_sync_damage_reduction(this, store, h)
         ember_sync_hardened_fist(this, store)
         coroutine.yield()
     end
     ```
     然后把协程内**每一处** `coroutine.yield()` 换成 `wait_frame()`。
   - ⚠ 用**源码结构断言**把这条钉死，因为离线 harness 跑不了 tick：
     切片 `hero_<x>.update` 的函数体（`find('function scripts.hero_x.update')` 到下一个
     `function scripts.` 的位置）→ 先去掉行内注释（`body:gsub('%s*%-%-[^\n]*','')`）再数：
     裸 `coroutine.yield` 应**恰好 1 处**（`wait_frame` 内部），`wait_frame` 应 **≥ 定义+各调用点数**。
   - ⚠ 加**新等待分支**时忘了用它 = 这条纪律失效，代码注释里要写明"别再写裸 yield"。
   - ⭐⭐⭐ **「定时补发 / 连发」也是同一类坑**（2026-10-26 `Saurian_Deathcoil` 高效猎手连发实测）：
     在 `update` 顶部判"到点就补一发"**完全不够** —— 蓄力段最长 2.5 秒全待在内层 `while` 里，
     **0.7 秒的连发被吞成 2.7 秒**（实测：主弹 4.30s 出膛，追加弹拖到 7.00s 才飞）。
     症状跟 buff 冻结相反（这里是**延迟**而不是不生效），所以更难联想到同一条纪律。
     - **首选解**：把语义定成「补发算这一次普攻还没打完」⇒ **待发期间整段普攻被闸住**：
       `if not volley and chain_pending <= 0 and <冷却到了> then`。塔不开新蓄力，0.7 秒自然准点，
       而且视觉上不会出现「蓄力动作里冒出一发子弹」；连发链走完才起下一次蓄力（实测准星 5.23s 才出现，
       主弹 4.30s / 追加弹 5.03s）。
     - ⚠ **齐射（多目标瞄准）也要加 `chain_pending <= 0`**：它要瞄 3 秒，且期间 `chain_fire` 被 `volley`
       闸住 ⇒ 不加就把 0.7 秒冻成 3 秒以上。
     - ⚠⚠ 这条解法依赖不变量「**进蓄力时 pending 必为 0**」：能加 pending 的只有主弹发射与连锁掷骰，
       两处都在蓄力之外。改了闸门必须重新确认，否则内层 while 会再次把补发吞掉（第一版就是这么翻的）。
     - **备选解（确实要让蓄力继续跑时）**：把到点逻辑抽成 `update` 内的**局部闭包** `chain_fire(animated)`
       —— 它要改 `chain_pending` / `chain_ts` / `shooting` / `idle_ts` 四个 upvalue，
       只有 `update` 体内的闭包能直接访问（抬高成模块函数就得传一堆引用来回写，净添 bug）。
       顶部调 `chain_fire(true)`（播开火动作 + `y_wait(shoot_time)`）；蓄力内层 while 尾部调 `chain_fire(false)`
       （不播动作、不 `y_wait` —— 那会儿正在播 `shoot_aim`，插 `shoot_loop` 会把瞄准动画打断）。
     - 排队用**计数**不用 bool：连续两次触发要各自顺延 0.7 秒，bool 会互相覆盖；
       `chain_ts` 只在 `pending == 0` 时设，避免覆盖前一个待发时刻。
     - 到点没目标 ⇒ **作废这一次**（别攒着，否则脱战回来会一次性连喷）。
     - **验证「有没有偷偷起新蓄力」的探针手法**：蓄力开始时必然 `queue_insert` 一枚准星 ⇒
       把它 `__probe_ts` 收成数组，断言「主弹与追加弹之间没有新准星」「连锁期间全程只有 1 枚」。
       ⚠ 实体名在 **`e.template_name`** 上（`register_t` 写的是 `t.template_name`），`e.name` 是 nil，
       拿 `e.name` 过滤会静默得到空数组 = 这条断言恒真（我踩过）。
   - ⚠⚠ **「追加的那一发按蓄满伤害算」必须照抄主弹的双乘口径**，否则伤害静默少一半：
     主弹 `damage_total` 已经乘过一次 `tower.damage_factor`，子弹自身又带 `damage_factor`，
     `SU.create_bullet_damage`（`all/script_utils.lua:607`）里 `math.max(1, bullet.damage_factor * value)` **再乘一次**。
     ```lua
     local tpl = E:get_template(a.bullet)
     local _, hi = M.charge_bounds(tpl.bullet.damage_max, tpl.bullet.damage_max, this.tower.damage_factor, 0)
     e.bullet.damage_min, e.bullet.damage_max = hi, hi
     e.bullet.damage_factor = this.tower.damage_factor
     ```
     只写模板 `damage_max`（漏 `charge_bounds`）= 结算值小一整个系数，**不报错不崩**。
     **验证法**：离线真跑 `SU.create_bullet_damage`，断言「追加弹结算值 == 蓄满主弹结算值 == `ceil(f×上限) × f`」
     在 f = 1 / 1.25 / 1.6 三档都成立；探针要区分主弹/追加弹时给追加弹打个**纯标记字段**
     （如 `bullet.sdc_chain = true`，引擎不消费），靠"间隔 < 1 秒"猜会因主弹插队而错位。
13. ⭐⭐ **同一个数值往往有两份「住址」：技能表 vs 定时攻击条目** —— 代码读哪份就要往哪份写
   （2026-10-02 ember 火山 `refund` 实战，症状是"面板调多少都没用"）：
   - 典型结构：数值的**权威配置**落在 `tt.hero.skills.<x>.<field>`（技能表），
     而运行时脚本读的却是 **`this.timed_attacks.list[n].<field>`**（定时攻击条目）。**两张不同的表**。
     `level_up` 必须**逐字段搬运**（ember 火山搬了 `cooldown` / `shots`，唯独漏了 `refund`）。
   - ⚠⚠ 漏搬的后果**完全静默**：`a.refund` 恒 nil ⇒ 下游 `a.refund or 0` = 0
     ⇒ 若它是个"上限/封顶"参数，`math.min(x, 0)` **恒 0** ⇒ 功能整体失效，
     且**面板上的每一项调整都不会有反应**（不报错、不崩、不打印）。
   - **症状识别**：某个"上限/系数"类配置**改了完全没反应**时，先怀疑**读的字段根本不是写的那份**，
     而不是公式错。查法：`grep -n "<字段名>" <插件目录>`，看**写入点**与**读取点**的表名是否一致。
   - **探针配方**（`.workbuddy/probe_ember_skill_fields.lua`，通用）：
     拿**真模板**当 `this` 桩（`E:get_template('hero_<x>')`）→ 跑一遍**真 `level_up`**
     → 再逐个核对 `timed_attacks.list[n].{...}` 的实际值 == 配置值。
     ⚠⚠ **等级要取「技能解锁档」**（如 volcano 的 `xp_level_steps = { [3]=1,[6]=2,[9]=3 }` 要取 3/6/9）：
     取一个**不在表里**的等级（如 10）⇒ `sl` 为 nil ⇒ **整个技能块被跳过** ⇒ 探针会把
     "所有字段都没写"误报成 bug。这个坑我踩过一次（第一版探针用 10 级，全字段 nil）。
     顺带把公式**用真值复算**一遍并与 README 的查表对拍。

## ⭐⭐⭐ 秒杀：`instakill = true` 在 Dove 是死字段，必须换 `damage_type = DAMAGE_INSTAKILL`

（2026-10-23 `Redcap_Dwelling` 从 Kingdom Rush Conquest 移植「临终圣礼」实证）

**症状**：技能触发了（`fn_chance` 通过、挥刀动画播放、`hit_fx` 出了），但敌人**一滴血不掉，连伤害飘字都没有**。不报错、不崩溃。

**根因**：源版本用 `melee.attacks[n].instakill = true` 表达秒杀，而 Dove 的友军近战结算
`SU.y_soldier_do_single_melee_attack`（`all/script_utils.lua`）**只读 `attack.damage_type`**，
`attack.instakill` 在整条友军路径上**零消费点**（全局唯一的读取点是 `kr1/boss_scripts.lua:13230`，
那是**敌方 BOSS 打友军士兵**）。于是该攻击按 `melee_attack` 组件默认值走：
`damage_type = DAMAGE_PHYSICAL`、`damage_min/max = 0` ⇒ **0 伤害普通攻击**。

| | 源版本（Conquest/KR3 系） | Dove |
|---|---|---|
| 写法 | `attacks[n].instakill = true` | `attacks[n].damage_type = DAMAGE_INSTAKILL` |
| 实际伤害 | 目标直接死 | `hp_max × (1 − hp.instakill_resistance)`（`U.predict_damage`）|
| 护甲 | 无关 | **完全无视** |
| `damage_min/max` | 无关 | **被忽略**（填 0 不影响）|

**另一条静默链**：飘字挂在 `health.on_damage_applied` 里，而它只在
`health:on_update` 的 `if actual_damage > 0 then` 分支内被调用。
⇒ damage 为 0 时**`pop` 也不会出**。所以"连字都没有"正是 0 伤害的铁证，比掉血更早出现。

**Dove 的平衡阀 `health.instakill_resistance`**（默认 0 = 一击必杀）：
- `all/difficulty.lua:66`：**「不可能」难度**下 `hp_max > 2000` 的敌人被赋抗性
  `1 − (2000 + delta·e^(−delta/2000)) / hp_max`
- `all/systems/endless.lua:27`：无尽模式累加 `store.endless.enemy_instakill_resistance`
- 抗性 0.5 ⇒ 只打掉半血；**抗性 ≥ 1 ⇒ `predict_damage` 返回 0 或负数 ⇒ 完全免疫**（`> 0` 判断挡住，不会回血）
- ⇒ 移植「秒杀型技能」时这是**新引入的平衡特性**，不是 bug。要严格 1:1「必杀」得另外补偿，先问用户。

**对 BOSS 的两种处理**（源版本常见：普通怪秒杀 / BOSS 改固定伤害）：
1. 秒杀那条攻击加 `vis_bans = bor(F_CLIFF, F_BOSS, F_MINIBOSS)`（刺客 `soldier_assassin` 就是这个写法）
2. 另开一条 `damage_type = DAMAGE_TRUE` + `damage_min/damage_max = 固定值` 的攻击，
   `fn_can` 里 `band(target.vis.flags, bor(F_BOSS, F_MINIBOSS)) ~= 0` 才选中。
   `DAMAGE_TRUE` 在 `U.calc_protection` 里 `protection = 0` ⇒ 真·无视护甲。

### ⭐⭐ 「概率秒杀 + 秒不掉改吃比例伤害」的标准写法（2026-10-24 `Saurian_Deathcoil` 实证）

> ⚠⚠⚠ **先算再写**：Dove 的秒杀实伤 = `hp_max × (1 − instakill_resistance)`，而难度系统**按血量反推抗性**
> （`hp_max > 2000` ⇒ `resist ≈ 1 − 2000/hp_max`，`all/difficulty.lua:64-67`）。
> ⇒ **敌人血量 ×100 的 mod 环境里秒杀只剩 ~2000 点，打不死精英怪**，玩家看到的就是「这技能毫无存在感」
> （离线实测：hp 1000→1000 / 10000→2146 / 100000→2000 / 1000000→2000）。
> 本塔就是这么被删掉的 —— 用户真机测完直接要求「删除秒杀机制」。
> **结论：移植秒杀型技能先问清敌人血量量级；高血量环境请直接用「最大生命值 N% 真伤」。**
> 下面这段写法仍然正确，只是要确认前提成立。

需求形态：每次普攻 X% 概率秒杀；**首领或免疫秒杀者**改为吃「最大生命值 N%」。

```lua
-- ① 判据两条，缺一不可：
local is_boss = band(target.vis.flags, F_BOSS) ~= 0            -- Dove 没有 is_boss 字段，
                                                               -- boss 基模板就靠这个位标（templates.lua:988）
local cannot_kill = (hp.instakill_resistance or 0) >= 1        -- ⚠ 只有 ≥1 才算「杀不掉」

-- ② 先摇一次，摇中才分派（不要先判 boss 再摇 —— 概率要按「每次普攻」算，不是按普通怪算）
if math.random() < chance then
    if is_boss or cannot_kill then
        q[#q + 1] = E.assign_damage(DAMAGE_TRUE, math.floor(hp_max * pct), source_id, target.id)
    else
        local d = E.assign_damage(DAMAGE_INSTAKILL, hp_max, source_id, target.id)

        d.pop = { "pop_instakill" }   -- ⭐⭐ 缺这句 = 秒杀长得和普通掉血一模一样
        q[#q + 1] = d
    end
end
```

- ⭐⭐⭐ **秒杀的表现也在 `d.pop` 上，光设 `damage_type` 不会自动弹特写**：
  `health.on_damage_applied` 末尾的 pops 系统**只读 `d.pop`**（`all/systems/health.lua:596`），
  按 `E:create_entity(d.pop[random(1,#d.pop)])` 在 `source` 或目标头顶弹一下。
  Dove 自带的秒杀特写就是 `templates.lua:710` 的 `pop_instakill`（`pop_0020`，`pop_over_target = true`
  ⇒ 强制弹在**被打的目标**头顶，而不是施法者）。漏掉这句的症状：血瞬间清空、有红色伤害数字，
  但**没有秒杀特写**，玩家看不出是秒杀还是暴击。
  ⇒ 判据：`d.pop` 只在**真秒杀**那一支挂，附伤 / BOSS 改伤那两支**不许挂**（否则每次普攻都弹秒杀特写）。
- ⚠ **`d.pop` 要在入队前挂**：队列里放的就是这张 damage 表，`on_damage_applied` 拿到的还是同一个。
  顺手用 `E.assign_damage(...)` 的返回值变量挂，别写成 `q[#q+1] = E.assign_damage(...)` 再回头改。

- ⭐⭐⭐ **`dodge.pop` / `dodge.pop_offset` 是死字段，和 `d.pop` 完全不同**：
  `d.pop` 有 pops 系统消费（`health.lua:596`），但士兵闪避只置 `dodge.active`；引擎处理它的两处
  （`all/scripts.lua:760`、`precompile/templates/soldier_barrack.lua:130`）只播 `dodge.animation`
  + `signal.emit("soldier-dodge")`，**全库没有任何代码读 `dodge.pop`** ⇒ 写进模板不报错、也永远不弹。
  要做「闪避时飘 MISS!」必须自己建，照 pops 系统那四步：
  `E:create_entity("pop_miss")` → `pop.pos:set(x, y + pop.pop_y_offset)` →
  `pop.render.sprites[1].ts = store.tick_ts`（不写 ts 会停末帧；`pop` 基模板 `animated=false`，
  停住时看似正常，更难发现）→ `queue_insert_entity(pop)`。
  ⚠ 用 `local SIM = require("simulation")` 再 `SIM:queue_insert_entity`，别用裸 `simulation:` ——
  它虽是全局（`all/simulation.lua:7` 没写 local），但插件加载时机不保证已 require 过，
  探针环境里直接 nil（`attempt to index global 'simulation'`）。
  **两个触发点都要挂**：`HOOK(SU,"unit_dodges")` 返回 true 之后（单体近战/单体远程），
  以及自建 AOE 闪避的掷骰成功处（AOE 两条路径都不经过 `unit_dodges`）。

- ⚠ **`instakill_resistance` 在 (0,1) 之间时不要走「改伤」分支**：引擎本来就按
  `hp_max × (1 − resistance)` 结算（`U.predict_damage`），那仍是秒杀语义（只是打掉一部分血）；
  只有 `≥ 1` 才是真免疫。写成 `> 0` 会让「不可能」难度下的高血量怪全部降级成 N% 伤害。
- **比例伤害一定用 `DAMAGE_TRUE`**：按最大生命值的伤害再吃一次护甲（护甲 0.5 直接砍掉 2/3）等于白给。
- **挂在子弹命中处，等级随弹带走**：发弹时写 `bullet.bullet.<技能>_level = pow.level`、
  `..._tower_id = tower.id`；**别在命中时回查 `target.powers`** —— 塔升级换实体、卖掉更查不到。
- 同帧队列顺序是安全的：普攻那笔先入队，目标被打死后紧随的附伤会被
  `health` 的 `if not (h.dead or ...)` 跳过（不重复扣血、不飘字）。
- 眩晕弹/其它弹共用同一个 `update` 时，用**模板标记**区分（如 `tt.bullet.sdc_power = true`），
  并且在函数内部**再判一次**标记（调用点守卫 + 函数自带守卫，将来从别处调不会误加）。
- 附伤若走 `DAMAGE_TRUE` 且目标是「伤害共享」链上成员，会被共享吃到（共享读
  `on_damage_applied` 的 `damage_applied`，只有 INSTAKILL/EAT 被排除）—— 要排除得自己加标记。

### ⭐⭐⭐ 「伤害共享」被删过一次、又按新规则恢复：删/加都是「五处联动」

2026-10-24 在 `Saurian_Deathcoil` 做过「一人挨打、链上全吃」（`health.on_damage_applied` +
`M.share_damage` + 链登记表 + `no_share` 防指数扩散），同一天用户要「去除伤害分享」，整套删；
**同一天晚些时候又要求恢复成新规则**（见下一节「15% 转移」）。所以这段既是删除清单，也是复刻清单。

**数据源（唯一可靠）**：`health.on_damage_applied(store, d, e)` 里的
`d.damage_applied`（护甲/减伤全部结算完），`d.value` 是面板值不能用；钩子是**点号定义**
⇒ `HOOK(H,"on_damage_applied",fn)` 的参数是 `(next, store, d, e)`；
`DAMAGE_INSTAKILL | DAMAGE_EAT` 必须排除（`damage_applied` 是整条血，复制出去等于抹掉整条链）。

**删的时候五处一起摘**（漏一处就留悬空调用或死旋钮）：
1. 主入口 `HOOK` / `UNHOOK` **成对删**。只删函数、`HOOK(...)` 还挂着 ⇒ 进战斗立刻
   `attempt to call a nil value`，而且插件报错即自禁用，看起来像「整个插件坏了」。
2. 机制函数 + 它的私有登记表（`M.share_damage` / `chains` / `register_chain` / `unregister_chain`）。
3. 派发侧的标记字段（`nd.no_share = true`）—— 留着不报错，但下一任维护者会以为机制还在。
4. `config.lua` 的键 **和** `key_label_map` 的标签，两处都删。只删键 ⇒ 面板渲染出
   「改了没反应」的死旋钮；只删标签 ⇒ 面板显示英文键名。
5. 探针里所有引用（`scripts_mod.share_damage` 直接 nil 崩）、文案里的「各承受 X%」、
   以及 `find_upvalue(mod_stun_insert, "register_chain")` 这类**内部 upvalue 断言**
   （它会跟着红 —— 这是好事，改成断言函数已不存在，别改成恒真）。

### ⭐⭐⭐ 复刻范式：「链上成员之间互相转移 X% 伤害」（2026-10-24 第十二轮定稿）

需求原话：「被眩晕弹影响的敌人之间，额外受到其他被影响到的敌人的受到的 15% 伤害」。
落地拆成四件，缺一件就静默失效：

1. **组信息挂实体字段，别放模块表**：`e.sdc_link = { ids = 成员 id 数组, expire_ts = 到期时间 }`。
   ⚠⚠ `hook.E.load` 每关都会 `package.loaded[..._scripts] = nil` 再 `require`
   ⇒ **模块级表整张被换掉**（旧表成孤儿、新表空的），症状是「第一关生效、第二关起静默没效果」。
   实体是 `create_entity` 现建的独立表、移除后随对象丢弃 ⇒ 跨关/死亡都不用手动清。
2. **entry 只做转发，且必须现查当前模块**：
   ```lua
   local SCRIPTS_KEY = PLUGIN .. "." .. PLUGIN .. "_scripts"
   function hook.health.on_damage_applied(next, store, d, e)
   	next(store, d, e)
   	local m = package.loaded[SCRIPTS_KEY]
   	if m then m.share_on_damage(store, d, e) end
   end
   ```
   提前 `local SC = require(...)` 存下来 = 存的是上一关的旧表。
3. **单层保护用 `d.sdc_share` 标记**（转发的伤害带、源头不该参与共享的伤害也带）：
   没有它 ⇒ A→B→C→A 指数扩散。同时**排除源头伤害**是关键需求点 —— 束缚链自己每跳那 12/14/16
   必须带标记（否则 4 人满链每跳互相传 15%，链伤会自己滚起来）。
4. **生命周期两头堵**：`mod_stun_remove` 里先 `clear_link(store, bind.member_ids, bind)` 再删链，
   外加 `expire_ts = tick_ts + duration + 1` 兜底（mod 实体先被清掉时靠它失效）；
   转发时还要跳过 `other.health.dead` 的成员。

数值上：`share_amount(total, ratio) = floor(total*ratio + 0.5)`，为 0 就不派发（避免一堆 0 伤害入队）；
转发伤害用 `DAMAGE_TRUE`、沿用原 `d.source_id`（输出记在原施加者头上），值取 `damage_applied`。

⚠ 探针**不能真跑 `bind_tick`**：它走 `U.find_enemies_in_range` → `all/seek.lua` 的 `id_arrays`
在 love_stub 下是 nil，当场崩 ⇒ 链伤相关只能「源码断言 `d.sdc_share = true` 存在」+
「手工构造带标记的 damage 验行为」。断言源码时 pattern 要带缩进
（`'\n\t\td.sdc_share = true'`），否则 `nd.sdc_share = true` 会把断言变成恒真。


### ⭐⭐⭐⭐⭐ 派发新伤害只能写 `store.damage_queue`，写 `damage_queue_swapper` 会被静默吞掉

```lua
store.damage_queue[#store.damage_queue + 1] = E.assign_damage(damage_type, value, source_id, target_id)
```

`health:on_update`（`all/systems/health.lua:643-746`）的真实结构是：

```lua
local new_damage_queue = store.damage_queue_swapper   -- 上一帧处理完的那张表
table.clear(new_damage_queue)                         -- ⚠ 一进来就清空
local damage_queue_len = #damage_queue                -- 遍历长度在循环前缓存
for i = 1, damage_queue_len do ... end                -- 结算
for i = damage_queue_len + 1, #damage_queue do        -- 遍历期间追加的项搬到下一帧
	new_damage_queue[#new_damage_queue + 1] = damage_queue[i]
end
store.damage_queue_swapper = damage_queue             -- 本帧处理完的 → 变成 swapper
store.damage_queue = new_damage_queue
```

⇒ **写进 swapper 的伤害 100% 被下一帧开头的 `table.clear` 抹掉，永不结算、零报错**
（症状：附伤/秒杀/共享伤害「队列里有、游戏里一滴血不掉」；玩家以为「伤害卡在普攻上限」）。

在 `on_damage_applied` 里追加同样安全：遍历用的是缓存的 `damage_queue_len`，
尾部新增项被第二个 for 搬到下一帧，不会同帧重入。

**验证方式必须跑真 `health:on_update` 看 hp 真减少**，只断言「队列里有这笔」是假绿 ——
本插件 `probe_deathcoil_power` 59 项全绿、进游戏却零伤害，就是这个假绿骗过去的。
最省事的判据探针写法见 `kr-dove-offline-lua-harness`：`health:init(store)` +
`health:on_update(0, ts, store)`，再比 `before - e.health.hp`。

造对象用 `E.assign_damage(damage_type, value, source_id, target_id)`（普通 table，可自由加字段）。

派发侧四条容易写错的：

1. **`source_id` 填施加者**（塔 id），不是弹、不是目标。按塔的弹一秒后就没了，
   `damage_trace` 记到已消失的弹上会直接丢账（插件里的附伤、束缚链伤害都吃这条）。
2. **自己派发的伤害别再触发自己**：如果机制是「一次伤害派生出更多伤害」（共享、连锁、爆炸），
   必须带一个私有标记（如 `nd.no_share = true`）在入口提前 return，否则 A→B→C 指数扩散。
3. **秒杀 / 吞噬的 `damage_applied` 是整条血**：任何「按比例复制伤害」的机制都要用
   `band(d.damage_type, DAMAGE_INSTAKILL | DAMAGE_EAT) ~= 0` 跳过，否则会顺手抹掉整条链。
4. **跨帧状态要能自己回收**：注册表按 `store` 分组 + `setmetatable(t, {__mode = "k"})`
   （关卡结束 store 被丢弃时自动清），查表后除存活检查外还要 `tick_ts - ts > duration` 兜底
   （mod 被非正常移除时没人来注销）。

### ⭐⭐ `E:clone_entity` 是深拷贝 ⇒ 多副本时主身上的「列表字段」必须清

`clone_entity` 走 `quickcopy`（递归拷贝）。若主实体身上已有 `ray_ids = {1,2}`，
第 2 个副本会把这张表**连同内容**拷走 ⇒ 每个副本 remove 时都去删同一条射线（重复删/删别人的）。
模式：克隆后立刻清掉只属于主实体的字段。

```lua
local m2 = E:clone_entity(this)
m2.duplicate = true
m2.ray_ids, m2.bind_id, m2.chain = nil, nil, nil   -- 副本只留自己那一份
```

探针断言：遍历本次插入的副本，`e.ray_ids == nil`（注入「不清」⇒ 2 级/3 级各 FAIL）。

⚠ 注意 `-- 近战 3` 这类攻击若由 `table.deepclone(attacks[2])` 派生，会**继承** `DAMAGE_INSTAKILL`，
必须在其后显式改回 `DAMAGE_TRUE`（顺序写反 = BOSS 也被秒）。

**探针配方**（离线可验，不用进游戏）：
```lua
local a = E:get_template('soldier_x').melee.attacks[2]
ckt('damage_type 含 INSTAKILL', band(a.damage_type or 0, DAMAGE_INSTAKILL) ~= 0)
ck ('不吃 Conquest 死字段', a.instakill, nil)
local fake = { health = { hp_max = 1000, hp = 1000, instakill_resistance = 0,
                          damage_factor = 1, armor = 0, magic_armor = 0, poison_armor = 0 } }
-- ⚠ value 要传真实 damage_max，否则 BOSS 那条（DAMAGE_TRUE）会算出 0 而误报
local d = E.assign_damage(a.damage_type, a.damage_max or 0, 1, 2)
ck('1000 血无抗性 = 秒杀', require('utils').predict_damage(fake, d), 1000)
```
⚠ **必须注入原 bug 反证**：把 `damage_type` 换回 `instakill = true`，上面断言应报
`got=0 want=1000`。这一步做了才能确认断言不是恒真。

### ⭐⭐ 伤害类型＝护甲惩罚系数（`U.calc_protection`，`all/utils.lua:1963-1996`）

Dove 的 12 个基础伤害位**不是标签，是系数**。同一发 100 点伤害打 40% 护甲（`armor` 是 0~1 比例）：

| 类型 | 值 | protection 算法 | 打 0.4 甲 |
|---|---|---|---|
| `DAMAGE_TRUE` | 1 | 0 | 100 |
| `DAMAGE_PHYSICAL` | 2 | `armor - reduce_armor` | 60 |
| `DAMAGE_MAGICAL` | 4 | `magic_armor - reduce_magic_armor` | 60 |
| `DAMAGE_EXPLOSION` | 8 | `p * (0.2p + 0.4)` | 19.2 → 伤害 80.8 |
| `DAMAGE_ELECTRICAL` | 16 | `p * 0.5` | 0.2 → 伤害 80 |
| `DAMAGE_MAGICAL_EXPLOSION` | 32 | `p * (0.2p + 0.4)`（走 magic_armor） | 同上 |
| **`DAMAGE_SHOT`** | **64** | **`p * 0.7`** | **0.28 → 伤害 72** |
| `DAMAGE_RUDE` | 128 | `p * (0.2p + 0.4)` | 19.2 |
| `DAMAGE_STAB` | 256 | `p * (2 - p)`（贴脸收益） | 0.64 → 伤害 36 |
| `DAMAGE_MIXED` | 512 | `(armor + magic_armor) * 0.5` | 按双甲均值 |
| `DAMAGE_POISON` | 65536 | `poison_armor`（独立甲） | 按毒甲 |
| `DAMAGE_NONE` | 0 | `protection = 1`（`==` 精确比较） | **伤害 0** |

- **弓/狙击/火枪的行业标准是 `DAMAGE_SHOT`**（本体 `kr1/archer_towers.lua` 全是它），
  比 `DAMAGE_PHYSICAL` 多穿透 30% 护甲。源版照抄 `DAMAGE_PHYSICAL` 的塔搬进来会明显偏弱，
  但**这是数值改动，得用户点头**（我们是按用户 2026-10-24 指定才改的）。
- 免疫位要单独看：`DAMAGE_PHYSICAL_GROUP`（`:142`）= PHYSICAL + EXPLOSION + **SHOT** + RUDE + STAB +
  ELECTRICAL + AGAINST_ARMOR ⇒ **换成 SHOT 不会绕过物理免疫**（幽灵/幽魂骑士照样 0 伤）。
- `DAMAGE_NONE` 的分支是 `elseif d.damage_type == DAMAGE_NONE`（精确等于），
  所以 `bor(DAMAGE_NONE)` = 0 走这条、`protection = 1` ⇒ **0 伤害的控制弹必须这样写**，别写成 nil。
- 反证配方：探针断言 `d.damage_type == DAMAGE_SHOT` + `predict_damage(0.5 甲) == 65`；
  换回 `DAMAGE_PHYSICAL` 应立刻 `got=50 want=65`（实测过，2 条 FAIL）。

### ⭐⭐⭐ 改对 `damage_type` 也可能一刀不出：`melee.order` 决定谁先被选中

（2026-10-23 `Redcap_Dwelling` 二次返工实证：上一节修完后技能仍然完全不触发）

**症状**：技能面板正常、钱扣了、`disabled` 也确实被升级清成 nil，但战场上**只有普攻**——
`special` 动画不播、没有秒杀、伤害统计里也没有「秒杀」一栏。日志零报错。

**根因**：Dove 选近战攻击段是**按 `this.melee.order` 数组顺序遍历，第一个满足条件的直接 `return`**：

```lua
-- all/script_utils.lua:2618  SU.soldier_pick_melee_attack
for _, i in ipairs(this.melee.order) do
    local a = this.melee.attacks[i]
    if not a.disabled and 冷却好了 and flags 通过 and (not a.fn_can or a.fn_can(...)) then
        ... return a            -- ← 命中即返回，后面的段永远看不到
```

而 `order` 由 `scripts.soldier_barrack.insert` 用 `U.attack_order()` 重新生成（`all/scripts.lua:651`）
⇒ **模板里写 `tt.melee.order` 会被覆盖，写了没用**。

`attack_order` 两边规则不同（这是硬差异）：

| | 源版本（Conquest/KR3 系） | Dove |
|---|---|---|
| 排序键 | `chance` 升序 → **`order_id` 升序** | `chance` 升序 → `cooldown` **降序** → 下标升序 |
| 认 `order_id` 吗 | 认 | **不认**（`all/utils.lua:1687` 函数体里没有这个字段）|

**为什么必然翻车**：从源版本搬来的多段攻击，`chance` 通常都是默认 1、`cooldown` 都是 nil
⇒ Dove 排出 `{1,2,3}`，**普攻永远排第一**；普攻 `chance = 1` 无条件命中 ⇒ 冷却一好立刻 `return`，
第 2 段之后的技能攻击**一次都选不到**。

**改法**：在自己士兵脚本里按 `order_id` 语义把顺序纠正过来（不是写模板）：

```lua
-- 收割BOSS段(order_id=1) → 收割(2) → 普攻(3)
this.melee.order = { 3, 2, 1 }
```

两个调用点都要有：
1. `main_script.update` 的**循环外**——`insert` 已经用 `attack_order` 排过一次
2. `SU.soldier_power_upgrade` 之后——**若某段带 `chance_inc`，升级时引擎会用 `attack_order` 重排**
   （`all/script_utils.lua:2866`），把顺序打回 `{1,2,3}`

⚠ 顺序 `{3,2,1}` 与 Dove 本体 `kr1/hero_scripts.lua:28245` 同款，可放心照抄。
⚠ 把「BOSS 专用段」排在最前面**不会浪费输出**：它的 `fn_can` 查 `F_BOSS|F_MINIBOSS`，
对普通敌人不满足且**不置冷却**，循环直接落到下一段。

**探针配方**（实体级，跑真实引擎函数，不必等真机）：
```lua
_G.simulation = _G.simulation or { queue_insert_entity = function() end }  -- love_stub 缺这个
local e = E:create_entity('soldier_x')
pcall(scripts.soldier_barrack.insert, e, store)     -- 复刻引擎的 order 生成
e.powers.reap.level = 1
SU.soldier_power_upgrade(e, 'reap')                 -- 清掉 attacks[n].disabled
-- 取样 2000 次，统计 SU.soldier_pick_melee_attack 选中了哪一段
```
判据：目标段占比应接近它的 `max_chance`（如 10%）；≠0。**再注入 `{1,2,3}` 反证必须归零**。

⚠ 只看模板字段（`damage_type` / `disabled` / `fn_chance`）**全部正确也会整条失效**——
必须验到「哪一个 attack 被选中」这一层。这是「字段对 ≠ 机制通」的又一实例。

### ⭐⭐⭐ 让普攻附带「按技能等级」的效果：`attack.mod` + `power_name` + 等级 0 闸门

（2026-10-25 `Redcap_Dwelling` 给「杂技」加普攻流血实证）

引擎天生支持「命中即挂修饰符」（`all/script_utils.lua:2393-2420`）：

```lua
if attack.mod then            -- 单层；attack.mods = {..} 可以一次挂多个
    local mod = E:create_entity(attack.mod)
    mod.modifier.target_id = target.id
    mod.modifier.source_id = this.id
    mod.modifier.level     = attack.level          -- ← 技能等级就靠这一行
    mod.modifier.damage_factor = this.unit.damage_factor
    simulation:queue_insert_entity(mod)
end
```

于是「普攻附带一个按技能等级成长的效果」= 三件事：

1. **模板**：`attacks[1].mod = "mod_xxx"`；新修饰符直接拿本体 `mod_dps`
   （`precompile/templates/mod_dps.lua`）——它按 `dmin = damage_min + m.level * damage_inc` 算，
   所以**任意等差数列都能用 `damage_min` + `damage_inc` 表达**（要 4/7/10 ⇒ `min=1, inc=3`），
   不是只能「min=0 + 每级 N 倍」；
   `dps.damage_every` 用**秒**（见下方警告）；`dps.kill = false` 时长伤会被夹到 `hp-1`（永远杀不死），
   想让它能收人头就 `true`；`modifier.replaces_lower = true` 让高等级覆盖低等级
   （默认 `resets_same` 只在同等级时刷新计时，等级不同会直接拒插）。
   ⚠⚠ **改档位时若旧配置是「`inc × 等级`」语义，必须换键名**（如 `bleed_tick=5` ⇒ `bleed_tick_base` + `bleed_tick_inc`），
   老存档里的旧值会被 `apply_config` 读成新语义，4/7/10 就变成 6/11/16。探针加一条「旧键已不存在」防回退。
2. **等级接线**：`attack.mod` 是无条件创建的，等级只从 `attack.level` 来，
   而 `SU.soldier_power_upgrade` 只在 `a.power_name == 技能名` 时才写 `a.level = pow.level`
   ⇒ **必须给普攻补 `power_name = "<技能名>"` 和 `level = 0`**。
   两个反直觉点：①普攻不会被这个分支禁用（它只 `if a.disabled then a.disabled = nil end`）；
   ②同一分支还会把 `chance_inc / damage_inc / cooldown_inc` 加到普攻上 —— 普攻别填这几个字段。
3. **等级 0 闸门**：没买技能时 `attack.level` 是 0，`modifier.level` 也就是 0，
   必须在自定义 `insert` 里 `if (this.modifier.level or 0) <= 0 then return false end`，
   否则「没学技能也在掉血」，或者 `math.random(0, 0)` 每跳 0 点白白刷飘字。

**描述文案**：一个技能带两种效果时，三级描述仍要「同一句话 + 所有数字都在」；
中英占位符顺序经常不同（中文「每 %s 秒造成 %s 点」／英文「%s True damage every %s sec.」）
⇒ `string.format` 的参数要按 locale 分支传，否则英文会渲染成「0.5 True damage every 5 sec.」。

⚠⚠ **`dps.damage_every` 是秒，不要套 `fts()`**（`fts(v) = v / 30`）。
`fts(0.5)` = 0.0167 秒 ⇒ 每秒 60 跳，而真机上看不出"写错"，只觉得"伤害有点高"。
本体参照：`mod_lava.dps.damage_every = 0.2`（秒）、`mod_poison = fts(3)`（0.1 秒）—— 两种都合法，
但别把「秒」当帧传。探针必须写一条**负例**：`dps.ts` 只倒退 0.2 秒时不该出伤害，
否则 `== fts(cfg.x)` 这种「照抄实现」的断言会和 bug 一起绿。

⚠⚠ **自己写协程做周期结算时，`next = tick_ts + interval` 会系统性慢半档**（2026-11-02 导引者实证）：
30fps 下 `1/30 × 6 = 0.19999999999999998 < 0.2`，于是每 6 帧的判定**永远差那一点**，
必须等到第 7 帧（0.2333s）——12 秒实测只打出 52 跳而不是 60 跳，肉眼看不出来、玩家只觉"好像慢了"。
写成**按计划时刻累加**：`next = next + interval`（首帧初始化成 `tick_ts`），
再加一条 `if next < tick_ts then next = tick_ts + interval end` 兜住掉帧补跳。
探针断言要落在**跳数**上（如「12 秒 ≥ 58 跳」），只断言「每跳伤害值」抓不到这个 bug。

### ⭐⭐⭐ 击杀触发类技能：`mod_on_kill` 在 Dove 不存在，走 `track_kills`

源版（KR1/Conquest）表达「击杀后给攻击者挂 buff」用 `melee.attacks[n].mod_on_kill`，
消费点在近战伤害构造处 `all/script_utils.lua:2085`（**先 `U.predict_damage` 预判打死**才建实体）。
**Dove 把这段删了**，全库零引用。

Dove 的替代是击杀记账：`d.track_kills = this.track_kills ~= nil`（`all/script_utils.lua:2383`），
敌人真死时把 id 写进施加者的 `track_kills.killed`（`all/systems/health.lua:728`）。移植三件套：

1. **模板加组件、别设 `.mod`**
   ```lua
   E:add_comps(tt, "track_kills")     -- mod 保持 nil
   ```
   `track_kills.mod` 是「让 `soldier_barrack.insert`（`all/scripts.lua:675`）自动建常驻 watcher」的入口。
   ⚠ Dove 现成的 `scripts.mod_heal_on_kill`（`all/scripts.lua:7104`）语义是**每杀一个立即回固定 hp**，
   跟「持续 N 秒、每秒回一次」的 hps buff **不是一回事**，别拿它顶。

2. **脚本每帧轮询 `killed`**
   ```lua
   local tk = this.track_kills
   if not tk or #tk.killed == 0 then return end
   tk.killed = {}                      -- ⚠ 先清账：没学技能也必须清，否则无限增长
   if pow.level <= 0 then return end
   local m = E:create_entity("mod_xxx_heal")
   m.modifier.ts = store.tick_ts
   m.modifier.target_id = this.id      -- 挂在**攻击者自己**身上
   m.modifier.source_id = this.id
   m.modifier.level = pow.level
   simulation:queue_insert_entity(m)
   ```
   每次击杀重挂一个 + 在 `insert` 里 `U.has_modifiers` → `SU.remove_modifiers` ⇒ **刷新覆盖，不是叠加**（与源版一致）。

3. ⭐ **`mod_hps.insert` 的 `keep_on_max` 差异必须自己补**
   | | 源版 | Dove |
   |---|---|---|
   | 满血判断 | `hp == hp_max and not keep_on_max` | `hp == hp_max`（`all/scripts.lua:6457`，**没有 keep_on_max 分支**）|

   模板里 `modifier.keep_on_max = true` 的（满血击杀也挂 buff、等着接下来挨打回血）在 Dove 会
   被 `mod_hps.insert` 直接 `return false` ⇒ **满血击杀那一下全白给**。在自己的 `insert` 里补满血分支
   （手动设 `hps.ts = tick_ts - heal_every`、`modifier.ts = tick_ts`、emit `mod-applied`），再转交 `mod_hps.insert`。

**探针配方**（真跑 `health:on_update`，别只手塞 `killed`）：
```lua
package.path = './all/systems/?.lua;' .. package.path
local health = require('health')
local store = { entities = {}, soldiers = {}, enemies = {}, auras = {}, tick_ts = 100 }
health:init(store)                       -- 会设 damage_queue / dnum / damage_trace
-- 手搓靶子的 health 必须补全：immune_to / last_damage_types / instakill_resistance
--                              / damage_factor / damage_factor_magical / spiked_armor
local d = E.assign_damage(DAMAGE_INSTAKILL, 0, hero.id, victim.id)
d.track_kills = hero.track_kills ~= nil
store.damage_queue[1] = d
health:on_update(1/30, 100, store)
assert(#hero.track_kills.killed == 1)
```
⚠ `store` 少了 `soldiers`/`enemies` 会在 `health.lua:750` 崩 `pairs(nil)`；
靶子漏 `spiked_armor` 崩 707、漏 `damage_factor` 崩 `utils.lua:2004`。
⚠ 反证：拿一个**没有** `track_kills` 组件的基类单位（如 `soldier_militia`）同样打一枪，
断言 `d.track_kills == false` 且不记账——否则你测不出「记账是不是自动发生的」。

## 冷却控制（返还 / 加速）与「比例化」折算

1. **冷却的判据与入口**：`timed_attacks` 条目上的 `a.ts`（上次施放时刻）。
   可施放条件 `store.tick_ts - a.ts > a.cooldown`（或 `>=`，各技能不一，照抄原脚本）。
   ⇒ **缩短冷却 = 把 `a.ts` 往前移（减）**；写成 `+` 会**加长**冷却（2026-10-01 ember 火山实测踩过）。
   `a.ts = start_ts - cooldown * ratio` ⟺ 返还 `cooldown × ratio` 秒（下次可施放在 `start_ts + cd*(1-ratio)`）。
2. **"引导期被提前打断"的通用结构**：把 `a.ts` 的赋值**延后到引导结束**，用一个 `interrupted`
   标志区分「自然打完」（`a.ts = start_ts`，完整冷却）与「提前结束」（`a.ts = start_ts - cd*ratio`）。
   - ⚠ `interrupted` 要在**最早的 goto/break 之前**声明（Lua 的 `goto` 不能跳进 local 的作用域：
     `<goto L> jumps into the scope of local 'x'`）；若把 goto 改成 `break` 落穿，这个约束就没了。
   - ⚠ 尾部兜底用 `if not interrupted then a.ts = start_ts end`，**别再叠 `started == 1` 之类前置**：
     引导循环体才置位的标志一旦漏置，`a.ts` 会停留在**上一次施放**的时刻 = 白送一段冷却。
   - ⚠ 别让某条退出路径 `goto` **跳过**返还块：那会变成"0 发射却拿不到返还"的静默缺口。
3. ⭐⭐ **可调数值的折算一律用「比例」，不要用「绝对值」**（2026-10-02 ember 火山冷却返还定稿）：
   凡被折算的量，其基数若**玩家可调**（炮弹发数、技能等级、持续时间…），就必须写成
   `剩余 ÷ 总量` 这类**无量纲比例**再乘系数。
   反例：按"每少打一发免 X 秒"折算 —— 玩家把 `shots` 从 6 调到 20，单发价值立刻缩水到 1/3。
   正解：`ratio = (total - fired) / total`，与总发数无关（`shots=20` 打满一半仍恰免 50%）。
4. **上限与特例要分层写，别混进一个表达式**：
   ```lua
   if fired <= 0 then
       ratio = 1.0                                      -- 特例：完全没收益 ⇒ 全免（无视上限）
   else
       ratio = math.min((total - fired) / total, cap)    -- 常规：封顶
   end
   ```
   ⚠ 若把特例塞进同一个 `math.min` 表达式，一旦 `cap` 被玩家调小，特例会静默失效。
   ⚠⚠ **`cap` 这个变量必须来自"读的那张表"**：ember 火山的 `cap` 读的是
     `timed_attacks.list[n].refund`，而配置只写到技能表 ⇒ 恒 nil ⇒ `or 0` ⇒
     `math.min(..., 0)` **恒 0** ⇒ 只要发射过 ≥1 发就**一分不返**，且面板调多大都没反应。
     详见第 13 条「同一个数值两份住址」。
     （ember 火山的**出厂默认** `skill_volcano_refund` = **0.8**，2026-10-02 用户定稿；此前为 0.6。
      ⚠ 用户实机调的 AppData 值可能与之不同 —— 那是他们的实时配置，别当成默认值。）
   ⭐ **"已发射几发"的记账口径要与玩家看到的画面一致**：炮弹有"动画起手 → 弹丸生成"的
     windup（ember 火山是 `shoot_time`），玩家在这中间撤走时会觉得"它明明开火了"。
     做法：炮台侧加一个**只读提示位**（起手置 `firing = true`、弹丸入账后清掉），
     英雄侧 `fired = shots_fired + (firing and 1 or 0)` 并**封顶 total**。
     ⚠ **别**用同一个计数器提前自增 —— 若 `shots_done` 跟着提前置位，炮台会少打最后一发。
5. **数值探针怎么断言**（内嵌在永续协程里的公式没法直接调用）：**源码结构断言 + 公式复算**双管齐下 ——
   ① 断言真实源码含特征串（如 `'math%.min%(%(total %- fired%) / total, a%.refund or 0%)'`）**且旧口径特征串已消失**（防回退）；
   ② 用同构公式复算期望表并与 README 数字对拍。范式见 `.workbuddy/probe_volcano_refund.lua`。
   ③ ⭐⭐ **别把「会被用户改的数值」写死进探针** —— 写死的一定会随用户调平衡腐烂成**假红**
     （2026-10-02 一天踩了两次：`xp_gain_factor` 1.1→1.13 两处期望过期；`probe_ember_volcano_idle_refund`
     更惨，整条公式是旧版 ⇒ 6 条 FAIL 全是假的）。做法：
     - **能在运行时读到的量就当基准**：`local XPF = B.xp.gain_factor`，再 `expect = round(100 * XPF * MULT)`；
       用户改值后探针自动跟随，只有 README/config 需要更。
     - **只有不变量才配写死**：`a.ts` 必须**减**、`ratio ≤ refund`、"已发+剩余 = 1"。
     - **公式型探针（纯算法复算、不跑 tick）必须逐字照抄源码**，并在头部注明「源码改公式则本探针必须同步」；
       源码里"旧版 XXX 不公平 ⇒ 已统一"之类的注释，就是探针没跟上的信号。
     - ⚠ 报 FAIL 时**先查代码/配置实际值**再动手：若 config / `balance.lua` DEFAULTS / README **三处一致**，
       那就是**用户改动 + 脚本过期**，改脚本、别改代码（反面案例：`a.refund` 漏搬运才是真代码 bug，
       判别法见第 13 条 —— 那里"三处不一致"）。

### ⭐⭐⭐ 「击杀 N 个 ⇒ 缩短 X 秒冷却」= 归属识别 + 每轮清零（2026-10-26 `Saurian_Deathcoil` 精准齐射）

三步，缺一都不生效：

1. **致死判据只认 `DR_KILL` 位**：`band(d.damage_result, rawget(_G,"DR_KILL") or 2) ~= 0`。
   ⚠ 别判「目标 hp 现在 ≤ 0」——同一帧里后手补刀也会让 hp 归零，等于谁都能蹭。
   `all/systems/health.lua:691-693` 在 hp 归零时 bor 上去，`on_damage_applied` 时已就位。
2. **归属：`d.source_id` 是子弹、不是塔**。
   `SU.create_bullet_damage(b, target_id, this.id)` 的第三参是**子弹实体 id** ⇒
   在子弹命中处补 `d.sdc_tower_id = b.source_id`（`b.source_id` 是塔 id，建子弹时写的）；
   技能直伤（齐射 / 附伤）本来就以塔为源头，也显式标一份，让下游只读一个字段。
   只写入口不写脚本时要加 `if scripts_mod.xxx then` 守卫 —— 两端不同步时裸调用会让插件报错→自禁用。
3. **按「每轮冷却」封顶 ⇒ 减免记塔实体、起手清零**：
   `this.aim_cd_cut` 累加（`math.min(cap, cut + per_kill)`），起手那一刻 `= 0`；
   判定收口到一个函数 `M.aim_cooldown_now(this)`（基础 × `cooldown_factor` − 减免，下限 0）。
   ⚠ 别把「最多 3 秒」当成整场累计 —— 那样第二轮之后再也不减。

**探针**（三条都要，缺一条就有假绿）：
- 纯函数：构造 `{source_id=子弹id, sdc_tower_id=塔id, damage_result=DR_KILL}` ⇒ 16→15；连击 6 次封顶 13；
  非致死 / 非本塔 / 没买技能都不加。
- 端到端：`run_tower` 里注入 `aim_cd_cut` 量「齐射起手时刻」。⚠ 起手还受普攻蓄力相位影响，
  **差值不是整数秒是正常的**（实测 17.47→15.00，而冷却确实少了 3）；要硬证「主循环真读这字段」，
  把 `aim_cd_cut` 塞满冷却（=冷却 0）⇒ 必须首帧起手。
- 源码断言：LuaJIT 里 `io.open('../mods/local/<插件>/<插件>_scripts.lua','rb')` **能读**
  （相对路径不带中文即可），用它断言两处 `d.sdc_tower_id =` 仍在 —— 补住「只测读法、测不到写法」的漏洞。
  反证：删标记 / 删减免判定 ⇒ 对应断言必须 FAIL。

**「同一个附伤既要给普攻又要给技能」就抽纯函数**：`M.hunter_hp_bonus(target, level)`（算值）+
`M.queue_hunter_bonus(store, id, target, level, source_id)`（入队），两处调用同一份；
文案只在原技能写一次（用户可能要求新技能**不写进描述**，此时 README 也不写）。

## ⭐⭐⭐ 技能等级（`max_level`）、蓄力/返还伤害与多目标齐射（2026-10-24 `Saurian_Deathcoil` 定稿）

### 把三级技能降成两级：只改一处

`power.max_level` 是**唯一开关**，默认 3（`all/components.lua:292`）。本体自己就有两级技能：
`tt.powers.crow.max_level = 2`（`kr1/archer_towers.lua:1759`）。

```lua
tt.powers.charged = E:clone_c("power")
tt.powers.charged.max_level = 2   -- 就这一行
```

UI 全部读它，**不需要任何分支**：`game_gui.lua:8765/8775/9451/9791`（菜单格 / 价格）、
`screen_map.lua:6075-6091`（百科）。价格递增仍走 `price_base + (level-1)*price_inc`。
⚠ 还要同步**删掉第 3 级的 i18n 键**（`..._NAME_3` / `..._DESCRIPTION_3`）和塔菜单 `tt_list` 的第 3 条，
否则百科/详情页会取到一条永远点不到的文案（探针可以断言"能取到的最大等级 == 2"）。

### ⭐⭐ 技能「绝对值」描述容易整体差一档 —— 先实测 level 0/1/2/3 再写文案

`chance_inc` / `damage_inc` 这类字段的语义是「**每买一级加多少**」，
而模板里的 `chance` 在**没买技能（level 0）时就已生效**。两边一叠，绝对描述就会错位一档。

**根因（2026-10-25 查清）**：`all/script_utils.lua:2804` 是
`level_inc = pow.level - (pow._last_level or 0)` —— 首次学技能时 `_last_level == nil`
⇒ `level_inc = 1`，所以 `d.chance += chance_inc * level_inc`（2934 行）等效于
**`chance + chance_inc × 等级`**，不是 ×(等级−1)。

2026-10-25 在 `Redcap_Dwelling` 实测（`SU.soldier_power_upgrade` → `dodge.chance += chance_inc * level_inc`）：

| 杂技等级 | 0（未购买） | 1 | 2 | 3 |
|---|---|---|---|---|
| `dodge.chance` | 0.30 | 0.40 | 0.50 | 0.60 |
| 描述（修复前，错） | — | 30% | 40% | 50% |
| 描述（修复后，对） | — | 40% | 50% | 60% |

即描述公式应为 `chance + chance_inc * level`。判定手法：探针里 `E:create_entity(士兵)`
→ 设 `powers.x.level = n` → 跑 `SU.soldier_power_upgrade` → 打印实际字段，四个等级一次跑完，比读代码快。
⚠ 顺带记住：0 级（没学）就有 `chance` 那份加成是真的 —— `SU.unit_dodges` 只看 `this.dodge.chance`，
不判技能等级。要么接受「白送」，要么把 `chance` 压到 0 改由 `chance_inc` 全权承担（会改变手感，先问用户）。

### ⭐⭐⭐ 「闪避连范围伤害一起闪」——AOE 根本不经过 `unit_dodges`

**症状**：兵营小兵单体挨打会闪（飘 miss / 动画），但被爆炸、横扫、AOE 技能打时从来不闪。

**根因**：`SU.unit_dodges`（`all/script_utils.lua:205`）只被三处调用 —— 单体近战
（`all/scripts.lua:2372`）、两处单体子弹命中（`2234` / `2543`）。真正的 AOE 是独立路径：

| 路径 | 位置 | 是否调 unit_dodges |
|---|---|---|
| 子弹 `damage_radius > 0` | `all/scripts.lua:3130` 循环 `queue_damage` | ❌ |
| 近战 `area_attack` 组件 | `SU.y_soldier_do_single_area_attack`（`script_utils.lua:1976`）循环 `assign_damage` | ❌ |

（`unit_dodges` 内部 `is_special_attack = ranged_attack or attack.type == "area"` 会打 0.6 折，
但那只覆盖「单体远程」和「`type="area"` 的单体近战」，真 AOE 用不到。）

**做法（三步，全在插件侧）**：

1. **模板打标记**：给该兵种顶层加一个自定义字段，值是系数
   ```lua
   tt.redcap_aoe_dodge = cfg.dodge_aoe_factor   -- 0.5 = 概率减半，0 = 关闭
   ```
   `entity_db.create_entity` 走 `quickcopy(t)`，后者是**逐 key `table.deepclone`**（`entity_db.lua:9-15`）
   ⇒ 任意自定义顶层字段都能带到实体，且不共享模板。别往 `tt.dodge` 里塞未注册字段来自证「更内聚」，
   顶层最省事。

2. **给子弹 AOE 打标记**（覆盖「范围内只有 1 个兵」这种同源计数识别不了的情况）
   ```lua
   function hook.SU.create_bullet_damage_without_pops(next, bullet, target_id, source_id)
       local d = next(bullet, target_id, source_id)
       if d and bullet and (bullet.damage_radius or 0) > 0 then d.redcap_aoe = true end
       return d
   end
   -- _and_value 版本同样处理（技能先建 0 值伤害再赋 value）
   ```

3. **结算前扫描**（`health:on_update` 是**冒号**定义 ⇒ handler `(next, self, dt, ts, store)`）
   ```lua
   function hook.H.on_update(next, self, dt, ts, store)
       aoe_dodge_pass(store, store.damage_queue, ts)   -- 改 d.value = 0 就整条作废
       return next(self, dt, ts, store)
   end
   ```
   判「是 AOE」的两条：`d.redcap_aoe` 为真，**或** 同源命中 **≥2 个不同目标**
   —— ⚠ 必须按 `target_id` 去重，多段攻击（`hit_times`）同帧打同一个目标也会有多条，
   简单计条数会把多段攻击误判成 AOE，白送闪避。
   排除项照抄 `unit_dodges` 口径：眩晕、`DAMAGE_NO_DODGE`、`DAMAGE_ARMOR`/`DAMAGE_MAGICAL_ARMOR`
   （破甲不是伤害）、`DAMAGE_INSTAKILL`/`DAMAGE_EAT`、`health.dead`。
   掷中后置 `dodge.active / last_attack / last_dodge_ts / from_ranged_attack` 交给主脚本清理，
   视觉链路与原生闪避一致。

**为什么改 `d.value = 0` 就够**：`health:on_update` 里 `actual_damage = U.predict_damage(e, d)`，
只有 `> 0` 才设 `damage_applied` ⇒ 0 值不进扣血分支、不飘字、不触发 `track_damage`（吸血）
与 `track_kills`（击杀记账）。

**探针要点**：
- 主入口 `return hook` ⇒ `require('<P>.<P>')` 拿到的**就是** hook 表；写 `mod.hook.X` 会被
  `auto_table_mt` 自动建成空表，断言全假红。
- 真跑 `H:on_update` 前必须 `H:init(store)`（建 `damage_trace` 等模块 upvalue），
  否则一进扣血分支就 `attempt to call upvalue 'damage_trace' (a nil value)`（`health.lua:681`）。
  被闪的那条因为不进分支反而「跑得通」—— 所以**必须有单体对照组验证真的会掉血**，
  否则这条测试恒绿。
- 概率断言要跑万级循环（`chance=0.6` ⇒ AOE 实测 ≈0.3）；再配一个「单体对照组恒 0」，
  证明减半只作用于范围。

### 「+X% 攻速」的口径：频率 ×(1+X) = 冷却 ÷(1+X)

```lua
-- ✅ 正确
cooldown * tower.cooldown_factor / (1 + spd_bonus)
-- ❌ 错误：+80% 会变成 0.2 倍冷却（= 频率 ×5），差 2.8 倍
cooldown * (1 - spd_bonus)
```

用户说的「攻速 +40%」这类都是**界面标度**（40 就是 40%），落到代码是 `0.4`。
探针要断言「可反推口径」的量（如把 `cooldown_factor` 设 0.8 ⇒ 两发间隔变成基数的 0.8 倍），
只断言"变快了"抓不到乘除写反。

### 「蓄力：每 N 帧 ×1.1，蓄满或预测可击杀才出膛」+「差额转存」（源版 `SaurianSniper`）

**先看源版怎么写，别凭感觉造**：`kr1/game_scripts_conquest.lua:5478-5680` 是这套机制的唯一权威，
`kr1/game_templates.lua:16082`（`charge_tick = fts(10)`）与 `:15976`（`charged_damage = 0`）是字段。

抽成 4 个纯函数 + 1 个等级映射，主循环只负责协程节奏 —— 这样每一条公式都能离线断言：

```lua
function M.charge_step(value, growth)                       -- :5545-5548
	return math.max(1, math.ceil((value or 1) * (growth or 1.1)))
end

function M.charge_bounds(base_min, base_max, damage_factor, charged)  -- :5514-5522
	local f, c = damage_factor or 1, charged or 0
	return math.max(1, math.ceil(f * (base_min or 0))) + c,
		math.max(1, math.ceil(f * (base_max or 0))) + c
end

function M.charge_total(value, damage_max)                  -- :5592-5598
	return math.min(damage_max or 0, value or 0)
end

function M.charge_refund(damage_max, total, factor)         -- :5656-5665
	if not factor or factor <= 0 then return 0 end
	local gap = (damage_max or 0) - (total or 0)
	if gap <= 0 then return 0 end                            -- 蓄满 ⇒ 不返还
	return math.ceil(gap * factor)
end
```

**核心不变式（最值得写的那几条断言）**
- 下限/上限**加的是同一个 `charged_damage`** ⇒ 存量抬的是整段区间，不是只抬下限。
- 实际伤害 `min(damage_max, value)` ⇒ 蓄过头不会破上限。
- 返还只存**差额 × 系数**、且蓄满 / 目标到终点 / 0 级都归零 ⇒ 不会「越打越强」滚雪球。
- 「66 蓄到 142 需要 8 格」可以整段循环跑出来断言，这比单点断言更能锁住节奏。
  ⚠⚠ **每格实际耗时 = (`charge_tick_frames` + 1) 帧，不是 `charge_tick_frames` 帧**：循环条件是
  `store.tick_ts - charge_ts > charge_tick`（**严格大于**）+ 逐帧推进 ⇒ 36fps 也会在整数格之后再多等一帧。
  所以 `charge_tick_frames=3` @30fps 蓄满 **≈ 1.07 秒（8×4 帧）**，按公式算出来的 0.8 秒是错的 ——
  用户问「蓄满要多久」一律按 `(F+1)/30 × 格数` 报，别拿 `F/30 × 格数` 糊弄。
  ⚠ 想让「蓄满正好用满 2.5 秒上限」：`F=8` ⇒ 每格 9 帧 = 0.3 秒，8 格 **≈ 2.4 秒蓄满**（实测首发 4.3 秒
  = 冷却 1.7 + 蓄力 2.4 + 前摇，枪与枪间隔 ≈ 2.7 秒），2.5 秒上限只剩 0.1 秒余量、仍蓄得满；
  **`F=9` 会被 2.5 秒截断在第 7 格（136 而不是 142）**，差额照旧返还 —— 贴着上限设必然打不满。
  ⚠ 余量这么薄，`charge_growth` 一旦调小（格数变多）就会开始截断；改 `F` 后必须重跑 `dps` 看首发/间隔。
  ⚠⚠ **改伤害区间会连带改蓄力格数**（`ceil` 逐格 ×1.1：56→132 是 9 格、66→142 是 8 格，浮点尾巴还会让 90×1.1=99.000…1 变 100）⇒
  探针里「只蓄 2 格 = 81」「3 格 = 90」「差额 78 进下一发基数」这些**中间值是手算写死的**，
  只改 `config` 会让 `dps` 探针红 4 条，必须逐个按新序列重算（`charge_step` 在 Lua 侧算是唯一权威）。

**协程里必须照抄的 6 件事**
1. **`charge_tick` 要乘 `tower.cooldown_factor`**（源版 `:7877` 同款）：攻速科技同时缩短蓄力与冷却，
   漏乘的表现是「攻速加了但蓄满时间不变」，离线只有把 `cooldown_factor` 设 0.8 再数格子才抓得到。
2. **提前释放 = 每帧 `U.predict_damage(enemy, probe) >= enemy.health.hp` 就 `break`**（`:5578-5583`）。
   ⚠⚠ `U.predict_damage`（`all/utils.lua:2002-2044`）会读 `damage_type` / `value` / `reduce_armor` /
   `reduce_magic_armor` / `hooks` **五个字段**，少一个就 `attempt to index nil`。
   做法：循环外建一张 `probe` 表，**每帧只改 `probe.value`**（每帧新建表会制造垃圾）。
3. **中断条件含「目标死 / 走到路径终点」**（`P:next_entity_node(enemy, store.tick_length)` 为 nil）⇒
   置 `aborted`，撤准心与射线后 `goto continue_main` 重挑目标；否则弹丸飞向尸体只放 `hit_fx` 不掉血。
4. **射线起点每帧跟着射手朝向量**（`:5557-5562`）：用 `U.animation_name_facing_point` 拿到 `aidx`，
   `r.pos = this.pos + a.bullet_start_offset[aidx_r]`、`r.bullet.from = V.vclone(r.pos)`。
5. **蓄满光效只在「刚亮起」那一帧补一次音效**：源版用 `charged` 变量做一次性标记
   （`:5340-5348` 显示 `sprites[6]`、`:5660-5662` 播 `SaurianSniperCharge`）。写成「有存量就每帧播」= 音效复读。
6. **带存量的一发换 `hit_fx` / 音效**（`:5625-5629`）：源版还会把 `prefix` 换成蓄力版子弹，
   本插件图集没烘那套帧 ⇒ **只换 fx / 音效，不换贴图**（别为了"逐字照搬"去补资产）。
7. **蓄力时长上限要做成配置键**（用户会说「蓄力最多 X 秒」）：循环体开头
   `if charge_max > 0 and store.tick_ts - charge_begin >= charge_max then break end`。
   ⚠ 这是**正常出膛不是中断** —— 别复用 `aborted` 分支（那会撤弹重选目标 = 永远打不出去）；
   没蓄满的差额照常走 `charge_refund`，于是形成「截断 → 返还 → 下次上限更高」的稳态。
   `0 / nil = 不限制`，并给一条「运行期把上限压到 0.3 秒 ⇒ 这一发只蓄 2 格」的探针，
   否则这个旋钮是死是活没人知道（本例实测：压到 0.3 秒后打出 69 而不是 132，下一发基数 +95）。

**节奏口径：间隔 ≈ max(冷却, 蓄力)，不是两者相加**
`a.ts` 是在**蓄力开始**时更新的（源版同款），所以蓄力期间冷却并行在走。
- 蓄力 3.0 秒 + 冷却 2.2 秒 ⇒ 间隔 ≈ 3.3 秒（蓄力主导）；
- 蓄力 0.9 秒 + 冷却 1.7 秒 ⇒ 间隔 ≈ 1.73 秒（**冷却主导，蓄力被完全盖住**）。
⇒ 用户说「蓄力 X 秒」时，先算蓄满要几格：`ceil(log(damage_max/damage_min) / log(growth))` 格 ×每格秒数。
如果这个值比冷却短，蓄力机制在实战里基本只剩「视觉」，调参时要提醒用户。

**「攻速加成有没有进蓄力」怎么验**：蓄力与冷却**都乘** `cooldown_factor`，
所以「谁主导」的比值恒定 —— 只改 `cooldown_factor` 永远看不出漏乘。
唯一能抓的是**不随攻速缩放的固定秒数上限**：设 `charge_tick = 0.4 秒/格`、`cooldown_factor = 2`
⇒ 每格 0.8 秒 ⇒ 2.5 秒上限内只蓄 3 格（56→62→69→76 = 76）；
把乘法删掉则仍 0.4 秒/格 ⇒ 6 格 ⇒ 93。**用「伤害数字差 76 vs 93」判，比读源码可靠。**

**⭐⭐⭐ 蓄力期间挂的准心 / 射线：只凭 `a.ray_id` 回查会崩，必须存对象**

蓄力循环里要每帧把射线起点跟到枪口（`r.pos = this.pos + a.bullet_start_offset[aidx]`），
源版写的是 `store.entities[a.ray_id]`。**蓄力回归后这条必崩**：
射线在「释放/中断」时被 `queue_remove`，同帧又有新实体（齐射准星、弹丸）拿到同一个 id，
于是 `store.entities[a.ray_id]` 返回一个**没有 `.bullet`** 的对象 ⇒
`attempt to index field 'bullet' (a nil value)`，每帧一条、整座塔停摆。

```lua
					a.ray_id, a.ray_ent = ray.id, ray        -- 建的时候两个都存
					...
					local r = a.ray_ent                      -- 用对象，不用 id
					if r and store.entities[r.id] == r and r.bullet then
						r.pos.x, r.pos.y = this.pos.x + a.bullet_start_offset[aidx_a].x, ...
						r.bullet.from = V.vclone(r.pos)
					end
```
- 判活一律 `store.entities[e.id] == e`（对象池会复用 id，`health` 也会骗人）。
- `M.remove(this, store)` 里撤准心/射线同理：按对象删，别按 id 删（按 id 会误删别人的实体）。
- ⚠ 这类崩**离线只在「多目标齐射 + 普攻同时存在」的用例里才复现**（本例 case D），
  单目标用例永远撞不到 ⇒ 探针里必须留一个三目标用例。

**血泪：蓄力与「连打叠层」不能共存**

同一天里先被要求删蓄力改成「连打同一目标叠层（每层 +X% 伤害 / +Y% 攻速）」，接着又被要求
「叠层删了，回归原来的蓄力」。教训不是"哪种更好玩"，而是：**两者都在改「这一发的伤害基数」**，
一个是时间驱动、一个是次数驱动，同时存在就有两套乘算口径、面板/描述也说不清。
换机制时**整套删干净**（纯函数 + 主循环分支 + config 键 + `key_label_map` + 描述 + 探针 section），
并在探针里留「旧机制已删」的哨兵（`function M %. stack_new` 必须查不到、旧 cfg 键必须 nil）。

### ⭐⭐⭐ 「人没拉满 ⇒ 缺口按比例补给已命中者」：缺口要**每跳重算**，单人也要有分支

需求形态（用户 2026-10-24 第六轮）：技能最多拉 N 人，实际只拉到 k 人 ⇒
「每个没拉到的敌人」那一跳伤害的 50% 平摊给已命中的 k 人。塔自己每 0.2 秒对链上每人结算一跳。

```lua
local max_n  = this.max_count or #ids    -- ⚠ 建链时快照进链实体
local miss_n = max_n - #alive            -- alive = 当前存活成员（死了的等同没拉到）
local bonus  = 0
if miss_n > 0 then
	bonus = math.floor(miss_n * base * (cfg.bind_miss_share or 0.5) + 0.5)
end

-- 累进取整：第 i 人拿 floor(bonus×i÷n) − floor(bonus×(i−1)÷n)
-- ⇒ 各人加起来恰好 = bonus，余数自然落在靠前的成员身上，不用额外补差
local acc = 0
for i = 1, #alive do
	local cum = math.floor(bonus * i / #alive)
	d.value = base + (cum - acc)
	acc = cum
end
```

四个必须做对的：

1. **`max_count` 在建链时写进实体**（`bind.max_count = link_count`）。别在每跳里
   `store.entities[source_id]` 回查塔的技能等级 —— 塔升级会换实体，回查会退化成兜底值。
2. **缺口按「当前存活数」算**，不是建链时的 `#ids`。链上的人被打死 = 更打不中 = 该补更多；
   用 `#ids` 会让「死了两个」还按满员补，补偿永远不涨。
3. **只命中 1 个人也必须建链**。`if #chain_ids >= 2 then` 这种守卫会让「人最少 = 补偿最该生效」
   的场景**零输出**（实测：3 级只拉到 1 人时整条链根本不建，一笔伤害都没有）。
   给单人链一条独立分支：`this.pos` 贴住目标、按 `damage_every` 结算，目标死则 `queue_remove`。
   不要硬塞进「两端来回弹」的主循环 —— 那里 `seq` 找不到第二个端点就直接 `queue_remove`。
4. **`math.random(min,max)` 换定值**：`damage_min == damage_max` 时没必要随机；
   而且 `base * damage_factor` 是浮点，传给 `math.random` 会因「无整数表示」崩。用 `math.floor(x + 0.5)`。

### 「每 N 秒瞄准 M 名敌人、瞄准 T 秒后齐射」——复用闲置射线

先看模板里有没有现成但没人用的瞄准线（本例 `sdc_ray_aim` + 自管生命周期的 `M.ray_aim_update`）：
它已经会跟随目标 / `ray_duration` 兜底，**比新写一套省掉全部生命周期坑**。
⚠ 但它当年那套「目标死就自己 `queue_remove`」**恰好和「瞄准期改锁」冲突** —— 见下面
「### 瞄准期目标死亡 ⇒ 改锁」一节，做改锁时第一件事就是把自删摘掉。

```lua
function M.aim_start(this, store, a, level, list)
	local targets = M.aim_pick(list, M.aim_count(level))
	local windup = cfg.aim_windup or 3
	local volley = {
		hit_ts = store.tick_ts + windup,
		mult = M.aim_mult(level),
		target_ids = {}, ray_ids = {},
	}
	for i, t in ipairs(targets) do
		volley.target_ids[i] = t.id
		local ray = E:create_entity(a.ray)
		ray.pos.x, ray.pos.y = mx, my
		ray.bullet.target_id = t.id
		ray.ray_duration = windup + 1        -- 逐根覆盖模板兜底值
		queue_insert(ray)
		volley.ray_ids[i] = ray.id
	end
	a.aim_ray_ids = volley.ray_ids           -- 塔被卖/被毁时 remove() 要把没结算的线撤掉
	return volley
end
```

**几条必须踩过的：**
- **多目标直接拿 `U.find_foremost_enemy` 的第二个返回值**：它是"射程内所有敌人、已按最靠前排序"的
  整张列表（`all/seek.lua:460`：`return result[1], result, ...`），取前 N 个即可，不用二次搜索。
- **齐射伤害不要走子弹**：走子弹会再触发一次"命中时附加 X% 最大生命值"这类 `damage_hooks`，
  倍率被二次叠乘。直接 `E.assign_damage(DAMAGE_SHOT, dmg, tower_id, target_id)` + `queue_damage`。
  （⭐ `store.damage_queue` 每帧开头被 `table.clear`，写进 `damage_queue_swapper` 永不结算。）
- **瞄准期停火但不阻塞协程**：主循环里用 `if not volley then ...普攻... end` 挡住普攻，
  齐射只在 `store.tick_ts >= volley.hit_ts` 那一帧结算一次（不要用 `y_wait` 睡 3 秒，
  那 3 秒里连锁弹、眩晕插入全停）。
- **倍数只乘「模板随机值 × `tower.damage_factor`」**：`math.random(bullet.damage_min, bullet.damage_max)`
  → `* damage_factor * mult`。⚠ 别把普攻的**蓄力值 / 返还存量**乘进来（齐射不走蓄力循环，
  再叠一次就等于「白送一发满蓄」；本例 `M.aim_damage(base_dmg, damage_factor, mult)` 三参数就够）。
- **瞄准期的普攻停火是能被探针抓的**：`during-aim shots` 必须是 0；去掉 `not volley` 守卫立刻红。
- ⚠ 普攻也建射线时（蓄力视觉同样用 `a.ray`），**射线数量不再等于目标数** ⇒ 认齐射只能按
  「同一 `store.tick_ts` 同时建出 N 根」的时间戳分组，不能数总数。
- 灰线用 `render.sprites[1].name` 识别（实体上没有 `.name` 字段），别按 id 猜。
- **三技能必须用弧形槽 5 / 6 / 7**（`tower_menu_button_places`：`1..4` 是四技能方阵坐标、
  8=集结、9=出售）；保持两技能的 `1/2`，第三个按钮会叠在第一格上且**零报错零日志**。

### 瞄准期目标死亡 ⇒ 改锁（2026-10-26 `Saurian_Deathcoil` 精准齐射）

需求形如：「瞄准期间敌人死亡会瞬间换到范围内其他敌人身上」＝锁死的目标死了要把这一格
**当帧改锁**到射程内另一个还没被锁的敌人，而不是白丢一发。四件事按顺序做：

**① 状态按「格」存，别用三个平行数组**
平行数组（`target_ids` / `rays` / `marks`）查不到「这格属于谁」⇒ 无法整格换人。
```lua
volley.slots[i] = { id = t.id, ray = ray, mark = mark, dropped = false }
```
`rays` / `marks` 仍保留（`M.remove`、撤视觉按数组遍历），但**永远不从里面删元素**
（删了 `ipairs` 会断在半路），作废只置 `slot.dropped = true`，由结算端跳过。

**② 死亡判据要三件，只判 `health.dead` 会晚一帧**
```lua
return not e or not e.pos or not e.health or e.health.dead or (e.health.hp or 1) <= 0
```
`all/systems/enemy.lua:87` 是「先 `hp <= 0`，同一帧里再置 `dead`」⇒ 同帧中间态判不出来，
表现是准星在尸体上多停 1 帧；再有「敌人漏水直接 `store.entities[id] = nil`」这种情况也要算死。

**③ 改锁要「四件同步 + 当帧就位」**
`slot.id` / `volley.target_ids[i]` / `ray.bullet.target_id` / `mark.modifier.target_id` 全改；
并且**当帧**把灰线端点 + `sp.r` 角度 + `sp.scale.x` 长度、准星 `pos` + `sp.scale` 体型 + `sp.offset.y`
全部抄到新目标身上。视觉协程是**下一帧**才跑，不抄就会有一帧停在尸体上 ——
「瞬间换过去」的手感全靠这一下。

**④ ⚠⚠⚠ 视觉实体必须摘掉「目标没了就自删」**
原来 `ray_aim_update` / `aim_mark_update` 里都有 `if not target ... then queue_remove(this); return end`。
改锁要靠它们**活着被改 id**，自删和换人在同一帧抢 ⇒ 玩家看到的从「换到别人身上」退化成「凭空消失」。
改法：只在 `target and target.pos` 成立时更新几何，其余照常 `yield`；
寿命交给「兜底 `ray_duration` / `mark_duration` + 拥有者 `aim_resolve` / `remove` 主动撤」。
⚠ 同一个模板还被普攻蓄力复用（`a.ray`），它在中断/出膛时都由塔显式 `queue_remove` ⇒ 不受影响。

**⑤ 排队与去重**
- `locked` 集合在换人前建好（含还没作废的各格自己），否则两根线会锁到同一个敌人。
- 换成功后要 `locked[旧 id] = nil`、`locked[新 id] = true`，否则下一格会把它当空位。
- 找不到替补（射程内全被锁 / 已无敌人）⇒ 这一格作废：撤线撤准星、结算跳过，不许「对着空地等 3 秒」。

**⑥ 挂点：结算块之后、`tower.blocked` 之前**
```lua
if volley and store.tick_ts >= volley.hit_ts then ...resolve...; volley = nil end
if volley then M.aim_retarget(this, store, volley, a, at.range) end
if this.tower.blocked then coroutine.yield() ...         -- ⚠ 被挡时瞄准照走，也要能换人
```

**探针配方**（`probe_deathcoil_retarget.lua`，52 项，直接调函数不跑协程）：
`aim_start` → 手动弄死某格（三种形态各一遍）→ `aim_retarget` → `aim_resolve`，断言
格 id / 灰线 `target_id` / 准星 `target_id` / 端点坐标 / 角度 / 缩放 / `dropped` / 结算 target 集合。
**五条反证**（都实测过，缺一条就是假绿）：
`aim_retarget` 改空操作 ⇒ 23 FAIL；判据只留 `health.dead` ⇒ 8 FAIL；
灰线恢复自删（源码里 `queue_remove(this)` 计数变 2）⇒ 1 FAIL；
挑替补时不排除已锁 id ⇒ 23 FAIL（两格锁同一个）；挑替补只判 `is_valid_target`（只认 `health.dead`，会把 hp=0 的尸体放进来）⇒ 6 FAIL。
⚠ 原来那些「目标死亡 → 视觉自删」的旧断言必须**反向重写**，否则改动会被旧契约拦住。

### 给瞄准叠一层「贴在敌人身上」的特效（复用别的插件的素材）

用户常见要求：「用 XX 插件里那个单位的秒杀/瞄准特效」+「线和瞄准应该共存」（不是替换）。

**① 素材必须重烘成自己的小图集，不能直接引用对方文件**
- `db_atlas` 是**单表、后加载者覆盖** ⇒ 同一个帧名（如 `kr6_mk_*`）在两个插件里 `f_quad` 不同，
  谁后加载谁把对方的图错位；而且会强依赖「对方插件装没装 / 谁先加载」。
- 做法（`gen_sdc_aim_atlas.py` 可照抄）：读对方 `.lua` 里目标帧的 `f_quad` → 从对方大 png 裁图 →
  重排到自己的小页（保留 `size` / `trim` 原值，只改 `f_quad` / `a_size` / `a_name`）→ 帧名换成
  自己的独占前缀 → 写 `<插件>_xxx.lua` + `-1.png`。
- **加载尺度单独定**：插件主图集可能是 `0.7111`（1080 基准），但若用户要的是「和对方插件里
  看到的一样大」，就按 `ref_scale = 1` 单独 `I:load_atlas`（多数 KR6 搬运插件都是 1:1 加载）。
  给个 `xxx_scale` / `xxx_offset_y` 配置项，用户嫌大嫌高能直接调，不用改代码。
- `hook.I.unload_atlas` 里要把新图集**一起拦住**（`name == CUSTOM_ATLAS or name == NEW_ATLAS`），
  否则换关被卸载、特效消失。缺 `.lua` 时只 `log.warning`，逻辑照跑（伤害不该被视觉拖死）。

**② Dove 的 `mod_track_target` 没有 `use_head_offset`**
KR6 的头顶标记模板写 `modifier.use_head_offset = true`，但 `all/scripts.lua:5730-5774` 只认
`health_bar_offset` / `use_mod_offset` ⇒ 照搬会在目标**脚底**画。要么自己写 update：
```lua
this.pos.x, this.pos.y = target.pos.x, target.pos.y      -- 每帧跟随
local oy = (target.unit and target.unit.hit_offset and target.unit.hit_offset.y or 0) + cfg.xxx_offset_y
s.offset.x, s.offset.y = 0, oy                          -- ⚠ 每帧「重算」不是「累加」
```
抬升值若写成 `s.offset.y = s.offset.y + lift` 就一帧一帧往上飞（离线能断言：两帧后偏移不变）。

**②b ⭐⭐⭐ Dove 世界坐标 y 轴「+向上」，别按图集直觉取反（2026-11-02 导引者两次实证）**
`unit.hit_offset.y` / `mod_offset.y` / 飞行高度全是**正数 = 向上**（空军
`hit_offset.y = flight_height + 12`，见 `kr1/barrack_towers.lua:2148`）。而图集帧的
`trim.y` 是**从画布顶部往下数**——两套 y 方向相反：
- 「发射点/挂点提到头部」这类**向上偏移**必须取**正数**：写 -28 实测更向下（用户指认
  「调反了」才翻正）。换算公式：`(锚点y - 头部图集y) × ref_scale × sprite_scale`。
- 自绘弹道/射线打**空军**时，目标端 y 必须补 `tgt.unit.hit_offset.y`（引擎远程攻击同口径
  `b.to.y = pos.y + hit_offset.y`，`all/script_utils.lua:1855`），否则连线连到空军脚下。
- 哨兵/弩类不打空军就 bans `F_FLYING`，无需处理；打了才要补。

**③ 临时视觉存「实体本身」不存 id**
`queue_insert` 是**帧末落地** ⇒ 同一帧回查 `store.entities[id]` 可能拿不到 ⇒ 撤不掉就留残影
（射线当年就这么堆起来的）。`volley.rays[i] = ray` / `volley.marks[i] = mark` 存对象，
`queue_remove(e)` 直接收；再在塔上留 `a.aim_rays / a.aim_marks` 让 `M.remove` 兜底。
结算时**两套一起撤**，并把字段置 nil。

**④ 探针要点**
- 建出几个：按 `render.sprites[1].prefix` 数准星、按 `name` 数灰线，同时断言两边数量都对。
- 挂在谁身上：`mark.modifier.target_id` 必须分别等于那几个目标 id。
- 撤干净：在 `sim_rem` 里数两套的移除条数（只数建出数就是假绿 —— 残影正是「建了就忘」）。
- 跟随与寿命：单独拿模板跑协程 —— 目标平移后 `mark.pos` 跟着变、目标 `health.dead` 立刻自删、
  超过 `mark_duration` 自删（三条都能被「删掉跟随那行」「删掉寿命判断」分别打红）。

**⑤ 渲染链探针的模板清单是手写的 ⇒ 新模板默认「不在覆盖里」（假绿）**
`probe_sdc_visual` 里的 `rnd = { 'sdc_tower_deathcoil', ... }` 是逐字列出的模板名，新加模板
**不手动加进去，`1` / `1b` 两段根本不跑它**（`assets` 探针只断言「`.lua` 里有这个帧名」，
不断言 `A.db` 解析出来的**每个帧号**都在**已加载的**那张图集里）。今天 `sdc_aim_mark` 就这么漏了一轮。
- **插件加载了几张图集，探针就得查几张**：只 `require` 主图集时二图集里的帧一律查不到 ⇒
  该条不跑（假绿）或全红（假红）。做法：两张表合并成 `ALL` 再查。
- 再加一条反向断言：「二图集专属帧在主图集**查不到**」+「二图集里不出现对方的 `kr6_mk_*` 帧名」
  —— 这是唯一能在离线挡住「跨插件抢 `db_atlas` 键」静默错位的判据。
- **有效性自检**：把动画定义的 `to = 9` 改成 `to = 12`（引 3 帧没烘的帧）必须当场红
  （`3 缺, 例 sdc_xxx_0010`）；不红就说明这条根本没跑。

### 删掉 / 恢复蓄力时的字段与素材清单（同一天被要求删、又要求恢复）

用户说「别删，留着」时：**删逻辑、留资产**，这样回归成本几乎为 0（本轮实测恢复只改脚本 + 4 个 config 键，0 资产改动）。
- 删：`charge_tick`、`charge_growth`、`factor / charged_damage` 一类数值键 + config 键 + `apply` 里的赋值 + 主循环分支。
- 留：准心 / 瞄准射线 / 蓄满光效 sprite / 蓄力音效——它们只是**没人再创建**，模板字段
  （`crosshair_name` / `ray`）也留着，加个注释"脚本不再创建，素材保留"即可。
- ⚠ 旧配置键必须**全部**从 `config.lua` 删干净（连 `key_label_map` 一起），
  否则面板会渲染出几个改了没用的死旋钮；探针里断言 `cfg.charge_growth == nil` 这类哨兵。
- **恢复时按这个顺序回填**（漏一环就静默失效）：`config.lua` 键 + `key_label_map` →
  `*_templates.lua` 字段（`charge_tick = fts(n)` / `charged_damage = 0` / `factor = {…}`）→
  `<entry>.lua` 的 `apply_config`（面板改值要当场生效 ⇒ 重跑 `charge_tick` 与 `factor`）→
  脚本纯函数与主循环 → 描述文案（`build_descriptions`）→ 探针三处（power / templates / dps）。
  ⚠ 模板上的 `charged_damage` 只在**模板**上给初值，运行期权威值是 `this.powers.charged.charged_damage`。

### 探针怎么写

1. 纯函数部分直接断言数值表（`power_damage` / `power_cooldown` / 状态机剧本）。
2. 攻击循环部分要**先空转到指定秒数再开打**，并且把"这一发的 damage 值 + 发射时刻"都记下来
   （`queue_insert_entity` 里打时间戳 —— `e.bullet.ts` 不一定被写）。
3. ⚠ `E:create_entity` 造出来的塔 `powers.<x>.level` 是 **0**，探针里要手动置等级。
4. 至少三条反证：把阈值改成恒真（`idle >= 0`）、把 `spend` 去掉（永不过期）、把 `spd_bonus` 从
   冷却公式里漏掉。三条分别能红 8 / 5 / 3 条，才算判据真的抓住了这个状态机。
5. ⚠⚠ **一次 `health:on_update` 会把队列里所有人的伤害全结算掉**。想验「4 个人各吃 18」时，
   写成 `for i in 1..4 do lost[i] = settle(store, es[i]) end` 会得到 `18/0/0/0` ——
   第 1 次已经在 `before = e.health.hp` 之前把 4 笔都扣完了。必须
   **先记下全部 hp → 跑一帧 → 再逐个比差值**（探针里的 `settle_all(store, list)`）。

## ⭐⭐ 价格链路与 `price_fn`（2.1.2.0 统一入口，`4309222c`）

塔和技能的价格**只有两个出口**，UI 显示的价和实际扣的费都走它们（这就是"统一价格路径"的含义）：`all/tower_utils.lua:81 get_upgrade_price` 与 `:248 get_power_price`。想改价就挂 `price_fn`，**不要**在脚本里改 `store.player_gold` 或自己算显示值。

### 塔价顺序（`get_upgrade_price(store, entity, upgrade_to)`，`tower_utils.lua:81-106`）

```
target = E:get_template(upgrade_to)            -- build_animation 则解到 build_name
price  = target.tower.price                    -- ① 目标模板的底价
price  = target.tower.price_fn(target, store)  -- ② 自定义（注意传的是**目标模板**，不是当前实体）
price  = 0                                     -- ③ entity 自己是 build_animation（正在建造）
price  = entity.tower_holder.unblock_price     --    或 塔位解封价 > 0 ⇒ **覆盖 ②**
price  = ceil(price * entity.tower.upgrade_price_multiplier)，
         floor(/10)*10                         -- ④ 当前实体的倍率，仍会作用在 price_fn 结果上
return floor(price)
```

- ② 的签名是 `(target, store)`：拿到的是**目标塔模板**，所以 `price_fn` 里要读"当前这塔"的状态得靠 `store`/别处（本体矿工干脆不读当前塔，只数全场同模板数量）。
- ③④ 会**盖掉/再加工**你的自定义价：给新塔挂 `price_fn` 时若同时有 `unblock_price`（塔位解封）或 `upgrade_price_multiplier`（难度/科技倍率），最终价 ≠ 你返回的价，**验收时要看 UI 标签与实际扣费两端**。
- 取整是 `floor`；走 ④ 时先 `ceil` 再 floor 到 10 的倍数。

### 技能价（`get_power_price(entity, power, store)`，`tower_utils.lua:248-255`）

```
price = (power.level == 0) and power.price_base or power.price_inc
price = power.price_fn(entity, store)          -- 自定义（这里传的是**塔实体**）
return floor(price)
```
⚠ 与塔相反：技能 `price_fn` 的第一个参数是**实体**，且基准价要自己按 `level == 0 and price_base or price_inc` 取（照着 getter 写，别只写 `price_base`）。
⚠ 这两个 getter 是"同源"的：`game_gui.lua:8479/8489/8496`（按钮可点判定）、`:8863`（实际扣 `spent`）、`:9430-9441`（菜单价格标签）、`tower_utils.lua:141`（升级实际扣费）全都调它们 ⇒ **只改一处就够，别两套逻辑**。

### 本体范例（直接抄）

`kr1/barrack_towers.lua:4265`（淘金矮人塔价随全场同模板数量涨）：
```lua
tt.tower.price = 300
tt.tower.price_fn = function(this, store)
	local count, price = 0, this.tower.price
	for _, v in pairs(store.towers) do
		if v.template_name == this.template_name then count = count + 1 end
	end
	return price * (0.15 * count + 1)
end
```
`:4302`（技能价随全场该技能总等级涨，`this` 是实体）：
```lua
tt.powers.skill_c.price_fn = function(this, store)
	local count = 0
	local price = this.powers.skill_c.level == 0 and this.powers.skill_c.price_base or this.powers.skill_c.price_inc
	for _, v in pairs(store.towers) do
		if v.template_name == this.template_name and v ~= this then
			count = count + v.powers.skill_c.level
		end
	end
	return price * (0.06 * count + 1)
end
```

### 字段位置与探针

- 模板侧：`tt.tower.price_fn`、`tt.powers.<技能>.price_fn`；组件侧默认值 `all/components.lua:408 tower.price_fn = nil`（`AC(tt,"barrack",…)` 之后才会有）。
- 探针断言点：`TU.get_upgrade_price(store, e, "<目标模板>")` 与 `TU.get_power_price(e, tt.powers.x, store)` 的返回值（别自己复刻公式），再对齐 `game_gui` 三处调用参数（`:8479` 用 `c.item_props.action_arg`、`:8489` 用 `e.tower.terrain_style`）。
- ⚠ 改价属于「数值口径」⇒ 移植原版塔要 1:1，给用户的是「原始值 + 偏离量」，别顺手把矿工那种动态价搬给别的塔。

## 科技树（天赋）注册——自定义塔吃到加成的必要条件

所有职业科技都由 `UP:patch_templates()`（`kr1/upgrades.lua:1535`）遍历 `archer_towers` / `arrows` 等列表**改模板**实现，调用点在 `all/systems/level.lua:99`（`E:Load` 之后）。所以：

1. **同时写两张表**：`GS.<class>_towers`（`kr1/game_settings.lua`）和 `UP.<class>_towers`。`upgrades.archer_towers = GS.archer_towers` 名义上是同一张表，但 `archer_critical` 直接用 `GS.archer_towers`，任一份被重建都会漏条目。
2. **所有箭矢模板都要单独登记进 `UP.arrows`**：`patch_templates` 只改列表里点名的模板，子模板（`RT(name, 父)`）注册时已克隆完毕，穿刺/黑曜石/裂伤/魔法箭这些改 `bullet` 的科技不会从父模板传导。
3. **在 `hook:init` 和 `hook.E.load` 里都调用**，不能只在插件 init 注册一次（列表可能随 `E:Load` 被重建）。
4. 登记后会吃到：鹰眼/远射=射程、致命一击/飞行克星=`tower.damage_factor`、穿刺=箭矢 `reduce_armor`、黑曜石=箭矢 `damage_hooks` 追加、裂伤/魔法箭=箭矢 `mods`、急速射击=`cooldown_factor`+精灵 fps、伐木=特技价、回收=建塔价。
5. **与"配置写模板"的冲突**：`patch_templates` 每关只跑一次，热更新配置若把射程/价格写回基础值会冲掉科技加成 → 热更新分支传 `keep_tech=true`，用 `UP:get_upgrade(...)` 手动补回倍率；关卡正常加载传 nil 交给 `patch_templates`，否则双倍加成。
6. `tower.damage_factor` / `tower.cooldown_factor_divider` 组件默认都是 1（components.lua:398-400），自定义塔不会因缺字段崩。

### ⭐⭐⭐ 注册进白名单 ≠ 天赋生效：弹丸命中时塞 mod 必须传全「四件套」（2026-10-24 `Saurian_Deathcoil` 实证）

**症状**：天赋点满了、`UP.arrows` 也登记了、破甲/撕裂都正常，唯独**「放血射击」一次都没触发过** —— 没有飘字、没有流血、没有任何报错和日志。用户原话：「一次没触发过」。

**根因**：`UP:patch_templates` 只是把 `mod` 名字挂到 `bullet.mods` 列表上；真正施加 mod 是**你自己的弹丸脚本在命中时**干的活。照抄本体口径不全会静默失效：

```lua
-- 本体口径（all/scripts.lua:2574-2586、precompile/templates/arrow.lua:128-142）
if mt and (not mt.modifier or U.flags_pass(hit_target.vis, mt.modifier)) then
    local m = E:create_entity(mod_name)
    m.modifier.target_id     = hit_target.id
    m.modifier.level         = b.level
    m.modifier.source_id     = this.id          -- ⚠ 子弹自己，不是塔
    m.modifier.source_damage = d                -- ⚠ 这一发的伤害对象
    m.modifier.damage_factor = b.damage_factor
    queue_insert(m)
end
```

少任何一个都**静默**（零报错，因为插件不崩）：

| 缺什么 | 后果 | 依据 |
|---|---|---|
| `source_damage` | 放血（`mod_blood_elves`）/ 附魔（`mod_archer_magic`）**永不生效** | `kr1/game_scripts.lua:14276` / `:14314`，为 nil 直接 `return false` |
| `source_id` 填成**塔** id | 放血的兜底分支也走不通：它要求 `store.entities[source_id]` 有 `.bullet`，塔身上没有 | `:14281` |
| `U.flags_pass(...)` 守卫 | 免疫流血的单位照样被挂 mod | `arrow.lua:131` |

**判据（探针里必须真跑 insert，不能只看队列）**：

```lua
bm.chance = 1                                  -- 模板 chance=0.15，不置 1 会随机假红
ck('放血 insert 返回 true', all_scripts.mod_blood_elves.insert(bm, store) == true)
```

反证要成对做，才能钉死"丢的就是这一个字段"：

- 旧写法（`source_id=塔` + 无 `source_damage`）⇒ `insert` 返回 `false`
- **只**补 `source_damage` ⇒ 返回 `true`

**对照真相**：`mod_archer_tear`（撕裂）走 `mod_damage` 的比例伤害，**不依赖** `source_damage` ⇒ 它一直正常。所以"有的天赋好用有的不好用"不是玄学，就是这一个字段的差别。**下次遇到「插件弹不触发本体天赋」，先查 mod 四件套，别怀疑天赋没点。**

### ⭐⭐ 塔技能冷却必须乘 `tower.cooldown_factor`（漏了就只有普攻吃攻速加成）

本体所有"每隔 X 秒"的塔技能都走引擎收口点，它们**都会乘塔的冷却系数**：

- **技能**：`U.tower_ready_to_use_power(pow, power_attack, store, tw)`（`all/utils.lua:3643-3645`）
  ⇒ `store.tick_ts - power_attack.ts > power_attack.cooldown * tw.cooldown_factor`。**优先直接调它**，别自己写比较式。
- **普攻**：`local function ready_to_attack(attack, store, factor) → * (factor or 1)`（`kr1/tower_scripts.lua:50`），调用处传 `tw.cooldown_factor`。
- `tower.cooldown_factor` 组件默认 1（`all/components.lua:399`）；`entity_db.lua:577-579` 在载入时按难度重写为 `1 / tower.cooldown_factor_divider`。
- 玩家侧"攻速加成"（侏儒技术 / 战鼓光环 / 无尽科技 …）走 `SU.insert_tower_cooldown_buff(ts, target, factor)`
  （`all/script_utils.lua:4524`）：`divider += (1 - factor)`、`cooldown_factor = 1 / divider` ⇒ **`cooldown_factor < 1` = 更快**；`remove_...`（:4598）反向。
- ⇒ 自己写的技能计时（`cfg.<x>_cooldown[lvl]`、`cfg.<x>_interval` 这类）**必须补 `* (tw.cooldown_factor or 1)`**，
  否则只有普攻吃到攻速加成、技能照旧。2026-10-15 扫 18 个塔插件，命中 6 个漏点：
  Demon_Sentinel 技能2/3、weird_archer 符文禁锢、toxic_tomato 魔法花/食人花、TrollAxeThrower 战鼓敲鼓、
  VoidFavor 剧毒喷吐、alien_bug_nest 异星来客孵化 + 收割者狂怒脉冲。
- **反例（不要乘）**：`timed_actions.list[*].cooldown`（`SU.y_soldier_timed_actions` 裸比较）、
  士兵/子单位自身冷却（乘 `unit.cooldown_factor`）、召唤物的攻击冷却、
  `balloon_crash` 那种"只 `power.cooldown = 15` 赋值、运行时从不消费"的字段。
- 已经标准的 5 个：Shining_Holy_Nuclear_Tower、leaf_vein_archer（自带 `ready_to_use_power`）、
  movable_wild_magus、sorcerer_split_shot、sparking_geode_enhanced（后三者直调引擎）。
- 文案侧：`docs/ai_tips/PROJECT_CONTEXT.md:295-299` 要求"塔的「每隔 X 秒」一律乘 `tcd`"——
  那是渲染期求值的 DSL；用静态 `string.format` 生成的描述只能写**基础值**，别把系数算进字符串。
- 自建塔若在模板里显式写 `tt.tower.cooldown_factor = 1`，注意 `entity_db.lua:578` 载入时会再覆盖一次（同值，无副作用）。

## ⭐⭐ 名字与描述：先拿英文名去本体 strings 搜一遍，别自拟译名（2026-10-23 `Saurian_Deathcoil` 实证）

**症状**：给 Conquest 的塔起了自拟中文名「蜥蜴人狙击塔」，而本体百科里同一单位叫「蜥蜴人狙击手」。

**根因**：Conquest（`qwe/Kingdom_Rush`）**大量复用 KR1 本体素材**，很多"新塔"其实是把 KR1 的**敌人**改成塔。
`Saurian Deathcoil` 就是本体敌人 —— 英文名一字不差：

| 来源 | 键 | 值 |
|---|---|---|
| Dove `_assets/kr1-desktop/strings/en.lua:3124` | `ENEMY_SNIPER_NAME` | `Saurian Deathcoil` |
| Dove `_assets/kr1-desktop/strings/zh-Hans.lua:3129` | `ENEMY_SNIPER_NAME` | `蜥蜴人狙击手` |
| Conquest `strings/en.lua:1998` | `TOWER_DEATHCOIL_NAME` | `Saurian Deathcoil` |

更硬的证据：本体 `ENEMY_SNIPER_DESCRIPTION` 与 Conquest 塔描述的**前半句逐字相同**，
Conquest 只在后面接了一句蓄力说明 ⇒ 它就是同一段文本的二次利用。

**硬规则**：
1. 移植任何单位前，先拿**源版英文名**（不是中文名）去本体 `strings/en.lua` grep 一遍，
   命中就说明本体已有官方译名，**中文名与描述必须照抄官方**，不得自拟。
2. 官方译名分散在 `ENEMY_*` / `TOWER_*` / `UPGRADE_*` 三类键下，都要搜。
3. 源版自己没中文的（Conquest 的 `zh-Hans.lua` 里 `DEATHCOIL` 计数为 0）才自拟，
   并在 `strings/*.lua` 头注释写明「名字取自本体 ENEMY_xxx 官方译名」或「自拟」。
4. 探针写法：**先钉住参照物**（`本体官方名 == '蜥蜴人狙击手'`），再断言插件名与之相等。
   这样本体哪天改译名，探针会 FAIL 提醒跟进，而不是静默分叉。

**版面容量**：百科页描述 label = `screen_map.lua:5732` `GGLabel(V.v(330, 50))` / `font_size 16` / `fit_lines 3`
⇒ 约 20 全角字/行 × 3 行。`DESCRIPTION` 控制在 **60 全角字（180 字节）内**。
LuaJIT 5.1 **没有 `utf8` 库**，探针里只能用 `#s`（字节）≤ 180 这种上界。

**⭐⭐⭐ 中文技能描述里不要给数字加空格**：LÖVE 的 `getWrap`（`all/gg_views.lua:180` `GGLabel:get_wrap_lines`）
只按**半角空格**切词。写成 `每 0.2 秒对链上每人造成 12 点` 时，`每`、`0.2`、`秒`… 各自成为独立词块，
块整体换行 ⇒ 出现「每 0.2」挤在行尾、「秒对链上」掉到下一行的碎行（技能 tooltip 只有 3~4 行，
字号再被 `_fit_text` 缩小，最难看）。零空格 `每0.2秒…` 时整段是一个超宽词，引擎**逐字符**填满折行，
和本体（`每%$…%$秒`）及其它插件（`每0.15秒回复2点生命值`）的写法一致。
⇒ 自拟中文文案一律 `每%s秒` 不加空格；英文串照常用空格（英文才靠空格断词）。

**⚠ 回归防线（2026-10-25 Redcap 实翻车）**：每逢改数值改文案，极易把空格重新加回来（手写 `每 %s 秒` 比
`每%s秒` 自然得多），而游戏里表现为「有 40%」单独一行、下一行「概率闪避…」。描述探针必须两条互补断言：
① **格式**：遍历所有中文描述断言 `desc(key):find(' ', 1, true) == nil`，报错时打出「第 N 个字符处有空格 + 原文」；
② **内容**：`nz(s)`（`gsub(s,' ','')`）去空格后再 `find`，否则间距一调整就批量假红、逼你去改断言而不是改排版；
③ **反向**：给英文描述加一条「仍有半角空格」，防止把零空格规约误套到英文（英文全靠空格断词）。
只留 ②不留 ① 就是本轮假绿的根因：`nz` 比较永远看不出空格回来了。

## 技能描述随配置自动生成

1. 在主入口写 `build_descriptions(v)`，用当前生效数值 `string.format` 拼 `..._DESCRIPTION_1~3` 与 `..._SPECIAL`，写进 `i18n.msgs["zh-Hans"]`。
2. 调用点：`write_values` 末尾（同时记 `_last_values`）；`register_i18n` 内若 `_last_values` 存在再覆盖一次——否则 `i18n.load_locale` 会用静态文件把生成文本冲掉。
3. 静态 `strings/zh-Hans.lua` 只作兜底（插件 init 早于首次 `E:Load`）。
4. 建造/升级菜单里的 `tt_desc` 是烘焙字符串，热更新分支要再调一次菜单注入函数重建。

   - ⭐⭐⭐ **键名必须与本体消费点逐字一致**：本体菜单数据写死的键是 `TOWER_<X>_LVL4_<POWER>_...`（四级塔统一带 `LVL4`）。插件自拟 `TOWER_<X>_4_...` 时 `_()` 永远取不到 ⇒ 要么显示本体文案、要么直接显示键名，且**不报任何错**。2026-10-30 电涌巨像就是 `_4_` vs `_LVL4_` 白折腾两轮。核对法：`grep -o 'TOWER_<X>_LVL4_[A-Z0-9_]*' _assets/kr1-desktop/strings/zh-Hans.lua | sort -u`，再跟 `kr1/data/tower_menus_data.lua` 里的 `_()` 调用逐条对齐。
   - ⭐⭐⭐ **`_()` 在 `require` 那一刻就把结果固化进菜单表**：注入 i18n 必须排在 `require(..._menus)` **之前**；排在后面只能改 i18n、改不动已经烘焙好的字符串（菜单会永久记住键名）。
   - ⭐⭐⭐ **`i18n.load_locale` 会整表替换 `i18n.msgs[locale]`**：与其在每个调用点手动补注入，直接 `HOOK(i18n, "load_locale", …)` 一次收口。handler 用 `function(next, ...)` 透传参数（该函数可能被点号/冒号两种方式调用），`unload` 里成对 `UNHOOK`。
   - ⚠ 本体只写到二级（`_1_` / `_2_`）的技能，**第三级键本体根本不存在**（如 `TOWER_SPARKING_GEODE_LVL4_CRYSTALIZE_3_NAME`），插件不补就显示键名。

5. 支数显示 = `extra_arrows + 1`（配置里存的是附加箭数）。
6. **技能伤害别用"普攻基准 + damage_inc×等级"推导**——改普攻会连带抬高技能伤害，改成 balance 里写死 `per_level_damage = {{min,max},{min,max},{min,max}}`，注册时展开到 `attacks.list[n].per_level_damage_min/max`，脚本里取 `per_level_damage_min[level]` 并置 `damage_inc = 0`；箭矢模板的 `bullet.damage_min/max` 只留 1 级值兜底（`damage_inc = 0`）。这样普攻和技能两个数值轴互不干扰。
6. **数值格式化两个坑**：① `(1.4-1)*100` 有浮点尾巴（40.000000000000006），必须先 `math.floor(n*10+0.5)/10` 再判整数；② `tostring(40.0)` 在 Lua 5.4+ 是 `"40.0"`、游戏用的 5.1 是 `"40"` → 整数一律 `string.format("%d", n)`。
7. 快速验证：`.workbuddy/check_leaf_desc.py`（lupa 跑真实 Lua）把主入口的 `num()`/`build_descriptions()` 抽出来跑，对比静态文本并改数值看是否跟着变。lupa 要点：Lua 的 `io.open` 在中文路径报 Illegal byte sequence → 由 Python 读文件再 `load(src)`；`lua.execute` 的 local 不进全局 → 用 `load(src .. " return fn")()` 导出。
8. 写完含 `%` 的 Lua/文本要回读校验（曾出现 `20%` 被吞）。
9. ⭐⭐ **英雄殿堂的技能描述（`hero_room_special`）是另一套，别和塔描述混**（2026-10-01 ember 实战）：
   - **冷却必须显式给**：原生 `_assets/kr1-desktop/strings/hero_room_special.lua:96-97` 的
     `get_cooldown()` 直接读 **`s.cooldown[max_lvl]`**（`s` = 当前技能模板表），再由 `:205-206` `cooldown_str()`
     套 `HERO_ROOM_FMT_COOLDOWN`（zh-Hans：`"每隔%s秒，"`）拼在描述开头。
     ⇒ 技能模板里**没有 `cooldown` 字段，殿堂描述就整个缺冷却**（该字段对部分技能是"纯展示"的，不驱动任何计时，
     但只要它存在，原生逻辑就会写）。
   - 插件里手写殿堂文本（如 `scripts/hero_room_texts.lua`）时要**自己拼这句**，写法照抄口径：
     `"每隔" .. str(cooldown_arr[满级]) .. "秒，"`。
   - ⚠⚠ **`top(arr, fallback)` 的 fallback 也是要跟改的**：描述里的数值若写成 `top(hf.heal_ratio, 0.1)`，
     改配置为 `0.14` 后描述仍会（在某些路径下）显示旧值 —— fallback 只在数组缺失时生效，但**改数值时极易漏改**，
     实测就漏了一次（描述显示 10%、实际 14%）。
   - ⚠ **新增能力 / 改机制时都容易漏改描述**（改数值那一类见上一条的 `top()` fallback）：
     校验脚本通常只查 config / balance / 模板契约，**不查"描述生成出来的文本"**。
     2026-10-02 的典型：硬化拳从"永久叠加"改成"只保留 4 秒"，描述里那句「**永久**提升」
     必须一起改成「持续4秒；每次命中刷新持续时间」—— 否则描述直接说谎。
     ⇒ 加一个**打印文本的探针**（`.workbuddy/probe_room_text.lua` 范式：直接 `require` 描述模块并 `print` 每条）
     然后**目视一遍**；再把关键措辞做成**断言**（如"不得含『永久』+ 必须含『持续4秒』"），防下次回归。
     这一轮就是靠目视 + 断言抓到两个既有 bug（百分比错、新能力没写进文案）和一次改机制的漏改。
   - ⭐⭐ **文案风格口径（写描述前先读这 9 条，全部实证自 `zh-Hans.lua`）**：
     ① 伤害一律 **`<数值>点<类型词>`**（`HERO_ROOM_FMT_DAMAGE = "%s点%s"`），
        类型词取 `HERO_ROOM_DMG_*`：`爆炸伤害` / `真实伤害` / `物理伤害` / `法术伤害`。
        ⚠ **绝不能写「造成35」这种裸数字**，也不能自己造「点无视护甲的真实伤害」——
        `点真实伤害` 本身就含真伤语义。
     ② 范围一律 **`<数值>范围内敌人`**（全库 103 处），⚠ **不加「的」**，不写「范围内所有敌人」。
     ③ 冷却前缀 **`每隔%s秒，`**（`HERO_ROOM_FMT_COOLDOWN`），放句首。
     ④ 回血一律 **`恢复%s%%最大生命值`**（见 `HERO_ROOM_IGNUS_FLAMING_FRENZY_DESC`）；
        单值生命写 **`%s点生命值`**（`HERO_ROOM_FMT_HP`）。
     ⑤ 减速一律 **`并使其受到%s%%的减速效果`**，⚠ 不写「移动速度降低X%」。
     ⑥ 眩晕写 **「眩晕」**，⚠ 不写「击晕」。
     ⑦ 英雄自称原生一律用 **「英雄」**（兼容她/他双性别，原生大量这么写）；
        ⚠ 但**本插件（ember_hero）用户 2026-10-01 明确要求改用英雄名「余烬」** ⇒ 该插件文案口径以「余烬」为准，
        别照抄本条把它改回「英雄」。
     ⑧ 句式直述、不堆辞藻；原生会长到 200+ 字且用分号连缀多个效果，这是**正常的**。
     ⑨ 数值来源统一：数组取满级（`arr[#arr]`，与原生 `ss(key) = s[key][max_lvl]` 同口径），
        百分比 = `math.floor(x*100+0.5)`，小数最多 2 位去尾零（`str()`）。
     ⑩ **换行由引擎自己排，`tt_desc` 里不要写 `\n`**（写了也会被排版吃掉）；技能框宽度固定，
        中文字数直接决定行数：实测 128 字 ≈ 7 行、92 字 ≈ 5 行、70 字 ≈ 4 行（用户两次嫌丑要求精简）。
        ⚠⚠ **`200%` / `2%` 这类「数字+%」是不可拆的整体**，当前行只剩 2 个字宽时整块掉到下一行 ⇒
        屏幕上看起来就是「一行只有 200%」。缩字数是唯一手段（不能调换行），别试图加空格或 `\n`。
        ⇒ 自写描述的目标是 **≤ 约 90 字（能压到 70 更好）**，砍的优先级是：虚词（「使其」「射出」「对链上所有敌人」）、
        重复主语（「普攻…普攻…」合并成一句）、前摇时长（瞄准/蓄力那 1 秒，玩家自己能感知）
        > 保留硬信息（CD / 时长 / 人数 / 比例 / 伤害）。
        ⚠ 精简后要同步**文案断言**（探针里那些 `find('承受其中 15%')` 会当场红，
        这类断言的本意是「数值来自配置」，句式变了就跟着改，别为了断言保留啰嗦措辞）。
        ⚠ 拼接式文案（按 level 条件加一段）**注意空格**：`"普攻" .. extra .. "3%"` 在 extra 为空时会粘成「普攻3%」。

## ⭐⭐⭐ 子弹 / 特效 / 射线的 sprite：`prefix` 和 `name` 必须**两段都写**

引擎拼动画 key 的方式是 `key = prefix and (s.prefix .. "_" .. s.name) or s.name`（`all/systems/render.lua:398`），
而 `sprite.name` 的默认值是 **`"idle"`**（`all/components.lua:180`）。

⇒ **只写 `tt.render.sprites[1].prefix = "tower_xxx_proj"` 会去找 `tower_xxx_proj_idle`**。
命不中时引擎只 log 一次 `render.error on_render_update() - animation xxx not found`，
然后 `link = A.EMPTY_LINK`、`_link_len = 0` ⇒ **该实体全程隐形**，功能却完全正常（最阴的一种）。

判据（照抄进探针）：对每个模板的每个 sprite 拼出 key，要求
- `s.animated == true` ⇒ `A.db[key] ~= nil`；
- `s.animated == false` ⇒ `s.name` 必须是**完整帧名**且在图集里（走 `render.lua:456` 的 `I:s(fn)` 分支）。

2026-10-24 `Saurian_Deathcoil` 实战三处：
| 实体 | 错误写法 | 正确写法 |
|---|---|---|
| 普攻弹 | `prefix="sdc_bolt"`（无 name）⇒ 找 `sdc_bolt_idle` | `prefix="sdc_bolt"` + `name="flying"` ⇒ `sdc_bolt_flying` |
| 眩晕弹 | `prefix="tower_deathcoil_proj_stun"` ⇒ 找 `_idle` | 同上 + `name="flying"` |
| 隐形束缚链 | 有 prefix、`hidden=true` ⇒ 每次建链刷一条 not found | `animated=false` + `prefix=nil` + `name="<完整帧名>"` |

⚠ 源版模板里这两处也没写 `name`，靠它自己的默认值蒙对了 —— **移植时不能照抄"省略"**。

⚠⚠ **顺带一条同源结论**：`scripts.ray_simple.update` 只跑 `b.hit_time`（源版射线普遍是 `fts(1)`）就
结束协程，**几何只算一次、之后不再跟随**，1 帧的存活期在真机上甚至画不出来（表现为「原版明明有连线、
我这儿没有」）。射线一律改成自管生命周期：每帧按 `src_id` / `b.target_id` 重算
`this.pos` / `b.to` / `s.r = V.angleTo(...)` / `s.scale.x = dist / this.image_width`，任一端死了 `queue_remove`。
参考 `Saurian_Deathcoil_scripts.lua` 的 `M.ray_stun_update` / `M.ray_aim_update`。

## ⭐⭐⭐ 技能按钮图标与台词音效：都不在模板里（2026-10-23 `Redcap_Dwelling` 实证）

移植自带技能的原版塔时，**技能按钮的图标和音效是两处最容易漏的**，漏了都不报错。

### 图标：在 `tower_menus_data.<tower.type>` 的 `item.image`，不在模板 `powers` 上

- 模板里 `tt.powers.<key>.enc_icon` 是**百科页**的技能图标编号，Dove 只对**敌人**消费 `info.enc_icon`，
  `powers.*.enc_icon` 是**死字段**（照抄无害，别指望它画图标）。
- 真图标的唯一来源：源版本 `kr1/data/tower_menus_data.lua` 里那个塔自己的页
  （Conquest 的键是 `redcap = {{...}}`，注意**不是** `tower_redcap`、也不是 `barrack_v`——
  建造按钮在 `barrack_v` 第 3 页，技能在同名专属页）。逐项抄 `image` / `sounds` / `tt_phrase` / `tt_list`。
- 实例：`tower_v_icons_0013/14/15` = 临终圣礼 / 杂技 / 血祭（82×76，在 `gui_common.lua`，**裸键格式**）。
  ⚠ **引用了图集里不存在的帧 = 按钮图标全空白，引擎零报错** —— 本轮我凭印象写了
  `kr3_special_icons_0010/11/12`（KR3 命名，Dove 图集根本没有），三个按钮全空。
  ⇒ 探针必加：`require` 插件图集 lua，断言每个 `item.image` 的帧名 `atlas[name] ~= nil` 且尺寸符合。
  ⇒ 断言「源码引用了某帧」要用 `src:find('and "帧名"')` 这种**带上下文**的片段：纯帧名会被
  注释里的说明命中，变成恒真（本轮注入 bug 没报 FAIL 才发现）。
- Dove 的 `tpl.upgrade_power`（`kr1/data/tower_menus_data_templates.lua:22`）默认已带
  `halo = "glow_ico_special"` + 3 项 `tt_list`，**不用自己写 halo/check**；`action = "upgrade_power"` 原生支持。

### 音效：源版本 `sounds/sounds.lua` 里的 id + files 逐字搬

- ⭐⭐⭐ **`RT(x, "fx")` 派生的实体默认「播完一轮动画就自删」**（2026-11-02 skywalker 哨兵实证）：
  `fx` 基模板是 `timed.runs = 1`，派生时**必须显式覆盖** `tpl.timed.runs = 1e9`
  （duration 基模板已是 3.4e38），寿命自己用协程管。症状：特效/临时塔「登场动画一播完就原地消失」，
  消失时长恰好等于那套登场动画。一次性特效（射线 / 命中闪帧）反而**要**保留 `timed.runs = 1` 自删。
- ⭐⭐ **单张图做「左右两片镜像」= 第二个 sprite 的 `scale.x` 取负**（2026-11-02 护盾实证）：
  原版常把一张半片贴图用两次——一份 `scale=(+s, s)`、一份 `scale=(-s, s)`，各自 `offset.x = ±d`
  拼成完整特效。只做一片 = 永远只有半个（用户报「只有半面」）。`sprite.offset` 是相对实体 pos
  的像素偏移；render 里 `sx = ref_scale * scale.x`，负值即水平镜像。
- ⚠ `U.animation_start_loop_specific(ent, name, flip_x, ts, idx)` / `..._once_specific` 的
  **第 3 个参数是 `flip_x`，不是 prefix**——传 prefix 字符串（truthy）= 整层水平翻转。
  prefix 只由模板 sprite 的 `prefix` 字段决定。这两个函数只设 `name/loop/ts`，**不建 `_link`**；
  `_link` 由 render 每帧按 `prefix .. "_" .. name` 惰性建立（`render.lua:400-429`），
  键不存在时打 `animation %s not found` 并退化成空链（不渲染）。
- ⭐⭐⭐ **`flip_x` 传 `nil` ≠ 保持原样，是强制改 false**（2026-11-02 导引者实证）：
  `all/utils.lua:485-511` 里三个 `animation_start_*_specific` 与 `animation_start` 都是
  `a.flip_x = flip_x and true or false`。所以「每帧压动画」的守卫代码若写
  `U.animation_start_loop_specific(s, anim, nil, ts, 1)`，会把角色的朝向每帧刷回**朝右**。
  症状极具迷惑性：攻击特效/射线方向由 `angleTo` 独立算（向左打），人物却始终朝右
  —— 看着像"方向不同步"，其实是守卫把它压平了。修法是**透传现有朝向**：
  `local sp = s.render.sprites[1]; ...(s, anim, sp and sp.flip_x or false, ts, 1)`，
  并在真正决定朝向的那处（如射线/子弹 update 每帧按 `target.pos.x < src.pos.x`）回写
  `sprite.flip_x`。引擎口径等价于 `U.animation_name_with_direction` 的「单角度组 ⇒ dx<0」。
- ⭐⭐⭐ **多帧特效必须当动画播，别拿单帧拉伸**（2026-11-02 哨兵射线实证）：
  同一前缀的多帧往往是**形态变化序列**（射线：完整波形 → 断裂成段 → 碎成方块 → 零星碎片，
  10 帧 @30fps ≈ 0.33s；每张重复 2 帧是最常见的「关键帧 + 停留」写法），不是长度渐变。
  只取第 1 帧再 `scale.x = 距离/基准` ⇒ 永远停在最亮形态、完全没有消散过程
  （用户报「特效和原版不太行」）。原版 C# 里通常**没有长度控制**（如
  `MasterDiplomatTowerScript` 只管 `TimeToLive`）⇒ 贴图即长度，`scale` 只跟人物档走。
  先用 PIL 把这几帧裁出来拼图看一眼再决定怎么用，10 秒就能定性。
- ⭐⭐⭐ **自建图集 sprite 的 anchor 相对画布 `size`，不是相对裁剪块 `trim`**
  （2026-11-02 射线整条飞出 319px 实证）：绘制偏移 = `anchor.x * size.w − trim.x`
  （`render_utils.lua:288`）。带大 trim 的帧（射线画布 640×128、内容只占右半、
  `trim.x ≈ 319`）用 `anchor=(0,0.5)` 会让 offset ≈ −319，把整条特效推出画布；
  正确是 `(0.5,0.5)`，内容左端正好落在实体 pos。口诀：**anchor = 内容关键点在画布里的
  相对位置**（内容居中就 0.5，内容贴左下才 0）。
- ⭐⭐ **anims 表的「键名」不一定等于「帧前缀」**：键 `master_diplomat_tower_ray_hit`
  的帧前缀是 `master_diplomat_tower_hit`（帧名 `..._tower_hit_0001`）。引擎按
  `sprite.prefix .. "_" .. sprite.name` 查键 ⇒ 要按**键名**反推 prefix/name
  （`prefix="..._tower_ray"` + `name="hit"`），**不能**按帧名前缀反推。
- ⭐⭐⭐ **兵营兵回血：一个 `regen` 字段都别自己写**（2026-11-02 两次踩坑）：
  `soldier` 基模板本来就挂了 `regen` 组件（`all/templates.lua:892`），`soldier_militia`
  给了 `regen.cooldown = 1`。**回血量让引擎自己填** —— `health:on_insert_unconditional`
  （`systems/health.lua:582`）在 `regen.health == nil` 时自动算
  `ceil(hp_max * GS.soldier_regen_factor)`，`GS.soldier_regen_factor = 0.2`
  （`kr1/game_settings.lua:136`）⇒ 改 hp_max 会跟着变。
  推进由 `SU.soldier_regen`（`script_utils.lua:2965`）做：先过 `last_hit_standoff_time`
  （默认 2s 脱战）才累计，过 `cooldown` 回一次。
  ⚠ 自己写 `regen = {health=50, last_hit_standoff_time=0}` = 顶掉整套官方口径，
  变成**战斗中每帧狂回 + 血量改了不跟随**（守护者、外交官都中过）。
- ⭐⭐⭐ **「免疫负面状态」= 拦 modifier 插入，不是每帧清**（2026-11-02 次数盾实证）：
  Dove 的毒/流血/减速都是 **modifier 实体**（`e.modifier.type` = `MOD_TYPE_POISON` /
  `MOD_TYPE_BLEED` / `MOD_TYPE_SLOW` …，见 `constants.lua:407`），插入时由
  `systems/last_hook.lua:on_insert_unconditional` 挂到 `target._applied_mods`。
  桩点在 `U.insert_insert_hook(store, entity_id, fn)`（`utils.lua:2880`，回调 `fn(e, store)`）
  ⇒ 回调里判断 `e.modifier.type` 命中就 `simulation:queue_remove_entity(e)`，**毒连第一跳都
  跳不出来**。每帧 `SU.remove_modifiers_by_type` 只能兜底（会先吃一跳）。给盾/给 buff 时
  还要顺手清已有的那份。⚠ 必须 `if store.last_hooks then` 守卫——离线探针的 store 桩没有它。
- ⭐⭐ **找「可调集/可站立」落点 = `grid_db` 的 `cell_is_only`，出怪点 = `path_db` 首点**：
  `GR:cell_is_only(x, y, bor(TERRAIN_LAND, TERRAIN_ICE))` 与引擎 rally 落点同口径
  （`rally_utils.lua:138` 就这么判），`GR.cell_size` 一般 16，按格螺旋外扩即可。
  出怪点：`P.paths[pi][1][1]`（`P = require("path_db")`，`P.active_paths[pi]` 判是否激活；
  `paths[路径][段]` 是点数组，`[1][1]` 即该路径起点）。塔的落点要「离出怪点近」时按此实现。
  两者都要 `pcall(require, ...)`——离线探针里没有这些模块，退化到固定偏移保证可测。
- ⭐⭐⭐ **自定义 `main_script.update` 覆盖子弹模板 ⇒ 引擎的弹道推进不再跑**：
  协程里必须自己插值 `this.pos = from + (to-from)*k`；只设 `sp.r` 朝向 = 球停在发射点一闪即没
  （用户报「法球丢失」）。同理任何「只设 ts 不动 pos」的自管实体都会看起来"没生成"。
- ⭐⭐⭐ **形态/状态相关的音绝不能挂模板 `sounds`（2026-11-02 skywalker_outpost 实证）**：
  菜单项 `sounds` 与模板 `sound_events` 都是**注册时写死**的静态字符串——多形态塔切到 B 形态，
  GUI 点按钮瞬间照样播 A 形态的音（先响错的那条，运行时路由的正确音随后才到，用户必报）。
  正确姿势：模板/菜单**不配**（或只配中性音），播放点走运行时路由——
  `play_voice(form_voice(tower, base_key), ...)` 按实体当前形态取 id；
  `sound_events.change_rally_point` 这类要动态换的，先在 `tower_insert` 把
  `this.sound_events` 换成**实体私有副本**（模板表是所有同类塔共享的，原地改 = 全体串音），
  再在形态切换点改指向。人声防叠：`play_voice(id, holder, key, throttle, store)` 按持有者节流。

- `tt.sound_events.insert / change_rally_point` 存的是**音效 id 字符串**，消费点 `all/scripts.lua:9531` 的 `S:queue(id)`。
  id 在 Dove 不存在时播放静默失败，只 log 一次。
- 技能菜单项的 `sounds = {"...TauntXxx"}` 由 `all-desktop/game_gui.lua:9275` 消费（点按钮就播）。
- 搬法（ogg 直接拷进 `_assets/sounds/`）：
  ```lua
  local S = require("sound_db")
  -- ① sources 的 key 必须是**裸文件名**，和 files 里写的字面量逐字一致
  local ok, src = pcall(love.audio.newSource, "plugins/<Plugin>/_assets/sounds/x.ogg", "static")
  S.sources["x.ogg"] = { src }                      -- 必须是数组：sound_db 会 source_pool[1]:clone() 扩容
  -- ② 定义表交给 register_sounds，别手写 S.sounds / S.sound_extras
  S:register_sounds({
      [id] = { files = { "x.ogg" }, gain = 0.8, loop = false, mode = "sequence"|nil, source_group = "TAUNTS" },
  })
  ```
  ⚠⚠ **两个必踩的死写法**（2026-10-24 `Saurian_Deathcoil` 实证，症状是进战斗第一次开火就刷
  `sound_db.error play() - SOUND xxx defined but sound sources missing.`）：
  1. **`S.sources["../../../" .. path]` 是错的**。内置音效由加载线程回传**裸文件名**
     （`all/sound_db.lua:326 self.sources[fn] = {master_src}`），播放时也是拿 `files[i]` 去查
     （`:723/:730/:737/:744`）⇒ 拼了路径前缀的 key 永远查不到。**key 只认 files 里的字面量**。
  2. **`S.sound_extras[id] = {}` 是错的**。`play` 里是 `_extras_arr + sound_extras[id]`（数字下标），
     `_precache_sound` 在 `register_sounds` 里分配 ⇒ 手塞 table 会在播放时 `number + table` 崩。
  判据：写完后 `S.sources[f]` 存在 ⇔ `S.sounds[id].files` 里的每一项都有对应 key。
  3. ⚠⚠⚠ **别用 `if not S.sounds[id]` 当幂等守卫**（2026-10-24 第二报，同一个 missing 报错的第二层原因）：
     **本体 `_assets/kr1-desktop/sounds/sounds.lua` 里可能已经有这个 id**（`SaurianSniperBullet` 就是），
     而它的 ogg 属于某个只在特定 KR1 关卡才 `queue_load_group` 的组（`groups.lua` 的
     `SaurianSniperSounds`）⇒ Dove 里那个组永不加载 ⇒「定义在、sources 缺」。
     只看「定义存在」就跳过 ⇒ 插件自己的 ogg 永远不加载 ⇒ play 报 missing。
     **正确判据**：「定义在 **且** `existing.files` 每项都能在 `S.sources` 查到」；
     不满足就自己加载 sources 并**覆盖**定义（覆盖会重新 `_precache_sound`，旧下标成孤儿但无害）。
     排查用日志：注册完打印「注册 N 条 + samples_dir」，只报 1 条 missing 时能区分「目录没找到」和「个别文件失败」。
- **多句轮播**（4 句挑衅台词）用 `mode = "sequence"` + `files` 列全。`sound_db:play` 里
  `self.sources[options.files[i]]` 直接拿 files 元素当 key ⇒ `files` 里要放 **sources 的 key**，不是文件路径。
- 时机：`hook.E.load`（`sound_db:init` 已跑完）。放 `hook:init` 会被 init 的 `self.sounds = f_sounds`
  整体覆盖 ⇒ **两处都注册**最稳；但幂等判断不能用「定义存在」，见上面第 3 条。
- 路径探测：`mod_data.check_paths["/_assets/sounds"]` 可能是宿主绝对路径（`love.filesystem` 只认虚拟路径）⇒
  `local ok, info = pcall(fs.getInfo, p); if ok and info then`。
  ⚠ 只判 pcall 第一个返回值会把「不存在」误判成「存在」（`ok=true, info=nil`）。
- 全失败时要**回退**：模板 `sound_events` 改回 `BarrackTaunt`、菜单 `sounds` 置 nil，
  否则每次出击刷一条 `SOUND ... missing sources` 错误。

## 游戏内配置面板（数值可调）

参照 `arcane_archer_custom` 模式：

1. 配置值文件命名 `<entry>_config.lua` 放插件根目录（require 路径 `<entry>.<entry>_config`），结构：`enabled` 总开关 + 扁平数值字段 + `key_label_map`（字段→中文标签，游戏配置面板按此渲染；标签加技能名前缀便于区分）。
2. 主入口：`E.load` 里模板注册完成后 `apply_config()`（`E:get_template(name)` 改模板字段）；HOOK `simulation.update` 每 30 帧 hash 检查配置文件变更实现热重载；`enabled=false` 时把 balance 默认值写回模板。
3. **特技价格机制**（game_gui.lua:8236/9038）：首次学习付 `power.price_base`，之后每次升级付固定 `power.price_inc`（不是逐级累加公式）。
4. 插件环境无全局 `T()` 依赖风险，用 `local E = require("entity_db")` + `E:get_template(name)`（冒号方法，entity_db.lua:403）。

## 百科全书缩略图（自定义塔）

- 原版塔缩略图源 PNG：`mods/local/资源/图集/KingdomRushDove-store/源文件/encyclopedia/`（塔 86x82，敌人 64x62）；运行时打包在 `_assets/kr1-desktop/images/fullhd/encyclopedia-1.dds + encyclopedia.luac`（组名 `encyclopedia`；敌人缩略图单独 `encyclopedia_creeps` 组）。
- 取图逻辑 `all-desktop/screen_map.lua` `EncyclopediaView:load_towers`：tower_data 条目有 `thumb_image_name` 直接用；否则 `U.splicing_from_kr(from_kr, "encyclopedia_tower_thumbs_%04i" % t.icon)`（from_kr 决定 krN_ 前缀）。右侧详情大图 = `encyclopedia_towers_%04i`。排版目标尺寸 `encyclopedia_view_size_map.tower_thumb = v(84,78)`。
- 自定义塔做法（leaf_vein_archer 已验证）：① 图集描述补独立单帧页（a_name 写真实 .png、f_quad 全图）；② `I:add_image("xxx_enc_thumb", img, "<插件组>", scale)`，scale=显示尺寸/源尺寸（如 172x164 的 2x 图用 0.5 → 86x82）；③ hook `U.splicing_from_kr` 按名字劫持 `encyclopedia_tower_thumbs_XXXX` 返回自定义图名；④ `map_data.tower_data` 注入条目（icon 编号先查重）。参考 `leaf_vein_archer.lua` 的 `load_encyclopedia_images` / `hook_splicing_for_encyclopedia` / `inject_encyclopedia`。
- ⭐⭐ **直接挂图集帧名最省事，不用劫持 `splicing_from_kr`**（2026-10-23 Redcap_Dwelling 实证）：
  条目同时给 `thumb_image_name` + `detail_image_name` = 同一帧名 ⇒ 列表缩略图与右侧大图都用它，
  **两者都优先于编号拼名**（`screen_map.lua:5583` / `:5698`）⇒ 不需要 `I:add_image`、不需要 icon 编号查重。
  ⚠ 缩略图是**拉伸填充**不是等比：`create_thumb_cell` 里 `G.draw(..., frame.inner_w/content_w, frame.inner_h/content_h)`
  ⇒ 非方形图会形变。且 `analyze_thumb_sprite` 先做**画框检测**：四边若有浅色带
  （`r,g,b ≥ 170/255` 且 `a ≥ 200/255`，占比 ≥ 80%、连续 ≥ 2 行、最多内缩 14px）判 `framed=true`，
  按 `frame.crop_frac` 裁掉四边。实景截图（草地等深色铺满四边）⇒ inset 全 0 / `framed=false`，用不透明包围盒整图。
  **上线前用 PIL 复刻这套判据先算一遍四边 inset**，别等进游戏才发现被裁。
  大图显示尺寸 = `encyclopedia_view_size_map.tower_detail = v(260,250)` 与 `ss.size × ref_scale` 取 min
  （375×346 + ref_scale 0.7111 ⇒ 约 260×240，正好铺满）。

- ⭐⭐ **往现有自烘焙图集里手工追加一帧**（不值得重烘焙整包时）：
  ① 统计所有 `f_quad` 的 `max(y+h)` 找空白区；② PNG 粘上去，先用 `crop().getchannel('A').getextrema()[1] == 0` 确认目标区全透明；
  ③ `.lua` 里加一条 `{a_name, size={w,h}, trim={0,0,0,0}, a_size, f_quad={x,y,w,h}, alias={}}`
  （**不裁边时 `size` 必须等于 quad 宽高**，`size` 是逻辑尺寸、参与缩放计算）；④ 脚本断言新 quad 与所有已有帧无矩形重叠。
  ⚠⚠ **重跑烘焙脚本会重建整张画布 ⇒ 手工帧消失**（症状：百科图退回兜底帧，不崩但不对）
  ⇒ 源图单独留一份在 `_assets/images/<plugin>_encyclopedia.png`，并在 README 写明「重烘焙后要重新贴」。

- 图像分三档，别混用（用户明确纠正过）：小缩略图 86x82（`encyclopedia_tower_thumbs_*`，encyclopedia 组）；小详情图 82x82（`info_portraits_*`，战斗内选中信息条头像，game_gui 槽 68x68，模板 `info.portrait` 字段）；百科右侧大图 260x250（`encyclopedia_towers_*`，**在 encyclopedia_creeps 组不在 encyclopedia 组**，screen_map 里再乘 scale 0.7/0.708 显示）。大图源尺寸不必正好 260x250（如 260x239 用 scale 1 即可），宽对齐 260 就不糊。
- 查"某图在图集里多大/哪一帧"：`.workbuddy/read_atlas_frame.py <atlas.luac> <帧名...>`（`--list` 列全部帧名）——ctypes 调 lua51.dll 执行编译图集 luac，兼容压缩格式（根表 {count,keys,values}，帧={f_quad(4),a_size(2),trim(2),ref_scale,size(2),alias}，见 scripts/compile_image_atlas.lua）。坑：每个用到的 lua_* 函数都必须声明 argtypes 且 luaL_newstate 设 restype=c_void_p，漏了指针截断直接 OverflowError；中文路径用 luaL_loadbuffer 不用 loadfilex。判断两张纹理页是否可合并：逐帧按 f_quad 裁区域像素比对，全部一致才安全换 a_name。
- ⭐⭐ **塔菜单按钮图标显示尺寸（自定义技能/建造图标异常大必看）**（2026-10-06 leaf_vein_archer 实证）：
  `all-desktop/game_gui.lua` 的 `TowerMenuButton`/`CriketMenuButton` 共用 `tower_menu_button_size_map`：
  `tw_upgrade` 边框=`main_icons_0000`（**82×74**）、`upgrade_power` 边框=`special_icons_0000`（**82×76**），target=v(44,42)。
  分支规则（game_gui.lua:7810/9311）：**图标声明 `size` == 边框 size** ⇒ 当"原生图标"**原尺寸铺满按钮不缩放**；
  **≠ 边框 size** ⇒ 走自适应：`GU.measure_sprite_content` 量可见内容 → 缩放到 44×42 居中（边框 bo 后绘制遮住溢出）。
  ⇒ **自定义图标声明 size 千万别照抄图集像素 82×76**（会被当原生图标撑满整个按钮、被金属圈裁掉），
  要声明成 ≠82×76/82×74 的值（推荐 44×42）强制走自适应分支；圣核塔正常正因其声明 58×56/56×56。
  建造图标 `leaf_build_icon` 55×55 ≠ 82×74 所以一直正常。PNG 不用重导，改图集描述 lua 的 `size` 即可（f_quad/a_size 照旧）。
  验证：改完用 lua51.dll harness loadbuffer 该 atlas lua 确认语法+取值（mods 图集是明文 .lua，非字节码）。

- ⭐⭐ **局内 sprite 显示尺寸公式**（想调"某个单位在游戏里多大"必看）：`all/render_utils.lua:461-504` ⇒
  **最终显示像素 = 帧图集的 `size`（整幅 canvas，非 trim 后的可见内容）× `sprite.scale` × `ref_scale`**；
  局内（战斗/关卡）`ref_scale` 默认 **1**（`all/systems/render.lua:174`，只有 UI 切图 `gg_views` 才另算）。
  ⇒ **改大小只需改 `render.sprites[n].scale`**，与 `trim`/`f_quad`（只决定从图集哪块裁）**无关**。
  ⚠ `sprite.offset` 是**世界像素偏移**（`render_utils.lua:571-572` 里 `x = f.pos.x + f.offset.x`），
  **在 scale 之后加、不随 scale 缩放** ⇒ 缩小一个单位后，若挂件（血条/近战槽/点击框）显得飘，直接微调它们各自的 offset 即可，别去乘 scale。
  ⚠ **两个单位"看起来一样大"≠ scale 值相同**：若两者帧 canvas size 不同（如 192 vs 202，约差 5%），
  等比口径下 scale 相同但显示尺寸差几百分点；要**逐像素一致**得 `scale_自身 = scale_参照 × size_参照 / size_自身`。
  ⭐ 本项目【英雄】统一口径 = 等比 `sprite_scale = 0.67`（与 `ember_hero` 相同）+ 通用布局
  `anchor=(0.5,0.17)` / `offset=(0,-5)` / `health_bar.offset=(0,46)` / `melee_slot_offset=(12,0)` / `mod_offset=(0,15)` / `click_rect=(-15,-5,30,40)`。
  ⚠ 改缩放后**记得同步探针里写死的旧 scale 断言**（否则假红，见 `kr-dove-offline-lua-harness`）。

- ⭐⭐ **给单位/特效改缩放时的三个坑**（2026-10-03 Zezitra 特效缩小实证）：
  1. **`sprite` 组件默认 `scale = nil`**（`all/components.lua` `E:register_c("sprite")`，**不是 `v(1,1)`**，
     渲染时才把 nil 当 1）⇒ 探针断言"该模板未被改动"要用 **`scale == nil`**（或恰为 v(1,1)），
     **别写 `scale.x == 1`** —— 会假红。
  2. **跟随类 modifier 不碰 scale**：`scripts.mod_track_target.insert/update`
     （`all/scripts.lua:5538/5568`）只重写 `sprite.flip_x` 与 **`sprite.offset`**（按 `unit.mod_offset` 或
     `health_bar_offset` 算），**从不写 `scale`** ⇒ 挂在单位身上的特效（护盾光环等）在模板里写死的 scale
     会稳定保持，不会被跟随逻辑覆盖。
  3. ⭐⭐ **引擎通用特效模板是全局共享的，改缩放必须另建插件私有副本**：
     如 `fx_ground_hit`（`all/templates.lua:467`，`name="ground_hit_smoke"` / `anchor.y=0.27`）
     在 Dove 有 **20+ 处引用**（KR1 `archer_towers`/`boss`/`enemies`/`game_templates`/`heroes`/`mage_towers`
     + `ember_hero` + `troll_brute`…）⇒ 直接改它会把别人的特效一起缩小。
     **做法**：插件里 `E:register_t("fx_<plugin>_ground_hit","fx")` 复制同帧名/同 anchor，只多一个
     `scale`，再把引用方（`hit_fx` 等）改指新模板。**改完顺手用探针断言"引擎原模板未被污染"**。
     同理 `fx_ray_*` / 自定义 fx：**先确认是本插件自建还是引擎共享**（`grep -rn '"模板名"'` 数引用面）。
  4. ⚠ **单位本体的"挥砍刀光/攻击轨迹"通常内建在动画帧里**（如 `hero_xxx_attack`），
     随本体 `sprites[1].scale` 一起缩，**无需单独处理** —— 别去给它找不存在的独立 fx。
  5. ⭐ 项目口径：局内**特效**缩放统一用 `balance.fx_scale`（Zezitra = 0.67，与英雄本体同比例），
     改一处即可全插件生效；特效与本体同比例最协调（特写镜头下"特效过大"就是没同比例缩）。

- ⭐⭐ **射线/光束类弹丸的 `image_width` 必须 == 图集帧 canvas 宽 `size[1]`**（2026-10-03 Zezitra 实证）：
  这类脚本（`scripts.ray_*`）用 `s.scale.x = dist / image_width` 把贴图**横向拉伸到落点**，
  而 **Dove 实际绘制长 = `size[1]` × scale.x**（`all/render_utils.lua:572` 锚点也用
  `f.anchor.x * ss.size[1] - ss.trim[1]`）。
  ⇒ **`image_width ≠ size[1]` 时射线按 `size[1]/image_width` 倍拉长**，
  症状 = **"攻击距离越远，射线终点越过命中爆炸的位置越多"**（累积误差，近战距离看不出来）。
  ⚠⚠ **根因多半是"重排打包图集"**：`size = f_quad宽 + trim左右`，打包 padding 策略一变 canvas 就变，
  而 `image_width` 是从 KR1 抄来的旧值 ⇒ **凡从 KR1 抄的尺寸类常量（`image_width` /
  `line_image_width` / 依赖贴图尺寸的 offset）都必须按 Dove 实际帧 `size` 复核**。
  案例：Zezitra `ray_zezitra` `238 → 366`（KR1 原贴图 238，插件重排后帧 size=366）。
  ⭐ 探针写法：**别写死数字**，从插件图集描述文件读 `['<代表帧>']` 块的 `size[1]` 再和
  `template.image_width` 比（正则要 `\n\t\tsize = { ` 以避开 `a_size`）。

## ⭐⭐ Dove 相对 KR1 的「回归性改动」清单（移植原版机制时必查）

**背景**：Dove 是 KR1 重制版的二次开发。**若把 KR1 的机制 1:1 搬到 Dove，必须逐条确认 Dove 侧的引擎函数
没被改过**——下面的改动都是"KR1 有、Dove 没有"，直接照搬会崩或静默失效（2026-10-03 由 Zezitra 蛊惑宠物 + 护盾两 bug 实证）。
排查手法：`.workbuddy/ljdv2/luajit-decompiler-v2.exe` 反编译 KR1 的 `all/utils.lua` / `all/scripts.lua`，
与 Dove 同名文件**逐函数对照**（不变量在 KR1 有守卫/前置条件，Dove 删了 ⇒ 就是它）。

| 函数 | KR1 | Dove | 照搬后果 |
|---|---|---|---|
| `scripts.enemy_basic.insert` | `if this.enemy or this.soldier and this.soldier.moving then P:next_entity_node(this,...) end`（**有守卫**） | `all/scripts.lua:870-871` **无条件** `P:next_entity_node(this,...)` | `E:clone_entity(敌人)` 出的克隆体 `nav_path=nil` ⇒ 崩 `path_db.lua:604 attempt to index local 'n'` |
| `scripts.enemy_mixed.update` | 有 `elseif this.soldier and this.soldier.pet then` 分支（**宠物行为内建在敌人脚本**） | **该分支被删**（grep `soldier.pet` 无果） | 克隆出的宠物不会跟随/攻击（静默无效，不报错） |
| `U.find_soldiers_in_range` | `all/utils.lua:641` 带**前置条件 `v.soldier`**（只挑真士兵/英雄） | `all/utils.lua:1189` **删掉了 `v.soldier`** | 敌人（`vis.flags=F_ENEMY`，只要不撞 `F_RANGED\|F_MOD`/`F_FLYING`）被当友军 ⇒ **护盾/增益套到敌人身上** |
| **信息条取数函数返回的字段名** | KR1 用 `damage_min_ranged` / `damage_max_ranged` / `damage_icon_ranged`，**且不返回 `cooldown`** | `all-desktop/game_gui.lua:3165-3178`（`STATS_TYPE_SOLDIER`）读 **`cooldown` / `ranged_damage_min` / `ranged_damage_max` / `ranged_cooldown`** | **面板只显示近战伤害**，近战 CD 与远程伤害/CD 全空（`GU.damage_value_and_cooldown_desc(min,max,nil)` 返回 `None`；`all/gui_utils.lua:122`） |
| **敌人的 `nav_rally`** | KR1 里敌我单位**都有** `nav_rally`（KR1 的 `soldier.pet` 分支直接写 `this.nav_rally.center`） | **Dove 的敌人模板没有 `nav_rally`**（离线实测：60 个带 `death_spawns` 的敌人，其子模板 59 个 `nav_rally=nil`、只有 `nav_path`） | 照搬 KR1 的 `death_spawns` 摆位代码 ⇒ 给**敌人子体**写 `s.nav_rally.center` ⇒ `attempt to index field 'nav_rally' (a nil value)`（2026-10-14 ilor_final 真机崩）|
| **`U.attack_order`** | `chance` 升序 → **`order_id` 升序**（KR1/Conquest 用它表达"技能段优先于普攻"） | `all/utils.lua:1687` **不认 `order_id`**（只比 `chance`/`cooldown`/下标）| 多段近战的技能段**永远选不到**（普攻排第一且 `chance=1` 直接 return）⇒ 技能买了等于没买。详见上文「`melee.order` 决定谁先被选中」 |
| **`melee.attacks[n].mod_on_kill`** | 击杀后给攻击者挂 mod | **Dove 全库零消费点**（`SU.y_soldier_do_single_melee_attack` 只读 `attack.mod` / `attack.mods`，那是**每次攻击**都挂）| 击杀回血/击杀增益类技能**完全不生效**。改用 `track_kills` 组件 + 脚本每帧轮询 `track_kills.killed`，详见上文「击杀触发类技能」 |
| **`modifier.keep_on_max`（hps 类 mod）** | `mod_hps.insert` 判 `hp == hp_max and not keep_on_max` | Dove 的 `mod_hps.insert`（`all/scripts.lua:6457`）**没有 keep_on_max 分支**，满血一律拒插 | 「满血击杀也挂 buff、2 秒内挨打回血」的持续回血技能在满血时**静默不生效**。自己在插件 `insert` 里补满血分支再转交 `mod_hps.insert` |

⭐ **摆位置要按"实体实际有什么"分支**（`hero_zezitra.place_death_spawn` 的写法，推荐照抄）：
```lua
if s.nav_rally and spread then            -- 士兵类：环绕 ±7px（原 KR1 口径）
    s.nav_rally.center = V.v(x, y); s.nav_rally.pos = V.vclone(s.nav_rally.center)
elseif s.nav_path then                    -- 敌人：按路径节点（口径同引擎 SU.do_death_spawns）
    s.nav_path.pi, s.nav_path.spi = pi, km.zmod(spi + i, 3)
    -- spread_nodes 算法：ni + spread*-2*floor(i/3) + spread
end
```
⚠ 引擎 `SU.do_death_spawns` **读 `this.nav_path`**（它写给敌人）⇒ **宠物是士兵、没有 nav_path，不能直接委托它** ✗；
宠物侧要用 `P:nearest_nodes(this.pos, ..., NF_RALLY)` 自己算节点（并对 `P:is_node_valid` 做 pcall fail-open，
离线/无关卡时会报错）。

- ⭐⭐ **插件里用 `P` / `GR` 必须自己 require**（2026-10-04 `hero_zezitra` 真机崩
  `attempt to index global 'P' (a nil value)`）：`plugin/plugin_globals.lua` 注入插件的全局只有
  `E` / `U` / `SU` / `km` / `bit` / `band` / `bor` / `bnot` / `V` / `SH` / `storage` / `UPGR` / `signal` /
  `copy` / `clone` / `RT` / `AC` / `CC` / `T` / `create_entity` / `fts` / `d2r` / `queue_insert` /
  `queue_remove` —— **没有 `path_db` / `grid_db`**。
  ⇒ 凡用到 `P:nearest_nodes` / `P:node_pos` / `P:is_node_valid` / `GR:find_waypoints` / `GR:cell_type`
  的地方必须 `local P = require("path_db")` / `local GR = require("grid_db")`
  （与 `all/scripts.lua:13`、`all/game.lua:15`、`boss_crocs_hero/scripts/hero_scripts.lua:4` 一致）。
  ⚠ 崩点会在**调用处**（如一个内层函数 `distribute_pets`），报错文本只说 "global 'P'"，连累整条协程。
  ⭐ 自查法：列出文件里所有 `X:method()` / `X.field` 的模块名，逐个确认"文件级 `local` 或
  plugin_globals 注入"；`plugin_globals.lua` 就是那份权威清单（别凭印象）。
- ⭐⭐ **把 `clone_entity` 改成 `create_entity` 时必须自己补初值**（2026-10-04 `hero_zezitra` 真机崩
  `attempt to compare number with nil`）：原版常用 `E:clone_entity(敌人)`（= 整表深拷贝，
  `all/entity_db.lua:397`）⇒ 拿到的实体**每个组件都已是运行值**；改成 `E:create_entity` 后，
  "原版默认就已存在的东西"全都要重新补。已知必补项：
  - **`health.hp` 组件默认就是 `nil`**（`all/components.lua:27`），引擎靠**插入时**的
    `health:on_insert_unconditional` 才补（`all/systems/health.lua:575-579`：`if not hp then hp = hp_max`）；
    而 `queue_insert()` 是**异步**的 ⇒ 插入队列被处理**之前**（包括同帧紧接着的下一行）读
    `e.health.hp` 就是 `compare number with nil`。**写法**：建完就走一行
    `x.health.hp = x.health.hp_max`（与引擎同口径、幂等）。
  - 外观 / `melee.attacks` / `timed_attacks` / `auras` / `unit.*` 同理逐项过一遍。
  ⭐ 通用判据：**原版那段代码"能跑"，往往是因为它操作的对象是由 clone 带来的；换构造方式 = 换契约。**

**修复范式**：一律**不改引擎**，在插件侧补回语义。

### ⭐⭐ 参照实现：「敌 → 友」转换在 Dove 的现成成品 —— `我的插件/Chen`（`holy_persuasion` 神圣劝服）

**同款机制**（策反敌人 → 变成自己人、护在身边），是 Dove 侧另一份**跑得通**的实现，
路径：`<工作区>\..\我的插件\Chen`（即 `C:\Users\29140\Desktop\我的插件\Chen`，工作区外的外部成品，`scripts/chen_scripts.lua`，主函数
`create_servant_from_enemy` / `scripts.soldier_chen_servant.update`）。
改造这类机制前**先翻它一遍**，能省几轮真机迭代。可直接借用的点：

| 主题 | Chen 的做法 |
|---|---|
| 造仆从 | `E:create_entity(attack.servant_template or "soldier_chen_servant")`（模板派生自 `soldier_paladin`） |
| **血量** | `max(70, 敌人 hp_max × health_factor)`，**并显式 `hp = hp_max`**（factor 是面板项 1.35/1.65/2） |
| **护甲** | 从敌人拷 `raw_armor` / `raw_magic_armor` + `SU.update_armor` / `SU.update_magic_armor` |
| 敌人 hp_max 可能是**数组** | `max_health_value()` 取表内最大值（离线实测确有这种敌人） |
| 外观 | 拷 `sprites[1]`（**只单层** —— 我们已改成逐层，比它强），并 `safe_walk_angles` /
  `safe_visual_animation_name` 校验动画名、`hidden=false`、清 `idle_flip.animations` |
| 攻击 | 从敌人提取伤害再按 `attack_factor` 缩放；`ranged`/`timed_attacks`/`timed_actions` 各自
  normalize，并**过滤"不安全法术"**（`unsafe_spell_name` / `has_unsafe_spell_fields` 等） |
| insert | 委托 `scripts.soldier_barrack.insert`（引擎标准士兵初始化） |
| AI | **自写士兵循环**：每帧重算 `servant_guard_pos` → block 管理 → timed_actions → timed_attacks →
  spell → ranged → melee → `go_back_step` → idle+regen，**末尾 `coroutine.yield()`** |
| **站位** | `servant_rally_pos`：以 owner 为圆心按槽位环形（`follow_radius` 42，y 压 0.55）；
  敌人进入 `chase_radius`(110) 且处于 owner `guard_radius`(170) 的"牵引半径"内才去追 |
| 目标筛选 | 排除 boss / 特殊路径态 / `hp_max > hp_limit`（900/2200/99999），再按 score 排序 |
| **block 清理** | `release_servant_block`（`U.unblock_target` + 清 `enemy.blockers` 悬空 id）、
  `prune_servant_block_refs`、`servant_can_hard_block_enemy` |

### ⭐⭐ 把敌人的「攻击」整套搬过来：先数清有几个通道（2026-10-04 `hero_zezitra` 实证）

"友军沿用敌人的攻击"这件事**不止一个通道**，漏一条那类敌人就等于没攻击。离线数一遍（380 个敌人模板）：

| 通道 | 有该通道的敌人数 | 搬不搬 | 备注 |
|---|---|---|---|
| `melee.attacks` | 311 | ✅ 搬 | 记得给每条清 `F_ENEMY`、补 `F_BLOCK`，并重算 `melee.order` |
| `ranged.attacks`（`attacks[i].bullet`） | **67** | ✅ 搬 | ⭐ **最易漏**：其中 **41 个敌人"只有远程、没有 timed_attacks"** ⇒ 不搬就完全没攻击。搬完**必须重算 `ranged.order`**（组件默认 `{1}`，第 2 招会被漏） |
| `timed_attacks.list` | 82（91 条条目） | ❌ **不搬、更不要跑** | ⚠⚠ **上一版这里写错了，2026-10-04 真机崩后纠正**：引擎的士兵通道 `SU.y_soldier_do_timed_attack`（`all/script_utils.lua:1883`）是 **`spell` 型专用**（`E:create_entity(attack.spell)` + `attack.cast_time`，且先算 `a.min_range`）；而敌人条目 **spell 型 = 0 条 / 91**、**61 条连 `min_range` 都没有**，type 多为 `custom`（**依赖敌人自己的脚本**）⇒ 硬跑必崩 `all/seek.lua:777 arithmetic on local 'min_range'`。**结论：敌人的"特殊技"无法跨单位沿用**，友军只沿用 **近战 + 远程** |
| `timed_actions.list` | **4** | ❌ **不搬** | 那是**召唤单位**语义（`entity` / `entity_names` 字段，如 `enemy_necromancer` 召骷髅）⇒ 搬过来会让宠物召唤**敌对**单位 |

**拷贝时的四件事**（缺一件就崩或静默失效）：

0. ⭐ **显式清空"技能通道"**（2026-10-04 用户要求"被蛊惑的单位不使用技能"）：
   除了"少拷"，落地时再补
   ```lua
   if e.timed_attacks then e.timed_attacks.list = {} end
   if e.timed_actions then e.timed_actions.list = {} end
   ```
   把"友军只用普通近战/远程"这条约束**写进代码**。
   ⚠ 原版 KR1 的脚本里**没有**任何 `disabled = true` 之类的显式禁用 —— 它是靠"宠物跑士兵分支 +
   敌人技能条目本来就不适配士兵通道"**自然达成**的（查证过 `mod_possession_pet` / `soldier_possessed_pet`
   全文）；我们改成显式清空，语义一致、且以后有人想拷回来会被挡住。
   ⚠ 边界：远程攻击**弹丸自带的效果**（减速 / 范围）仍随普攻生效 —— 属"普攻口径"，不算技能。
   ⭐ **"攻击里的特殊效果"实测占比**（2026-10-04 离线统计，回答"只留普攻"这类需求时用得上）：
   敌人**近战**条目 354 条里 **141 条**带特殊字段（`mod` 命中挂状态 / `hit_fx` / `type=area`+`damage_radius` 范围近战，
   如 `enemy_crystal_golem`）；**远程**条目 68 条只有 1 条带特殊字段（基本干净）；
   但**远程弹丸模板 62 个里 60 个自带 `main_script.update`** ⇒ 弹丸行为（范围/减速/特殊）是挂在**弹丸模板**上的，
   受弹丸名控制、不只是攻击条目。⇒ 要"彻底纯化普攻"就得连弹丸一起换，**会改变伤害形态，需先跟用户确认**。

1. **过滤坏引用**：原版攻击条目里确实有 `bullet = ""`（`enemy_necromancer_kr6`）或在 Dove
   **解析不出的模板名** —— 照搬会在友军开火时 `E:create_entity("")` 崩。
   ⇒ 逐条检查 `bullet` / `entity` / `entity2` / `mod` / `spell`：**nil 合法**，空串或 `E.entities[ref] == nil` ⇒ **丢弃该条攻击**。
2. **别"顺手"把敌人条目塞进引擎的士兵/友军处理函数**：每个引擎通道都有**自己的条目形态契约**
   （例：士兵 `timed_attacks` 通道只认 `spell` 型；`selfdestruct` 要 `hit_time`/`damage_radius`）。
   把敌人条目直接喂进去 ⇒ 多半是 **nil 参与算术** 的崩（如 `min_range`）或空引用 `create_entity(nil)`。
   ⇒ 挪进陌生通道前，**先读那个 `do_*` 实现**，列出它读哪些字段、缺了会怎样。
3. **别翻 flag 也别不翻**：敌人远程攻击与其弹丸的 `vis_bans` 通常就是 **0**（引擎靠
   `find_enemies_in_range` / `find_soldiers_in_range` 选边）⇒ 原样拷即可；但**近战**要补 `F_BLOCK`
   并清 `F_ENEMY`（原版做法）。判据 = **看那个字段在引擎里被谁读**，别凭"敌人/友军"猜。

### ⚠⚠ 「有一整套模板 + 脚本」≠「这个机制真的在生效」：把数值代进公式手算一遍

2026-10-04 `hero_zezitra` 实证：宠物挂的退化光环 `aura_possessed_pet_degeneration`
（模板 + 脚本**都齐全**、名字就叫 degeneration）—— 但它的
`factor_start = factor_end = 0`（**原版就是这个值**）⇒ 每 2 秒扣 `最大生命 × 0 = 0` 血 ⇒ **空转**：
既不扣血也不治疗（唯一的"托底"分支还被外层 `hp >= 10%` 守卫挡死）。
⇒ 结论："宠物随时间掉血"是**误读**；我此前照抄上一版文档写错了，后来靠"手算"才发现。

**通用判据**：看到"某模板/光环/字段暗示有某个机制"时，别信名字，**把值代进公式算一遍**；
尤其注意 **乘法型因子为 0/nil**、**守卫条件互相排斥**（外层要求 `x >= a`、内层却只在 `x < a` 时生效）这两种
"写着却永不触发"的形态。这类错误**不报错、只静默失效**，只有手算/实测才能发现。

### ⭐⭐ 「沿用敌人的攻击条目」必须做"友军化翻译"（2026-10-04 `hero_zezitra` 两连崩实证）

把敌人的 `melee.attacks` / `ranged.attacks` 直接深拷贝给友军**不够** —— 敌人形态的条目有两类坑，
且都**只在开火那一刻**才炸：

| 坑 | 实测占比 | 崩点 | 修法 |
|---|---|---|---|
| **缺 `cooldown`**（射速写在组件级 `ranged.cooldown`） | 4/68 条远程 | `soldier_pick_ranged_target_and_attack`（`all/script_utils.lua:1734`）算 `a.cooldown × unit.cooldown_factor` | 缺就回落 `ranged.cooldown` → 再回落 1 |
| **带敌人专用回调 `side_effect`**（回调里读 `this.enemy`） | 3/354 条近战 | `y_soldier_do_single_melee_attack`（`:2391`）命中后调 `attack.side_effect(this, store, d, target)`；`kr1/enemies.lua:612` 读 `this.enemy.can_do_magic` | **剥掉 `side_effect`**（顺带补 `F_BLOCK`/清 `F_ENEMY`/补音效） |
| **引用坏模板**（`bullet = ""` / 解析不出的名字） | 1/76 条远程 | 开火时 `E:create_entity(a.bullet)` → `quickcopy(nil)` | 按字段逐查"存在性"，坏条目直接丢 |
| **模板自带占位攻击**（见下，与"拷敌人"无关但同类崩） | 模板级 | 同上 `:1734` | 置 `disabled` + 数值兜底 |

### ⭐⭐ 「模板自带占位攻击」是个独立的坑（2026-10-08 `hero_zezitra` 真机崩）

派生士兵模板时，只要基模板带 `ranged` 组件，就会继承一条 **`CC("bullet_attack")` 占位攻击**，
而 `bullet_attack.cooldown` 的**组件默认值就是 `nil`**（`all/components.lua:580`；`max_range/min_range/ts = 0`）。
*只把 `bullet` 置 nil 是不够的*（`tt.ranged.attacks[1].bullet = nil` 这种写法很常见）——
只要单位**有机会走到远程取招循环**（`this.ranged` 存在且 `ranged.order` 指着它，默认 `{1}`），
`a.cooldown * unit.cooldown_factor` 就是
`attempt to perform arithmetic on field 'cooldown' (a nil value)`。
⚠ 它**极难触发**（`max_range = 0` ⇒ `dist2 <= 0`，只有"敌人与单位坐标完全相同"才命中 ——
同波同节点堆叠刷怪时才出现），所以表现为**偶发**，很容易被当成玄学。

**正确姿势**：
```lua
-- 没有可用远程时：保留那一条（别清空！order 默认 {1}，空了会在 `a.disabled` 处索引 nil；
--                 而且 all/game.lua:1117 等处有 ranged.attacks[1] 的裸读）
ph = e.ranged.attacks[1]
ph.disabled = true                        -- 取招循环 `if a.disabled then` 会跳过 ⇒ 不崩也不开火
ph.cooldown, ph.chance, ph.ts = 1, 1, 0   -- 数值兜底：万一被重新启用也不会 nil 运算
ph.min_range, ph.max_range = 0, 0
e.ranged.order = { 1 }
```
⇒ **通用结论**：给"改造成友军/宠物"的模板加远程能力时，**一律整表重建** `ranged.attacks`
（有就归一化拷贝、没有就 disable 占位），别只在模板上打 `bullet = nil` 补丁。
**近战侧没有这个坑**（`melee.attacks[1]` 是实打实的普攻，不是占位）。

### ⭐⭐ 清空 `timed_attacks.list` 会让"选中该单位"直接崩（2026-10-08 `hero_zezitra` 真机崩）

把单位改造成"不用任何技能"时，最直觉的写法是 `e.timed_attacks.list = {}` —— **这是坑**：
`all-desktop/game_gui.lua:779`（选中单位时画射程圈）写的是

```lua
elseif e.timed_attacks and e.timed_attacks.list[1].max_range and not e.timed_attacks.list[1].disabled then
```

**只守了 `e.timed_attacks`，`list[1]` 没守卫** ⇒ 空表 ⇒ `attempt to index a nil value`，
而且**只有玩家点选这个单位时才崩**（平时不触发，很难联想到）。同理 `ranged.attacks[1]` 在同一段里也是裸索引。

⚠ 也**不能把 `timed_attacks` 整个置 nil**：`SU.y_soldier_timed_attacks`（`all/script_utils.lua:1936`）
对 `this.timed_attacks.list` 同样无守卫。⇒ **正解 = 留一条 `disabled = true` 的占位条目**：

```lua
-- 保留/补一条占位；禁用 + 抹掉能触发的引用 + 数值字段补 0
ph.disabled = true
ph.bullet, ph.mod, ph.spell, ph.power_name, ph.fn_can = nil, nil, nil, nil, nil
ph.cooldown, ph.ts, ph.min_range, ph.max_range = 0, 0, 0, 0
```
消费者见 `disabled` 都会跳过（`ipairs` 里 `a.disabled or ...` 短路，不会再碰数值字段）✓。

**排查口令**：症状是"**点选某单位就崩**在 `game_gui.lua` 的 update 里、`attempt to index a nil value`"
⇒ 去看该单位的 `ranged.attacks` / `timed_attacks.list` **是不是空表**（空表比 nil 更阴险）。
扫全库同类无守卫读：`grep -rn "\.timed_attacks\|\.ranged\.attacks\[1\]" --include=*.lua all/ all-desktop/`
然后逐个看有没有 `if e.xxx then` 同层守卫。

⭐ **做法**：把"翻译"抽成**可离线单测的 helper**（`sanitize_ranged_attack(a, ranged_comp)` /
`sanitize_melee_attack(a)`），探针里**把缺字段/带回调的假条目喂进去跑**断言 ——
比"等真机崩了再修"快得多（本次就是这么修完还能立刻证明修对了）。
⚠ 顺带的防御：`vis_flags`/`vis_bans` 可能是 nil，`U.flag_*` 会 `band(nil)` 报错 ⇒ 写 `or 0` 与 `if x and ...`。

### ⭐⭐ 攻击自带的 `mod`/`mods`：**施加者 = 攻击者**（2026-10-08 `hero_zezitra` 真机崩）

"沿用敌人攻击"时最容易漏的一类：攻击条目上的命中效果（`a.mod` / `a.mods`）。
引擎的施加点是 `y_soldier_do_single_melee_attack`（`all/script_utils.lua:2395`）：

```lua
if attack.mod then
    local mod = E:create_entity(attack.mod)
    mod.modifier.source_id = this.id        -- ← **攻击者自己**
    ...
    simulation:queue_insert_entity(mod)
end
```

⇒ 宠物/友军用了这条攻击，`source` 就是**它自己**。而有些 mod 的脚本假设 source 是**敌人**：
`mod_lycanthropy.insert`（`all/scripts.lua:8299/8303`）读 `source.nav_path.pi/spi/ni` 与 `source.enemy.can_do_magic`
—— 士兵类实体**没有 `nav_path`、也没有 `enemy`** ⇒ 崩在 `:8299`（`attempt to index field 'nav_path'`），
且**只在命中那一刻（mod 被 insert）才炸**，表现为"狼人宠物一咬就崩"。

**判据（怎么找出该剥哪些）**：`grep -rn "source\.nav_path\|source\.enemy" --include=*.lua all/ kr1/`
（本次全库 7 处），再逐个看能不能**经由"拷来的攻击"到达**：
- 攻击 mod（如 `mod_lycanthropy`）⇒ **能** ⇒ 必须处理；
- `*_aura.update` / boss 脚本 ⇒ 拷攻击到不了 ⇒ 不用管。
⇒ 建一个**黑名单常量**（`UNSAFE_ATTACK_MODS`）+ `sanitize_*(copy)` 里剥掉；⚠ **别一刀切全剥**：
实测敌人近战 **39/397 条**带 mod（毒/燃烧/吸血/网…），那些不读 enemy 字段，剥了会丢"沿用敌人攻击"的味道。
远程同理：效果在**弹丸模板**的 `bullet.mod` 上（施加者仍是射手）⇒ 建 `bullet_mod_unsafe(tpl)` 在重建远程时跳过。
排查口令：崩在 `script_utils.lua` 的 `pick_*`/`do_*` 里、且参数是**从敌人拷来的条目** ⇒ 就是缺字段/带敌人回调。

### ⭐⭐ 攻击条目上的**函数型字段**一律剥掉（`fn_can` / `fn_filter` / `side_effect`）

2026-10-08 又一次真机崩（`kr1/game_scripts.lua:41915: attempt to compare number with nil`）：
`enemy_basic_lava` 的 `melee.attacks[2].fn_can = scripts.enemy_basic_lava.fn_can_attack_breath`，
而这个回调读 **`this.melee_start_ts`** —— 那是**敌人脚本自己每帧写的状态**（`enemy_basic_lava.update`），
宠物没有 ⇒ 引擎在 `soldier_pick_melee_attack`（`all/script_utils.lua:2633`）里
`(not a.fn_can or a.fn_can(this, store, a, target))` **以攻击者为 `this`** 一调就崩。

**关键认识：这些回调是"敌人脚本的闭包"，只要换了 `this` 就必然不可靠。**
引擎对攻击条目的回调读取点（全部把**攻击者**当 `this`）：
- `fn_can`：选招 `all/script_utils.lua:1859 / 2633 / 4048`
- `side_effect`：命中结算 `:1642 / 2390`（以及 `:4122 / 4174`）
- `fn_filter`：范围伤害筛目标 `:4140`

⇒ **做法：`sanitize_*` 里剥掉条目上「所有 `type(v) == "function"` 的字段」**（不用维护名单）：

```lua
for k, v in pairs(copy) do if type(v) == "function" then copy[k] = nil end end
```
比"逐条 nil"更稳：`Desktop/我的插件/Chen (1)`（`scripts/chen_scripts.lua:1109/1206/1327/1413`）是逐条
`fn_can = nil` / `side_effect = nil` —— **会漏掉 `fn_filter`**（`enemy_bandersnatch` 有一条）。
离线量化（`.workbuddy/scan_enemy_melee.lua` 新增"函数型字段"段）：近战条目上共 **17 个**函数字段
（`fn_can` 12 / `side_effect` 4 / `fn_filter` 1），远程/技能通道 0 个。
➕ 回归断言（探针里，**全库横扫**）：把 397+ 条敌人攻击条目逐条 `sanitize`，要求"剥后函数字段数 == 0"，
再拿 `enemy_basic_lava[2]` / `enemy_bandersnatch[1]` 两条真条目做定点回归（`fn_can` / `fn_filter` 必须为 nil）。

### ⭐⭐ **敌人通道 ≠ 士兵通道**：拷来的条目要按"士兵通道的必填字段"补契约（`loops` 坑）

紧跟着的第二次真机崩（`all/script_utils.lua:1491: bad argument #1 to 'ipairs' (table expected, got nil)`）：

引擎只要看到 `attack.loops` 有值，就走 **循环远程** 分支 `SU.y_soldier_do_loopable_ranged_attack`
（`script_utils.lua:1778` ⇒ `:1491`），而该分支**裸读**两样东西：
```lua
for i = 1, attack.loops do
    U.animation_name_facing_point(this, attack.animations[2], target.pos)   -- :1485 裸读 animations[2]
    for si, st in ipairs(attack.shoot_times) do                            -- :1491 裸读 shoot_times（ipairs）
```
而**敌人自己的通道**根本不读 `shoot_times` —— 它在循环里按 `attack.shoot_time` 出手。
⇒ 于是出现"**敌人本体跑得好好的条目，拷给宠物一开火就崩**"：
`enemy_twilight_elf_harasser[1]` 是 `loops=4 + shoot_time=0.1`、**没有 `shoot_times`**（离线实测：
敌人远程 76 条里 4 条带 `loops`，只有它缺 `shoot_times`）。

**通用结论（比"逐条事故修补"更重要）**：从敌人条目"翻译"到士兵通道时，
**要按士兵通道的必填字段补齐契约**，而不是假设"敌人能跑就行"。
本次做法（`sanitize_ranged_attack` 末尾）：
1. `loops` 有值且 `shoot_times` 不是表 ⇒ 补 `{ shoot_time }`（每个 loop 一发 ⇒ 保住 4 连发的手感）；
2. 连 `animations[2]` 都没有 ⇒ **清掉 `loops`**，回落单发路径；
3. 回落单发时补**单数** `animation`（单发函数 `y_soldier_do_ranged_attack`（`:1596`）读的是 `attack.animation`，
   缺了会 `animation ... not found`）。
➕ 探针里立个**全库不变式**：所有远程条目 sanitize 后必须满足"有 `loops` ⇒ `shoot_times` 可 `ipairs` 且
`animations[2]` 存在"，违反数为 0 —— 以后游戏数据再多一条也不会漏。

排查口令：**崩在 `ipairs`/裸字段索引、且参数是"从敌人拷来的攻击条目"⇒ 十有八九是士兵通道的必填字段没补**。

### ⭐⭐ 收口方案：**契约校验 + 标准普攻兜底**（用户 2026-10-09 定，推荐照抄）

"沿用敌人攻击"这条线一路踩了四层坑（缺数值 → `side_effect`/`mod` → `fn_*` 回调 → 通道契约）。
与其每次崩了再补，**改成"出不通过就退化成本体行为"** —— 前提是**本体得有可用的普攻**：

⚠ 先查证：我们宠物模板自带的 `melee.attacks[1]` 是**桩**（伤害 2-6、`cooldown = 900000` = 永不触发），
`ranged.attacks[1]` 也是桩（`bullet = nil`/`cooldown = nil`）⇒ **照字面"遵循本体"= 宠物不攻击** ✗。
⇒ 必须**先造一套"标准普攻"**（骨架用本体、**数值沿用敌人**）。

落地三件套：
1. **契约校验**（只管"会不会崩"，不管手感）：列出引擎在该通道**无守卫读**的字段，
   `type(...) ~= "number"` 即判不合格（近战：`hit_time`/`cooldown`/`damage_min`/`damage_max`/`damage_type`；
   远程：`bullet` 非空 + `cooldown`/`ts`/`chance`/`shoot_time`/`min_range`/`max_range` + `loops` 契约）。
2. **标准普攻**：骨架 = 本体攻击的 `deepcopy`（字段干净、无敌人机制），数值/动画/音效用敌人的
   （逐个 `pick(key, "number"|"string", fallback)`）；近战补 `F_BLOCK`；远程**不带 `loops`/`shoot_times`**（走单发路径，
   绕开循环分支的契约负担）；远程拿不到合法 `bullet` ⇒ 返回 nil（该宠物就没有远程）；最后再 `strip_attack_callbacks`。
3. **接线**：`ok ? sanitize(保留全部手感) : standard_attack_for(...)`；两处（近战拷贝、远程重建）都要接。
➕ 探针立**全库不变式**：把敌人所有近战/远程条目走一遍"该走的那条路"，断言**产出的条目 100% 通过契约校验**（违规 0）。
这样以后游戏数据再多一条、或又冒出新的敌人机制，**最多是那一招变朴素，不会崩**。

⚠ 别选"白名单重建"：引擎在士兵通道读的字段近战就有 22 个（含 `damage_radius`/`damage_flags`/`damage_bans`/
`hit_times`/`dodge_time`/`include_blocked`…），凭记忆列清单**当场就会漏**，长期维护成本高。


**⭐ 近战第二坑（2026-10-05 真机崩实证，离线量化）**：`y_soldier_do_single_melee_attack`
**开头第一句**就是 `while store.tick_ts - start_ts < attack.hit_time` ⇒ **`hit_time` 必须是数值**。
离线统计 Dove（426 敌人 / 近战 397 条）：

| 字段 | 缺失条数 | 后果 |
|---|---|---|
| **`hit_time`** | **43/397** | **`attempt to compare number with nil` 直接崩**（敌人自己的通道不读它 ⇒ 本体不崩，友军走士兵通道就崩） |
| `cooldown` | 18/397 | 不崩，但 `pick_melee_attack` 里 `cooldown = 0` ⇒ **零冷却连击** |
| `damage_type` | 1/397 | 不崩（`~= DAMAGE_NONE` 虽真但 `damage_min` 也判 false ⇒ 那条不出伤） |
| `hit_times` | 350/397 | 引擎不读（loopable 变体才用）⇒ 不用补 |
| `sound` | 305/397 | `S:queue(nil)` 安全；补个通用音更好 |

⇒ 兜底统一取"**友军模板自己的那条普攻**"当基准（`E:get_template("<entry>").melee.attacks[1]`），
别写死魔数。⚠ **引擎原生 `betray`（`SU.betray_enemy` → `enemy_betray_logic`，`all/script_utils.lua:5280`）
有同一个坑**：它直接拿敌人条目跑 `SU.y_soldier_melee_block_and_attacks` ⇒ 那 43 个敌人要是被本体策反
也会崩（别以为"本体做了就安全"）。

**⭐ 多招敌人必须重算 `melee.order`**：`soldier_pick_melee_attack` 是 `for _, i in ipairs(this.melee.order)`
取招的 ⇒ 拷了 3 条近战却留着默认 `order = {1}` ⇒ **永远只出第 1 招**（`enemy_redcap` /
`enemy_armored_nightmare` / `enemy_nine_tailed_fox` 各 3 条）。远程同理（`ranged.order`）。

**⭐ 拷多层 sprite 后，第 2+ 层要 `ignore_start = true`**：`U.animation_start` /
`U.animation_start_default` 会把**每一层**都改名成 `idle/walk/attack`，而武器层 / 坐骑层 / `*_fx`
特效层各有自己的命名体系 ⇒ 请求到不存在的动画键，真机日志刷
`render.error on_render_update() - animation xxx_idle not found`。
置 `ignore_start` 后这两个入口都会**跳过**该层（`all/utils.lua` 里 `if not a.ignore_start then`），
它保留原本的动画名继续自播 —— 与"宠物红光覆盖层"同款做法。

**⭐ "原地拦截" vs "跟随"就差一个字段**：`SU.soldier_pick_melee_target` 里
`local center = this.nav_rally and this.nav_rally.center or this.pos` —— **索敌圆心是 `nav_rally.center`**，
半径是 `this.melee.range`。所以：
- 想让单位**守在原地拦截** ⇒ 只设一次 `nav_rally.pos/center`（生成点）且**别再动它**；
- 想让它**跟随某人** ⇒ 那人每次改集结点时把它的 `center/pos` 一起改、并置 `nav_rally.new = true`。
`nav_rally.pos` 是"回位点"（`SU.soldier_go_back_step` 用），`center` 是"索敌圆心"，语义不同。

### ⭐ 死亡特效 / 自爆：优先用引擎的 `selfdestruct` 组件，别手搓

`SU.y_soldier_death`（`all/script_utils.lua:1375`）对 `this.selfdestruct` 有**完整结算**：
播 `sd.animation` → 等 `sd.hit_time` → `sd.hit_fx` 落地 → 在 `sd.damage_radius` 内向
`sd.vis_flags/vis_bans` 选出的目标做一次范围伤害（含 `sd.mod`）→ 收尾。
⇒ 想给单位加"死亡自爆"，**只需在模板上 `add_comps("selfdestruct")` + 填字段**：

```lua
tt.selfdestruct.damage_min/damage_max/damage_radius = ...
tt.selfdestruct.damage_type  = DAMAGE_PHYSICAL
tt.selfdestruct.animation    = "death"        -- ⚠ 见下
tt.selfdestruct.hit_time     = fts(20)
tt.selfdestruct.hit_fx       = "fx_xxx"       -- 得是真实存在的 fx 模板
tt.selfdestruct.sound        = "BombExplosionSound"  -- ⚠ 见下
```
- ⚠ **`animation` 不能用 `"selfdestruct"`/`"suicide"` 当贴图是"别人"的**：`selfdestruct` 组件的默认动画名
  就是 `"selfdestruct"`，但只有原版那几个自爆单位有该帧；如果单位贴图是**沿用敌人**的（敌→友转换），
  只能用每个单位都有的 **`"death"`**（引擎模板也有先用例：`kr1/heroes.lua:20507`）。
- ⚠ **音效要选"常规关卡一定会加载的声音组"里的**：用 `BombExplosionSound`
  （`kr1/enemies.lua:648` 就有敌人拿它当死亡音）这类通用音，别用自定义/关卡特有音
  （否则 `SOUND X ... sound sources missing`）。`S:queue(nil)` 是**安全**的（开头就 `if not id then return end`）。
- 组件默认 `damage_type = DAMAGE_PHYSICAL`、`vis_flags = F_RANGED`、`vis_bans = 0`；
  击杀伤害类型是 `DAMAGE_EAT/HOST/DISINTEGRATE` 时**不触发**自爆（引擎行为，别当 bug）。
- ⭐ **要"伤害随技能等级"就只能在建实体时逐只写**（模板只存一份值）：
  `e.selfdestruct.damage_min/max = <按技能等级取数组>`，模板里留**最高档**做兜底；
  抽个可单测 helper（如 `explode_damage_for(skill_level)`，内部 clamp 到数组长度）。
  ⚠ 伤害类型若要用 `DAMAGE_MAGICAL_EXPLOSION`（32，`all/constants.lua:113`）—— 它是**伤害类型**枚举，
  与 `F_BOSS/F_MINIBOSS`（也是 32，但属 **flag 位**枚举）**不同命名空间**，别混。
- 引擎自爆伤害取 `sd.damage or math.random(sd.damage_min, sd.damage_max)` ⇒ 组件 `damage = nil`（默认）才会用 min/max。

### ⭐⭐ 把某个 balance 值"标量 → 按等级数组"是一次**跨文件重构**（2026-10-08 `hero_zezitra` 真机崩）

`wormtongue.cooldown` 从标量 `25` 改成数组 `{25,22,20}` 后，**只改了 balance / config / 面板 / 文案**，
漏了**模板把整表写进条目**这一跳：

```lua
tt.timed_attacks.list[2].cooldown = B.skills.wormtongue.cooldown   -- ← 现在是个 table！
```
⇒ 主循环 `store.tick_ts - a.ts >= a.cooldown` 直接 `attempt to compare table with number`（崩）。

**排查套路（改完数组一定要跑）**：
```bash
grep -rn "\.<字段名> = " scripts/hero_templates.lua scripts/hero_scripts.lua   # 逐条看右侧是不是整表赋值
```
凡"会被引擎**做算术/比较**的字段"（`cooldown` / `damage` / `max_count` / `range` / `hp_max`…）
**在实体/条目上必须落成数值**；数组只能活在 `balance` 与"技能表"这类**由代码按等级索引**的地方。

✅ 正确姿势（三件套，缺一就崩或静默失效）：
1. **模板**：条目字段写**数值兜底**（取数组第 1 档，并兼容"配置还是标量"的老情况）；
2. **`level_up`**：按当前技能等级把数值写回条目（`a.cooldown = s.cooldown and s.cooldown[sl] or 25`）；
3. **模板技能表**：把数组挂到 `tt.hero.skills.<技能>.cooldown`（**level_up 要从这儿取**；
   只挂 `pets_max` 之类、忘了挂 cooldown ⇒ 上面那行会索引 nil）。
➕ 回归守卫：探针里断言 **`type(条目的 cooldown) == "number"`**（模板层）+ 每档数值（运行层），
这样"再把数组塞回去"会立刻红。

### ⭐⭐ "一次操作影响多个目标"（一次抓多只 / 一次上多个 debuff）：**派生同款 mod 实例**

2026-10-08 `hero_zezitra`："一次施法最多策反两只"。**别手写第二套协程** —— 正确姿势是
**给每个额外目标各建一个同款 mod 实体**，让引擎替你把协程跑起来：

```lua
local mod = E:create_entity(entry.mod)          -- 与攻击通道同一套字段（照 all/script_utils.lua:2395 抄）
mod.modifier.ts = store.tick_ts
mod.modifier.target_id = target.id
mod.modifier.source_id = hero.id
mod.modifier.level = entry.level
mod.modifier.damage_factor = hero.unit.damage_factor
mod.extra = true                                -- ⭐ 自标"派生体"
queue_insert(store, mod)
```
- 每个实例自带完整生命周期（生效 → 守护 → 收尾），**一个都不会漏**（本次是"宠物死亡爆炸/被顶替复活"这些收尾）。
- ⚠ **派生体必须自标记并据此跳过"只该做一次"的事**：本次是"**不写 CD、不再派生**"
  （否则两个实例会互相覆盖 CD、甚至指数级派生）。主实例负责按"本次实际影响了几只"统一收尾。
- 目标挑选：复用主通道**同一套**筛选（同一个 `detect_foremost_*_filter_on` + 同一个 `fn_can` 回调），
  用一个 `picked` 表排除主目标与已选的，别另写一套规则。

### ⭐⭐ 容量上限别用 `#list` + `==`（"延迟移除"的集合 + 一次插多个）

同一次的另一个真机现象：**"同时持有上限"表现成 4 只**。旧写法

```lua
if pa.pets and #pa.pets == pa.pets_max then pa.pets[1].replaced = true end   -- ← 只**标记**
table.insert(pa.pets, e)                                                    -- ← 标记的那只还在表里
```
两处都不成立：① 被标记 `replaced` 的对象**要等它自己的协程下一拍**才 `table.remove` ⇒ 列表长度**立刻超上限**；
② "一次插多个"时第 2 次插入 `#list` 已经 ≠ 上限 ⇒ **顶替根本不触发**，能一路涨到 4、5…

✅ 正确姿势：**按"有效元素个数"算容量**（跳过"待移除 / 已死"的），再把**最老的**若干个标记掉直到装得下：
```lua
local live = {}                    -- 只数还活着的（not replaced and not health.dead）
for i = 1, #pets do local p = pets[i]; if p and not p.replaced and not (p.health and p.health.dead) then live[#live+1]=p end end
for i = 1, #live + 1 - cap do if live[i] then live[i].replaced = true end end   -- 从最老的开始腾位置
table.insert(pets, e)
```
➕ 别忘了**每条"离开"的路径都要摘表**（本次死亡分支原本没摘 ⇒ 死宠长期占长度，让 `==` 判断进一步失效）。

### ⭐⭐ 挂在单位身上的 mod「视觉残留」：自带 teardown + `remove` 所有权守卫（2026-10-04 `hero_zezitra` 护盾实证）

护盾/光环这类"挂在目标身上的 mod"，视觉常是 **mod 实体自己的 `render.sprites`**（靠
`scripts.mod_track_target.update` 每帧把 `this.pos` 贴到目标上）。当"护盾看起来还在、其实已经失效"时，
排查与修法如下：

- **静态结论**：`mod_track_target.update`（`all/scripts.lua:5574`）本身**是带到期判断的**
  （`m.duration >= 0 and store.tick_ts - m.ts > m.duration`），`render` 系统的
  `on_remove_unconditional` 也会把所有 sprite 标 `marked_to_remove` ⇒ **正常路径下"实体没了贴图一定没"**。
  所以"残留"99% 意味着**实体压根没被移除**（而不是移除后贴图没清）。
- **兜底修法（按症状，别赌路径）**：给 mod 写**自己的 `main_script.update`**（照抄 `mod_track_target` 的
  跟随 + offset 逻辑），把到期判断变成**本协程显式 deadline**，并让**所有出口**都走一个
  `teardown(this, store)`：
  ```lua
  function scripts.<x>.teardown(this, store)
      if this.render and this.render.sprites then
          for i = 1, #this.render.sprites do
              this.render.sprites[i].hidden = true
              this.render.sprites[i].marked_to_remove = true
          end
      end
      queue_remove(store, this)          -- plugin_globals：= simulation:queue_remove_entity
  end
  ```
  `on_damage` 里"打碎/被无视护盾击碎"那两条路也要改走 `teardown`（原版是裸 `queue_remove`）。
- ⭐⭐ **`remove` 必须加所有权守卫 + 还原"我接手前的 `on_damage`"**：护盾靠
  `target.health.on_damage = 护盾处理` 接管受击，原版 `remove` 一律 `target.health.on_damage = nil` ——
  **若目标本来就有自己的 `on_damage`（宠物 = `soldier_possessed_pet.on_damage`）就被清掉了**；
  多面盾先后失效时旧盾还会把新盾的处理清掉。正确写法：
  ```lua
  -- insert：this._prev_on_damage = target.health.on_damage；然后才接管
  -- remove：if target._shield_mod == this then
  --             target._shield_mod = nil
  --             if target.health.on_damage == <本护盾处理> then
  --                 target.health.on_damage = this._prev_on_damage end
  --         end
  ```
- ⚠ 若"残留"仍复现，**先取三条信息再动手**：留在谁身上（英雄/友军/宠物）、是"到期留"还是"打碎后留"、
  日志里有没有 `remove <模板名> aborted`（`simulation:remove_entity` 里某 system `on_remove` 返回 false 会打）。



### ⭐ 禁止"策反/控制 boss"：`F_MINIBOSS` 就是 `F_BOSS`（同位），要写在攻击的 `vis_bans` 上

2026-10-04 `hero_zezitra`（禁止蛊惑 boss/小 boss）查证：
- **`all/constants.lua:294-296`：`F_BOSS = 32`，`F_MINIBOSS = F_BOSS`**（同一个位；`-- F_MINIBOSS = 64` 是注释掉的旧设想）
  ⇒ 写 `bor(F_FLYING, F_BOSS)` 与 `bor(F_FLYING, F_BOSS, F_MINIBOSS)` **语义等价**，后者只是把意图留在代码里 + 未来防错。
- **`vis_bans` 是"目标不能有的 flag"**，而**引擎真的会拿它过滤**：
  `SU.soldier_pick_melee_attack`（`all/script_utils.lua:2633`）选招式时判
  `band(a.vis_flags, target.vis.bans) == 0 and band(a.vis_bans, target.vis.flags) == 0`
  ⇒ 带 `F_BOSS` 的敌人**选不到**那条攻击（所以 boss 根本吃不到"策反一击"）。
  ⚠ 注意：**近战选"目标"时不看某条攻击的 `vis_bans`**（`soldier_pick_melee_target` 只看 `F_BLOCK` + filter）
  ⇒ 英雄仍可能去**拦** boss，只是拦到之后只会用没被 ban 的那条招式（本例是普通近战）打。
- 数据事实（离线枚举 380 个 `enemy_*` 模板）：**33 个带 `F_BOSS`**（含 `enemy_miniboss_stage_39`、`enemy_boss_stage_*`、
  `enemy_twilight_brute` 等），且**没有"`lives_cost` 高但没打标签"的漏网 boss**（lives_cost ≥15 而不带 F_BOSS 的 = 0）
  ⇒ 用 flag 判定足够，不必再按 `enemy.lives_cost` 兜。
- ⭐ **双保险写法**（推荐）：除了攻击的 `vis_bans`，在**真正生效的那个函数**开头再判一次
  `if band(target.vis.flags, bor(F_BOSS, F_MINIBOSS)) ~= 0 then 清理并 return end`
  —— 因为"能挂上 mod 的路径"可能不止一条（其它机制/将来改配置）。
- ⚠ `F_BOSS` 位不与 `F_ENEMY`/`F_FRIEND` 重叠 ⇒ 这个判定**不会误伤普通敌人**（探针里有正的/负的两向断言）。
- 探针写法：**别只断言"模板上有 ban"**，要断言"**引擎会在选招时用这个字段**"（结构断言）
  + 真跑一次生效函数（拿一个真带 F_BOSS 的模板当目标、store 里**故意不给 hero**，
  兜底生效则函数不会走到读 `hero.…` 那行 ⇒ 用"没崩在 hero 上"当通过判据）。

#### ⭐⭐ "这个位置站得住吗"：用 `U.has_valid_rally_node_nearby(pos)`（2026-10-08 实证）

禁止"策反/附身/召唤到**水里**（或任何站不住的地方）"时，**别自己写地形判断** —— 引擎原生策反
`SU.is_valid_betray_target`（`all/script_utils.lua:5276`）已经有官方口径：

```lua
U.has_valid_rally_node_nearby(pos)
-- = GR:cell_is_only(pos.x, pos.y, bor(TERRAIN_LAND, TERRAIN_ICE))
--   and P:valid_node_nearby(pos.x, pos.y, nil, NF_RALLY)
```

① 所在格**只能有 LAND/ICE 位**（水 / 悬崖 / NOWALK 一律不通过）；② 附近**有合法 rally 节点**。
第②条对"生成一个要自己走位的单位（士兵类）"尤其重要：它保证那个点是**它自己站得住、能回位**的地方。

⚠⚠ **离线（探针 / 没有关卡）时 `GR`/`P` 没加载，这个函数会直接报错**
（实测 `lib/klua/macros.lua:53: attempt to compare number with nil`，因为 `cell_is_only` 里
`band(nil, …)` 走进了数值比较）⇒ 包一层 `pcall` 并 **fail-open**（读不到地形就照旧放行），
否则探针里的假目标单测会全线崩（我第一版就差点这么干）。

验证写法（离线也能证明语义）：直接套引擎公式算一遍常量 ——
`band(TERRAIN_WATER, bnot(bor(TERRAIN_LAND, TERRAIN_ICE))) ~= 0` ⇒ 水格必不通过；
LAND/ICE 各自 `== 0` ⇒ 通过 ✓。比"真跑一遍地形"更可靠（离线没有关卡数据）。

#### ⭐⭐ 同一位（bit）的别名、以及"变形单位"这类特殊标记（2026-10-08 `hero_zezitra` 实证）

`all/constants.lua` 里**多个名字共用一位**（历史遗留），判定时极易误伤：

| 位 | 共用这个名字的常量 |
|---|---|
| `16777216` | **`F_RAGGIFY` / `F_THORN` / `F_TWISTER` / `F_FLYING_FAKE`** |
| `1073741824` | `F_LYCAN` / `F_DARK_ELF` |
| `536870912` | `F_SERVANT` / `F_UNDEAD` |
| `32` | `F_BOSS` / `F_MINIBOSS` |

⇒ 同一个位在 **`vis.flags`** 上和在 **`vis.bans`** 上语义完全不同：
例：位 `16777216` 在 `vis.flags` 上是"幽灵类的 flying-fake"（`enemy_ghost` / `enemy_phantom_warrior`），
在 `vis.bans` 上才是我们用的"**已策反**"标记。**判 `bans` 还是判 `flags` 必须按语义选，不能混。**

**"变形单位"要排除（`F_POLYMORPH = 2097152`）**：离线扫全部敌人（`.workbuddy/scan_enemy_flags.lua`）得到
- **`vis.flags` 带 `F_POLYMORPH` 的只有 2 个模板**：`enemy_pumpkin_witch` / `enemy_pumpkin_witch_flying`
  （`kr1/heroes.lua:12221/12240`，两形态同源；由英雄女巫的 `mod_hero_skill_polymorph` 把敌人变成的南瓜）
  ⇒ 这是"**变形术产物**"标记，策反它没意义（原形态随时恢复）。
- ⚠ **`vis.bans` 带 `F_POLYMORPH` 的有 56 个**（骷髅 / boss…）= "**免疫**变形"，语义完全不同
  ⇒ **拿 bans 去判会把一大片正常敌人误排掉**（`mod_polymorph.insert` `all/scripts.lua:7388` 读的就是 bans）。

⇒ 排除变形单位同样做**三层**：攻击条目 `vis_bans`（引擎层）+ 目标挑选函数 + 挂 mod 的生效层。
⚠ 给"纯谓词"函数加新条件时，**先看既有单测喂进来的假对象有没有那个字段**
（本次直接写了 `target.vis.flags`，而单测喂的假目标没有 `vis` ⇒ `attempt to index field 'vis' (a nil value)`，
被探针当场抓到）⇒ 写成 `target.vis and band(...) ~= 0`。



### ⭐ 想让技能"自动触发"时：引擎通道的能力边界（2026-10-04 `hero_zezitra` 实证）

- ⚠ **`timed_attacks` 通道本身不带筛选回调**：`SU.y_soldier_timed_attacks`
  （`all/script_utils.lua:1934`）用 `U.detect_foremost_enemy_between_range_filter_off` 选目标
  ⇒ 只有 `vis_flags` / `vis_bans` 两个位过滤，**`fn_can` / `filter_fn` 在这条路径上不会被调用**。
  ⇒ 想加"血量门槛 / 更复杂条件"的技能**别以为挂上 `timed_attacks` 就完事**：
  要么在自己主循环里写触发（用 `detect_foremost_enemy_between_range_filter_on(..., filter_fn)`），
  要么走 `ranged` / `melee` 路径（那两条会读 `attack.filter_fn`，见 `:1627`）。
- ⚠⚠ **`detect_*_enemy_*` 的 flags/bans 参数是「反向映射」**：`all/seek.lua:45`
  `enemy_filter_simple(e, P4, P5) = band(e.vis.bans, P4) == 0 and band(e.vis.flags, P5) == 0`
  ⇒ **"目标不能带哪些 flag"（飞行/BOSS…）要传给第 5 个参数 P5**（P4 查的是目标的 `vis.bans`）。
  **传错位置 ⇒ 过滤静默失效**（技能照样放，只是不该打的目标也被打了）。
  （对比：写模板攻击的 `vis_flags`/`vis_bans` 字段时，语义是引擎那套"目标需有/不能有"，
  与这里传参的位置不同 —— 别把两者混为一谈。）
- 现成范式（自动触发 + 短重试）可照抄 `hero_zezitra` 主循环里"暗影双生 / 蛇语蛊惑"那两段：
  ```lua
  a = <timed_attacks 条目>
  if a and not a.disabled and store.tick_ts - a.ts > a.cooldown then
      local target = U.detect_foremost_enemy_between_range_filter_on(this.pos, a.min_range, a.max_range,
          0, a.vis_bans, function(e) return <门槛回调>(...) and not U.has_modifiers(store, e, a.mod) end)
      if not target then
          SU.delay_attack(store, a, 0.1333)   -- 无目标：短延迟重试（别每帧空转）
      else
          S:queue(a.sound); U.animation_start(this, a.animation, nil, store.tick_ts)
          if SU.y_hero_wait(store, this, a.shoot_time) then --[[ 被打断 ]]
          else
              a.ts = store.tick_ts
              SU.hero_gain_xp_from_skill(this, this.hero.skills.<x>)
              local mod = E:create_entity(a.mod); mod.modifier.target_id = target.id; ...; queue_insert(store, mod)
              SU.y_hero_animation_wait(this); goto <帧尾 label>
          end
      end
  end
  ```
  ⭐ `SU.delay_attack(store, atk, t)` 的语义 = `atk.ts = now - cooldown + t`（**t 秒后即可重试**），
  不是"把 CD 拉满"。



### ⭐⭐ 把敌人"暂时移出场面"就必须懂 `count_groups` 的 limbo 账（策反 / 吞噬 / 放逐类机制）

`all/systems/count_groups.lua`（只有 40 行，值得全文读）：
- `on_remove_unconditional`：`if entity.count_group and not count_group.in_limbo and type == COUNT_GROUP_CONCURRENT then 递减 end`
- `on_insert_unconditional`：`if count_group.in_limbo then in_limbo = nil; return true end`（**清标记并跳过一次递增**）

⇒ 正确用法（"临时离场、稍后回来"）：
1. 离场：`target.count_group.in_limbo = true` → 再 `queue_remove(target)` ⇒ 引擎**不减**（计数保留，场面上少一个但名额还占着，刷怪器不会趁机灌怪）。
2. 回来：**保留 `in_limbo = true` 直接 `queue_insert(target)`** ⇒ 插入钩子自己清标记并**跳过递增** ⇒ 净账为零。
3. **回不来**（被打死 / 被消耗）：必须**补一次递减** —— 把 `in_limbo` 清 nil 后手动调
   `require("all.systems.count_groups"):on_remove_unconditional(target, store)`。
   ⚠ 漏了 ⇒ `store.count_groups` 只增不减 ⇒ 刷怪器的 `cg[name] >= count_group_max`
   （`all/scripts.lua:1224`）越卡越死 ⇒ **后面几波可能永远刷不出来**（关卡卡死）。
- ⚠⚠ **别在 insert 前手动清 null**：`KR1` 原版就是先 `target.count_group.in_limbo = nil` 再 insert ⇒
  钩子的早退分支失效 ⇒ **每次循环 +1 漂移**（2026-10-04 `hero_zezitra` 实证并修掉）。
- 排查手法：`grep -rn "in_limbo" all/ kr1/` —— 引擎里凡是"把单位移出场面又打算拿回来"的技能
  （boss 束缚、raggify 变羊、策反）都会成对出现 `= true` / `= nil`；错在哪一侧一读就知道。



### ⭐⭐ 「`clone_entity` → `create_entity`」= 换契约：逐组件过一遍

原版"策反/召唤"类代码常用 `E:clone_entity(敌人)`（`all/entity_db.lua:397` 整表深拷贝）
⇒ 拿到的实体**每个组件都已是运行值**。换成 `E:create_entity(自己的模板)` 后，
"原版默认就有的东西"全都要**自己补**。照着 clone 会带的东西列清单（每一项都是踩过的坑）：

- `health.hp`（默认 **nil**，见上文）· `health.hp_max` · `health.armor`/`raw_armor` ·
  `magic_armor`/`raw_magic_armor`（护甲是"重甲敌人变友军"最容易漏的一项）
- `render.sprites[*]`（**逐层**）、`unit.size/hit_offset/mod_offset/marker_offset`、`health_bar.offset`
- `melee.attacks` / `timed_attacks`（**深拷贝**，别共享引用）
- `motion.max_speed`、`nav_rally.pos/center`、`vis.flags/bans`
- ⭐ 判据：**"原版那行代码能跑，只是因为它身边的对象是 clone 来的"** ⇒ 换构造方式就要重新付这份账。

### ⭐⭐ 移除"会 block 的友军"时必须先解阻挡（否则敌人永久卡住）

宠物/召唤物/移动塔这类友军带 `melee.attacks[*].vis_flags = F_BLOCK` ⇒ 它会 `block_enemy`
（把 id 写进敌人的 `enemy.blockers`）。**任何不走 `SU.y_soldier_death` 的移除路径**
（`replaced` 顶替、超时回收、直接 `queue_remove`）都要先 `U.unblock_target(store, this)`：
否则敌人的 `enemy.blockers` 里留下一个**已不存在的 id**，而引擎判定"被阻挡"只看这个列表
⇒ **该敌人永久停在原地不走**。`SU.y_soldier_death`（`all/script_utils.lua:1371`）本身就是先 unblock；
Chen 另有 `release_servant_block` + `prune_servant_block_refs` 双保险（连"别的敌人身上记着我"也清）。
⚠ KR1 原版自己就漏了这条（顶替分支只置 hp=0 后 `queue_remove`），照搬会继承这个 bug。

- 涉及「克隆敌人当友军」时：**别用 `E:clone_entity`**，改用 `E:create_entity("<soldier 系模板>")`
  + 拷外观/行为（Chen 插件 `create_servant_from_enemy` 范式；本项见 `hero_zezitra` 的
  `create_entity("soldier_possessed_pet")`）。
  ⚠ **行为表（`timed_attacks.list` / `melee.attacks`）必须深拷贝**（`table.deepclone`，`lib/klua/table.lua:124`
  已全局安装）：原敌人只是进 limbo 且稍后会复活，共享引用会被宠物 update 污染。
  ⚠ 且**必须拷**：`soldier_possessed_pet` 模板 `timed_attacks.list` 为空，而宠物 update 读 `list[1]`/`list[2]`
  （`tac.count_group_type`）⇒ 不拷直接索引 nil 崩。
  ⚠⚠ **手动拷 sprite/组件字段必须逐字段防 nil**（2026-10-04 `hero_zezitra` 蛊惑宠物真机崩
  `systems.error on_update() - Error running mod_possession_pet coro: lib/klua/vector.lua:113: attempt to index local 'vec' (a nil value)`）：
  `sprite` 组件**大量字段默认就是 nil**（`scale` / `angles` / `draw_order` / `size_names`…，
  `all/components.lua` `E:register_c("sprite")`），其中 **敌人模板基本不写 `scale`**
  （离线抽查 423 个敌人模板只有 18 个写）⇒ 裸 `V.vclone(src.scale)` 必崩（`vclone` 里 `vec.x` 索引 nil）。
  **写法**：`dst.x = src.x and V.vclone(src.x) or nil` —— **nil 语义原样保留**，别补成 `v(1,1)` 之类的猜测值。
  ⚠ 敌人**可能有多层 `render.sprites`**（74/423 个 >1，如 `enemy_zealot` 3 层、`enemy_perython_rock_thrower` 3 层）
  ⇒ 拷外观要**逐层**拷，缺层用 `E:clone_c("sprite")` 补。（`exo` 字段是 **boolean 标志**，不是对象。）
  ⭐ 抽成**可离线单测的 helper**（`copy_sprite_visual` / `copy_visuals`），判据 = **探针真的把 nil 传进去跑过**，
  静态 grep 只防回退。
- 涉及 `find_soldiers_in_range` 时：在 `filter_func` 里补 `e.soldier`（英雄也带 `.soldier`，
  `all/templates.lua:953` `hero = E:register_t("hero","soldier")` ⇒ 不会被误滤）。
- 涉及**信息条显示**时（`tt.info.fn = ...`），两条路要按数据形态选：
  - **改走 `scripts.hero_basic.get_info`**（= `soldier_barrack.get_info`，`all/scripts.lua:520-645`）——
    引擎标准口径，字段名天然对；但**近战只认"第一个有 `damage_min` 的 attack"**，
    且**远程只认 `b.bullet.damage_min/max`**（`:554`）。
  - **保留自带 `get_info`**，把返回字段名改成 Dove 口径 + 补 `cooldown` / `ranged_cooldown`
    （CD 乘 `unit.cooldown_factor`，口径见 `all/scripts.lua:539-541` / :570-572）。
  - ⭐ **判据**：若伤害走 **`damage_*_levels` 数组**（`bullet.damage_min` 刻意写 nil）⇒ **必须保留自带**，
    否则标准版判为"无远程"。反之若就是普通 `bullet.damage_min/max` ⇒ 直接用标准版最省事
    （ember / viper 就是这么做的，但它们的远程是普通弹丸）。

### ⭐⭐ 移植前先确认「那段原版代码在原版里真的会执行」（2026-10-04 `hero_zezitra` 实证）

反编译出来的脚本**可能是死代码**：函数在、模板也引用了，但**没有任何地方会创建那个模板**。
`hero_zezitra` 就踩了这个坑 —— 移植的 `scripts.soldier_possessed_pet.update`（宠物 AI）在原版里
**没有任何模板会被 create**；原版真正的宠物是 `E:clone_entity(敌人)` 跑的
**`enemy_basic` 的 `soldier.pet` 士兵 AI 分支**（`all/scripts.lua:724` 起）。
照搬死代码 = 连同它**隐含的模板契约**一起搬，而那个契约（"宠物必有 2 条 `timed_attacks`"）在真实数据上不成立：

| 数据事实（离线实测 2026-10-04） | 数量 |
|---|---|
| Dove `enemy_*` 模板总数 | 380 |
| `timed_attacks.list` **0 条** | 298 |
| **1 条** | 73 |
| **≥2 条** | **9** |

⇒ `tac = this.timed_attacks.list[2]` 后面紧跟 `store.count_groups[tac.count_group_type]`，
**几乎必崩**（真机 `attempt to index local 'tac' (a nil value)`）。
**修法**：`local tac = this.timed_attacks and this.timed_attacks.list[2]` + `if tac then … end` 全段 guard
（那两三个字段只服务于敌人专属分支，取不到就整块跳过，不影响普攻/自爆/光环）。

**动手前的三问**（省一轮真机迭代）：
1. 这段代码**谁调用**？`grep` 模板名 + 脚本名，确认有 `create_entity` / `main_script.*=` 指向它；
   找不到 ⇒ 很可能是死代码，**优先照抄原版真正的行为路径**。
2. 它读的每个字段，**在原版是谁保证存在的**？（clone 带来的？模板默认值？插入时补的？）
3. 这些保证换到 Dove 的实现里还成立吗？（换构造范式 / Dove 回归改动 / 数据分布都会破坏它）


- ⭐ **`sound_db.sound_extras[id]` 条目形态随引擎版本变过三次，mod 补丁必须 type 分流**（2026-10-06 balloon_crash "attempt to index local 'se' (a number value)" 实证）：
  旧版=散列表 `{last_play_ts, every_counter}`（缺了补表即可）；中间版=FFI 数组**数字下标**；新版（`all/sound_db.lua:174 _precache_sound`）=`_extras_arr + _extras_cnt` 的 **cdata 指针**。
  给 `S.sounds[id]` 直接赋值注册的自定义音效（绕过 `register_sounds`）在新版引擎里没有 extras 条目 ⇒ 引擎 `play()` 里 `se.last_play_ts` 直接崩。
  **正确做法**：注册自定义音效后调 `S:_precache_sound(id, sd)`（存在才调，老引擎退回 `S.sound_extras[id] = S.sound_extras[id] or {}`）；包装 `S:play` 做兜底时，对条目**按 type 分流**——table 才补字段，number/cdata 一律不碰（对数字/cdata 取字段就是崩溃根因）。同类补丁散布在 alien_bug_nest / DemonRealm / ember_hero / hero_viper / hero_zezitra / johnny_deadeye / toxic_tomato / TrollAxeThrower / weird_archer 等插件里（全是 `or {}` 旧写法），游戏更新到中间版/新版时都会以同样方式崩。

### ⭐⭐ 改完必须同步 AppData —— 游戏只读那里，工程目录里的 `mods/` 不生效（2026-10-20 定型）

- **真实加载路径**：`C:\Users\<user>\AppData\Roaming\LOVE\kingdom_rush_dove\plugins\<entry>\`
  （工程里的 `mods\local\<entry>\`、`mods\我的插件\<entry>\` 只是源码副本）。
  查有没有推过：直接 `diff -q` 两边同名文件，别靠时间戳猜。
- **逐类文件的推法**：
  | 文件 | 做法 |
  |---|---|
  | `*.lua`、`readme.md` | 直接覆盖 |
  | `config.lua` | ⚠ **禁止整份覆盖**。游戏在安装/更新/应用插件时会回写 `last_used_at`（`plugin_manager_view.lua:1906` 等），整份覆盖会丢掉游戏侧状态并让版本号打架。只替换版本行：`re.sub(r'version = "[^"]+"', 'version = "x.y.z"', s)`。**2026-10-21 又踩了一次**：`cp` 整份推四个插件，`last_used_at` 从游戏侧的 `1792555506` 被退回源码里的旧值，得手工 spot 还原。判据：`diff 备份 vs AppData` 若 `last_used_at` 也出现在差异里，就是覆写过头了 |
  | `*.lua.bak` | 不要推；AppData 里已经存在的顺手删掉（那是本地备份，不该出现在游戏插件目录） |
  | `<entry>.zip` | 重打包后覆盖（见下面第 5 条） |
- ⚠⚠ **游戏运行中推送不生效**：`love.exe` 已把 lua 模块读进内存，覆盖磁盘后行为不变，必须重启游戏。判断在跑：`tasklist | grep -i love`。
- ⚠⚠ **游戏运行中别在插件管理器点「应用」**：`_set_enabled` / `on_toggle`（`plugin_manager_view.lua:2572`、`:4500`）
  只改**内存里的 cfg 表**，点应用时整表写盘 —— 内存里是启动时读的旧 `version`，于是刚改的版本号被退回旧值。
  **先重启游戏，再动插件管理器。**（2026-10-20 实测：21:24 的 `last_used_at = 1792502667` 就是这么来的，同时把 0.3.12 写回成 0.3.11。）
- **校验同步结果**：`lua_syntax_check.py` 一次传工程副本 + AppData 副本，两边都 OK 才算同步成功。
  ⚠ Python 不认 Git Bash 的 `/c/...`，路径必须写 `C:/Users/...`（否则 `FileNotFoundError`，别误判成文件丢了）。

2. 验证：**首选语法校验**——用游戏自带的 `lua51.dll`（工作区根目录）直接真编译，零依赖、零启动开销：`python .workbuddy/lua_syntax_check.py <lua文件...>`（ctypes 调 `luaL_newstate`/`luaL_loadstring`，非 0 时用 `lua_tolstring` 取带行号的错误；必须先 `os.add_dll_directory(ROOT)`，因为 lua51.dll 依赖同目录的 msvcr120.dll；记得剥 UTF-8 BOM）。批量校验时把工作区副本和 AppData 副本一起传入，顺带确认同步。备选 `luaparser`（pip install luaparser，纯 Python）。再 `./lovec.exe KingdomRushDove > 日志 2>&1`，必须**后台方式启动**（前台 `&` 会随命令结束被杀，日志截断在 204 行），lovec stdout 是块缓冲，完整日志要等进程退出后 grep；有时 lovec 日志为 0 字节，此时以语法校验 + 游戏内实测为准。
2-bis. **零依赖备选：`lovec.exe` + 临时 Love 项目做 `loadfile` 语法校验**（2026-10-02 实战，不需要 Python/ctypes）：
   - 在纯 ASCII 目录（如 `C:/tmp/luacheck/`）建 `conf.lua`（`t.window=false`、关掉 graphics/audio 模块）+ `main.lua`：
     ```lua
     local files = { "scripts.lua", "xxx.lua" }   -- 待检文件名
     local base  = "C:/tmp/luacheck/src/"          -- 待检文件所在的 ASCII 目录
     local out, ok_all = {}, true
     for _, f in ipairs(files) do
         local fh, err = loadfile(base .. f)
         if fh then table.insert(out, "OK   "..f)
         else ok_all = false; table.insert(out, "FAIL "..f.." => "..tostring(err)) end
     end
     table.insert(out, ok_all and "ALL PASS" or "HAS ERRORS")
     local w = io.open("C:/tmp/luacheck/result.txt","w"); w:write(table.concat(out,"\n")); w:close()
     love.event.quit()
     ```
   - 跑：`cd 王国保卫战Dove版 && ./lovec.exe C:/tmp/luacheck`，然后读 `result.txt`（stdout 被块缓冲吞，写文件最稳）。
   - ⚠⚠ **必须先把 .lua 复制到纯 ASCII 路径**：`loadfile` 对含中文的路径（工程目录名「王国保卫战Dove版」）报
     `cannot open ...: Invalid argument`（Lua 5.1 的 ANSI `fopen`）——**这是路径问题，不是语法错误**，别误判。
   - 同理 `/tmp` 在 Git Bash 与原生 exe 下**不是同一目录**（原生 exe 看到的 `C:/tmp/`），临时目录统一写 `C:/tmp/...`。
3. 图集：FL 图组提取用 `.workbuddy/extract_leaf_sprites.py` 模式（去行内注释、容忍坏帧、生成后校验 lua）；原版图组加载必须 `I:load_atlas_new`，本地图集用 `I:load_atlas(1, path, name)`。
4. 模板注册 HOOK `entity_db:load`（E.load），注册发生在 entities_backup 前，可跨开局存活。
5. **打包发布 zip**：Git Bash **没有 `zip` 命令**（`zip: command not found`）。**首选 Python `zipfile`**（能排除垃圾文件、能自检）：
   ```python
   files = sorted(f for f in os.listdir(d) if f.endswith((".lua", ".md", ".txt")))  # 排除 .bak / *.zip
   with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
       for f in files: z.write(os.path.join(d, f), f)   # 平铺，不建子目录
   zipfile.ZipFile(zp).testzip()                        # 返回 None 才算好
   ```
   ⚠ **插件 zip 是平铺结构**（不带 `<entry>/` 顶层目录），重打前先 `zipfile.ZipFile(old).namelist()` 看一眼旧包层级，别自作主张加子目录。
   ⚠ **打完必须核对包内每个文件的字节数**：常见事故是"刚改了 pager，包里的还是旧版"（2026-10-20 实见：zip 里 pager 4680 字节，磁盘已 4905）。按"打包时间 vs 各文件 mtime"比一遍。
   备选 PowerShell `Compress-Archive -Path <文件们> -DestinationPath <zip> -Force`；
   `Add-Type` 会被安全策略拦（"compiles and loads .NET code at runtime"），列 zip 条目改用 `unzip -l`。

---

## ⭐⭐⭐ 主入口登记清单：塔插件的「最后一公里」（2026-10-23 `Saurian_Deathcoil` 全链路实证）

模板与脚本都写对、探针也全绿，塔照样可能**建不出来 / 点不出技能 / 百科没条目** ——
因为 Dove 要把一座塔接进 6 张表。逐项核对：

| # | 表 | 写法 | 漏了会怎样 |
|---|---|---|---|
| 1 | 建造按钮 | 箭塔 → `tower_menus_data.archer[3]`（第 4 级选择页），插在 `tpl.sell` 之前。该页条目**不带 `place`**，走 grid 滚动布局（`game_gui.lua:8390` 的 `is_grid_item` 只看 `action`，见「塔菜单网格收纳」节） | 菜单里没有这座塔 |
| 2 | 塔自身菜单 | key 是 **`tt.tower.type`**（不是模板名！`game_gui.lua:8360` / `screen_map.lua:5907`）。两技能塔 `place = 1 / 2`（本体 ranger/totem/archmage… 全是 1+2），三技能 5/6/7，出售 9 | 点塔没有技能按钮，或按钮叠到出售上（零报错） |
| 3 | 百科 | `data.map_data.tower_data` 追加 `{name=<模板名>, icon=<独占号>, from_kr=1, thumb_image_name=..., detail_image_name=...}`。自带 image 名时优先于按编号拼名（`screen_map.lua:5583/5698`）；`screen_map.tower_data` 与它是**同一张表** | 百科里没有条目 |
| 4 | 科技 | `GS.archer_towers` / `UP.archer_towers` 各插一次（两者常是同一张表，`kr1/upgrades.lua:1267`） | 塔吃不到任何箭塔天赋 |
| 5 | 弹丸白名单 | `UP.arrows` 只放**有伤害**的弹（0 伤害控制弹会被撕裂/附魔/放血挂无意义 mod） | 弹丸吃不到破甲/附魔/撕裂 |
| 6 | 音效 | `S.sounds[id]` + `S.sources[key]` + `S.sound_extras[id]` **三张表都要占位**；`key = "../../../" .. 虚拟路径`；加载失败要回退本体音 | 静音且零报错 |

⚠ 表里第 4、5 项只是**登记**，登记完还得让弹丸脚本在命中时按本体口径传全 mod 四件套 ——
见上文「注册进白名单 ≠ 天赋生效」，漏了 `source_damage` 会让放血/附魔静默失效。

### ⭐⭐ 主图集图标槽位排满了 ⇒ 单开一页小图集，但**尺度必须跟主图集一致**

主图集 y=0 行的技能图标槽位是**固定间距 84px** 排下来的（`x = 117 / 201 / 285 / 369`，
后接塔身帧与准心帧），到第 5 个技能就没位置了。此时不要硬挤（会叠在塔身帧上，零报错），
**单开一页专放图标**：

```lua
local ICON_ATLAS = "<Plugin>_icon"
I:load_atlas(TEXTURE_SCALE, images_path, ICON_ATLAS)   -- ⚠ 必须 TEXTURE_SCALE
```

- ⚠⚠ **尺度**：图标页要与主图集里的 `sdc_icon_stun` / `sdc_icon_charged` **并排显示**，
  所以 `I:load_atlas` 的 scale 必须与主图集同一个口径（`TEXTURE_SCALE = 768/1080 = 0.7111`）。
  传 `1` 会让它比同排另两个**大 1.4 倍**（1080/768），一眼能看出来但很容易归因到"画得大了"。
  对照：特效/准星那种独立观感页可以传 `1`（要与源插件 1:1 一致），**目的不同，别混**。
- 每页各自一个 `*_loaded` 布尔开关；`hook.I.unload_atlas` 要把**所有页**都拦住（漏一页 = 重启后图集被卸载、按钮空白）。
- 缺图要能降级：`ic_x = icon_atlas_loaded and "sdc_icon_aim" or "special_icons_0020"`。

**画风一致性技巧**：不重画金属环 —— 直接裁现成图标的底板（裁 `sdc_icon_charged` 缩到目标尺寸），
中心用椭圆软掩膜压暗 ~38%（保留六边形网格质感）再叠主体。这样一排三个必然同源同质。
素材本身颜色与底板撞色时（橙红准星压橙红底），把主体 RGB 往白混 ~0.74 并加外发光；
显示尺寸只有 ~58px 宽时细十字线会糊，对 alpha 做 `ImageFilter.MaxFilter(3)` 膨胀 ≈ 加粗 1px
（只膨胀透明度、不动颜色，边缘不会变硬）。

### ⭐⭐⭐ `lib.klua.log` 的方法必须**点号**调用

- `function newlog.error(fmt, ...)` 是点号定义（`lib/klua/log.lua:130`）⇒ 写 `log:error(...)` 会把 log 对象当格式串，
  当场崩 `string.format: bad argument #1 (string expected, got table)`。
- 默认 `level = error`，`log.info` / `log.warning` 是**空实现** ⇒ 冒号写在这两个上**不报错也不输出**，最难查。
- 本体代码 765 处点号 vs 18 处冒号（那 18 处是历史 bug）。`Redcap_Dwelling` 通篇冒号 ⇒ 它的 info/warning 全是哑的。

### ⭐⭐ 局部变量必须声明在用到它的函数**之前**

`local sounds_available = false` 若写在 `register_sounds()` **之后**，函数体里的同名变量会解析成**全局**，
局部永远 false ⇒ 菜单项 `sounds` 永远是 nil（红帽实测：技能台词一次都不播）。Lua 是词法作用域，别指望运行时再赋值。

### ⭐⭐ `UP.arrows` 幂等守卫（每关 patch 可能跑两次）

`all/systems/level.lua:125` 常规 + `:130` 存档兜底 ⇒ 白名单里每个名字都会被**就地改写两次**
（`reduce_armor` 累加、`mods` 追加、`main_script.insert` 被包两层）。照抄 `hero_viper/scripts/arrow_tech.lua`：

- 模板上打本关标记（模板每关由 `E:Load()` 重建 ⇒ 标记天然每关清空）
- 已标记的关卡再 patch 时，临时把名字从白名单摘掉、patch 完按原位置放回
- `max_level` 拿不到（`get_upgrade` 全 nil、什么都没施加）时**不打标记**
- 每次同步按 `E:get_template(name)` 实际存在性增删 —— 悬空名字会让 `T(n).bullet` 当场崩
  （地图界面 `screen_map.lua:4945` 也会跑 patch）

### ⭐⭐ 卸装要摘干净

`hook:unload` 除 UNHOOK 引擎钩子，还必须：摘掉 `patch_templates` 守卫 + 把塔名/弹名从
`GS.archer_towers` / `UP.archer_towers` / `UP.arrows` 删掉。插件禁用后模板不再注册，
名单里留悬空名字 = 下次 `patch_templates` 的 `T(n).tower` 直接崩。

### ⭐ `power.enc_icon` 是死字段

Dove `v2_0_2_6` changelog 明写「删除 power 的 enc_icon 字段」。
技能图标真正来源 = `tower_menus_data[type][1][i].image`（`screen_map.lua:5960` 起），必须指向你图集里真有的帧。

### ⭐ 配置表要**保持表身份**

脚本/模板都 `require` 同一个模块名 ⇒ 主入口读配置时**不能换表**（`package.loaded[k]=nil` 后 require 出来的新表，
脚本手里还是旧表）。做法：清 `package.loaded` 读新文件 → 把标量字段**就地覆盖**进旧表 →
再把 `package.loaded[k]` 设回旧表。这样面板改完值，脚本里的 `cfg.xxx` 才跟着变。

### ⭐ 探针侧：love_stub 给 `animation_db` / `image_db` 装了「任意 key 返回函数」的 `__index` 代理

`hook_utils.HOOK` 的 `if not obj.__hooks` 会被这层代理骗成「已存在」，随后 index 一个函数崩
`attempt to index field '__hooks' (a function value)`。真机没有这层代理 ⇒ 只在**探针里**
`rawset(require('animation_db'), '__hooks', {})`（`image_db` 同理），别改插件代码去迁就桩。

### ⭐⭐⭐ 插件里**没有** `UP` 这个全局 —— 它叫 `UPGR`

`plugin/plugin_globals.lua` 给插件铺的全局只有这些：`IS_KR5 / IS_LOVE_11 / signal / km / SH / V /
class / bit / band / bor / bnot / copy / clone / E / UPGR / storage / SU / U / fts / d2r / RT / AC /
CC / T / create_entity / queue_insert / queue_remove / queue_damage`。
**`UPGR = require("kr1.upgrades")`**，没有 `UP`、没有 `GS`、没有 `P`。

引擎各文件自己写 `local UP = require("kr1.upgrades")`（`all/scripts.lua:20`）—— 移植时照抄这一行，
否则 `UP:get_upgrade("archer_piercing")` 就是读一个 nil 全局：

- 加载期不执行到 ⇒ **探针全绿、模板注册正常、塔能建出来**；
- 一进战斗走到那条分支（本例是蓄力狙击）⇒ 每 tick 刷
  `systems.error on_update() - Error running <coro>: attempt to index global 'UP' (a nil value)`，
  整个协程当场死掉，塔只剩站着不动。

**同类高危名字**：`GS`（`kr1.game_settings`）、`P`（`path_db`）、`S`（`sound_db`）、`A`（`animation_db`）、
`I`（`image_db`）、`D`（`director`）、`AC`/`RT` 之外的引擎模块短名 —— 全部要自己 `require`。
其中 `AC`/`RT`/`T` 是**函数**全局，撞名了会被文件级 local 遮蔽（见「plugin_globals 的 helper 与引擎模块撞名」）。

**静态扫描兜底**（探针抓不到这类，因为 update 路径离线不跑）：

```bash
python mods/dove_skills/kr-dove-offline-lua-harness/check_globals.py mods/local/<插件>/*.lua
# 期望 === 0 个文件有裸全局 ===
```

脚本会剥注释/字符串、剥字段链（`UP:get_upgrade` 只留 `UP`），收集 `local` 声明 + 函数参数 + for 变量，
再减去 plugin_globals + Lua 标准库 + 自动解析的 `all/constants.lua`（308 个常量，如 `F_RANGED` / `Z_EFFECTS`）。
`*_config.lua` / `*_constants.lua` 里那种「故意定义全局常量供别的文件读」的写法会误报，按设计忽略即可。

### ⭐⭐⭐ 百科「特技」页的技能描述：每级必须是**同一句话 + 所有数字都在**

`all-desktop/screen_map.lua:6118-6143` 把相邻两级的描述喂给
`dove_modules/gui/text_utils.create_diff_text`，它 **按数字出现顺序逐位**比（`find_number_diffs`），
变化的数字渲染成 `旧→新`（红 193,33,33 / 绿 63,137,45）。

所以二级描述**不是**「本级新增了什么」，而是「带上全部数字的完整句，让引擎自己标 diff」：

```lua
-- ❌ 缩略句：一级 4 个数字、二级 1 个 ⇒ 拿一级第 1 个数字去比
d.XXX_DESCRIPTION_1 = "每损失 5% 生命，概率 +1%，上限 10%。对 BOSS 造成 100 点真实伤害。"
d.XXX_DESCRIPTION_2 = "处决概率上限提升至 20%。"       -- 渲染成「上限 5→20%」，旧值错

-- ✅ 每级同一句，只换数字（本体 Tesla 范式）
local fmt = "每损失 %s%% 生命，概率 +1%%，上限 %s%%。对 BOSS 造成 %s 点真实伤害。"
for lv = 1, 2 do d["XXX_DESCRIPTION_" .. lv] = fmt:format(p, cap(lv), dmg) end
```

- 参照物：`_assets/kr1-desktop/strings/zh-Hans.lua:181`（带 `%$…level…%$` 公式）+ `:9023-9025`
  （`_DESCRIPTION_1/2/3` 三级都指向同一个 `DYN` 别名）。Dove 本体就是「一句 + level 公式」。
- 不变式：**同一技能各 `_DESCRIPTION_i` 的数字个数必须相等**，否则 diff 一定错位。
  探针里直接断言这条（`#numbers(d1) == #numbers(d2)`）+ 调真 `create_diff_text` 断言渲染出 `10→20`。
- 一级同样会走 `text_diff.mark_number`（所有数字标绿），所以一级也不该只写半句。

### ⭐⭐⭐ 百科塔页四处文字的前缀**不一致**：特技栏用容器名，标题/描述用 i18n_key

`all-desktop/screen_map.lua`（塔百科详情页）：

| 位置 | 拼法 | 实际查的键 |
|---|---|---|
| `:5673` 标题 | `upper(dt.info.i18n_key or tower_name) .. "_NAME"` | `TOWER_X_NAME` |
| `:5740` 描述 | 同上 `.. "_DESCRIPTION"` | `TOWER_X_DESCRIPTION` |
| **`:5867` 特技** | **`upper(tower_name) .. "_SPECIAL"`**（漏了 `or i18n_key`） | **`SDC_TOWER_X_SPECIAL`** |
| `:6035` 技能名 | `i18n_key .. "_" .. power键 .. "_NAME_{lv}"` | `TOWER_X_BURST_NAME_1` |

`tower_name = t.name`（`:5663`）= **容器名**（`register_t` 那一个，带插件前缀）。
⇒ 只写 `TOWER_X_SPECIAL` 时，标题和描述都正常，**唯独特技那一栏把 `SDC_TOWER_X_SPECIAL` 原样显示出来**。
用户报「百科这里显示一串大写英文」= 就是这个，别去查字体/加载顺序。

- 修法：SPECIAL 键**必须带容器名前缀**。动手前 `grep -n "register_t" *_templates.lua` 确认容器名。
- 旧的无前缀键**要删掉**：它是死键，留着会让人以为改动生效了。
- 探针判据：从 `i18n.msgs` 取键 + **真调 `_("SDC_..._SPECIAL")` 断言返回值不等于键名本身**
  （`_()` 缺键会原样回显键名，这是最接近界面的证据，比只查文件内容强）。
- ⚠ 用 `tbl.X:find(...)` 断言这类键时先判 `type(tbl.X) == "string"`：缺键时 `nil:find` 会让整支探针
  硬崩，后面的断言一条都不跑（假象是"没有失败输出"）。

### ⭐⭐⭐ 特效/射线实体必须**自管生命周期**，不能只靠「外部持 id 回查再 `queue_remove`」

2026-10-24 `Saurian_Deathcoil` 实证：玩家看到场上留着几根**静止的长条**，以为是某种"打不出伤害的攻击"。

根因在引擎侧，两层叠加：

1. `scripts.ray_simple.update`（`all/scripts.lua:4200`）的游标循环是
   `while store.tick_ts - s.ts < b.hit_time do`，而射线模板写着 `b.hit_time = fts(1)`（1 帧）
   ⇒ **第一帧就退出循环、函数返回**。`ray` 是 `bullet` 类型，**没有 `timed` 组件兜底**
   ⇒ 协程结束后实体**不会自删**，就停在那儿。
2. 收尾只能靠塔脚本里的 `queue_remove(store.entities[a.ray_id])`。但这次回查依赖
   `simulation:queue_insert_entity` **已经落进 `store.entities`**；同帧回查拿不到 id 就是
   `if aim_ray then` 直接跳过 ⇒ **永远删不掉**，每次开火再堆一根。

⇒ **范式：任何自己 `create_entity` 出来的视觉实体，都要能自己死。**
参考同工程已验证的 `sniper_tower`：`fx_sniper_ray` 是纯 `fx`（靠 `timed`）、
`fx_sniper_ray_skill` / `fx_sniper_mira` 都是 `E:add_comps(tt, "main_script")` +
自己的 update 里 `queue_remove(this)`，**外部从不持有 id**。

```lua
-- 模板：tt.main_script.update = S.ray_aim_update; tt.ray_duration = 6
function M.ray_aim_update(this, store, script)
	local b, s = this.bullet, this.render.sprites[1]
	local t0 = store.tick_ts

	s.scale = s.scale or V.v(1, 1)
	s.ts = store.tick_ts
	while store.tick_ts - t0 < (this.ray_duration or 6) do
		local target = store.entities[b.target_id]
		if not target or not target.health or target.health.dead then
			queue_remove(this); return            -- 目标没了立刻走
		end
		-- 跟随目标 + 按距离重算 scale.x（射线贴图是 1px 长条，靠 scale 拉伸）
		b.to.x, b.to.y = target.pos.x + ox, target.pos.y + oy
		s.r = V.angleTo(b.to.x - this.pos.x, b.to.y - this.pos.y)
		s.scale.x = math.max(0.001, V.dist(b.to.x, b.to.y, this.pos.x, this.pos.y) / this.image_width)
		coroutine.yield()
	end
	queue_remove(this)                          -- 到期兜底
end
```

- `modifier.duration = -1` 的准心同理：给它换成盖住最长蓄力的正数，否则目标一直活着就永不超时。
- 外部 `queue_remove` **保留**作双保险，但别把它当唯一出路。
- 反证：把 `main_script.update` 改回 `scripts.ray_simple.update` ⇒ 探针 4 条 FAIL（跟随/目标死自删/到期自删全红）。

### ⭐⭐ 「目标在飞过来之前就死了」会静默吃掉一整发 —— 两道闸都要补

同一插件实证，两种表现都是玩家眼里的「蓄力白蓄、打完没伤害」，而且**零报错、零日志**：

| 时机 | 源版行为 | 补法 |
|---|---|---|
| 蓄力/前摇途中目标死 | 蓄力循环的退出条件（`d.value` 蓄满 / 塔被阻挡 / 目标出射程）**不含存活**，只有循环体内部判 `health.dead`；退出后还有一段 `U.y_wait(shoot_time)` 才发弹 ⇒ 弹丸飞向尸体 | 发弹前补一次校验：`enemy` 存活 + `store.entities[enemy.id] == enemy` + 仍在椭圆内，任一不成立就清掉准心/射线 `goto` 回主循环。`a.ts` 早在蓄力开始就更新过，冷却已走完，跳回去会立刻重选目标，不惩罚 |
| 弹丸飞行途中目标死 | `bolt_update` 的 `if target and not target.health.dead` 直接跳过结算，**但 `b.hit_fx` 在守卫外面**照样炸在落点 ⇒ 画面命中、零伤害 | 原目标没了就把伤害落到落点附近的存活敌人（半径写死常量，如 60）。原目标活着时行为完全不变，不会抢伤害 |

- `store.entities[b.target_id]` 返回 nil 的三种来源：目标移出 world、`target_invalid` 粘性为真、
  对象池回收后 id 被复用 ⇒ 第一条是最常见的。
- 探针要 stub `U.find_foremost_enemy` 但**按真距离语义**实现（`V.dist <= maxr`），
  否则「落点补结算」会变成恒真断言；同时必须有 case 断言「原目标活着时不去搜索、不改打别人」。
- 相关：`P:next_entity_node` 只用来判「目标快到路径终点」，**没有 `nav_path` 的实体（克隆/召唤物）不能直接喂给它**，要先判 `enemy.nav_path`。

### ⭐ 自建兵营塔三个高频坑（2026-11-01 突击队员实战，详见 `iron-marines-hero-port` E 节）

1. **拦截/近战会闪回基础皮**：`all/script_utils.lua:2691`（近战结束）与 `:2779`（走向肉搏位）**硬编码 `"idle"`**，换皮后只在这两条路径失效 ⇒ 需要插件侧包 `U.animation_start`/`U.animation_start_default` 做「基础名 → `*_upgraded`」重映射（门控模板名 + 换皮标记，幂等）。
2. **光柱/特效被塔体盖住 = 图层问题**：塔体 sprite 与光柱同一 `z`（都 `Z_OBJECTS`）时按 sprite 顺序绘制，光柱先画会被盘面遮住、只留一圈光晕；光柱要 `Z_OBJECTS_COVERS`。同理平台接地不要用「内容底边贴 pos」，那会让盘面整体浮在塔位上方。
3. **选择环飘头顶**：环位置读 `unit.marker_offset`（组件默认 `v(0,0)`），写成大值会飘到头顶。
