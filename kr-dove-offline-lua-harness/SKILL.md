---
name: kr-dove-offline-lua-harness
description: 用《王国保卫战 Dove 版》自带的 lua51.dll（LuaJIT 2.1）在**不开游戏**的情况下离线跑引擎代码、验证插件逻辑——加载真 entity_db、真模板、真 scripts，对自定义模板/科技/波次做断言。含 ctypes runner、love 打桩用法、中文路径与 require path 的坑、「插件模板必须挂在 hook.E.load 之内才进 entities_backup」这类会让测试假阴性的时序陷阱，以及**动画键 / 帧名的离线校验**（引擎算键 = `prefix.."_"..name`，查不到只 log.error 后渲染成隐形、不崩 ⇒ 只能靠这套工具提前抓；含 size_names/size_prefixes/运行时补前缀等四类间接与"复数 animations 优先"两条语义）。触发词：离线验证插件、不开游戏测 Lua、lua51.dll、LuaJIT 跑游戏代码、entity_db 离线加载、love_stub、验证科技是否生效、动画键未注册、animation not found、素材隐形、帧名查不到、check_kr6_anim_keys。
agent_created: true
---

# Dove 插件离线验证（lua51.dll + ctypes）

已验证案例：`johnny_deadeye` 的「英雄弹丸吃箭塔弹丸类天赋」——43 项断言全绿，
其中「幂等」「不覆盖第三方 main_script.insert 包裹」「跨关标记清空」这类结论**只有跑真引擎才能证**。

## A. 为什么需要它 / 边界

- 本机没有 `luajit.exe`，但**游戏根目录有 `lua51.dll`**（实测 `LuaJIT 2.1.1700008891`）。
  用 Python `ctypes` 驱动它，就得到一个能跑真 Lua 的解释器。
- `KingdomRushDove/scripts/ci/love_stub.lua` 已经把 `love.*` / `image_db` / `animation_db` / `sound_db`
  等打成空实现，于是 `require('entity_db')` + `E.Load()` 能在纯 LuaJIT 下跑通
  （`scripts/ci/check_text_expr.lua` 是官方示例）。
- ⚠⚠ **`love_stub.STUB_MODULES` 里的 `animation_db` / `lib.klove.image_db` / `sound_db` 是「假表」**：
  它们被顶成「`__index` 一律返回 no-op 函数」的代理表 —— 连 `type(db.fn) == 'table'` 之类判断都会**假阳性**。
  **想读真 db 必须先清缓存**：
  ```lua
  package.loaded['animation_db'] = nil;  package.preload['animation_db'] = nil
  local A = require('animation_db')      -- 现在才是真 animation_db
  ```
  ⚠ 但 `image_db` / `sound_db` 清缓存后**也会崩**（它们依赖 love.graphics / love.audio 的真实资源）。
  ⇒ 这两个要**自造真表**：插件的 `prevent_missing_resource_errors()` 会对 `I.atlas_uses` 调
  `setmetatable`，拿到 no-op 函数就崩 → 至少给 `I.atlas_uses = {}`、`I.db_atlas = {}`。
- 适合：验证模板注册/科技作用面/脚本分支/配置映射/**幂等性**。
  不适合：渲染、音频、真实战斗节奏（那些只能进游戏看）。

## B. Runner

`run_lua.py`（本技能包内，项目里也放了一份在 `<项目>/.workbuddy/run_lua.py`）：

```bash
python <skill>/run_lua.py <游戏目录> <.lua 脚本> [args...]
```
（`<skill>` = 本技能包目录；`<游戏目录>` = `<Dove工程>\KingdomRushDove` = `C:\Users\29140\Desktop\qwe\王国保卫战Dove版\KingdomRushDove`。用 managed venv 时把 `python` 换成 `%LOCALAPPDATA%\..\.workbuddy\binaries\python\envs\default\Scripts\python.exe`，非必须 —— 纯标准库。）

关键设计（都是踩出来的）：

| 问题 | 处理 |
|---|---|
| 本机没有 luajit 可执行文件 | `ctypes.CDLL("lua51.dll")` + `luaL_newstate/luaL_openlibs/luaL_loadbuffer/lua_pcall` |
| 脚本路径含中文（工程目录名「王国保卫战Dove版」）→ Lua 的 `fopen` 走 ANSI 打不开 | **脚本内容由 Python 读进来交给 `luaL_loadbuffer`**，chunkname 只用相对路径；同时 `os.chdir` 到游戏目录，让 `require` 的相对路径由 Windows 内核按 CWD 解析 |
| `version.lua` 读全局 `arg[0]` | pcall 前先 `arg = { [0] = ... }` |
| `lua_pushcfunction` 不是导出符号 | 别声明它（它是宏） |

## C. 被测脚本的固定开头

```lua
package.path = './?.lua;./kr1/?.lua;./all/?.lua;./lib/?.lua;./kr1-desktop/?.lua;'
	.. './all-desktop/?.lua;./_assets/?.lua;./_assets/kr1-desktop/?.lua;'
	.. '../mods/local/?.lua;../mods/local/<entry>/?.lua;'  -- 插件自己的模块（cwd=游戏目录，dev 在工程根 mods/local）
	.. './plugin/all/?.lua;'                             -- hook_utils 在这（游戏里由插件加载器加进 path）
	.. package.path

require('scripts.ci.love_stub')      -- 打桩副作用
local E = require('entity_db')
local hook_utils = require('hook_utils')

-- ⚠ 本体模块在「模块级」就会调 _()，i18n 必须先装语言包，否则报
--   all/i18n.lua:41: attempt to index local 'l' (a nil value)
require('i18n').load_locale('zh-Hans')
```

## D. 三个会让测试**假阴性**的时序陷阱（一定要照做）

1. **不要用 `love_stub.load_entity_db()`**：它内部就 `E.Load()` 跑掉了，
   此时 `entities_backup` 已生成 → 插件模板永远进不去备份 → 之后任何 `E:Load()` 都会把模板清掉。

   ⚠ **具体机制（2026-11-02 实测，非常显反直觉）**：`entity_db:Load()` 只有在
   `if not self.entities_backup` 时才会调 `self:load()`（`all/entity_db.lua:30`），否则走
   「`table.clear(entities)` + 从备份深拷贝」分支 —— **`self.load()` 根本不执行，插件的 `E.load` 钩子一次都不会触发**。
   症状是最坑的那种：`pcall(E.Load, E)` **返回成功、零报错**，但 `E:get_template('tower_xxx')` 恒 nil，
   探针只会看到「模板未注册」这行假红，很容易去查模板文件本身。

   正确姿势是**先装钩子再自己调**：

   ```lua
   hook_utils.HOOK(E, 'load', function(next, self)
       next(self)
       require('<entry>.scripts.hero_scripts')
       require('<entry>.scripts.hero_templates')   -- 复刻插件的 hook.E.load 时序
   end)
   pcall(E.Load, E)
   ```
   这样 `entities_backup` 才含插件模板，才能测「跨关重建」这类行为。

2. **`entity_db.load` 整个进程只跑一次**（`entity_db:Load()` 首次才走 `self:load()`）。
   想测"每次 `E:Load()` 都重新执行 X"的东西，先确认它挂的是 `E.load` 还是别的点。

3. **第二关的状态要真的走一遍 `E:Load()`**：它是 `table.clear(entities)` + 从 `entities_backup` 深拷贝，
   挂在模板上的自定义标记会自然消失 —— 幂等设计经常就靠这一点，值得专门断言。

## E. 用技术手段替代「跑不动的真函数」

`scripts.shotgun.insert` 之类需要 `pos/from/to` 等运行时字段，离线直接调用会崩。
**用哨兵函数替换它**，既可以跑通包裹链，又能数出"被包了几层"：

```lua
local calls = 0
local function sentinel(this, store) calls = calls + 1 return true end
E:get_template('my_bullet').main_script.insert = sentinel

-- patch 之后，用假 store + 飞行目标调一次，读倍率就知道叠了几层
local fake_store = { entities = { [1] = { id = 1, vis = { flags = F_FLYING } } } }
local this = { bullet = { target_id = 1, damage_factor = 1 } }
E:get_template('my_bullet').main_script.insert(this, fake_store)
print(this.bullet.damage_factor)   -- 1.25 = 只 1 层；1.5625 = 叠了 2 层
```

同理，测"科技/天赋是否施加"时直接伪造 `UP.list` / `UP.max_level` / `UP.levels`：

```lua
UP.list = { [1] = merged_talents }   -- 可把 4 张科技表的 archers 项并成一张
UP.list_id = 1
UP.max_level = 6
UP.levels = setmetatable({}, { __index = function() return 6 end })
UP:patch_templates(6)
```

## E-bis. 跑实体 `update`（永续协程）—— 两个必做桩

想在离线环境里驱动英雄/塔的 `update` 走完一整轮逻辑（例：真的触发一次技能施放，
看它有没有给经验），只搭 `E.Load` 是不够的，还要处理两件事：

1. **每步把 `render.sprites[*].runs` 推高**（最关键）。
   离线桩不跑动画系统，`runs` 恒为 0，而 `U.y_animation_play`
   （`all/utils.lua:788`）是 `while a.runs <= times do coroutine.yield() end`
   —— 会**永久挂住**。症状很有迷惑性：协程一直 `suspended`、帧号在涨、
   但协程里任何 `print` 都不输出，看起来像"逻辑没走到"。
   ```lua
   local function bump_anims(ent)
       for _, s in pairs(ent.render.sprites) do
           if type(s) == 'table' then s.runs = (s.runs or 0) + 100 end
       end
   end
   -- 主循环里：store.tick_ts = store.tick_ts + 1; bump_anims(hero); coroutine.resume(co)
   ```

2. **`this.nav_rally` 不能是 nil**：主循环每帧读 `this.nav_rally.new`
   （例 `johnny_deadeye/scripts/hero_scripts.lua:303`）→ nil 直接崩。
   给哨兵：`hero.nav_rally = { new = false, pos = v(400, 300) }`。

**还要给齐的运行时字段**：`id` / `pos` / `health.dead=false` / `health_bar` 表 /
`render.sprites` **至少 2 项**（有的脚本读 `sprites[2]`）/ `unit.cooldown_factor` /
`unit.is_stunned` / `timed_attacks.list[*].ts` 设成很大的负值（让 CD 立刻就绪）。

**桩替换「选敌」这一层**：`U.find_enemies_in_range` / `U.find_foremost_enemy`
走 `all/seek.lua` 的空间索引（靠 `seek.set_id_arrays` 注入，离线必 nil 崩）。
用假函数返回自己造的敌人即可 —— 范围查询本身通常不是验证目标。

**崩了也可能是对的**：施法成功后协程会继续往下跑，那里常会碰
`all/simulation.lua:228` 之类的动画帧数（桩没有）→ 抛错。断言要在
`coroutine.resume` 返回 false 时**先查目标字段（如 `xp_queued`）再退** ——
崩在 resume 内部时，协程里已执行的赋值仍然生效。

## E-bis-1. ⚠⚠ 手动驱动 `template.main_script.update` 必须先补 `main_script.context`

引擎在 `E.Load` 时会把一批高频脚本**预编译**（`precompile/interface.lua:226 compile`），
换成一个从字符串 `load` 出来、读 `this.main_script.context` 当状态机的版本。
症状（2026-10-25 Redcap 流血探针实测）：

```
[string "return function(this, store)..."]:13: attempt to index local 'context' (a nil value)
```

三个连带结论：

1. **不能按引用比对**：`tt.main_script.update == scripts.mod_dps.update` 恒为 false
   （本体 `mod_lava` / `mod_poison` 也一样）。要断言"用的是本体那套"，只能靠**行为**
   （真跑一帧看 `store.damage_queue` 里落了什么）。
2. **跑之前补 context**（真机由 `all/systems/main_script.lua:23` 的 `on_insert` 建）：
   ```lua
   local m = E:create_entity('mod_xxx')
   m.main_script.context = E:clone_c('context')   -- context.state 默认 0
   coroutine.resume(coroutine.create(function() m.main_script.update(m, store) end))
   ```
   缺了它，`mod_dps` 这类状态机首帧算不出 `dmin/dmax`，`math.random(nil, nil)` 再崩一次。
3. **插入路径不要绕过引擎**：若模板的 `insert` 是自定义 Lua 包装（内部直接调
   `scripts.mod_dps.insert` 这种未预编译版），真机上仍安全 —— `context` 是
   `main_script` 系统在 `on_insert` 里统一建的，不看 insert 是谁。离线探针才要自己补。

## E-bis-2. ⭐ 「路标崩溃法」：证明"函数开头几行不再崩"，不必造完整 store

场景：真机报的崩点在某函数**开头几行**（例 `hero_zezitra` 的 `soldier_possessed_pet.update`
第 894 行 `store.count_groups[tac.count_group_type]`，其中 `tac = timed_attacks.list[2]` 为 nil），
而那个函数**整条跑不动**（要真 store / 动画 / 寻路）。造完整桩成本极高，但"改完还崩不崩"必须验。

做法：**把真函数丢进 `pcall`，并在崩溃行之后故意留一个"路标"字段缺失**：

```lua
local pet = E:create_entity("soldier_possessed_pet")   -- 用真实体（真组件）
pet.timed_attacks.list = {}            -- ⬅ 真机崩溃条件（0 条）
pet.render = nil                       -- ⬅ 路标：只有越过 ta/tac 两行，才会因 render 缺失报错
local fake_store = { tick_ts = 0, count_groups = {}, entities = {}, level_difficulty = 1 }
local ok, err = pcall(scripts.soldier_possessed_pet.update, pet, fake_store)

ck("list 为空时不再崩在 tac", ok or tostring(err):find("'tac'") == nil, tostring(err))
ck("（路标）确实越过了 ta/tac 行", (not ok) and tostring(err):find("render") ~= nil, tostring(err))
```

要点：
- **必须调用真函数**（`scripts.<x>.update`），别把逻辑抄进探针 —— 抄一遍就是同义反复的自证。
- 路标要选**紧跟崩溃点之后**才会被读到的字段，且错误文本里能出现它的名字。
- 断言写两条：① 错误里**不含**原崩溃关键字；② 错误里**含**路标字段（证明真的越过去了）。
- 与上文"崩了也可能是对的"同一思路（用"后方的崩"给"前方的通过"当证据），区别在于路标是**主动设计**的。

## E-ter. 源码结构断言要用 plain 查找

`string.find` 的第二个参数是 **Lua 模式**，`(` 会开启捕获，未转义的 `)`
匹配不上 → `s:find('f(x)')` **静默返回 nil**（看起来像"源码里没有这句话"）。

```lua
local idx = s:find('SU.hero_gain_xp_from_skill(this, skill)', 1, true)  -- ✅ plain
```

## E-quater. `io.open` 相对路径随 cwd 变

`run_lua.py` 会 chdir 到 `KingdomRushDove/`（为了绕开中文路径 ANSI 问题），所以路径分两类：

- **游戏本体文件**：`kr1/...`、`all/...`、`_assets/...`（相对游戏目录）。
- **插件 dev 文件**：`../mods/local/...`（工程根 `mods/local/`）。⚠ 游戏目录里**没有** `mods/`，旧写法 `./mods/local/...` 已失效；`.dsh/plugins_en` 同理是 `../.dsh/plugins_en/...`。

不确定时先探一下：

```lua
local f = io.open('probe_cwd.txt', 'wb'); f:write('x'); f:close()  -- 看文件落在哪
```

### E-quater-bis. ⚠⚠ 中文目录下的被测文件**读不进来** —— 先 cp 成 ASCII 副本

`mods/local/我的插件/<entry>/<file>.lua` 这类**路径里带中文**的文件，
`io.open` / `require` 一律失败：Lua 把 UTF-8 字节原样交给 CRT 的 `fopen`，Windows 按 ACP(GBK) 解释 ⇒ ENOENT。
（能被 `require` 的是整条相对路径都 ASCII 的文件。⚠「相对路径不受代码页影响」这条**只在路径本身是 ASCII 时成立**。）

`require` 还会掩盖症状：找不到就是 `module not found`，看起来像"我 path 写错了"。

**做法**：Python 侧先复制成 ASCII 副本，再让 Lua 读 —— 顺便让探针能读**待测文件本身**做结构断言：

```bash
mkdir -p KingdomRushDove/_verify_tmp
cp "mods/local/我的插件/<entry>/<file>.lua" KingdomRushDove/_verify_tmp/plain.lua
```

```lua
local function load_table(p)          -- 读 Lua 表文件（不 require，避开 package.path 与中文）
	local f = io.open(p, 'rb'); if not f then return nil, 'open failed: ' .. p end
	local s = f:read('*a'); f:close()
	local chunk, e = loadstring(s, '@' .. p)
	if not chunk then return nil, e end
	return chunk()
end
local cfg = load_table('_verify_tmp/plain.lua')
```

**跑完记得 `rm -rf KingdomRushDove/_verify_tmp`** —— 留在游戏目录里会被当成资源扫。

## E-quinquies. ⚠ 别 `require("scripts")` —— 会拖进整条引擎依赖链

想断言「引擎里有没有 `scripts.hero_basic.get_info` 这个函数」时，**不要** `require("scripts")`。
它会连带拉进 `all/kr5_taunt_balloon.lua` → `data.kr5_text_balloons`（离线缺这份资源）→ 直接崩：

```
all/kr5_taunt_balloon.lua:4: module 'data.kr5_text_balloons' not found
```

**改用源码结构断言**（读 `all/scripts.lua` 文本 + `plain` 查找）：

```lua
local engine = io.open('all/scripts.lua'):read('*a')
check(engine:find('get_info = scripts.soldier_barrack.get_info', 1, true),
      'hero_basic.get_info 指向 barrack 版')
check(not engine:find('get_info_melee', 1, true),
      'Dove 没有 get_info_melee（KR1 独有）')
```

**⚠ 陷阱**：`mods/local/资源/output/all/scripts.lua` 是**整份引擎源码备份，不被加载** ——
在里面 `grep get_info_melee` 会**命中**（`:1580`），很容易误判"Dove 有这个函数"。

**⚠ 反向陷阱（同样致命，实测踩过）**：备份与真源码**同名不同实现**时，先读备份会让你**建立起错误的模型**。
例：`all/script_utils.lua:783`（真）的 `hero_level_up` 净 XP = `xp_queued × store.hero_xp_multiplier`（**只一个乘数，取自 store 字段**），
而 `资源/output/all/script_utils.lua` 那份是 `xp_queued × expected_level_multiplier × difficulty_multiplier`（读 `GS.hero_level_expected*`）。
照备份写探针 ⇒ store 少了 `hero_xp_multiplier` ⇒ `:1039 attempt to perform arithmetic on field 'hero_xp_multiplier'`。
⇒ **凡是要断言/复现引擎行为，一律以 `all/`、`kr1/`、`all-desktop/` 下的真文件为准**；备份只作"历史差异"参考，
且**读之前先确认同名真文件存在**，两边不一致时信真的。

## E-sexies. ⚠ `love_stub` 的桩是「返回空函数的表」—— 会破坏「不存在则创建」

`love_stub.lua:44-55` 把 `STUB_MODULES` 里每个模块 `package.preload` 成同一个对象：

```lua
local stub_fn = setmetatable({}, { __index = function() return function() end end })
```

关键危害：**`__index` 返回的是 truthy 的空函数**，所以任何"字段不存在就创建"的写法全部失效：

| 代码 | 期望 | 实际 |
|---|---|---|
| `I.atlas_uses` 当表索引 | 表 | 拿到**函数** → `attempt to index field 'atlas_uses' (a function value)` |
| `local mt = getmetatable(I.atlas_uses) or {}` | `{}` | `getmetatable(fn)` 返回 function → 下一行 `setmetatable(fn, fn)` 崩 |
| `if not obj.__hooks then obj.__hooks = {} end`（`hook_utils.lua:82`） | 建表 | `obj.__hooks` 是 truthy 函数 ⇒ **不建表**，`obj.__hooks[fn_name]` 立刻崩 |

⇒ **修法：探针里用 `package.preload` 覆盖成「安全桩」**（同 key **后写者胜**，在 `require('scripts.ci.love_stub')` 之后、`require` 插件之前写）：

```lua
local TABLE_KEYS = { atlas_uses = true, persistent_textures = true,
                     groups = true, __hooks = true }
local function safe_stub()
	return setmetatable({}, {
		__index = function(t, k)
			if TABLE_KEYS[k] then local v = {}; rawset(t, k, v); return v end
			local fn = function() end; rawset(t, k, fn); return fn   -- 其余保持可调用
		end,
	})
end
for _, name in ipairs({
	'lib.klove.image_db', 'sound_db', 'animation_db', 'wave_db',
	'gg_views', 'game_gui', 'lib.klove.shader_db',
}) do package.preload[name] = safe_stub end
```

覆盖清单要**宁可多写**：凡插件里会被 `索引` 或 `HOOK` 的 stub 模块都要包进来
（漏一个就在那一行崩，且报错位置与真因相隔很远）。

⚠⚠⚠ **安装时机：必须在 `require('entity_db')` 之前**（2026-10-26 Redcap 实测）。
`entity_db:load()` 内部会 `require('animation_db')` / `lib.klove.image_db`（还带 precompile），
这两个模块在你写覆盖之前就已被 require 过。此时只改 `package.preload` 而不清
`package.loaded`，`require` 会直接返回旧桩（旧 `__index` 返回 truthy 空函数）
⇒ 症状仍是 `hook_utils.lua:87: attempt to index field '__hooks' (a function value)`，
且「先 require 插件、后补桩」同样无效。
**正确顺序**：`love_stub` → **安全桩** → `require('entity_db')` → `require(插件)`。
验证桩是否真生效：`type(require('sound_db').__hooks) == 'table'`（生效）vs `'function'`（旧桩）。

**2026-10-03 zezMitra 移植补三条**：

1. **探针侧更根本的修法是给插件 guard 加 type 防护**（一次性、真机无害）：
   `prevent_missing_resource_errors` 里 `atlas_uses` / `S.groups` 先 `type(x)=="table"`
   再挂元表/建组，否则 stub 环境下 `setmetatable(fn, mt)` / `S.groups[名]` 直接崩在 hook.init。
2. **`E:clone_t(模板)` 在 stub 环境 = 段错误**（Python 端无 traceback，连 runtime error 都不打）
   ⇒ level_up 类探针**直接拿真模板当 this**（ember/zezitra 探针同款），别 clone。
3. **animation_db.extract_frame_from 返回值**：`def = {frame_count, prefix, nums(ffi uint32 数组, 0 基)}`
   ⇒ 取 `def[1]`（帧数）、`def[3][i]`（帧号）；**别写 `def[3].nums`**（cdata 无该字段 → nil 索引崩）。
   断言 ANIM_DEFS 时优先读 `A.db[k]`（真模块 register_animations 已写入），别断言入参定义表。

## E-septies. ⚠ 插件的启动链：`init()` 挂钩子 → **第一次** `E.Load()` 才注册模板

插件的 `HOOK(...)` 注册在 `hook:init(mod_data)` 里；而**模板注册**（`require hero_templates`）
在 `hook.E.load` 里，它被挂到 E 的 **小写 `load`**（`all/entity_db.lua:57 function entity_db:load`）上。

**`E.Load()`（大写）只在第一次走 `self:load()`** —— 第二次走 `entities_backup` 分支
（`entity_db.lua:36-42`）**不再调 load()** ⇒ 插件钩子不跑 ⇒ **所有插件模板都是 nil**。

⇒ 正确顺序（**先 init，再 Load，且只 Load 一次**）：

```lua
local hook = require('ember_hero.ember_hero')  -- ⚠ 模块常直接 return hook 本身
pcall(hook.init, hook, {})                     -- ① 挂钩子（含 E.load 上的模板注册钩子）
local ok, err = pcall(E.Load, E)               -- ② 首次 Load → 触发 → 模板注册
-- 不要在之后再来一次 E.Load：那是 no-op，且不会补注册任何东西
```

**症状对照**：如果顺序写反（先 `E.Load` 再 `hook.init`），`E:get_template('hero_ember')`
以及**所有**插件模板都是 `nil`（不是只有"你要测的那个"）——看到"全是 nil"就往这个方向查。

**判断模块返回什么**：看被 require 文件的 `return` 那一行。
`mods/local/ember_hero/ember_hero.lua:854` 是 `return hook` ⇒ 模块**就是 hook 表**，
写成 `hook.init(hook.hook, {})` 会拿到 `auto_table_mt` 造出的**空表** ⇒ `attempt to call a table value`（报错指向 `pcall` 那行，看不出真因）。
⚠ 反过来，`hero_scripts.lua` **没有 `return`**（末尾是 `log.info`）⇒ `require` 返回 **`true`**。
这类文件里的函数挂在**全局 `scripts` 表**上 ⇒ 要 `require('scripts').ember_hellfire_side_effect` 取，
不要 `require('ember_hero.scripts.hero_scripts').xxx`。

判断"引擎真实行为"只认 `all/`、`kr1/` 这些**实际搜索根**下的文件。

**⚠ 什么时候可以放心 `require("scripts")`**：当这个校验脚本**本来就要跑整套引擎**时
（已经 `E.Load` / 加载了 `entity_db`），依赖链早就拉全了，`require("scripts")` 不会更糟 ——
而它往往是**唯一**能拿到插件函数的途径（`hero_scripts.lua` 之类**没有 `return`**，
函数挂在全局 `scripts` 表上）。上面那条禁令针对的是「只想查一个字符串却在空环境里 require」的场景。

**⭐ `E.Load()` 之后可以遍历 `E.entities` 做"数据分布断言"** —— 当 bug 的根因是"原版代码假定了某数据形态，
而 Dove 的真实数据形态不同"时，这是最有力的证据（例：宠物 AI 假定 `timed_attacks.list` 有 2 条，
实测 380 个敌人里 298 个 0 条 / 73 个 1 条 / 仅 9 个 ≥2 条 ⇒ 必崩）。

```lua
local n_all, n_ok = 0, 0
for name, t in pairs(E.entities) do
    if type(name) == 'string' and name:sub(1, 6) == 'enemy_' and type(t) == 'table' and t.enemy then
        n_all = n_all + 1
        local list = (t.timed_attacks and t.timed_attacks.list) or {}
        if #list >= 2 then n_ok = n_ok + 1 end
    end
end
-- ✅ 断言「量级/比例」，别写死计数 —— 数据会随版本变（写入数字 = 下次假红）
check(n_all > 0 and n_ok * 2 < n_all, "敌人 timed_attacks ≥2 条的不足一半", n_ok .. "/" .. n_all)
```
字段/组件名写法与小抄（`t.enemy`、`t.health.hp_max`、组件的表被 `quickcopy` 深拷贝过来）见
`kr-dove-enemy-data`。

## E-octies. ⚠⚠ 「假绿」：脚本中途报错 + 只看输出尾部 = 全盘漏测

**2026-10-02 实测踩过，代价是从上一轮起整段校验静默瘫痪而没人发现。**

```lua
-- 第 181 行用了 B_bal ……
check(math.abs(vl.refund - B_bal.skills.volcano.refund) < 1e-9, ...)
-- ……
local B_bal = require('ember_hero.scripts.balance')   -- ← 第 257 行才声明
```

`local` **声明之前**的引用不是编译错误 —— Lua 把它当作**全局变量**（nil），
于是运行时炸在 `attempt to index global 'B_bal' (a nil value)`，
**脚本从第 181 行起当场中断**，后面的 C 尾段 / D / E 全部没跑。

要命的是**怎么发现的**：跑完用 `| tail -3` 看输出，看到的是最后几个 `PASS`，
**完全没有异常感**；用 `| grep FAIL` 更是干干净净（因为根本没跑到会 FAIL 的地方）。
于是"没有 ALL PASS"这个最关键的信息被 tail 掉了。

**纪律（三条，缺一不可）**：

1. ⭐⭐ **永远看退出码，不要只看输出**。`run_lua.py` 遇运行时错误会打印
   `[run_lua] runtime error: <文件>:<行>: <消息>` 并返回**非 0**。所以：
   ```bash
   python .workbuddy/run_lua.py KingdomRushDove <probe>.lua > /tmp/o.txt 2>&1; echo "EXIT=$?"
   ```
   ⚠ 别写成 `... | tail -3; echo $?` —— `$?` 拿到的是 **tail** 的退出码，永远是 0。
   要拿管道前的码就用 `${PIPESTATUS[0]}`，或干脆重定向到文件。
2. ⭐ **把成功也变成一条可断言的输出**：脚本末尾必须有显式的
   `ALL PASS` / `os.exit(1)` 分支，读结果时**同时**确认「EXIT=0」**且**「出现了 ALL PASS」。
   缺任何一个都当成失败。
3. ⭐ **`local` 一律就近提前声明**。所有 `require(...)` / 公共句柄集中放在文件**头部**，
   永远不要中途二次 `local` 一个同名句柄（哪怕"只是补一下"）。
   ⇒ 同一个模块重复 `require` 得到的**是同一张表**，多余的那次 `local` 只有坏处没有好处。

**顺带**：这类"中途中断"会让**旧断言永久失效**而表面一切正常 —— 所以
任何"改了被测代码"的动作之后，都要先确认校验脚本本身**跑满**了（对比 PASS 数量是否只增不减）。

### 同一族的另外两个假绿陷阱（2026-10-24 在 Saurian 探针上实测踩到）

**① 直接读 `i18n.msgs` 断言文案 → 必须先显式 `plugin:init`。**
插件的技能描述**不是**在 require 时写进 i18n 的，而是 `hook.init → apply_descriptions(v)` /
`register_i18n()` 才落表。探针里写 `local zh = i18n.msgs['zh-Hans']; zh['TOWER_X_DESCRIPTION_1']`
能读到，往往只是因为**别的段落（模板/菜单/科技）顺带调过 init**，属于隐式依赖；一旦那段落被删或
调整顺序，几十条文案断言同时变 nil —— 而且是**全红**（不是假绿，是脆弱）。
⇒ 拿到 `plugin` 后立刻补一句：
```lua
do local ok = pcall(function() plugin:init(nil) end); ckt('显式 init 以烘焙文案', ok) end
```

**② 别把「中文不给数字加空格」的排版钉进断言。**
项目风格是 `每18秒`（LÖVE `getWrap` 按半角空格断词，加空格会碎行，用户定规）。
但探针历史断言写的是 `:find('18 秒')`、`:find('眩晕一名敌人 4 秒')` —— 排版一回到零空格，
几十条就集体假红，看起来像功能坏了。
⇒ 统一走一个去空格比较器，**只断言数字和词元，不断言间距**：
```lua
local function nz(s) return (tostring(s or ''):gsub('%s+', '')) end
ckt('含冷却 18 秒', nz(zhk('TOWER_X_DESCRIPTION_1')):find('18秒', 1, true) ~= nil)
```
另外「数字个数相等」这类 diff 不变式（`create_diff_text` 按序逐位比）要**先剥掉 `$T(...)` 段**再数，
否则 `$T('tower_x').powers.a.b` 里的 `0`/`1` 会被当成数值，个数永远对不上：
```lua
for _ in tostring(s):gsub("%$[%w_%[%]%.']+", ''):gmatch('%d+%.?%d*') do n = n + 1 end
```


**③ 断言照抄实现 = 和 bug 一起绿（2026-10-25 Redcap 流血实证）。**
模板里写 `tt.dps.damage_every = fts(cfg.bleed_every)`（单位写成帧，`fts(0.5)=0.0167` ⇒ 每秒 60 跳），
探针跟着写 `ck(..., bleed.dps.damage_every, fts(cfg.bleed_every))` —— **两边同错，全绿**。
行为测试也没抓到：`dps.ts` 倒退 1 秒时不论 0.0167 还是 0.5 都会打。
⇒ 两条纪律：
- 断言写**物理单位**（`== 0.5`），不写"跟实现同一个表达式"；
- 时间/距离类阈值必须配**负例**（只过 0.2 秒时不该触发），负例才是唯一能区分「间隔是 0.5 还是 0.0167」的断言。


## E-novies. ⚠ `re_farmer` 派生的自定义援军**必须覆盖 `main_script.insert`**

**2026-10-02 实测踩过**：`reinforcement_more_choice` 插件 1~4 号援军全部刷
`render.error animation <模板名>_2_idle not found`（`_2` 是随机数）。

**根因在 `kr1/game_templates.lua:481-486`**：
```lua
tt = RT("re_farmer", "soldier_militia")
tt.main_script.insert = fn_group(function(this, store)
    local i = math.random(1, 3)
    this.info.portrait = string.format("info_portraits_soldiers_%04d", this.info.portrait_idxs[i])
    this.render.sprites[1].prefix = this.template_name .. "_" .. i   -- ← 元凶
    return true
end, scripts.soldier_reinforcement.insert)
```
`re_farmer` 是**农民援军**，insert 会随机挑 1~3 号立绘并把 prefix 改写成 `<模板名>_<i>`。
插件 `E:register_t(x, "re_farmer")` 后 prefix 虽已正确复制成 `enemy_dark_knight`，
但**实体一跑 insert 就被改回** `reinforcement_more_choice_dark_knight_N`；
`all/systems/render.lua:398` 用 `prefix .. "_" .. name` 查动画库 → 查不到。
⇒ **模板上看 prefix 是对的，实体上才是错的** —— 只断言模板会假绿，必须 `create_entity` 后再断言。

**修法**：
```lua
e.main_script.insert = scripts.soldier_reinforcement.insert   -- 覆盖掉 fn_group 包装
```
（`re_farmer` 及其派生 `re_farmer_well_fed` / `re_conscript` / `re_warrior` / `re_legionnaire` 全都带这段。）

**副作用（可接受）**：援军不再随机换立绘，固定用插件自己指定的 `info.portrait`。

**通用诊断手法 —— sprite 字段的 `__newindex` 陷阱**（sprite 是普通 Lua 表不是 ffi，能挂代理）：
```lua
local sp = ent.render.sprites[1]
ent.render.sprites[1] = setmetatable({}, {
    __index = function(_, k) return sp[k] end,
    __newindex = function(_, k, v)
        if k == 'prefix' then print('WRITE -> '..tostring(v)); print(debug.traceback('', 2)) end
        sp[k] = v
    end,
})
pcall(ent.main_script.insert, ent, { tick_ts = 0 })
```
⚠ `__newindex` **只在 key 原先不存在时**触发，所以要**先 `sp.prefix = sp.prefix` 赋一次**再挂代理。
本例靠它一次定位到 `game_templates.lua:484` —— 静态 grep `prefix` 在 `all/` 里**完全搜不到**这段。

## E-decies. ⚠ 「裸全局」的两面：离线假阳性 vs 真机必崩（2026-10-23 重写）

插件与引擎共用同一个 Lua 状态，`plugin/plugin_globals.lua` 会往 `_G` 上铺一批名字。
**离线不加载那个文件**，所以离线跑插件代码时会缺这些全局 —— 这是**假阳性**。
反过来说，**属于这个名单之外的名字，真机也一样是 nil** —— 那才是真 bug。

### 当前 Dove（`plugin/plugin_globals.lua` 全文实测）注入的全局，一个不多一个不少

`IS_KR5` `IS_LOVE_11` `signal` `km` `SH` `V` `class` `bit` `band` `bor` `bnot` `copy` `clone`
`E` `UPGR` `storage` `SU` `U` `fts` `d2r` `RT` `AC` `CC` `T` `create_entity`
`queue_insert` `queue_remove` `queue_damage`

⚠⚠ **`UP` / `GS` / `F` / `P` / `S` / `A` / `I` / `D` 全部不在名单里**，历史笔记里
「`GS`（存档）、`F`（格式化）是注入全局」**对当前 Dove 是错的**：

- `GS` 只在 `all/storage.lua` 里是 `local`；`F`（`font_db`）在所有引擎文件里都是 `local F = require("lib.klove.font_db")`。
- 插件要存档走 `storage`，要字体/格式自己 require。
- `hook_utils` 也不是全局；`require("hook_utils")` 能拿到是因为 `package.path` 里有 `plugin/all/?.lua`。
- 升级科技必须 `local UP = require("kr1.upgrades")`（`UPGR` 是同一个模块的注入名）。

### 判定顺序（别凭直觉）

1. 名字在**上面那张注入表**里 → 离线报 nil 是假阳性，探针里手动补一句即可（`SU = require('script_utils')` 等）。
2. 不在表里 → 先查引擎有没有全局赋值（`grep -n "^NAME\s*=" --include=*.lua all/`），
   没有就是**真裸全局**，必须 `local NAME = require(...)`。
   `UP` 就是这样：加载期不执行到（探针全绿、塔能建出来），一进战斗每 tick 刷
   `attempt to index global 'UP' (a nil value)`，协程当场死。
3. 拿不准就跑静态扫描（下面），别靠读代码猜。

### 静态扫描器 `check_globals.py`（本目录，与 `run_lua.py` 并列）

```bash
python mods/dove_skills/kr-dove-offline-lua-harness/check_globals.py mods/local/<插件>/*.lua
# 期望：=== 0 个文件有裸全局 ===
```

做法：剥注释/字符串 → 字段链只留头（`UP:get_upgrade` → `UP`）→ 收 `local` 声明 + 函数参数 + `for` 变量
→ 减去注入表 + Lua 标准库 + **自动解析** `<根>/all/constants.lua`（308 个，`F_RANGED`/`Z_EFFECTS`/`DAMAGE_*` 等）
→ 剩下的按「全大写短名」报警。根会自动向上找（含 `<项目>/KingdomRushDove`），也可用 `KR_ROOT=` 指定。

⚠ 已知误报：`*_config.lua` / `*_constants.lua` 里「故意定义全局常量供兄弟文件读」的写法 —— 那是设计，不是 bug。
⚠ 它抓不到「`local` 声明写在用到它的函数之后」那类（词法作用域问题），那个只能靠人工/真机。

## E- undecies. ⚠ `run_lua.py` 的三个环境坑（2026-10-02 修正）

1. **`lua51.dll` 常常不在游戏目录里**，而在**它的上一级**（实测 `王国保卫战Dove版/lua51.dll`，
   而 `KingdomRushDove/` 里没有）。官方 runner 按「skill 目录的上一级」找，会报
   `FileNotFoundError: ...\skills\lua51.dll`。修法：依次找 `cwd` / `cwd 上一级` / `skill 上一级`。
2. **`arg[]` 传不进去** —— `run_lua.py` 自己 `os.chdir(cwd)` 并用 `sys.argv`，
   传给 Lua 的 `arg` 不可靠。**探针参数一律用 `os.getenv()`**。
3. **脚本路径要传绝对路径**：runner 先 `os.chdir` 再读脚本，传相对路径会 FileNotFoundError。

## E-duodecies. ⚠⚠ 探针里**手打引擎标识符必须字节校验**（2026-10-10 `sparking_geode` 实证）

探针要模拟引擎去查表（`tower_menus_data.sparking_geode`、`E:get_template("...")`、i18n 键……）时，
若标识符**手打**而不是从源码复制，一个字母之差就会让引擎侧**静默取到 nil**，于是：

- 引擎函数早退（例：`patch_tower_menus_data` 的 `local menu = tdata.sparking_geode` 为 nil ⇒ `return false`），
- 补丁**整段不生效**，而探针断言报出的是**完全无关的症状**（例："`tt_list` 是 nil"）⇒ 你会去查一个不存在的问题。

**识别信号（很好用）**：`rawget(t, k) == nil` 但 `pairs(t)` 能列出这个键 —— 说明**两个字符串的字节不相等**
（一个是源码里的真名、一个是你手打的假名）。`for k in pairs(a) do print(#k, table.concat({k:byte(1,-1)}, ",")) end` 对比即可确认。

**核对手法**（一条命令定音；`SPARKL?ING` 同时兼容少写/多写 `l`）：
```bash
grep -oE "SPARKL?ING_GEODE|sparkl?ing_geode" <各文件> | sort | uniq -c
```
本项目实测：全工程（插件 + `kr1/data/tower_menus_data.lua` + `kr1/engineer_towers.lua` + 本体 locale）
**只有 `sparking_geode`（无 `l`），零处 `sparkling`**。

⇒ 规则：**能从源码/`require` 读到的名字就别手打**；必须手打时（i18n 键、模板名、`action_arg`）
**先 grep 一次拿到真名再粘贴**。另外：被 `require` 的桩模块若用 `package.preload` 装，
查表前先断言"桩确实被拿到了"（例如 `check(t[1][1].tt_list ~= nil, "补丁拿到了菜单表")`），
否则拼写/键路径错误会伪装成业务失败。

## E-terdecies. ⭐ 验证「删除类改动」的探针三断言（2026-10-10 `sparking_geode_enhanced` 清理死代码实证）

删代码比加代码**更容易假绿**：语法过了、游戏也没崩，但你无法证明"该删的删了、不该删的还在"。
删完**必写**探针，且至少覆盖这三条：

1. **该消失的确认消失** —— 别只 grep 源码。用**运行期记录器**：把 `RT(name, parent)` 桩成
   `registered[name] = {...}`，跑完断言 `registered["<被删模板>"] == nil`。
   （纯 grep 只能证明"文本没了"，证明不了"注册也没了"。）
2. **不该消失的确认还在** —— 同一次运行里断言**真机制**仍注册 / 仍被挂钩：
   - 实体类：`registered["<真机制模板>"] ~= nil`；
   - **挂钩类最有效的一招**：桩里存住原函数引用，跑完断言 `tt.main_script.update ~= ORIGIN_AL_REF`
     ⇒ 直接证明"包装仍然装上去了"（比检查文本里有没有 `HOOK` 字样强得多）。
3. **幻键清零** —— 被删代码常引用过**从不存在的 config 键**。把那些键名写成 Lua 数组，
   逐个 `src:find(k, 1, true)`（plain，别用模式），断言全为空。
   顺便把「模板改造值」的断言**一并带上**（本例 14 条），一次运行同时覆盖"删干净 + 没删错 + 数值没跑偏"。

**桩的最小配方**（`templates.lua` 这类"注册模板 + 改数值"的文件）：
`package.preload` 装 `entity_db`（`get_template` / `create_entity` / `create_damage`）、`sound_db`、
`utils`、`game_templates_utils`、`all.constants`；`_G` 补 `RT/AC/CC/V/vv/vec_1/fts/FPS/Z_*/F_*/DAMAGE_*/queue_*`；
**假 `E._templates` 要预先塞进被 `get_template` 查的那几个真模板名**（否则 `if tt and tt.xxx` 分支全被跳过、
断言拿到 nil —— 又是假绿）。真 config 用 `package.path = "../mods/local/?.lua;"` 直接 require 真文件，
**别桩**（要验的就是它和代码对不对得上）。

## E-quaterdecies. ⭐⭐ 动画键 / 帧名离线校验（2026-10-16 立，抓过一个真机才现形的 bug）

**为什么必须单独立一条**：引擎算动画键是
`s.prefix and (s.prefix .. "_" .. s.name) or s.name`（`all/systems/render.lua:398`），
查不到只 `log.error("animation %s not found", key)` 然后退化成 `EMPTY_LINK` ——
**不崩、不抛到插件侧，只在画面上变成"隐形"**。所以这类错只能靠实机盯画面，历史上真的漏过：
`kr6_powers` 的 l5b 子弹写了 KR6 的帧名 `Musketeers_TrailInstakill`（`prefix=nil`）
⇒ 键 = `Musketeers_TrailInstakill` ⇒ 库里没有 ⇒ 子弹隐形；而当时的探针只查"数值/帧名对不对"，
**完全没覆盖"这个键有没有被注册"**，全绿放行。

**工具**（`kr6_powers` 项目里已落地，别的插件照搬脚本即可）：
```bash
python .workbuddy/check_kr6_anim_keys.py     # 一键：刷基集 + 跑 lua 检查器
```
- `.workbuddy/_parse_anim_bin.py`：直接解析 `<game>/kr1/data/game_animations.bin` 得**本体全部动画键**
  （`u32 count` + 每条 `u16 len+name`、`u16 len+prefix`、`u32 count`；全小端）⇒ `_anim_keys_base.txt`。
  为什么不用 `animation_db:load()`：它走 `love.filesystem`，离线是桩，读不到 bin。
- `.workbuddy/check_kr6_anim_keys.lua`：真 `animation_db` + 真模板，逐模板算键并断言"已注册"。

**⚠⚠ 拿"真 animation_db"的正确姿势（比 A 节的"清缓存 require"更稳）**：
`love_stub.STUB_MODULES` 里有 `animation_db`，所以 `require` 拿到的是空壳。
本检查器**只需要插件自注册这一副作用**，不需要 bin ⇒ 用 `loadfile` 拿真模块、再把 `load` 打空：
```lua
package.preload['animation_db'] = nil
package.loaded['animation_db'] = nil
local A = loadfile('all/animation_db.lua')()
package.loaded['animation_db'] = A   -- 让插件内部 require('animation_db') 也拿到真身
A.load = function() end              -- 离线读不到 bin，别让它读
local keys = {}                      -- 包一层记录插件注册了哪些键
local orig = A.register_animations
A.register_animations = function(self, t) for k in pairs(t) do keys[k] = true end return orig(self, t) end
Spells.register_animations()   -- 装 HOOK
A.load(A)                      -- 触发 HOOK 里的自注册
```
⚠ `all/scripts.lua:8` 是模块级 `local A = require("animation_db")`，所以**必须在 require 插件之前**
就把 `package.loaded` 换成真身。`entity_db` 本身不依赖 `animation_db`，换掉不会伤 `E.Load()`。

**⚠⚠ 四个"间接"必须一起支持，否则全是假阳性**（第一版实测 4 条假 FAIL）：
1. `size_names` + **名替换**：`s.name = s.size_names[unit.size]`（`all/scripts.lua:1339`）⇒ 键 = `prefix_<size>`
2. `size_names` + **前缀加长**：`s.prefix = s.prefix .. "_" .. s.size_names[...]`（`all/scripts.lua:5866`、
   `kr1/game_scripts.lua:1208`）⇒ 键 = `prefix_<size>_name` ← 本体 `mod_stun` 就是这类（`stun_small_loop`/`stun_big_loop`）
3. `size_prefixes`（注意字段名是**复数**）：`s.prefix = s.size_prefixes[...]`（`kr1/game_scripts.lua:3336`）
4. **前缀留给运行时补**：模板静态 `prefix` 以 `_` 结尾（插件自写 `e.render.sprites[1].prefix = "kr6_re_lvl3_" .. i`）
   ⇒ 判定要放宽成"库里存在 `prefix..<非空>.."_"..name`"，并把**同族变体全部**标为已使用（否则假报未使用）

**⚠⚠ 两条引擎语义**：
- **复数 `attacks[].animations` 优先于单数 `.animation`**：`SU.y_soldier_do_loopable_ranged_attack`
  （`all/script_utils.lua:1478`）/ `..._loopable_melee_attack`（:2134）读的是复数数组；
  只有没有复数时才走单数（`SU.y_soldier_do_ranged_attack`:1604）。同时收两个 ⇒ 把"被覆盖掉的默认单数"
  当真需求 ⇒ 假 FAIL。
- **`attacks[].animation` 拿到的是「组名」不是「动画名」**：引擎交给
  `U.animation_name_facing_point` → `U.animation_name_for_angle`（`all/utils.lua:611`）——
  **`angles[组名]` 存在就用它的名单，不存在才把组名本身当动画名**。
  ⇒ 若 `sp.angles[nm]` 存在，nm 已被 angles 展开覆盖，不能再当字面名查。
  （`kr6_powers_mk_soldier` 的 `ranged.attacks[1].animation = "ranged_attack"` 配了
  `angles.ranged_attack = {"shoot","shootup","shootdown"}` ⇒ 真键是 shoot 系。）

**报告分桶**（避免噪声淹没信号）：
① 未注册 = **FAIL**（退出码 1）；② 注册了没人用 → 末段**不是**标准组名的单独列（疑似死键/错拼，
实测抓到 `kr6_mk_Bala_spin`），是标准组名（idle/walk/attack/death/in/out/…）的另列（脚本运行时按 group 取用，正常）；
③"靠运行时补前缀才命中"仅告知。⚠ 有噪声是正常的：脚本运行时赋的动画名静态看不到，
所以②只是**提示**，真正的门禁是①。

**⭐ 负向自测必做**：把已知正确的键临时改回错误写法跑一遍，确认 FAIL + 退出码 1 + 报出正确候选，
再还原（比对 md5）。不然你无法区分"检查器真的在工作"和"它什么都没查"（参见 E-octies 的假绿）。

## E-vicies. ⭐⭐ 探针直接驱动插件协程函数的四个坑（2026-10-19 乌鸦探针实证）

从插件源码**原文提取**某个 `M.xxx = function(this, store)` 到沙盒里驱动（不抄逻辑）时：

1. **提取块是赋值语句，不是函数**：`loadstring` 后必须先 `pcall(chunk)` 执行赋值、
   再取 `g.M.xxx` 当协程体；且沙盒要**预先建 `M = {}`**（`M.crow_update = f` 对 nil 索引直接崩，
   报错行号会落在赋值完成行=块尾，极具迷惑性），还要 `g._G = g`
   （块内 `rawget(_G, "E")` 才能拿到沙盒注入的 E）。
2. **提取边界用 `X = function` 匹配定义**：`find('M.mk_control_insert', 1, true)` 会命中
   **更早的引用**（`tt.main_script.insert = M.mk_control_insert`、注释）⇒ 提取出垃圾块，
   症状是"函数里 y_wait 找不到"。同理，函数体内含**多个行首 `end`**（`do..end` 包裹的 helper）
   时，终止边界必须取「下一个定义之前的最后一个 `\nend\n`」。
3. **引擎单例的桩签名按调用方式定**：插件里 `simulation:queue_remove_entity(this)` 是
   **冒号调用** ⇒ 桩必须 `function(self, e)`，`function(e)` 会把 **simulation 表自己**记进
   移除队列 ⇒ "removed==1" 假绿、断言实体字段时 `render` nil 崩。
4. **同帧多动画记录**：脚本常在同一帧 `animation_start("attack")` 后紧跟
   `animation_start("idle")` ⇒ 驱动器只看「最后一条动画记录」**永远**看不到 attack
   ⇒ 依赖 attack 时间戳的驱动条件恒假、探针假挂死。要扫「本帧新增记录区间」
   （记 `anim_seen`，resume 后遍历 `anim_seen+1 .. #records`）。

另：探针里 make_env 的局部（如 target_ref）在**外层驱动函数**里引用 = 全局 nil、条件恒假
—— E-octies 的现行犯变体，共享状态一律挂到 env 表上用 `env.xxx(store)` 取。

## E-vicies-bis. ⭐ `U.find_enemies_in_range` 离线必崩（必须打桩）

`U.find_enemies_in_range(store, origin, min_range, max_range, flags, bans, filter)`
最终落到 `seek.find_enemies_in_range_filter_on`，第一行就 index upvalue `id_arrays`
（`all/seek.lua:14`，由 `seek.set_id_arrays` 在真机 simulation 建网格时设）。
离线探针没有网格 ⇒ `attempt to index upvalue 'id_arrays' (a nil value)`，
而这个崩溃会被 `pcall(insert)` 吞成「insert 返回 false」，症状是「拉了 0 个人、链没建」。

桩的写法（照 `enemy_filter_simple` 的语义：`band(e.vis.bans, flags) == 0 and band(e.vis.flags, bans) == 0`）：

```lua
U.find_enemies_in_range = function(store, origin, min_range, max_range, flags, bans, filter)
	local out = {}
	for _, e in pairs(store.entities) do
		if e and e.health and not e.health.dead and e.pos then
			local ok = band(e.vis.bans or 0, flags or 0) == 0 and band(e.vis.flags or 0, bans or 0) == 0
			if ok and V.dist(origin.x, origin.y, e.pos.x, e.pos.y) <= max_range
				and (not filter or filter(e, origin)) then
				out[#out + 1] = e
			end
		end
	end
	return #out > 0 and out or nil
end
```

三个易错点：
- **`origin` 是坐标向量，不是实体** ⇒ 写 `origin.pos.x` 会报 `'struct 97' has no member named 'pos'`。
- 返回数组**不保证按距离排序**（网格扫描序）⇒ 要「最近的 N 个」必须自己 `table.sort`。
- `filter` 的实参是 `(entity, origin)`（`all/seek.lua:330`），不是 `(entity)`。

- 同一族都要桩：`U.find_enemies_in_range_filter_on_consider_hit_offset`（`all/utils.lua:67`）等
  全部落到 `seek.*`，签名 `(origin, range, flags, bans, filter_fn)`，离线同样崩。

## E-vicies-bis-2. ⭐⭐ 驱动插件「子弹」脚本的四个必踩点（2026-11-01 工程师弹射/炸弹实证）

给自定义弹丸写 `main_script` 脚本、再用假 store 驱动时，下面四点各自会造出**零报错的假绿**：

1. **桩要打在 `require("simulation")` 的模块表上，不是全局**。插件顶部常写
   `local simulation = require("simulation")`（upvalue 捕获模块表），改 `_G.simulation` 完全无效 ——
   症状是桩里的计数一直 0，而 `simulation.queue_insert_entity` 报
   `all/simulation.lua:228: 'for' limit must be a number`（跑的是真方法、self 是未 init 的模块表）。
   正确写法：`local sim = require('simulation'); function sim:queue_insert_entity(e) ... end`。
   顺带：`queue_damage` / `queue_remove` 这两个**全局**由 `plugin/plugin_globals.lua` 提供，
   离线没加载它 ⇒ 自己等价实现（`queue_damage = table.insert(store.damage_queue, d)`）。
2. **基模板 `bullet` 的 `main_script.insert/update` 都是 nil**（`all/components.lua:272`）。
   自定义弹丸只挂 `insert` ⇒ 弹丸**原地不动、永不结算、一声不响**。两个都要挂。
   而一旦自管 `update`，命中时引擎的 `b.payload` 自动生成（`all/scripts.lua:2321`）**也不再执行** ——
   弹射/分裂类 payload 必须在自己命中分支里手动 spawn（照抄：`p.pos` 写命中点 + `p.target_id`
   + `p.source_id = this.id` + `for k,v in pairs(b.payload_props) do p[k]=v end`）。
   `payload_props` 是把「技能等级/倍率」从发射者带到克隆弹的**唯一**通道：克隆弹的 `source_id`
   是父弹 id，在它身上查塔查不到（`store.entities[source_id]` 是子弹），等级会静默变 0。
3. **两个必填字段缺了就是 nil 算术崩**（真机同样崩，不是离线特有）：
   `scripts.bomb.insert` 要 `b.flight_time`（算抛物线初速）；`SU.create_bullet_damage` 要
   `b.damage_factor`（乘伤害）。自己拼的临时弹丸表（如射线每跳伤害）别忘 `damage_factor = 1`。
4. **`game_gui` 真文件离线起不来**（`all-desktop/gg_views_custom.lua:301: append_serialize_keys nil`），
   而插件 init 会往 `game_gui.plugin_required_textures`（表）里写 ⇒ 直接喂桩表、别 require 真的：
   `package.loaded.game_gui = { plugin_required_textures = {}, plugin_required_sounds = {}, plugin_required_exoskeletons = {} }`；
   `animation_db` 相反（`all/animation_db.lua` 能离线加载），要 `package.preload['animation_db'] = nil`
   换成真的，否则 `A.db[k]` 全是「空函数」，动画键断言假阴性。

弹射链的真值断言（一条就能揭穿「只排除当前目标」的写法）：放 4 个等距敌人 + `bounces_left = 3`，
**命中序列必须是 4 个不同 id**。只写 `e.id ~= this.target_id` 的实现在两目标场景会来回弹。
另注意 `bounce_insert` 里要么统一用 `b.target_id`、要么把它同步回 `this.target_id`：
只改 `b.target_id` 会让「已命中名单」永远读到 spawn 时的旧初值。

## E-vicies-bis-3. ⭐⭐ 驱动「引擎原生士兵攻击协程」的成套打法（2026-11-01 狙击手致命武器实证）

要验「钩在 `SU.y_soldier_do_ranged_attack` 上的开火逻辑」（改弹丸、掷骰、累积次数、命中特效），
只有跑真协程才抓得到「变量作用域 / 流程分支」级别的 bug —— 纯函数单测和语法检查全过，
机制却可能**静默失效**。步骤：

1. **造最小 store**：`{ entities, enemies, towers, soldiers, damage_queue, tick_ts = 0, tick_length = 1/30 }`。
2. **塔**：`E:create_entity('tower_assault_marine')`，手写 `t.powers[技能键] = { level = N, max_level = M }`
   （士兵→塔靠 `s.tower_id = t.id`，见 `soldier_tower`）。
3. **士兵**：`E:create_entity('soldier_assault_sniper')`，设 `id / pos / tower_id / health.dead=false / unit.is_stunned=false`。
4. **敌人**：`E:create_entity('enemy_cutthroat_rat')`，**必须手写 `e.enemy = true`**
   （`can_instakill` 只看这个字段，模板自带的不一定是它）。
5. **`attack` 表要浅拷贝一份**（`for k,v in pairs(src) do attack[k]=v end`）—— 直接改模板的
   `ranged.attacks[1]` 会污染后续用例。`attack.shoot_time` 单位是**秒**（不是帧）。
6. **跑**：`co = coroutine.create(function() return SU.y_soldier_do_ranged_attack(store, s, e, attack, e.pos) end)`，
   外层 `for _ = 1, N do store.tick_ts = store.tick_ts + store.tick_length; coroutine.resume(co) end`。
   一次完整普攻 ≈ `aim_time / tick_length` 帧（2s ⇒ 约 61 帧）。

三个必踩点：

- ⚠⚠ **必须给 `U.animation_finished_default` 打桩返回 `true`**。引擎开火分支末尾有
  `while not U.animation_finished_default(this) do ... coroutine.yield() end`（`all/script_utils.lua:1877`），
  离线没有渲染系统推进 `sprites.runs` ⇒ **协程永远退不出来**，症状是「跑了 600 帧还 suspended，
  `return` 值恒 nil」。用 `debug.traceback(co)` 能一眼看到卡在 `script_utils.lua:1880`。
- **控骰子**：`rnd()` 的实现是 `rawget(_G, "random")`（每次都重新取）⇒ 运行中直接替换
  `_G.random = function() return 0.99 end`（永不中）/ `return 0.0`（必中）即可，不用 mock 模块。
- **`SU.y_soldier_do_ranged_attack` 的返回值 = 「弹丸是否真的创建了」**
  （`attack_done` 在 `simulation:queue_insert_entity(bullet)` 之后才置 true）。
  拿它当「这次普攻发生了」的判据，比猜时间点可靠。

配套：`sim.queue_insert_entity` / `queue_remove_entity` 桩要挂在 `require('simulation')` 的**模块表**上（见上节），
`E:create_entity` 出来的 fx 会全部走这里，不桩会崩在未 init 的 simulation。

> ⚠ 这一类测试的意义在于抓「流程不通」的 bug：本次实测发现
> `on_y_soldier_do_ranged_attack` 里有**两个并列的 `if aim_ok then`**（瞄准块 / 开火块），
> 新变量 `local ik_rolled` 一开始写在瞄准块里 ⇒ 开火块读不到、恒 nil，递增机制**完全不生效**，
> 而语法与纯函数单测全部通过。**凡是「跨块传递的状态变量」，一律声明到函数顶层。**

## E-vicies-ter. ⭐⭐⭐ 量「带闸门的概率函数」：闸门戳在 `this` 上，复用同一个 `this` 会让概率塌成 1/N

2026-10-24 红帽处决实证。被测函数形如
`fn_chance_instakill(this, store, attack, target)`，内部除了掷骰还有闸门
（血量门槛 / 「每个单位 N 秒一次」的 `this.reap_last_ts` 戳记）。

**坑**：探针的 `rate()` helper 若把**同一个 `this` 表**传给 N 次调用，
第一次掷中就把 `this.reap_last_ts = store.tick_ts` 戳上了，之后 `N-1` 次全被间隔闸门挡掉
⇒ 实测概率 ≈ 1/N（20000 次采样得到 0.00005），而**代码是对的**——假红，且看不出原因。

**正确写法**：

```lua
local function rate(fn, attack, hp, hp_max, n, this, store)
	local hit = 0
	local target = { health = { hp = hp, hp_max = hp_max } }
	local st = store or { tick_ts = 1000 }   -- 固定时刻，别让 tick_ts 漂移
	for _ = 1, n do
		if fn(this or {}, st, attack, target) then   -- ⭐ this or {} 必须在循环体内
			hit = hit + 1
		end
	end
	return hit / n
end
```

- `this or {}` **写在循环体内** ⇒ 不传 `this` 时每次迭代都是新表，戳记随用随丢，量到的是纯概率。
  注意别在调用处写 `rate(..., {}, ST)`——那个 `{}` 在循环外求值一次，等于又复用。
- 验「间隔到期后恢复」不能直接复用带戳记的 `this`（第一次成功后又把自己关掉了）：
  要在**每次调用前把戳记拨回 N 秒前**，模拟「刚好到期」：
  `s.reap_last_ts = T; fn(s, { tick_ts = T + 15 }, ...)`。
- **边界值单独钉**：「低于 80%」不含等于（`hp == 0.8*hp_max` 必须 false）、
  「15 秒内只一次」满 15.0 秒放行（`now - last < 15` 是严格小于）。这两个边界用
  `ck(... == 0)` / 全挡计数钉死，别只测中间值。
- 闸门误加到不该管的兄弟分支（如「对 BOSS 段也被血量闸门管了」）也要有断言：
  给那条分支单测一个「高于门槛仍按公式滚」的 case。

## E-vicies-quater. ⭐⭐⭐⭐ `require` 抛错会留下**永久**的缓存毒化（2026-10-30 kr6_powers 阿利万实证）

实机症状链（第二次调用才炸，且**重启前不自愈**）：

    kr1/heroes/registry.lua:193: loop or previous error loading module 'heroes.hero_arivan.templates'
    all-desktop/game_gui.lua:7983: in function 'show'        -- HeroMenu:show 遍历所有英雄

**机制**：`registry.ensure_template`（`kr1/heroes/registry.lua:191-195`）写的是

```lua
require(path)
package.loaded[path] = nil   -- ← require 抛错时这行执行不到
```

LuaJIT 在 require **开始前**就往 `package.loaded[name]` 塞了 C 层占位，loader 抛错时不回滚。
于是此后**任何** require 同一模块都直接报 `loop or previous error loading module`。
**库里那个报错点是第二次的症状，不是原因** —— 第一次的真错往往已被上层 `pcall` 吞掉。

**⚡ 最反直觉的一点（会让人白查半天）**：

```lua
package.loaded['x'] = true          -- Lua 层赋 boolean
print(pcall(require, 'x'))          --> true  true    ← **不报错！**
```

LuaJIT 的 `ll_require` 用 `!lua_isnil` 判断，Lua 层赋的 `true` 被当成「已加载」直接放行；
**只有真实 loader 抛错留下的 C 层占位才报 loop**（Lua 侧读出来是 `-5.68e-322` 这种垃圾 double）。
⇒ **模拟这个 bug 必须走真失败路径**，赋值 `true` 做不出来（我第一版探针就栽在这，3 项假 FAIL）。

**正确复现配方**（cwd = `KingdomRushDove/`）：

```lua
require('scripts.ci.love_stub')
local E = require('entity_db')              -- ⚠ 不要调 E.Load！要的就是「未加载」状态
local HEROES = require('heroes.registry')

E.entities, E.entities_backup = {}, {}
package.loaded['heroes.hero_arivan.templates'] = nil
HEROES:init()

local okA = pcall(function()                -- 旧写法：裸 pcall
	require('heroes.registry'):ensure_template('hero_arivan')
end)
assert(not okA)                            -- 环境不齐（base `hero` 不存在）必然失败
assert(package.loaded['heroes.hero_arivan.templates'] ~= nil)   -- 污染已产生

local ok, err = pcall(HEROES.ensure_template, HEROES, 'hero_arivan')
print(ok, err)   --> false  ...registry.lua:193: loop or previous error loading module ...
```

**修法（插件侧唯一正解）**：不要「无条件 pcall 吞错」，两条都做

1. **先判环境再调**：`rawget(E.entities, 'hero')` 等 base 齐了才发起，不制造污染；
2. **失败必须还原**：`pcall` 收到 false 时立刻 `package.loaded[<模块名>] = nil`。

探针：`.workbuddy/probes/probe_kr6_arivan_preload_order.lua`（20 项全 PASS；A 段一字不差复现
实机报错，D 段静态守住上面两条，防止被改回裸 pcall）。

⚠ 附带坑：探针里 `E.entities = {}` 之后**别再指望 `E.Load()` 复原** —— 会报
`attempt to call global 'RT' (a nil value)`（`E.Load` 依赖被清空的 backup）。
「模板本身能否加载成功」要另起一个进程用 `love_stub.load_entity_db()` 验（那里 81 个英雄模板全过）。

## F. 断言风格（照抄 verify_deadeye_arrow_tech.lua）

- `check(ok, label, detail)` 累加失败数，末尾 `os.exit(fails)`，`print('  PASS/FAIL ...')`。
- **每条结论都配一个"反例对照"**：例：自定义弹丸不被二次叠加，同时打印本体 `arrow_1` 二次 patch 后
  `reduce_armor=0.2 hooks=2` —— 既证明守卫有效，也证明"引擎本来就会叠"。
- 先打 FAIL 也不慌：常见原因是**时序**（见 D）和**断言写反**（比较对象取错了内外层）。

## G. 参考

- 项目内现成用例：`<项目>/.workbuddy/verify_deadeye_arrow_tech.lua`（43 断言，覆盖白名单/幂等/跨关/对照）
- 驱动真 `update` 协程的用例：`<项目>/.workbuddy/verify_deadeye_bounty_xp.lua`
  （端到端验证"技能施放 → 经验入账"，含上面 E-bis 的全部桩）
- 引擎语义探针：`<项目>/.workbuddy/probe_entity_load_semantics.lua`
- 官方 CI 示例：`KingdomRushDove/scripts/ci/check_text_expr.lua`、`scripts/ci/love_stub.lua`
- 相关技能：`kr-dove-plugin-config`（配置映射探针）、`iron-marines-hero-port`、`kr-dove-tower-port`

## E-duodecies. ⭐⭐ 别用「同一进程 init 两遍」验证 init 路径的差异

想做「有资源 vs 没资源」这类对照实验时，直觉是在同一个 Lua 进程里改完桩再 `require` 一次插件。
**这条路不可靠**，两个残留会把你骗成假绿或假红：

1. **表合并只覆盖非 nil**。插件里常见的菜单项写法是 `M(tpl.upgrade_power, { sounds = cond and {id} or nil })`，
   第二轮 `sounds = nil` 顶不掉模板对象上第一轮写进去的 `sounds` ⇒ 三个菜单项还共用同一张残留表。
2. **插件自己有缓存分支**，比如 `if S.sounds[id] then 复用 elseif not S.sources[file] then 才去加载`。
   只清 `S.sounds` 不清 `S.sources` ⇒ 第二轮直接命中缓存 ⇒ 判定「加载成功」。

**做法：拆成两个探针文件，各跑一次 `run_lua.py`**（独立进程 = 干净的 Lua 状态）。
命名建议 `probe_<插件>.lua` + `probe_<插件>_<场景>.lua`（如 `_sounds_absent`）。

同一个陷阱的另一面：断言也要贴着真实消费端写。菜单项的 `sounds` 因为有模板默认值 `{}`，
回退后的表现是**空表**而不是 `nil`，断言 `sounds == nil` 会一直红。

## 清理「过期探针断言」：先分清三类，别一刀切删

现象：某天全量回归突然 `runtime error: attempt to call field 'xxx' (a nil value)`
或一堆「配置键都有中文标签」假红。多数不是代码 bug，而是**重构后探针没跟上**
（尤其用户连续几天改平衡/换机制时）。

1. **先证明是有意变更**：grep 代码里有没有日期 + 「用户定」的注释。三处
   （config / templates / scripts）都留了同一条注释 ⇒ 是有意重构，可以改探针；
   只有一处改了 ⇒ 先怀疑漏改，别急着删断言。
2. **dump 真实键集合，别靠猜**。临时 Lua 脚本 `for k in pairs(cfg)` +
   `for k in pairs(cfg.key_label_map)` 打印成 `KEYS:` / `LABELS:` 两行，用 Python
   比对探针清单。⚠ 临时文件放**工作区内**；Git Bash 的 `/tmp` 与 Windows 原生
   Python 的 `/tmp`（= `C:/tmp`）不是同一路径，跨工具传文件会莫名找不到。
3. **三种过期，三种改法**：
   | 类型 | 判据 | 改法 |
   |---|---|---|
   | 键真删 | `cfg[k] == nil` | 从清单移除 + 断言 `cfg.k == nil`（防死开关回来） |
   | 键还在但撤面板 | `cfg[k] ~= nil` 且 `key_label_map[k] == nil` | 从「必须有标签」清单移除 + **反向断言** `type(cfg[k])=='number' and key_label_map[k]==nil` |
   | 数值改档 | `cfg[k]` 与探针写死值不同 | 把探针绝对值同步成当前值，注释写清定档历史 |
4. **机制被整体替换时**（如 IM reflect → 引擎 dodge）：别只删旧断言，
   正向断言新实现的接线（组件/字段/引擎入口），再反向断言旧实现三件套已移除。
   这样旧代码被误合回来会立刻挂红，而不是悄悄变绿。
5. **改完必须注入反证**：改错一个字段值、给已撤面板的键加回标签，
   确认新断言确实会挂。只删断言而不加反向断言 = 恒真断言 = 没测。
6. P2 那种 runtime error 会**提前终止整个探针**，后面的断言根本没跑到 ⇒
   修完崩溃后一定要再跑一遍全量，常会冒出第二波过期断言（本轮就又冒出
   亡魂数值、迅捷斩定档两类）。
