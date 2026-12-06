---
name: kr-dove-engine-hard-rules
description: 《王国保卫战 Dove 版》引擎层的硬规则与版本破坏面速查——写任何插件都先过这一遍：LuaJIT require 抛错不回滚 package.loaded（一次失败=此后永久崩）、每关 hook.E.load 会重跑且模块表被换掉、E.Load 每关清 entities 与备份（v2.1.0.2 起备份也清）、main_script.update 只 create 一次必须改外层协程、main_script.type/context 已删、image_db 换成 load_atlas_new 第4参、precompile_hot 零定义、strings.hero_room_special 已删、动画键三层前缀（A.db 键 / ANIMATIONS.prefix / 模板后缀）、sprite name 默认 idle、log 用点号、本地函数必须定义在使用点之前、中文路径与 BOM 的读写。触发词：loop or previous error loading module、missing frame、走路消失、模型隐形、插件静默无效、E.load 时机、模板被抹、只跑一帧、动画不动、log:info 崩、attempt to call method、attempt to call local、require 多返回值。
agent_created: true
---

# Dove 引擎硬规则（kr-dove-engine-hard-rules）

> 这些坑的共同特征：**不报错、或报错位置与真因无关**。写插件前逐条过。

---

## 1. LuaJIT `require` 一崩就永久崩 ⭐⭐⭐⭐⭐

`require` 内部抛错时，`package.loaded[名]` **不会回滚**，会留下一个 C 层占位（Lua 侧读出来是垃圾 double）。此后每次 require 都报：

```
loop or previous error loading module 'xxx'
```

**不自愈**，只能重启游戏。

```lua
local ok, err = pcall(require, "foo")
if not ok then
    package.loaded["foo"] = nil   -- ★ 必须手动清
end
```

⚠ 手工 `package.loaded["foo"] = true` **复现不出**这个状态（必须在 C 层失败过）。所以探针里验证这条没用，记住就行。
⚠ 同理适用于 `HEROES:ensure_template`（内部就是 require 模板模块）。

### 1b. `require` 永远只返回**一个**值 ⭐⭐⭐⭐

Lua 5.1 的 `require` 无论首次加载还是缓存命中，都**只返回模块的第一个返回值**：

```lua
-- 模块侧（看着没问题）
return scripts, patch_hero_priest

-- 使用侧（第二个变量恒 nil）
local ep_scripts, patch_fn = require("xxx.scripts")   -- patch_fn == nil，必崩
```

症状：`attempt to call local 'xxx' (a nil value)`，而且**首次加载也一样 nil**，所以「清缓存再 require」救不了。

✅ 多返回值一律挂到模块表上，使用侧取字段：

```lua
scripts.patch_hero_priest = patch_hero_priest
return scripts
```

```lua
local ep = require("xxx.scripts")
if ep.patch_hero_priest then ep.patch_hero_priest() end
```

真 lua51 实测：loader 明明 `return a, b`，`local m, b = require(...)` 的 `b` 仍是 nil。


---

## 2. 每关都会重跑：`hook.E.load`

- `level.lua` 进关 → `E.Load()` → **实体表清空后从备份恢复**；v2.1.0.2 起 `clear_backup()`（`all/entity_db.lua:72`，被 `all/level.lua:103` 调）**连备份也清** ⇒ 运行期改的模板开局全被抹，除非重新写一遍。
- 因此 `hook.E.load` 是**唯一可靠的挂载点**，每关都会跑一次。
- ⚠ 副作用：在 `E.load` 钩子里**裸 `HOOK(...)` 会每关叠一层**（`king_denas`、`balloon_crash` 曾中招）。要么 HOOK 一次（放在 `hook:init`），要么加全局守卫标记。
- ⚠ 模块表也会被换掉（插件 reload 时 `package.loaded` 清了再 require）⇒ **跨帧状态必须挂实体字段，不能放模块表**。

### 2b. ⭐⭐⭐⭐⭐ `hook_utils.HOOK` 的 handler 链式约定（2026-11-02，天行者哨所 P3）

`HOOK(obj, name, handler)` 后，引擎调用 `obj:name(args)` 时 handler 收到的是
**`handler(next_fn, obj, args...)`**——第一个参数是链上的下一个函数（最内层是
`__hooks[name].original`），**不是 obj 的字段值**：

```lua
-- 错（sim = next_fn 函数值 ⇒ sim.store 崩；且不调 next = 掐掉原函数）
self.simulation_update = function(sim, dt) local store = sim.store ... end

-- 对（先调 next 放行原逻辑，再做插件的事）
self.simulation_update = function(next_fn, sim, dt)
    next_fn(sim, dt)
    local store = sim.store ...
end
```

- **漏调 `next_fn` = 原函数整条被掐**（`simulation.update` 不跑 ⇒ 全场实体不调度、
  `queue_insert/remove` 永不结算）。i18n/E.load 类钩子同理（`hook.E.load(load, self)`
  里的 `load(self)` 就是 next）。
- `UNHOOK` 后必须靠 `rebuild_chain`（hook_utils 自带）；手写 `table.remove` 只动表、
  已编译闭包仍调被删的 handler。
- **`simulation` 等引擎模块永远不要在插件入口顶层 `require`**：`simulation.lua`
  模块体首行 `simulation = {}` 会把运行环境已有的 `_G.simulation`（探针桩 /
  引擎旧表）整个顶掉 ⇒ 用时 `rawget(_G, "simulation")` 懒解析，探针桩存在时天然命中。
- 探针侧注意：桩表必须带被 HOOK 的方法本体（如 `update = function() end`），
  否则 `HOOK` 报 `PLUGIN_UI_HOOK_MISSING_FUNCTION` 且钩子装不上。

### 2c. ⭐⭐⭐⭐⭐ 插件入口必须**显式**写 `init` —— 漏了报的是 `attempt to call a table value`（2026-11-05，精炼厂）

`hook_utils:new()` 返回的表挂了 `auto_table_mt`（`plugin/all/hook_utils.lua:6-15`）：
**读任何不存在的键都不返回 nil，而是现建一个空 table 并 rawset 存下来**。

流水线 `plugin_main:after_init` 会 `xpcall(loaded_plugin.init, ...)`（`plugin/plugin_main.lua:110`），
所以入口漏写 `function hook:init` 时的报错**不是** "attempt to call nil"，而是：

```
插件初始化错误 [xxx]
attempt to call a table value
stack traceback: plugin/plugin_main.lua:83: in function <plugin/plugin_main.lua:81>
```

—— 栈里只有框架自己的行（`plugin_error_handler` 里的 `debug.traceback`），
**完全看不到插件文件名**，极易误判成模块加载错 / require 失败。插件随后被自动禁用。

```lua
-- 入口必须齐全（init 必需；reload/unload/on_config_change 可选，缺了热重载会退回"保存并重启"）
function hook:init(mod_data)
    self.mod_data = mod_data
    register_textures(); register_animations(); register_i18n(); register_tower_menu()
    HOOK(E, "load", self.E.load)              -- 定义 ≠ 注册！只写 function hook.E.load 不会生效
    HOOK(i18n, "load_locale", self.i18n.load_locale)
end

function hook:unload(mod_data) ... UNHOOK 全部 + 摘菜单 ... end
```

- ⚠ **另一类同源静默失败**：`function hook.E.load(...)` / `hook.i18n.load_locale(...)` 定义了
  但 `init` 里没 `HOOK` 注册 ⇒ 钩子根本不跑，菜单/模板全不生效，且零报错。
- ⚠ `hook.E.load(load, self)` 里的 **`self` 是 `entity_db`**，不是插件表。往它身上挂
  `self.update = ...` 会把 handler 存到引擎对象上，`unload` 里 `self.update`（此时 self 是插件表）
  拿到 nil ⇒ 摘不掉。用模块级 upvalue 持有 handler。
- 自查一行：`grep -c "function hook[:.]init" <entry>.lua` 必须 ≥ 1。

---

## 3. 协程与首帧

- `main_script.update` 是协程：引擎**只 `create` 一次**，每帧 `resume` 同一个。写在函数体里（内层）的代码只跑一次 ⇒ 「每帧结算」必须 `while true do ... coroutine.yield() end`。
- `U.y_animation_play` / `U.y_wait` / `U.y_animation_wait` **内部 yield**：放进 `pcall` 会 `attempt to yield across C-call boundary` 直接崩。要非 yield 版本用 `U.animation_start`。
- `main_script.type` / `main_script.context` 字段**已删**；`runs = 1` ⇒ 写了 `type=1` 的状态机**只跑一帧**（读 `.context` 直接 index-nil 崩）。
  修法：改成 `while true do ... coroutine.yield() end`。**别信"末尾补一句 yield 就行"** —— 见下条。
- ⭐⭐⭐ **函数末尾单发 `coroutine.yield()` 是无效修法**（2026-10-31 实测，LuaJIT）：
  yield 之后函数体里没有后续代码 ⇒ 恢复时直接走到 `end` ⇒ 协程 `dead` ⇒ 引擎不再 resume。
  必须包在循环里：`while true do ...检查/结算...; coroutine.yield() end`。
  - 「只跑一帧」的症状通常是**到期判断再没人执行** ⇒ `buff_ts/duration` 冻结 ⇒
    塔伤害 buff 永久 ×2、特效旗子/火焰永久挂着（号角 `kr6p_horn_mod_tower` 踩过）。
  - 判别：`E:create_entity(名).main_script` 里没有 `type` 字段，写了也无用。
- `pcall` **不能跨 yield**：要常驻协程就不能整段 pcall。协程内抛错时引擎会
  `log.error + queue_remove_entity`（`main_script.lua:79-80`），对"buff 类实体"语义反而是正确的兜底。
- 「只有一个移除路径」的实体（如 totem 特效）应补 `timed` 组件做引擎级兜底：
  `add_comps(tt, ..., "timed")` + `tt.timed.sprite_id / runs / duration`
  （`all/systems/timed.lua:15`：`s.runs >= timed.runs or ts - s.ts > timed.duration` ⇒ 移除）。

- ⭐⭐⭐⭐ **士兵/塔的 `xxx_update` 开头那一段也只跑第一帧**（2026-11-01 踩）：
  插件里常见的写法是

  ```lua
  function mod.scripts.soldier_update(this, store)
      ...每帧想做的事（同步射程/攻速/换皮/查 buff）...
      return scripts.soldier_barrack.update(this, store)   -- ← 它是 while true ... yield() end
  end
  ```
  `scripts.soldier_barrack.update`（`all/scripts.lua:705`）是 `while true do ... coroutine.yield() end`
  ⇒ `return` 进去之后协程**永远停在循环里**，开头那段再也不会执行。
  - 症状：改了 `ranged.attacks[i].max_range` / `unit.cooldown_factor` / 皮肤，**只有重生才生效**；
    更阴的是「攻击流程开头也会顺带改一次」的写法 ⇒ 看起来偶尔生效，实际是「必须先打一发」才更新，
    而索敌用旧射程 ⇒ 打不到更远的敌人就永远进不了攻击流程 ⇒ **死锁在旧值**。
  - 修法：挪到 `on_simulation_update(next_fn, self, dt)` 的 **`next_fn` 之前**（真·帧首、且早于索敌）；
    遍历 `store.towers` → `tower.barrack.soldiers` 逐个刷。函数里保留一份作「出生当帧」兜底。

### 3b. ⭐⭐⭐⭐⭐ 协程抛错 = 实体被**直接删除**（"建出来就消失"的真凶）

`all/systems/main_script.lua:73-81`：任何 `main_script.update` 协程 resume 出错，引擎只 `log.error("Error running <template> coro: ...")` 然后

```lua
simulation:queue_remove_entity(e)
```

⇒ **实体当场消失**，不是"不更新"。表现：

| 症状 | 真相 |
|---|---|
| 塔一建成，塔基+塔身一起没了 | `update` 首帧就抛错 ⇒ 塔被 remove；塔基贴图是塔自己的 sprite，所以一起没 |
| 敌人刷出来立刻不见 / 英雄召唤出来消失 | 同上 |
| 日志只有一行 `Error running xxx coro:` | 就是它，去搜那行后面的错误 |

推论：**凡是"实体凭空消失"，第一步就去日志搜 `coro:`**，别去查渲染/图集/动画键。而且这类错误常在**从别的代（KR5/KR6）搬来的脚本**里 —— 调了 Dove 没有的函数（如 `SU.towers_swaped`），首帧即死。

---

## 4. 局部函数定义顺序

Lua 里 **local 函数必须在调用点之前定义**，否则调用点读到的是全局 nil —— 而这类错误常被 `pcall` 吞掉 ⇒ 症状是「零日志、零效果」。
用「先删后插」移动函数后，`grep -c` 数一遍份数，确认没有重复定义。

---

## 5. 日志与方法调用

- `lib.klua.log` 的实例方法是**点号定义**：`log.info(fmt, ...)` / `log.error(...)`。写成 `log:info(...)` 会崩（`attempt to call method 'info' (a nil value)`）。
- 格式化：Dove 用 `%s`，**禁裸 `%$`**；「数字+%」要写 `%d%%`。

---

## 6. 版本破坏面

### v2.1.0.2（2026-10-26）

| 变更 | 后果 |
|---|---|
| `load_atlas` 删除，改 `load_atlas_new(path, ..., not_binary)` | **第 4 参传 `true` 才读 `.lua` 清单**，漏传=静默无图 |
| `db_atlas` 的值变成 **number id** | 取帧要 `I:frame(id)`；旧的直接当表用会崩 |
| 帧对象变 cdata | `trim`/`size` 索引 **0-based**（手造 `ss` 写 `{[0]=x,[1]=y}`）；cdata **不能挂字段** |
| `atlas_uses` 的键变 **group_id** | 按组名清理的老写法失效 |
| `E:precompile_hot` 零定义 | 裸调用即崩。`is_hot and E.register_t_hot or E.register_t` 靠短路不崩 |
| 每关 `clear_backup()` | 见 §2 |

### v2.1.0.4

- **`strings.hero_room_special` 已删** ⇒ 老插件 `require` 它即崩、被自动禁用。殿堂说明改走 i18n（`HERO_ROOM_<X>_<KEY>_NAME/_DESC`）+ 注册表 `room_special_order`。
- ⚠ 插件在管理器里显示「(已自动禁用)」时，第一步就 grep 是否还在 require 已删模块。

### v2.1.1.8 ~ v2.1.2.0（2026-12-06 在 dev 预览包上逐个实测）

| 变更 | 版本 | 后果 / 插件侧动作 |
|---|---|---|
| 资源声明统一成 `resources = {game=…, map=…}` | 2.1.0.9 起，12 月才写进 wiki | 扁平 `required_textures` / `screen_map_*` 不再被读（**不报错**）；读入口 `all/director.lua:40 resources_of`、`all/registry.lua:169 Registry:resources` |
| 英雄解锁改 `room.available` | 同上 | `available_level` 零消费（写了也不解锁）；`{mode="level", gen="kr1", level=N}` / `{mode="default"}` |
| 英雄三图不再有 `from_kr` 号段回落 | 2.1.2.0 | `room.thumb_image`/`portrait_image`/`icon_image` 必须显式给，否则空白（`screen_map.lua:6758-6794`） |
| 移除旧代际组织结构兼容代码（破坏性） | 2.1.1.8 `982fb0dc` | 旧存档迁移代码将在 **2.1.2.8 删除** |
| 删除 `screen_slot` | 2.1.1.9 `4b77e768` | `all-desktop/screen_slots.lua` 变成死文件（没人 require） |
| 移除 `IS_TOUCH_UI` | 2.1.2.0 `63a5ae5e` | 引用它的老代码为 nil |
| 数字键盘移出 screen_map | 2.1.1.9 `08b12d5e` | 局内 `sm.numeric_keyboard` 恒 nil；改由启动器 `dove_launcher.lua:247 ensure_numeric_keyboard()` 注入 |
| 价格统一走 `TU.get_upgrade_price/get_power_price` + `price_fn` | 2.1.1.x `4309222c` | 见 `kr-dove-tower-port`「价格链路」节 |
| 新增 `__config_ui` 配置面板 schema | 2.1.2.0 `bb4104f0` | 见 `kr-dove-plugin-config` §B2 |
| 新增 `release_version` 上传字段 | 2.1.1.9+ | dev 插件可自动转正式 |
| 新增 `kr4` 代际 | 2.1.1.8 `236db561` | `kr1/generations/kr4/` |
| 本体自带法术扩到 **11** 个 `kr1/spells/*` | 2.1.1.x | 移植 KR6 法术前先查有没有现成的 |

> 行号基准 = 2.1.2.0（工程内已是这一版）；旧 2.1.1.4 的关键行号对照见 `.dsh/长期约定.md` §13。

---

## 7. 动画 / 帧名三层前缀（搞混 ⇒ "走路消失"、模型隐形）

| 层 | 规则 |
|---|---|
| **A.db 键** | `sprite.prefix .. "_" .. sprite.name`（`all/render.lua:404`）；`ANIMATIONS` 的**键**必须与之完全相等 |
| **`ANIMATIONS[x].prefix`** | 是**帧名前缀**（图集键 `<prefix>_0001`）。改图集前缀必须同步改它，否则逐帧 `missing frame` |
| **模板 `angles.<组>` / `attacks[n].animation`** | 是**纯后缀**（`all/utils.lua:713-717` 直接返回表内值，不拼前缀） |
| 无 `prefix` 的 fx sprite | `sprites.name` 要写**完整 A.db 键** |

其它：

- sprite `name` **默认 `"idle"`**：只写 prefix 会去找 `xxx_idle`，没这帧 ⇒ **隐形**。两段都写。

- ⭐⭐ **给「已有实体」播临时姿势动画时，绝不改 `sprite.prefix`**：`U.animation_start` 只设 `name` 不设 `prefix`，改完 prefix 再播 `name="bomb_launch"` 拼出的是 `原前缀_bomb_launch`（你注册的是 `临时前缀_bomb_launch`）⇒ `animation ... not found`；更糟的是引擎状态机随时把 `name` 改回 `"idle"`，此刻 prefix 还是临时的 ⇒ `临时前缀_idle` 也不存在，二次报错。
  正确做法：姿势帧注册进**实体自己的键空间**（键名 `原前缀_<姿势名>`，`ANIMATIONS[x].prefix` 写真实图集前缀），播时只改 `name`，prefix 全程不动。
- `animated = false` 的模板（多数 `bomb` 系基类）`name` 是**完整图集帧名**；派生后想用 `prefix + 语义名`，必须**显式** `sprite.animated = true`，否则渲染器拿裸语义名（如 `"grenade"`）查库 ⇒ `Sprite xxx was not found in the atlas db`。

- 插件注册是 `if not A.db[name] then ... end`（非无条件替换）⇒ 本体同名键直接沿用，「同名覆盖」的担心不成立。
- 跨插件搬特效必须重烘小图集 + 独占帧名前缀（`db_atlas` 是单表，后加载者覆盖）。
- `ray_simple.update` **只跑 1 帧**，别指望它逐帧。
- 音效 key 只认 `files` 里的裸文件名，走 `S:register_sounds` 注册。

---

## 8. 血量 / tween / 时间

- `health.hp` **初值 nil**（不是 0）⇒ 跨实体读之前先判 `health.dead`；判实体是否还在用 `store.entities[id] == e`；召唤物一律加兜底寿命（防止 store 里残留）。

- ⭐ **手写 damage 表调 `SU.create_bullet_damage` 必须给 `damage_hooks = {}`**：它末尾执行 `d.hooks = bullet.damage_hooks`，不给就**覆盖成 nil**（`E.assign_damage` 本来给了 `{}`），随后 `U.predict_damage` 的 `for i = 1, #damage.hooks` 直接 `attempt to get length of field 'hooks' (a nil value)`（`all/utils.lua:2014`）。凡是射线/持续伤害这类自造 bullet 表的场景都踩。派生自引擎 `bullet` 基模板的弹丸自带 `{}`，不用补。

- `tween.remove` **默认 true** ⇒ 播完即移除。`loop = true` 时 `finished` 恒 true ⇒ **首帧就被移除**，循环动画必须 `remove = false`。
- `store.tick_ts` 单位是**秒**（`fts(10)` ≈ 0.333s）；脚本自建特效要显式 `sprite.ts = store.tick_ts`，否则 ts 为 nil 不播。

### 8b. ⭐⭐⭐⭐ 攻速 / 冷却：`unit.cooldown_factor` 是**派生值**，不是可以随便写的开关

引擎的冷却体系是「**divider 累加，factor 取倒数**」：

- 就绪判定（`all/script_utils.lua:1921`）：`ready = store.tick_ts - a.ts >= a.cooldown * this.unit.cooldown_factor`
  ⇒ `cooldown_factor` 越小越快，**攻速 +100% ⇒ 0.5**。
- 引擎加攻速 buff 走 `SU.insert_unit_cooldown_buff(ts, target, factor)`（`script_utils.lua:4758`）：
  `divider = divider + (1 - factor)`；然后 `cooldown_factor = 1 / divider`。
  塔加 buff 时还会遍历 `tower.barrack.soldiers` 把每个士兵的 `cooldown_factor` **重算一遍**。

⇒ 插件里想叠自己的攻速，**必须** `unit.cooldown_factor = (1 / unit.cooldown_factor_divider) / (1 + bonus)`：
直接写 `1/(1+bonus)` 会把塔的 buff 抹掉；而塔一改 buff 又会把我们写的值冲掉 ⇒ 看起来"时灵时不灵"。
要幂等就在真·帧首每帧重算一次（见 §3 那条「`xxx_update` 开头只跑一帧」）。

- ⭐ **只缩 `cooldown` 可能缩不动**：`attack.ts` 是在**开火那一刻**才写的（`scripts.lua:1971`），
  而一发本身耗时 = 瞄准/前摇 + shoot 动画。若攻击流程本身已占 3.1s，cooldown 缩到 3.1s 以下就完全无效
  ⇒ `+100%` 实测只吃到 `+44%`。要让攻速真生效，**前摇/瞄准时间也得乘同一个 factor**。
- `cooldown_factor` 也会进属性面板（`scripts.soldier_barrack.get_info` 里 `cooldown * this.unit.cooldown_factor`）
  ⇒ 改了它，面板显示的间隔会跟着变，这是正确的，别当成 bug 去"修正"回来。

### 8c. 三段近战 / 单精灵帧率 / 士兵回血（2026-11-02 实测，天行者哨所 P1）

- ⭐ **`U.attack_order(attacks)` 返回的是「按下标排序的数组」`{3,2,1}`，不是 `{i,chance,cooldown}` 三元组**
  （源码里 `table.insert(order, {i, chance, cooldown})` 那段在运行时不生效，实测 `order[1]` 是数字）。
  消费点 `SU.soldier_pick_melee_attack`：`for _, i in ipairs(this.melee.order) do local a = this.melee.attacks[i]`。
- ⭐ **多段近战要均分概率，靠 `chance` 配平而不是 `order_id`**：排序是 **chance 升序**，
  引擎逐个试、掷失败立刻 `a.ts = store.tick_ts` 再试下一招 ⇒ chance 设 `1.0 / 0.5 / 0.34`
  得到三段各 ≈1/3（P(k)=c_k·∏(1-c_j)）。`chance` 为 nil 会 `math.random() >= nil` 崩。
- 多段攻击的冷却：三段都 `shared_cooldown = true` + `melee.cooldown = X` 才是真共享；
  但**属性面板读的是 `attacks[i].cooldown`**（`soldier_barrack.get_info`）⇒ 两处写同一个值，否则面板显示 0。
- ⭐ **单精灵帧率覆盖：`sprite.fps = 45`**（`all/systems/render.lua:435` 是 `local fps = s.fps or A.fps`）
  ⇒ 想让某段动画（如换形态过场 77 帧）放快，不必改全局 `A.fps`。**但它对整个精灵生效**，
  播完必须清 `nil`，否则按 30fps 设计的 idle/walk/attack 会一起快 1.5 倍。
- ⭐ **士兵持续回血必须自己写 `regen.health`**：`health.on_insert_unconditional` 只在它为 nil 时用
  `GS.soldier_regen_factor`(0.2) 兜底填（`hp_max × 0.2`）⇒ 不写就会被顶掉。
  无脱战门槛的持续回血 = `regen.last_hit_standoff_time = 0` + `regen.cooldown = 1` + `regen.health = 每秒量`。
- 兵营兵**没有独立 vision**：索敌半径只有 `melee.range`（`SU.soldier_pick_melee_target` 唯一出处），
  写 `soldier.vision_range` 是死字段。

### 8d. 士兵技能三件套：`health.on_damage` / `timed_attacks` / 写 `pos` 的窗口（2026-11-02 实测，天行者哨所 P2）

- ⭐⭐⭐ **「受击时做点什么」用 per-entity 回调 `health.on_damage`，不要全局 hook。**
  `all/systems/health.lua:656` 的判据是
  `not (h.dead or band(h.immune_to, d.damage_type) ~= 0 or h.ignore_damage or h.on_damage and not h.on_damage(e, store, d))`
  ⇒ 模板里直接 `soldier.health.on_damage = fn` 即可，签名 `(e, store, d)`。
  ⚠ **返回非 nil 会把这刀伤害挡掉**（这就是护盾/无敌的实现方式）⇒ 纯「反伤/触发」类回调**每条分支都必须 `return nil`**。
  引擎不会在 insert 时重置这个字段（`all/components.lua:41` 只有默认 `nil`）。
- ⭐⭐ **在 `on_damage` 阶段往 `store.damage_queue` 追加是安全的**，而且天然防套娃：
  `health:on_update` 记下 `damage_queue_len` 后逐条处理，末尾
  （`all/systems/health.lua:738-741`）把 `len+1 .. #queue` 的条目**搬进新队列** ⇒ 下一帧才结算。
  ⇒ 反伤/连锁伤害不会当场递归。
- ⭐⭐ **同帧去抖是必需的**：一段多段 AOE 会在同一 `tick_ts` 里对同一目标调多次 `on_damage`。
  去抖写法 `if e._xxx_ts == store.tick_ts then return end`（**不是 CD**，别叫它冷却）。
- ⭐⭐⭐ **`timed_attacks` 的动画窗口决定了「能不能写 `pos`」——但窗口可以续。**
  `SU.y_soldier_do_timed_attack`（`all/script_utils.lua:2070-2114`）的流程 =
  播动画 → 等 `cast_time` → 建 spell 实体 → **`while not U.animation_finished_default(this)` 一直 yield**。
  判据只是 `sprites[1].runs > 0`（`all/utils.lua:591`），**不是「动画真的播完了」**。
  ⇒ 技能协程只要在每一段开始时调一次
  `U.animation_start_once_specific(sol, "<片段>", flip, store.tick_ts, 1)`
  （它强制 `loop = false` / `runs = 0` / 换 name），就能把引擎的等待窗口**一直续下去**；
  **最后一段不再重启**，让它自然播完 → `runs` 变 1 → 引擎放行、主循环接管。
  - 每段等待必须留余量（帧步进会溢出）：片段 0.30s ⇒ 等 ≤0.24s；片段 0.43s ⇒ 等 ≤0.33s。
  - 这样整段技能期间 `pos` 只有**一个**写入者，长连段（6 连闪 2.5s）也不会抽搐。
  - 反例：不续窗口就直接连写 2 秒 `pos` ⇒ 动画 0.3s 后主循环醒来
    （`soldier_move_to_slot_step` 每帧 `set_destination` + `walk_off__accel__unsnapped` 也写 `pos`）
    ⇒ 两个协程抢同一字段，表现是**士兵原地抽搐/来回弹**。
  - 引擎自己也是直接写 `pos.x/pos.y`（`all/utils.lua:1110`），写字段本身合法；
    滑行结束后 `U.set_destination` 会重置 `motion.arrived = false`，主循环能正常接回来。
- ⭐⭐ **中断面**：`y_soldier_do_timed_attack` 的等待循环在 `this.health.dead` 或
  `this.nav_rally.new`（玩家重新调集）时会 break ⇒ 主循环提前接管，而你的技能协程还在跑。
  每段等待里都要 `if not alive(sol) then ... end` 自查，最坏情况是那一帧 `pos` 两边各写一次（不崩）。
- ⭐⭐ **「塔技能」的完整管道**（想做成钢铁哨站那种可购买技能，缺一不可）：
  ① 塔模板 `powers[key] = CC("power")` + `price_base/price_inc/**max_level**/name`
  （`max_level` 为 nil 时 `game_gui` 的 `power.level < power.max_level` 直接抛比较错误）；
  ② 塔菜单塞 `tpl.upgrade_power`（`action_arg = key`、`place` 按兵营弧位 6=左 / 7=右 / 5=顶中）；
  ③ 士兵模板同键占位 `CC("power")`（缺键 = 塔同步等级时 `index nil` 崩）；
  ④ `timed_attacks/timed_actions` 条目写 `power_name = key` + `disabled = true` + `level = 0`；
  ⑤ 不需要自己写 `on_power_upgrade`：`TU.set_power_level` 在没有回调时自动置 `power.changed = true`，
  引擎 `tower_barrack.update` 抄给每名士兵并置 `s.powers[pn].changed`，士兵主循环再调 `SU.soldier_power_upgrade`
  （它会清 `disabled` 并把 `a.level` 刷成新等级）；
  ⑥ **新兵出生是断点**：`all/scripts.lua:1902-1906` 只写 `s.powers[pn].level`，
  **不置 changed、不调 upgrade** ⇒ 满级塔新召的兵会丢技能。在 `soldier.main_script.insert`
  里自己补一次 `SU.soldier_power_upgrade(this, pn)`（`_last_level` 为 nil ⇒ inc > 0 会生效）。
- ⭐ **技能载体实体用 `RT(id, "spell")`**（`all/templates.lua:217` = 只有 `spell` + `main_script` 两个组件，
  **没有 render/pos** ⇒ 零渲染开销）。`main_script.update` 是协程（`systems/main_script.lua:75` 里
  `coroutine.create` + `resume(co, e, store)`），可以 yield；`source_id / target_id / level`
  由引擎在建实体后写入 `this.spell.*`。
- ⭐ **粒子/一次性特效用 `RT(id, "fx")` + `timed.runs = 1`**：`systems/timed.lua` 在
  `s.runs >= e.timed.runs` 时自动 `queue_remove_entity`，不用自己管生命周期。
- 离线探针里 `U.find_enemies_in_range_filter_off` 会崩 `id_arrays is nil`（`all/seek.lua:126`）——
  它依赖稀疏网格 + path_db，离线要 `seek.set_id_arrays` + `set_entities` 才能用；
  只想验自己的逻辑就在探针里用朴素扫描替换掉这个函数（同一张 `U` 表，`U.xxx = ...` 生效）。

### 8e. 伤害类型的护甲曲线 / 「音效只播一次」（2026-11-02 实测）

**⭐ 11 种 `DAMAGE_*` 不是同一条减免公式**（`all/utils.lua:1965-1995`）。改类型 = 改观感，
不是换个颜色：

```
DAMAGE_PHYSICAL         protection = armor - reduce_armor        （线性）
DAMAGE_SHOT             protection = (armor - reduce_armor) * 0.7
DAMAGE_ELECTRICAL       protection = (armor - reduce_armor) * 0.5
DAMAGE_STAB             p = armor - reduce_armor;  protection = p * (2 - p)
DAMAGE_RUDE             p = armor - reduce_armor;  protection = p * (0.2p + 0.4)
DAMAGE_EXPLOSION        同上（与 RUDE 同一分支 bor(EXPLOSION, RUDE)）
DAMAGE_TRUE / DISINTEGRATE / NONE  protection = 0
DAMAGE_MIXED            (armor - ra + magic_armor - rma) * 0.5
```

⇒ 同一把「38-66」的武器，`RUDE` 在 armor=0.5 时只吃 25% 减免、armor=1.0 时吃 60%，
而 `PHYSICAL` 会吃 50% / 100%（全免）。**打在无甲杂兵身上两者完全一样**。
i18n 文案用 `U` 里的类型表（`HERO_ROOM_DMG_RUDE = "残暴伤害"`），兵营兵面板会自动显示。
副作用坑：`script_utils.lua:3463` 的「尸体爆炸」判定把 `RUDE` 和爆炸族并列，
若实体 `unit.can_explode = true`，残暴伤害击杀也会炸尸。

**⭐「某个音效只允许在 A 时播一次」的正确写法**：先确认触发源，再**清掉更低优先级的挂点**。
反面例子（本插件踩过）：兵营调集语音写在塔级 `tower.sound_events.change_rally_point`，
看着只在玩家调集时响；但引擎还有两条**逐兵**路径会读
`soldier.sound_events.change_rally_point`（`scripts.tower_barrack_mercenaries.update`、
`rally_utils.apply_group_rally`），士兵级一旦有值就可能一兵一喊。
⇒ 想要「一次」就 `soldier.sound_events.change_rally_point = nil`，只留塔级。
（全库 `barrack.rally_new = true` 只有 `rally_utils.fire_rally_fn` 一个来源 = 玩家点调集，
所以塔级那条路径的时机天然是对的。）

**⭐⭐ 技能语音同理：`timed_attacks.list[i].sound` 是「每个实体各响一次」，多人同波就叠。**
引擎在 `SU.y_soldier_do_timed_attack` 开头 `S:queue(attack.sound)`（`all/script_utils.lua:2077`），
而 `timed_attacks` 是**每名士兵各一份**、冷却各自独立 ⇒ 一塔两个兵先后施法 = 两声，
玩家会听成「技能重复触发」。想要「一次施放只响一次」，就把 `a.sound = nil`，
改在技能协程真正开打时自己 `S:queue(id)`，并把节流记在 `store` 上而不是实体上：

```lua
store._myvoice = store._myvoice or {}
local last = store._myvoice[key]
if last and (store.tick_ts - last) < GAP then return end   -- GAP ≈ 1.0s
store._myvoice[key] = store.tick_ts
S:queue(id)
```

（`S:queue(nil)` 本身安全，会直接 return，所以「清掉挂点」不会有副作用。）

**⭐ 给实体加自定义伤害时的口径**：抄引擎而不是自己拍
——`(math.random(a.damage_min, a.damage_max) + this.unit.damage_buff) * this.unit.damage_factor`
（`all/script_utils.lua:2229 / 2565`，`a.damage_min == a.damage_max` 时直接取值）。
漏 `damage_buff` 会让被动/反击类伤害不吃攻击力 buff，和本体普攻手感不一致。

---

## 9. 文件读写（做工具/热更时）

- 备份别先 `io.open(p,'w')` 再读 —— 会先把文件清空。
- LuaJIT **没有** `table.pack/unpack`（只有 `unpack` 全局）。
- 中文路径 `io.open` 打不开（LuaJIT 走 ANSI）；改写用 `io.open(p, 'w', encoding)` + `newline=""` 保持原换行；带 BOM 的文件用 `utf-8-sig` 读、写回时**补回 BOM**。
- 大 `.bin` 用 `io.open` 读会被截断、`io.popen('ls')` 在沙箱失效 ⇒ 文件清单/大文件解析交给 python。

---

## 10. 加载顺序

- mod 加载**早于** GUI 类定义 ⇒ `rawget(_G, "XXXView")` 之前必须 `require("game_gui")`。
- ⚠ **绝不** `require("all-desktop/screen_map")`（会把大地图模块提前拉起来，症状是加载卡死/循环）。
- 大地图入口：就绪判 `screen_map.window` 存在；`director:update` 只在 `handler == director` 时被调 ⇒ 想每帧跑要 `HOOK(sm, "update")`。

---

## 11. 纯逻辑实体 / 图集键归属

- **纯逻辑实体**（不可见、只跑脚本，如"计时器""状态载体"）**别继承 `decal_scripted`**（它是可见 decal 基类，会带来 tween/render 期待）。正确做法：裸 `E:register_t(名)` + `add_comps("pos", "main_script")`。
- 若实体 `animated = false`，`sprite.name` 要写**完整帧名**（不是默认的 "idle"）。
- `db_atlas` 是**单表**，后加载的同名键直接覆盖前一个 ⇒ 插件自建帧名必须**独占前缀**，否则会和本体/别的插件互相踩。

---

## 12. 排查顺序（症状 → 先看哪）

| 症状 | 先查 |
|---|---|
| 插件显示「(已自动禁用)」 | 日志里第一条 `Error in loading coroutine` —— 位置常不是真因；grep 是否 require 了已删模块（§6） |
| 改了没效果、无报错 | 模板是不是 nil（§2 挂载时机）、`package.loaded` 是否留了坏占位（§1）、`local` 函数顺序（§4） |
| `attempt to call local 'xxx' (a nil value)` | `local a, b = require(...)` 的第二个变量（§1b，`require` 只返回一个值） |
| 每帧逻辑只跑一次 | 协程内层/外层（§3） |
| 模型隐形 / 走路消失 | sprite `name` 默认 idle，`ANIMATIONS.prefix` 与图集前缀不同步（§7） |
| **实体凭空消失（塔建好就没了 / 敌人刷出即无）** | 日志搜 `coro:` —— 协程抛错会被 `queue_remove_entity`（§3b），不是渲染问题 |
| 进第二关就坏 | 每关 `E.Load` 抹掉运行期改动 / 钩子叠层（§2） |

---

## 13. ⭐⭐⭐⭐⭐ 本体只读 —— 补丁一律落 mod 层

**这条是硬约束，不是偏好。** 在 `KingdomRushDove/` 里加守卫、改函数，等于只修了本机：
本体补丁不随插件分发，**玩家拿到的还是原版 ⇒ 你不崩、他必崩**，而且你测不出来。

本体升级删掉某个兜底时（例：2.1.0.4 删了 `kr1/heroes/registry.lua` 的 `normalize()`），
正确反应是**让插件补齐它依赖的契约**，不是给本体加 `if not x then return end`。

判断口诀：**补丁能不能随 mod 包发给别人？** 不能，就不是补丁。

---

## 14. ⭐⭐⭐⭐⭐ 资源声明是 scene 化的硬契约（2.1.0.9 起；2026-12-06 按远端 wiki + 本地 2.1.1.4 复核）

`HEROES:register(module)` 只做 `add(module)`（`kr1/heroes/registry.lua:123-135`）——
**不补默认值、不做白名单拷贝**。模块表里没写的键，到 `HEROES.declarations` 里就是 nil。

### 结构：`resources[scene]`，不再是扁平字段

```lua
resources = {
    game = {                       -- 进关卡要用的资源
        required_textures = {},
        plugin_required_textures = {},   -- ⚠ 必须写，哪怕空表
        required_sounds = {},
        plugin_required_sounds = {},
        required_exoskeletons = {},
        plugin_required_exoskeletons = {},
    },
    map = {                        -- 大地图/殿堂要用的资源（原 screen_map_* 那套）
        ... 同上 6 键 ...
    },
}
```

- 读入口：`all/director.lua:41-43` `resources_of(module, scene) = module.resources and module.resources[scene] or {}`；大地图侧是 `HEROES:resources("map")`（`director.lua:525`）→ `all/registry.lua:169` 按 module 聚合。
- 本体 **94** 个 `kr1/heroes/*/init.lua`（实测计数，`HEROES.module_names` 同样 94 条）全部写齐「2 场景 × 6 键」——那是契约，不是冗余。
- ⚠ **`screen_map_required_textures` / `screen_map_plugin_required_sounds` 这类扁平字段已并入 `resources.map`**，旧写法在 2.1.0.9 的「统一 registry 基类」重构（`65ed6904`，标注破坏性）里被删除；本地 2.1.1.4 已无任何消费点。

### 漏写会崩在哪（**行号基准 = 2.1.2.0**；旧 2.1.1.4 值在括号里）

- **`resources_of` 只兜外层**：缺整个 `resources` ⇒ 拿到 `{}` ⇒ `{}.plugin_required_textures` = nil ⇒ 裸传进 `load_plugin_texture_groups` ⇒ 函数体 **`all/director.lua:842`**（旧 834）的 `for group, info in pairs(groups)` 抛
  `bad argument #1 to 'pairs' (table expected, got nil)`。
- 调用点（2.1.2.0）：`:747` / `:772`（进关加载 & 换英雄重载；旧 739/764）、`:290` / `:300`（退出关卡的 unload；旧 282/292）、`:749` / `:774`（`EXO:queue_load_plugin` 也裸传；旧 741/766）。
- **`hero_sounds` 那几行有 `or {}` 保护**（`:745`/`:746` 与 `:770`/`:771`）——别把"只有音效不出事"当成"字段有守卫"。
- 行号会随版本漂，**不要硬编码成判据**：用 `grep -n "for group, texture_group_info in pairs(groups)" all/director.lua` 现场取（2.1.2.0 = 842，2.1.1.4 = 834）。
- 时序：崩在**进关加载资源**阶段，不是注册阶段 ⇒ 症状是"带这个英雄进关卡死/整局进不去"，而非插件一加载就崩。

### 两个反直觉的点

1. **不能把自己的图集塞进 `plugin_required_textures`**。director 走的是
   `I:queue_load_atlas(scale, "plugins/"..info.path, group, not_binary)`，`scale` 由
   `get_texture_scale(item_name, ref_height)` 按 768 基准重算。插件若本来用
   `I:load_atlas_new(1, ...)` 显式 scale=1 自加载，塞进去会**被缩掉一截**。
   正确做法就是给 `{}`，让 director 空转。
2. **非 registry 路径不会崩，别白改**。`game` / `game_gui` / `screen_*` / `editor` / `atlas_manager`
   这些**不是 registry 模块**，仍用扁平 `plugin_required_textures`，且初始化时就赋了 `{}`
   （2.1.2.0：`all/game.lua:216`、`all-desktop/game_gui.lua:159`、`all-desktop/screen_map.lua:106`、
   `all/game_editor.lua:101`、`dove_modules/atlas_manager/atlas_manager.lua:28`）。
   会崩的只有 `HEROES:register` / `SPELLS` 这类 registry 模块的 `resources[scene]`——那是插件自建、可能缺键。

### 一次扫全的办法

```bash
# 找出所有注册英雄/法术模块的插件，逐个确认 resources.game 里 6 键齐
grep -rln "HEROES:register\|SPELLS:register" mods/local/ "$APPDATA/LOVE/kingdom_rush_dove/plugins/" --include=*.lua
grep -c "plugin_required_textures" <各文件>     # 每个模块至少要 2 次（game + map）
```

2026-10-30 实测：`ember_hero` / `hero_zezitra` / `johnny_deadeye` /
`boss_crocs_hero` / `boss_bull_king_hero` / `hero_denas_warlord` 六个**全缺**，已补齐。
2026-12-06 复核：改 `resources[scene]` 结构后，判据从"有没有 `plugin_required_textures`"升级为"**两个 scene 各 6 键**"。

### 验证探针写法

`.workbuddy/probes/probe_plugin_required_textures.lua` 的做法值得复用：
- **从 `all/director.lua` 源码截出 `load_plugin_texture_groups` 函数体**，`loadstring` 编译后真跑（不复刻逻辑）；
- 先 `grep -n "for group, texture_group_info in pairs(groups)" all/director.lua` 取**当前**行号再断言（2.1.2.0 = `:842`，2.1.1.4 = `:834`；更早文档写的 737 早失效）；
- 正向：传 `{}` 不崩；传真实组合按 `plugins/<path>` 拼；
- **反向：传 nil 必须崩** —— 证明本体确实无守卫，从而说明插件补字段是唯一保护；
- 结构侧另加一条：`HEROES:get("<名>").resources` 必须同时有 `game` 与 `map`，各 6 键（缺 `map` 不崩但大地图 UI 资源不加载）。
- ⚠ 两个坑：① 源码里是 `function director:xxx` ⇒ 调用要显式传 self，否则参数整体错位一格；
  ② `I:load_atlas_new` 也是冒号调用 ⇒ 桩的**第一个形参**要吃掉 self。

## 15. 跨版本破坏性更新：双兼容写法与「临时兼容」标记

本体做了破坏性重构、但**玩家还在旧版**时，插件要同时活在两版上。做法与纪律（2026-11-07 2.1.0.8→2.1.0.9 实践）：

### 两个真崩点长什么样

| 面 | 新写法 | 旧版行为 |
|---|---|---|
| 英雄资源 | `resources = {game=…, map=…}` 各六字段 | 旧 director 只读**顶层** `module.plugin_required_textures`，`pairs(nil)` 崩 |
| 图鉴表 | `pcall(require,"data.tower_data")` | `data.map_data` 仍在，`map_data.tower_data` 是同一张表 |

⇒ 只写新版 = 旧版崩；只写旧版 = 新版崩。**必须双写**：

```lua
-- 英雄：嵌套（长期契约）+ 顶层六件套（临时）
resources = { game = { ...六字段... }, map = { ...六字段... } },
required_textures = {},              -- 旧版读这里
plugin_required_textures = {},
required_sounds = {}, plugin_required_sounds = {},
required_exoskeletons = {}, plugin_required_exoskeletons = {},
```

```lua
-- 图鉴：新模块优先，旧模块回退
local ok_td, tower_data = pcall(require, "data.tower_data")
if not ok_td or not tower_data then
	local ok_md, md = pcall(require, "data.map_data")
	if ok_md and type(md) == "table" and md.tower_data then ok_td, tower_data = true, md.tower_data end
end
```

⚠ `pcall` 失败时第二返回值是**错误字符串不是 nil** ⇒ 调用方必须按 `ok_td` 守卫。
⚠ `resources` 若是表内最后一个字段（无尾逗号），往后插兼容字段会变语法错 —— 先补 `},`。

### 标记纪律（给将来的自己留删除线索）

- 每处兼容块**必须**带统一标记 `[临时兼容 <旧版本号>]`，并写清「删到什么程度」：
  - 英雄：`删掉本节六个顶层字段即可；上面的 resources 块是长期契约，必须保留`（不写这句，将来有人会把 `resources` 一起删，直接回到 `pairs(nil)`）
  - 图鉴：`整段 if 可删，只留上面那行 pcall`
- 检索：`grep -rn --include=*.lua '\[临时兼容' <插件目录>`
- **删除时机由用户定**，到点只提醒、不动手（用户 2026-11-07 明确「等我需要删再删」）。
- 改动只落 dev（`mods/local`），另存一份保相对路径的归档目录（如 `mods/适配新版本/` + README），
  可一键覆盖还原；**别放 plugins/ 或 AppData 备份目录**，会被插件扫描器当插件读。

### 验证面（静态即可，别只靠手测）

`lua_syntax_check.py` → 全量 require 解析 → HOOK 目标存在性 → `screen_map` 成员访问。
任何「0 条问题」的结论都必须拿一个已知坏的样本再跑一遍，跑不红就是规则写错了（空集合假绿是真陷阱）。

### 15b. 英雄殿堂文案：`strings.hero_room_special` 已删除（2.1.0.9）

**旧机制（≤2.1.0.8）**：`strings.hero_room_special` 模块，结构 `[英雄key][技能显示名] = 描述`。
插件靠 `hrs["hero_x"][_("HERO_ROOM_X_Y_NAME")] = 新描述` 覆盖。

**新机制（2.1.0.9）**：该模块**全库不存在**（`find` 0 命中）。改为：

```
all-desktop/screen_map.lua:6759  get_hero_room_special(name)
  → 按 module.room_special_order 拼 HERO_ROOM_<X>_<ORDER>_DESC
  → U.format_text_expr(文本, {})    -- 求值 %$ … %$ 表达式
```

⇒ **旧覆盖写法会整段静默跳过**：`pcall(require, "strings.hero_room_special")` 失败 ⇒ `hrs=nil`
⇒ `if hrs and hrs[hero] then ... end` 不执行，面板永远显示本体硬编码文案。不报错，极难发现。

正确写法：直接写语言表（`_()` 就是查这张表，改完立刻生效）：

```lua
local msgs = i18n.msgs["zh-Hans"]          -- 也可 pcall(require,"strings."..loc)
msgs["HERO_ROOM_EISKALT_ICEPEAK_DESC"] = "……目标最大生命值50%的真实伤害……"
```

两条硬约束：

1. **文本必须与 `format_text_expr` 兼容**：纯文本带 `%` 是安全的（已实测），但若写 `%$ expr %$`，
   表达式里的模板会被求值——模板没注册时会 log.error 并留空，不会崩。
2. **描述里没有 `%$` 就永远是静态值**。本体 468 条 `HERO_ROOM_*_DESC` 里有 13 条纯静态、
   9 条含数字（冰刺 30%、阿斯拉 25%、贝雷萨德 6 枚金币…）。这些只要插件给了可调项，
   就必须自己覆盖文案，否则「面板改了、殿堂不变」。
3. 覆盖要**按 `room_special_order` 的键**写（`_NAME` 是显示名，不是描述键；描述键是 `_DESC`）。

## ⭐⭐⭐ 自定义 `main_script.insert` 必须显式 `return true`

`simulation:insert_entity`（`all/simulation.lua:248-253`）：

```lua
for i = 1, self.systems_on_insert_count do
    if not self.systems_on_insert[i]:on_insert(e, d) then
        return          -- 整个插入中断
    end
end
```

而 `main_script:on_insert`（`all/systems/main_script.lua:19-30`）是：
`return entity.main_script.insert(entity, store)` —— **直接返回你函数的返回值**。

⇒ 自定义 insert 函数**忘了 return（= 返回 nil）就等价于「插入失败」**：

- 实体不写进 `store.entities`；
- 不进 `entities_with_main_script_on_update`，**update 协程根本不会被创建**；
- 但 insert 函数体里已经执行过的副作用（`SU.stun_inc`、计数、`queue_insert_entity`、
  治疗、属性加成）**不会回滚**。

最典型症状：**敌人被永久定身 / 特效挂上再也不消失 / 召唤物只 inc 不 dec**。
（真实案例：天行者外交官的 `stun_holder_insert` 漏 `return true`，每发眩晕弹都
`stun_inc` 而 `stun_dec` 永不执行 ⇒ 一堆怪被永久晕住；见 `skywalker_outpost` §13.13。）

写法规矩：

1. 有效路径最后一行 `return true`；主动放弃插入的分支（已经 `queue_remove_entity`）就
   裸 `return`（返回 nil 正好让引擎跳过插入，这是唯一合法的 nil）。
2. 包引擎函数就透传：`local ok = scripts.xxx.insert(this, store) ... return ok`。
3. **探针必须断言 `insert(...) == true`** —— 只断言「副作用发生了」会把这种半截状态测成绿的。
   注入验证：删掉 `return true`，该断言必须 FAIL。
