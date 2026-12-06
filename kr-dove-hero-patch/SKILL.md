---
name: kr-dove-hero-patch
description: 给《王国保卫战 Dove 版》的**本体英雄**写加强/改技能插件（不改本体文件，用 hook.E.load 改模板与挂载点）的成套做法与必背坑：模板按需注册（E.load 后 E:get_template("hero_x") 恒 nil，必须 HEROES:init()+ensure_template）、行为脚本是 kr1/heroes/<名>/templates.lua 里的 **local 函数**（scripts.hero_x 与 hero_scripts.hero_x 都不存在 ⇒ 只能包 tt.main_script.update）、包协程必须先 resume 一帧保初始化顺序、apply 幂等（记原值再改，别每关累减）、英雄插件注册与殿堂 i18n（room_special_order 必须在注册表侧）、新技能字段三处齐、回血用 U.heal。触发词：英雄加强插件、改迪纳斯/艾莉丹、hero_elves_denas、hero_elves_archer、attempt to index field 'hero_xxx' (a nil value)、英雄数值没生效、大招不触发、技能等级不生效、加强版没反应、插件开着没效果、F4 召唤英雄、局内召唤英雄崩、英雄凭空消失、bad argument #1 to 'pairs' (table expected, got nil)、entity_db.lua:10、借用别的英雄特效、mod_priest_armor。
agent_created: true
---

# 改本体英雄 → 插件加强（kr-dove-hero-patch）

**适用**：想做「某本体英雄加强版」但只发插件、不动 `KingdomRushDove/kr1/heroes/*`。
**已实证**：`mods/local/elves_archer_enhanced/`（艾莉丹 1.0.7，包 update 式）、`mods/local/denas_enhanced/`（迪纳斯 0.2.6，重写 update 式）。

---

## 1. 两种必现病，先分清

| 症状 | 真因 |
|---|---|
| 加载即报 `attempt to index field 'hero_xxx' (a nil value)`，插件被自动禁用 | 代码里去取 `scripts.hero_xxx` / `hero_scripts.hero_xxx`，**这两张表里没有英雄** |
| 不报错，但加强完全不生效（数值没变、技能没多） | `E:get_template("hero_xxx")` 在 `E.load` 时刻**恒为 nil** ⇒ `if hero then ... end` 整段静默跳过 |

第二类更危险：**看起来活了，其实一行没跑**。判断只需一句：`E.load` 之后 `E:get_template(名)` 是不是 nil。

---

## 2. 英雄逻辑到底挂在哪

`kr1/heroes/<名>/templates.lua` 里是 **local 函数**，末尾赋给模板：

```lua
tt.main_script.update = hero_elves_denas_update   -- 行为主循环（协程）
tt.hero.fn_level_up   = hero_elves_denas_level_up -- 升级结算
```

- `scripts.hero_x` **不存在**；`hero_scripts` 只是 `scripts` 的续写，里面也没有英雄。
- ⇒ 想改行为只能**改模板这两个字段**，不能 HOOK scripts 表。

---

## 3. 入口骨架（顺序不能换）

```lua
local HERO = "hero_elves_denas"
local HERO_TEMPLATES_MODULE = "heroes.hero_elves_denas.templates"

local function ensure_hero_template()
    local ok, err = pcall(function()
        local HEROES = require("heroes.registry")
        HEROES:init()
        HEROES:ensure_template(HERO)   -- ★ 按需注册，必须手动触发
    end)
    if not ok then
        -- ★ LuaJIT：require 抛错会在 package.loaded 留下坏占位，不清掉此后每次都报
        --   "loop or previous error loading module"，且不自愈
        package.loaded[HERO_TEMPLATES_MODULE] = nil
        log.error("[x] 英雄模板加载失败: %s", tostring(err))
        return false
    end
    if not E:get_template(HERO) then
        log.error("[x] 模板 %s 未注册（该英雄本局未出战）", HERO)
        return false
    end
    return true
end

function hook.E.load(load, self)
    load(self)
    reload_own_modules()              -- 先清再 require，见 §4
    if not ensure_hero_template() then return end
    override_dependent_templates()    -- 再改派生模板（shield_xxx 等）
    Templates.apply()                 -- 最后写数值
end

function hook:init(mod_data)
    self.mod_data = mod_data
    HOOK(E, "load", hook.E.load)
end

return hook
```

**顺序理由**：`apply()` 内部要 `E:get_template`，派生模板（如 `shield_elves_denas`）在主模板注册后才存在。任何一步提前 = 静默跳过。

---

## 3b. ensure 失败别放弃：挂 `ensure_template` 补应用 ⭐⭐⭐⭐⭐

场景：英雄**本局还没出战**（局内 F4「召唤英雄」、或要在殿堂/编队里才注册），`hook.E.load` 里 `E:get_template(HERO)` 为 nil。若此处直接 `return`，之后真正注册时**没人补** ⇒ 症状就是「插件开着、配置 true、无报错，但一点效果没有」。

`hero_veznan_enhanced` 1.0.9 正是如此：`E.load` 里直接 `apply_modifications()`，`modify_*` 全走 `if not h then return end`，一次都没生效过。

```lua
local applied = false

local function apply_all_patches()
    if applied then return true end                  -- ★ 幂等
    if not E:get_template(HERO) then return false end
    apply_modifications()                            -- 真正改模板
    hook_hero_update()                               -- 包 update 也放这里
    applied = true
    return true
end

function hook.E.load(load, self)
    load(self)
    reload_own_modules()
    applied = false                                  -- 每关重置，模板改动会被抹
    if not apply_all_patches() then
        log.info("[x] 模板未注册，推迟到 ensure_template")
    end
end

function hook.HEROES.ensure_template(ensure, self, name)
    ensure(self, name)
    if name ~= HERO then return end                  -- ★ 别的英雄别误触发
    apply_all_patches()
end

function hook:init(mod_data)
    HOOK(E, "load", hook.E.load)
    HOOK(HEROES, "ensure_template", hook.HEROES.ensure_template)   -- ★ 与 UNHOOK 成对
end
```

- `applied` 防重复：`ensure_template` 会被调多次（选英雄、F4 召唤、换英雄）⇒ 每重复一次 `main_script.update` 就多包一层。
- `hook.HEROES.xxx` 这种二级表 `hook_utils` 的 auto_table 会自动建，可直接写；`unload` 里 `UNHOOK(HEROES, "ensure_template", self.HEROES.ensure_template)`。
- 离线验证时机（真 `hook_utils` + stub 本体模块）：断言「模板 nil 时不动」「ensure 后补上」「重复 ensure 不再动」「别的英雄不误触发」「新一关重打一次」。

### 还治不住就上「创建前自愈」⭐⭐⭐⭐⭐

`ensure_template` 钩子仍可能漏（模板被 `register_t` 重建、备份恢复、或 `ensure` 走缓存分支根本不重注册）⇒ 症状是**改完还是没效果**。最硬的兜底是**在创建英雄实体前检查补丁是否还在**：

```lua
local function apply_all_patches()
    if applied then return true end
    local h = E:get_template(HERO)
    if not h then return false end
    ...
    h.__xxx_applied = true     -- ★ 标记挂在模板上：模板被重建后标记自然消失 = 天然自愈判据
    applied = true
    return true
end

local function ensure_patches_before_create()
    local h = E:get_template(HERO)
    if not h or h.__xxx_applied then return end
    applied = false            -- 标记丢了说明模板被重建 ⇒ 强制重打
    log.info("[x] template lost its patches (rebuilt), re-applying")
    apply_all_patches()
end

function hook.E.create_entity(create, self, template_name, ...)
    if template_name == HERO then ensure_patches_before_create() end
    return create(self, template_name, ...)
end
```

- 判据用**模板上的标记**、不是模块里的 `applied` 布尔：模板重建时标记跟着消失，能自动发现「补丁丢了但标志还是 true」的假成功。
- `HOOK(E, "create_entity", ...)` 必须挂在任何**裸替换** `E.create_entity` 的代码（如 DarkWizard 兼容钩子）**之后**，否则被覆盖。
- 打完补丁顺手打一条 verify 日志（如 `ranged bullet = xxx`），玩家侧日志才能直接看出补丁有没有落地。


---

## 3c. 借用别人的模板（跨英雄复用特效/增益）⭐⭐⭐⭐⭐

「我复用德德尔的 consecrate/armor 特效」「我借用杰拉德的护盾实体」这类写法，最容易变成**英雄凭空消失**：

- 本体英雄模板全是**按需注册**的（`registry.lua:184 HEROES:ensure_template`）；`mod_priest_consecrate` / `mod_priest_armor` 只在 `heroes.hero_priest.templates` 被 require 过之后才进 `E.entities`。
- 没注册时 `E:create_entity("mod_xxx")` 拿到 **nil 模板**，本体 `quickcopy(nil)` 直接 `pairs(nil)` 抛错（`all/entity_db.lua:10` / `:283`），报错原文：
  `all/entity_db.lua:10: bad argument #1 to 'pairs' (table expected, got nil)`
- 这个错从 `main_script.update` 协程冒出来 ⇒ 引擎 `queue_remove_entity` 把**英雄本体删掉**（`main_script.lua:73-81`）。玩家看到的是「一召唤卫队英雄就没了」，不是报错弹窗。

三层防御，缺一不可：

```lua
local DEPS = { "mod_priest_consecrate", "mod_priest_armor" }
local DEP_MODULE = "heroes.hero_priest.templates"      -- 失败清理用

local function deps_ready()
    for _, n in ipairs(DEPS) do if not E:get_template(n) then return false end end
    return true
end

local function ensure_deps()
    if deps_ready() then return true end
    local ok, HEROES = pcall(require, "heroes.registry")
    if not ok or type(HEROES) ~= "table" or type(HEROES.ensure_template) ~= "function" then
        return false
    end
    local ok2, err = pcall(HEROES.ensure_template, HEROES, "hero_priest")
    if not ok2 then
        package.loaded[DEP_MODULE] = nil       -- ★ LuaJIT 抛错不回滚占位，不清理则永久 "loop or previous error"
        log.error("[x] require %s failed: %s", DEP_MODULE, tostring(err))
        return false
    end
    return deps_ready()
end

-- 每帧 buff 里调用：补不上就整段跳过（宁可不给 buff，也不能崩协程）
-- 再加 pcall(apply_buffs, store)：pcall 内不能有 yield（y_* / y_animation_* 一律不许进）
```

- 探测「补上了没有」用 `E:get_template`，**别用模块里的布尔**：`E:Load` 每关清 entities，缓存布尔会变成假成功。
- 依赖的贴图组要跟着加载：priest 的 decal/fx 全在 `go_hero_priest`（`kr1/heroes/hero_priest/init.lua` 的 `resources.game.required_textures`），加到本插件资源清单 + director 注入里，否则 buff 生效但**光效看不见**。
  ⚠ 2.1.0.9 起字段是 `resources = {game = {...}, map = {...}}`（`all/director.lua:41-43`）；写扁平 `required_textures` 不会被读，**不报错**。改本体英雄的资源走 `HEROES:get("<名>").resources.game.required_textures` 直接 insert。
- 同一个模板名被「别的英雄插件」也注册时注意先后：先 `register_t` 的一方定基线，后注册的会覆盖（深拷贝）。

---

## 3d. 改 `info.i18n_key` 会打断英雄殿堂文案 ⭐⭐⭐⭐

殿堂的技能名/描述键**不是**用模板名，而是用 i18n_key **现拼**的
（`all-desktop/screen_map.lua:6507`）：

```lua
prefix = "HERO_ROOM_" .. string.upper(tt.info.i18n_key or name):gsub("^HERO_", "") .. "_"
-- 再拼 module.room_special_order 里的技能键 + "_NAME" / "_DESC"
```

所以给本体英雄换 i18n_key（如 `hero_gerald` → `HERO_GERALD_ENHANCED`）后，前缀变成
`HERO_ROOM_GERALD_ENHANCED_`，而本体只注册了 `HERO_ROOM_GERALD_*`
（`_assets/kr1-desktop/strings/zh-Hans.lua:3141-3160`）⇒ 殿堂里技能名和描述**直接显示裸键**
（画面出现 `HERO_ROOM_GERALD_ENHANCED_PALADIN_DESC`）。**不报错，只有视觉症状。**

修法：把本体那套键整体**别名**到新前缀（别复制文案）：

```lua
local BASE = "HERO_ROOM_GERALD_"
local MINE = "HERO_ROOM_" .. string.upper(I18N_KEY):gsub("^HERO_", "") .. "_"

-- 收集后再写，避免 pairs 边遍历边插入；要排除已别名过的键，否则二次调用拼出 _ENHANCED_ENHANCED_
for k, text in pairs(msgs) do
	if k:sub(1, #BASE) == BASE and k:sub(1, #MINE) ~= MINE then pending[#pending+1] = {MINE .. k:sub(#BASE+1), text} end
end
```

要点：

- **必须逐 locale 处理**（`i18n.msgs[locale]`），并在 `i18n.load_locale` 的包装里**再跑一次**，
  否则切语言后新表里没有别名。
- 文案里的 `%$ ... T('hero_gerald') ... %$` 是表达式，取的是**实时模板值** ⇒ 别名后自动跟着加强后的数值走；
  复制成字面量反而会与本体更新脱节。
- 已存在的键不要覆盖（`if msgs[alias] == nil`），留给本体/别的插件。
- 同理先看 `hero_room_special`/`gui_utils:332`/`health.lua:447`/`game_gui.lua:3008` 这些
  `i18n_key .. "_NAME"` 消费点：换 key 时它们全要跟着补（`_NAME`/`_DESCRIPTION`/`_SPECIAL`）。

---

## 4. 每关重进的缓存处理

`hook.E.load` 每关都会跑（v2.1.0.2 起备份也被清，见 `kr-dove-engine-hard-rules`）。做法：

```lua
local MODULES = { "x.scripts.a", "x.scripts.b", "x.scripts.templates" }  -- 被依赖的在前
local function reload_own_modules()
    for _, n in ipairs(MODULES) do package.loaded[n] = nil end
    for _, n in ipairs(MODULES) do require(n) end
end
```

⚠ 清缓存**只清本插件前缀**。曾用 `^denas_` 宽匹配，把 `denas_constants`/`denas_enhanced_config` 也换成了新表，于是入口持有的旧引用与脚本内新表**分叉**（改了不生效、也不报错）。用 `^denas_enhanced%.scripts%.` 这种精确前缀。

---

## 5. 改行为的两条路，选一条

### A. 包一层（想保留原逻辑，只加判定/触发）

```lua
local orig = tt.main_script.update
local function wrapped_update(this, store)
    local co = coroutine.create(orig)
    local ok, err = coroutine.resume(co, this, store)   -- ★ 先跑一帧，别让初始化挤到后面
    if not ok then error(err) end
    if coroutine.status(co) == "dead" then return end
    coroutine.yield()
    while true do
        pcall(my_extra, this, store)                    -- 自己的每帧逻辑
        local ok2, err2 = coroutine.resume(co, this, store)
        if not ok2 then error(err2) end
        if coroutine.status(co) == "dead" then return end
        coroutine.yield()
    end
end
tt.main_script.update = wrapped_update
tt._xx_patched = true                               -- 幂等标记，防重复包
```

- 引擎只 `create` 一次、每帧 `resume` 同一个协程 ⇒ 想在每帧都结算的东西**必须放在外层 while**，写在内层等于只跑一次。
- 首帧 `resume` 不能省：原 update 开头常有 `y_animation_play("levelup")` 这类**放技能前的动画等待**，直接进 while 会让它排到你的逻辑之后。
- `U.y_animation_play` / `U.y_wait` **内部协程 yield**，绝不能塞进 `pcall`（`attempt to yield across C-call boundary`）；要用不 yield 的 `U.animation_start`。

### B. 整段重写（能力改动大，如新增多个技能）

把本体 update 复制过来改，`tt.main_script.update = 自己的函数`。迪纳斯的做法。代价是本体升级后要跟版本（Dove 更新会改英雄 update）。

> 两条路都**不要**去 HOOK `scripts` 表，也不要指望 `hero_scripts.hero_x`。

---

## 6. apply() 必须幂等

`hook.E.load` **每关都跑**，`apply()` 里任何「在现值上再算一次」的写法都会累积。

```lua
-- ✗ 每关 -8，第 5 关就变成冷却 8
for i = 1, #cd do cd[i] = cd[i] - 8 end
-- ✓ 记原值（模板上的，或首次读到的值）再算
local base = tt._xx_base_cd or tt.ultimate.cooldown
tt._xx_base_cd = base
tt.ultimate.cooldown = base - 8
```

攻速同理：`ra.cooldown = ra.cooldown / factor` 每关都会再除一次 ⇒ 先存 `_base_cooldown`。

---

## 7. 加新技能：三处必须齐

| 位置 | 内容 |
|---|---|
| `config` | 开关/数值键（面板可读） |
| balance `DEFAULTS` + `apply()` | 默认值与模板写入 |
| `tt.hero.skills.<键>` | 技能等级/冷却数组，**漏了 = nil 索引静默失效** |

殿堂展示走注册表侧（见 §8），`HERO_ROOM_<X>_<KEY>_NAME/_DESC` 是 i18n 键。

### 7.1 ⭐ 技能数值有两份副本，别只改一份

同一个技能的数值在本体模板里常存在两处：

| 位置 | 谁在用 |
|---|---|
| `tt.hero.skills.<x>.damage_min` | 殿堂展示 / 升级流程的同步源 |
| `tt.timed_attacks.list[N].damage_min` | **实际结算**（`custom_attack` 真正读这份） |

`upgrade_skill` 的升级回调只同步 `cooldown` / `damage_radius` / `stun_duration`，
**不同步伤害与 `hp_threshold`** ⇒ 只写 `hero.skills.*` = 「面板改了、局内还是原值」。

实测（`hero_malik_kr6`，2026-12-05）：

- 地震：`skills.skill_b.damage_min = 105` / `list[2].damage_min = 102`
- 毁灭重锤：`skills.skill_c.hp_threshold = 1500` / `list[3].hp_threshold = 3000`

两份值本身就不一致（作者改过其中一份）。**改数值必须写 `timed_attacks`，两处都写**，
否则升级/重载后会回退。先搜 `timed_attacks.list[N]` 确认 N 与技能名的对应（N = 解锁顺序，不等于 a/b/c）。

静态看不出来，必须跑真引擎探针：`love_stub.load_entity_db()` → `HEROES:init()` →
`HEROES:ensure_template(name)` → 调插件 `apply()` → 断言 `list[N]` 随 config 变；
再补反向断言（只写 `skills` 表时 list 不变）证明探针有判别力。

---

## 8. 英雄插件注册（新英雄，不是改本体）

```lua
HEROES:register{
    name = "...",
    room = { thumb_image = "...", portrait_image = "..." },
    name_style = {...},
    required_* = ...,
    room_special_order = {"celebrity", "mighty", ...},  -- ★ 必须在这里
}
```

⚠⚠ `room_special_order` **放模板 `tt.hero.*` 零消费**（`screen_map.lua` 只读注册表侧）⇒ 放错的表现是殿堂技能栏恒显示 `HERO_ROOM_PROCESSING`（"加工中"）。

---

## 9. 回血别手搓

`all/utils.lua:3256` 有 `U.heal(target, amount)`（自动 clamp 到 `hp_max`、带飘字）。
升级回满血：`U.heal(this, this.health.hp_max - this.health.hp)` 或直接 `this.health.hp = this.health.hp_max`。
⚠ 旧技能文档里「Dove 无 `U.heal`」已过期，别再照抄。

---

## 10. 验证（离线就能验，别只靠进游戏）

探针最少四条断言：

1. **旧写法能复现原报错**（`pcall(function() return scripts.hero_x.update end)` 报同类 nil）；
2. `E.load` 之后 `E:get_template(名)` 仍是 nil（证明「必须 ensure_template」不是多此一举）；
3. `apply` 后模板数值等于「原值 × 倍率」（写死期望值，别用变量自证）；
4. **连续 `apply()` 两次结果不变**（幂等）。

harness 用法见 `kr-dove-offline-lua-harness`；探针里要手动补的全局：`V = require('lib.klua.vector')`、`U`/`SU`、`simulation = { queue_insert_entity = function() end }`。

### 把「顶层副作用式」老插件改成 apply 式（最小改动，实测路径）

老的 hero 插件普遍长这样 —— `templates` 模块顶层直接 `local h = E:get_template("hero_x")` + `if h then ... end`，
入口只 `require` 一下。这在 2.1.0.4 之后 **100% 零效果**（模板还没注册），改法三步：

1. `templates` 模块：顶层那段 `if h then ... end` 整段塞进 `local function apply()`，开头加
   `if not h then return false end` + `if h.__xx_applied then return true end`，结尾打标记 `h.__xx_applied = true`，
   模块 `return { apply = apply }`。**顶层的 `RT(...)` / i18n 安装留在外面**（不依赖英雄模板）。
2. 入口：`E.load` 里清缓存 → require → 试跑一次 `apply()`（多半 false，正常）；再
   `HOOK(HEROES, "ensure_template", ...)`，`ensure(self, name)` 之后 `name == HERO` 才 `apply()`。
3. 加 `HOOK(E, "create_entity", ...)`：`template_name == HERO` 且模板上没有标记 ⇒ 强制重打（模板被重建的自愈）。

判据一定是**模板上的标记**，不是模块里的布尔：`ensure_template` 每次 `require` 都重建模板表，标记跟着消失才是可靠的「需要重打」信号。

实测样本：`mods/local/gerald_enhanced` 1.0.4（本体 hero_gerald，原 1.0.3 顶层式 ⇒ 开着零效果）。

### ⭐⭐⭐ 三类更隐蔽的写法（两类静默早退 + 一类直接崩）

**(a) 拿 `scripts.hero_x` / `hero_scripts.hero_x` 当早退条件**

```lua
local ok, scripts = pcall(require, "hero_scripts")
if not ok or not scripts.hero_muyrn then return end   -- ← 恒真，整段永不执行
```

`kr1/hero_scripts.lua` 里只有 `hero_muyrn_ranged_attack_bullet`、`hero_isfet_bolt` 这类**分支脚本**，
**没有裸的 `scripts.hero_muyrn` / `scripts.hero_beastmaster`** —— 英雄本体 update 挂在
`kr1/heroes/<名>/templates.lua` 里的 `tt.main_script.update`。所以早退条件必须是「**模板是否拿到**」：

```lua
local tpl = E:get_template("hero_muyrn")
if not tpl or not tpl.main_script then return false end
tpl.main_script.update = muyrn_update
```

`scripts.hero_x` 若真存在（极少数）再顺手覆盖，只能当**可选增强**，不能当门槛。

**(b) 多英雄聚合型插件（一个 apply_xxx 管一个英雄，几十个并列）**

`ensure_template(name)` **一次只注册一个英雄**，所以不能只对 `name` 打补丁。做法：
每个英雄一段 `apply_xxx()`，模块导出 `apply()` 全量跑（都是「本体硬编码值 × config 系数」覆盖写，天然幂等）；
入口 `ensure_template` 之后无条件 `apply_all()`（全量几十个函数只花几毫秒），**不要**加 `E.create_entity` 兜底 ——
`level.lua` 里 `ensure_template` 之后紧跟 `UP:patch_templates`，create_entity 阶段再写绝对值会**把科技加成抹掉**。

入口还要容住一种顺序：`ensure_template` 可能早于 `E.load`（英雄殿堂预览），`apply_all()` 开头加
`if next(loaded) == nil then load_modules() end`。

实测样本：`mods/local/hero_stats_enhanced` 1.44.1（80 个英雄，原来只有旧 `kr1/heroes.lua` 注册的
`hero_isfet` 一个人碰巧生效）。

**(c) 顶层 `RT(name, ref)` 的 ref 来自按需模板 ⇒ 不是零效果，是直接崩**

`E:register_t(name, base)` 的实现是 `local t = base and quickcopy(self.entities[base]) or {}` ——
`base` 传了但目标不存在时，`quickcopy(nil)` 里 `pairs(nil)` **当场抛错**，不会回退空表。所以插件顶层写

```lua
local tt = RT("bullet_asra_shadow_clone", "bullet_asra")  -- bullet_asra 在 hero_asra/templates.lua 里
```

装上去进关就崩在 `pairs`，与「本体 `director.lua:737` 的 `pairs(nil)`」是同一类报错。
**判别**：把插件顶层所有 `RT(_, "<ref>")` 的 ref 逐个反查注册点，落在
`kr1/heroes/<名>/templates.lua` 的一律是「按需」，必须挪进 `apply()`。

**(d) 混合型模块：通用部分留顶层，按需部分进 apply**

同一份 templates 里往往两类混着（`king_denas` 就是）。判据只看 ref 的注册文件：

| ref 注册在 | 例子 | `E.load` 时可用？ |
|---|---|---|
| `all/templates.lua` | `modifier` / `aura` / `mod_damage` | ✅ 留顶层 |
| `kr1/game_templates.lua`、`kr1/barrack_towers.lua`、`kr1/archer_towers.lua` 等 | `soldier_paladin` / `soldier_s6_imperial_guard` | ✅ 留顶层 |
| `kr1/heroes/<名>/templates.lua` | `hero_denas` / `denas_buff_aura` / `mod_denas_tower` / `projectile_denas` | ❌ 必须进 apply |

拆的时候模块级 `local tt` 在 apply 里赋值没问题；**只新建一次**的模板（一个英雄一套，如
`denas_buff_aura_enhanced`）要加 `if not E:get_template("xxx_enhanced") then RT(...) end` 防重复注册；
纯改字段/换脚本的不用防（幂等覆盖）。

**一次扫全 mods 的同类病**（只算「改本体英雄」的插件；自己 `HEROES:register` 的不受影响）：

```python
# 本体按需英雄名从 registry.module_names 取，再看哪些插件 get_template("hero_x") 却既没 ensure 钩子也不自己注册
```
实测样本：`asra_enhanced` 1.0.2（顶层 RT 直接崩）、`king_denas` 0.1.2（`if` 守卫静默跳过）。
2026-10-30 全库扫过一遍，`mods/local` 下 81 个本体英雄已无遗漏。

### ⭐⭐⭐ hook_utils 责任链方向（与直觉相反，别猜）

`hooks` 按 priority **升序**排，handler 签名 `function(next, self, ...)` 且**惯例是先调 `next` 再干自己的事**
⇒ 链头（priority 小）的「后置逻辑」最后执行。结论：

> **priority 大的先落地，priority 小的后落地（后落地者覆盖先落地者）。**

要「本插件先写基础值、别的插件后覆盖重叠字段」⇒ 本插件给**大** priority（如 10），对方保持默认 0。
`gerald_enhanced` 源码注释里写的「priority 10 让本插件最后执行」是**反的**，别照抄那句注释。

### 探针 stub 的坑（照抄，别重踩）

- `RT(name, ref)` 在真环境里是 `E:register_t(name, ref)` **按 ref 复制**一份；stub 只 `return {}` 会让
  `tt.modifier.duration = ...` 直接 nil 崩。stub 要按 ref 拷贝，并预置 `mod_poison` 这类基类模板。
- 每个用例开头 `E.entities = {}` 会把基类模板一起清掉 ⇒ 设成 `{ mod_poison = { modifier = {}, dps = {} } }`。
- `hook_utils:new()` 返回的是 **auto_table**（读 `hook.E` / `hook.HEROES` 时自动建子表）；stub 必须
  `setmetatable({}, { __index = ... rawset })`，否则入口里 `function hook.E.create_entity` 直接 `index nil`。
  （用真的 `require("hook_utils")` 最省事，它自带 auto_table。）
- 反向断言要真的能红：先用**老版本源码**（备份文件 + `loadfile`）跑一遍，断言「模板注册后数值仍是本体值」，
  再跑新版。只验新版 = 没证明修的是这个病。
- Lua 没有命名参数：`io.open(p, encoding="utf-8")` 会报 `')' expected near '='`，写 `io.open(p, "rb")`。
  另外 `loadfile` 的相对路径按**进程 CWD**（= 游戏目录）解析，备份在工程根 `.workbuddy/` 下要写 `../.workbuddy/...`。
- `CC("sprite")` / `CC("bullet_attack")` 这类**组件**不能桩成空表：`tt.render.sprites[2].anchor.y = ...`
  会直接 `attempt to index field 'anchor'`。桩要返回一个字段齐全的组件壳（`anchor`/`name`/`animated`/
  `z`/`offset`/`scale`/`color`/`angles`/`alpha`/`draw_order`，加上 `bullet_attack` 的
  `cooldown`/`bullet`/`range`/`shoot_time`…）。实测 `.workbuddy/probes/probe_asra_kingdenas_apply.lua`。
- `hook_utils` 桩要复刻 `tbl.__hooks[key].hooks` 数组结构，不能只做一个扁平记录表：老插件 `unload` 里
  有**手写遍历 `E.__hooks.load.hooks` 删除 handler** 的写法，桩不对就验不出「unload 有没有摘干净」。
- 想真跑 `E:Load()` 是不可行的（拖进 `lib/klove/image_db` 后要 `love.graphics` 全套，补不完）。
  正确做法是**E 桩 + 与真实现同构的 `register_t`**：`local t = base and dc(self.entities[base]) or {}`，
  `dc` 里 `for k, v in pairs(t)` —— 这样 `RT(name, 不存在的ref)` 仍会真的 `pairs(nil)` 崩，才是有效复现。

### 几十个 apply 一起上场前先「空壳压测」（可选但强烈建议）

这些代码从没真跑过（模板恒 nil ⇒ 全跳过），一修复就全部第一次执行。给每个 `hero_*` 注册一个半完整壳：

```lua
{ hero = { level_stats = { hp_max={}, armor={}, melee_damage_min={}, melee_damage_max={},
                           ranged_damage_min={}, ranged_damage_max={} }, skills = {} },
  motion={}, health={}, melee={attacks={{},{},{}}}, ranged={attacks={{},{},{}}},
  timed_attacks={list={{}}}, dodge={}, main_script={} }
```

pcall 跑全量 apply，`E:get_template` 桩里记录「最后一次访问的 `hero_*`」≈ 出错英雄，崩一个 ban 一个迭代收敛。
空壳缺字段的报错先对照本体 templates.lua 确认（如 `hero_rag` 的 `level_stats.ranged_damage_min` 本体真有），
确认是壳的问题就补壳，别去改插件。样本见 `.workbuddy/probes/dry_run_hero_stats.lua`。


---

## 11. 收尾清单

- [ ] `hook.E.load` 里 `HEROES:init()` + `ensure_template` 都在，失败清 `package.loaded`
- [ ] 没有引用 `scripts.hero_x` / `hero_scripts.hero_x`
- [ ] `apply()` 幂等（连跑两次数值不变）
- [ ] 协程包法首帧先 resume
- [ ] `log.info/error` 用点号
- [ ] 版本号两处（若有 `constants.VERSION` 也要改）+ readme changelog，见 `kr-dove-plugin-delivery`
- [ ] dev 与 AppData 两侧同步
