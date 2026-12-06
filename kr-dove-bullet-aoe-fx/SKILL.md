---
name: kr-dove-bullet-aoe-fx
description: 给《王国保卫战 Dove 版》的弹丸加"命中后范围伤害 / 落地地面特效 / 真实伤害"的薄包装范式——不改引擎、不复制基脚本。适用：自定义塔或英雄的子弹要做爆炸 AOE（`bullet.damage_radius` 基脚本根本不消费）、特殊弹要转真实伤害（DAMAGE_TRUE）、命中点要留地面印记（如兵营塔「火箭枪手」的 floor fx）、以及"每 N 发 / 每 N 轮触发一次强化弹"这类计数被动（粒度由调用点在循环内/外决定）。含基脚本薄包装写法、伤害入队口径、暴击污染坑、常驻图集核查、离线断言配方。触发词：子弹爆炸、弹丸范围伤害、damage_radius 无效、真实伤害、DAMAGE_TRUE、floor_fx 地面印记、瞄准靶心、特殊弹、每N发触发。
agent_created: true
---

# Dove 弹丸：范围伤害 / 真实伤害 / 落地特效

## 核心事实（先别急着改引擎）

- **`bullet.damage_radius` 不是通用的**：`all/components.lua:942` 只是组件默认值 0。真正消费它的只有写了这段逻辑的弹丸脚本（`all/scripts.lua:3136` 导弹、`:4236`、`:8146` 等）。基模板 **`scripts.shotgun.update`（`all/scripts.lua:3929`）完全不看 damage_radius** → 继承它的弹丸（含多数英雄枪弹、箭矢）写这个字段等于没写。**不要**去改引擎脚本，用薄包装。
- **真实伤害**：`all/constants.lua:108 DAMAGE_TRUE = 1`（独立位，与其它类型不重叠）。`U.calc_protection`（`all/utils.lua:1984`）`band(dt, DAMAGE_TRUE) ~= 0 → protection = 0` ⇒ 无视护甲与魔抗；`predict_damage` 得 `value * damage_factor`。伤害数字样式走 `health.lua:112` 第 15 档。**免疫按位判**（`health.lua:655`）→ 真实伤害不吃「物理免疫」这类分组免疫，只吃 `DAMAGE_ALL_TYPES`。
- 单发改类型是安全的：每次开火都是 `E:create_entity(tpl)` 新实例，改实例字段不会污染后续子弹（`level_up` 那类写模板才是全局的）。

## 从零做一枚自定义弹丸：继承哪个模板（2026-11-07 `refinery_mecha` 实证）

症状：**「子弹没有」** —— 塔/单位有射击动作，场上什么都不飞，也不报错。

- ⭐⭐ **`RT(id, "bullet")` 是陷阱**：`all/templates.lua:220-223` 的 `bullet` 只有组件
  （`bullet`+`pos`+`render`+`sound_events`+`main_script`），**没有 `main_script.update`**
  ⇒ 实体插进 store 后不走不动、不结算、不回收（`main_script.insert/update` 默认 nil）。
  每条弹道都要么继承本体已有实现（`arrow` / `fireball` / `shotgun` / 英雄专属脚本），
  要么自己给 `main_script.update`。**最省事 = `RT(id, "arrow")`**：自带 `insert`（算抛物线初速
  `SU.initial_parabola_speed`）、`update`（飞行 + 命中判定 + `SU.create_bullet_damage` + `hit_fx` + 自删）。
- ⭐⭐ **`arrow` 的 sprite 是 `animated = false`**（`all/templates.lua:237`，本体箭矢都是静态帧）。
  想用 `prefix`+`name` 播动画，必须显式 `sp.animated = true`，否则 render 把 `name`（如 `"idle"`）
  当**帧名**去查图集 → 查不到 → `EMPTY_LINK` → 弹丸隐形（且只 log 一次）。
- ⭐⭐ **动画精灵必须给 `sp.ts`**：`render.lua:436` `t = (ts - s.ts + s.time_offset) * fps`，
  `s.ts` 为 nil 直接崩；而 `scripts.arrow.insert` 只设 `bullet.ts`（弹道时间），**不碰 sprite.ts**。
  做法：自己包一层 insert——
  `local ok = scripts.arrow.insert(this, store); local s = this.render.sprites[1]; s.ts = store.tick_ts; s.runs = 0; return ok`。
  （同款坑见切换特效：`E:create_entity("fx_*")` 后不设 `sp.ts` ⇒ 当帧判定播完被删 = 一闪。）
- ⭐⭐⭐ **`bullet.flight_time` 有硬下限：小于 2 个 tick 就是「零伤害」**。
  `scripts.arrow.update` 里先算 `local expected_stop_time = b.ts + b.flight_time - store.tick_length`，
  再 `while store.tick_ts <= expected_stop_time do coroutine.yield(); ...移动... end`。
  `flight_time` 低于 2 个 tick（30fps 下 ≈ 0.067s）时这个循环**一帧都不跑** ⇒ `this_pos` 停在 `b.from`
  ⇒ 后面的命中判定 `dist2(this_pos, target_pos) < hit_distance² * 1.44` 必失败
  ⇒ **不结算、不报错、场上什么都没有**。想要「瞬发」也必须给 ≥ 0.1s（约 3 帧）。
  探针会以 `#store.damage_queue == 0` 的形式抓到它，别误判成「伤害接口写错了」。
- ⭐ `bullet.hit_fx` / `hit_fx_air` / `hit_decal` 必须指向**已注册**的模板：
  `arrow.update` 里是 `E:create_entity(b.hit_fx)`，模板不存在 → `quickcopy(nil)` 在
  `entity_db.lua:10` 崩（不是静默）。fx 骨架 `RT(id,"fx")` = `pos`+`render`+`timed.runs = 1`，播一遍自删，
  自带 `animated`，命中处由 `arrow.update` 负责设 `sprite.ts`。

离线验收（`probe_r3.lua` 同款）：直接**跑协程**——造 `store = {tick_ts, tick_length = 1/30, entities, damage_queue = {}}`，
`bullet.main_script.insert(bullet, store)` → `coroutine.create(bullet.main_script.update)` → 每帧 `tick_ts += 1/30`
再 resume，断言：`sprite.ts == 0`、`bullet.speed.x ~= 0`、`pos` 前进了、协程 `dead`（不残留）、
`#store.damage_queue >= 1`（`queue_damage` 是 `scripts.lua` 的**局部**函数，桩全局无效）、
`simulation.queue_insert_entity` 收集器里出现 `hit_fx` 实体且 `sprite.ts` 非 nil。

## 多发齐射 / 自定义攻击表现：挂 `attack.side_effect`（2026-11-07 `refinery_mecha` 实证）

需求：单位一次打 4 发（IM 暴风装甲 `missiles = 4`）、或攻击是「喷一条火舌」而不是「抛一枚弹」。

- 引擎的攻击循环 `SU.y_soldier_do_ranged_attack`（`all/script_utils.lua:1783`）**一次只发一枚**。
  不用重写循环（重写会丢掉索敌/朝向/移动中攻击/冷却），挂 `side_effect` 就行：
  ```lua
  a.side_effect = function(this, store, attack, target) ... end
  ```
  调用点在 `E:create_entity(attack.bullet)` **之前**（`script_utils.lua:1829-1831`）
  ⇒ 你在这里排的实体先入队、引擎那枚后入队；伤害归属与 `xp_dest_id` 仍由引擎那枚结算。
- `attack` 是**实例**的 `this.ranged.attacks[n]`（`E:create_entity` 走 quickcopy 深拷贝）
  ⇒ 在这里改 `attack.animation` 只影响这一只 ⇒ 多炮管交替（`shoot_left` ↔ `shoot_right`）直接这么写。
- 补发的子弹要手工填全（照抄引擎那段，少一个就静默不结算）：
  `from` / `to`（含 `target.unit.hit_offset`）、`target_id`、`source_id`、`xp_dest_id`、
  `level`、`damage_factor`、`damage_min/max + this.unit.damage_buff`、`mod`，
  最后 `simulation:queue_insert_entity(e)`。
- 多目标分摊用 `U.find_enemies_in_range(store, origin, min, max, flags, bans)`，
  返回**数组或 nil**（`all/seek.lua:142` `return count ~= 0 and result or nil`），必须判 nil；
  离线探针里这个函数离不了 seek 网格，直接调会 `attempt to index upvalue 'id_arrays'` ⇒ 桩掉它。

## 需要「长火舌」时：先用本体喷火器的现成素材，别自己拼（2026-11-07 更正）

⚠ 本条优先于下面的「铺火团」方案。**KR1 本体就有一条真正的长火舌**：

- 模板 `fx_tower_flamespitter_flame`（`kr1/game_templates.lua:4901`，矮人喷火器塔的火焰）
- prefix `dwarven_flamespitter_tower_flamethrower_fx`，40 帧按动画拆成
  **in(1..5 生长) / loop(6..17 持续) / out(18..41 消散)**（41 是 alias 回已有帧）
- 画布 1051×471，**火舌朝左（喷口在右端）**；锚点算出来是 `(0.520, 0.488)`
- 图集 `go_towers_group13` 在 `game.required_textures`（`all/game.lua:47`）**常驻**
  ⇒ 插件直接引用，不用 `required_textures`、不用防卸载
- ⭐ 本体模板写 `timed.runs = INT_32_MAX`（关掉 fx 骨架默认的「播完自删」），
  生命周期全交给脚本 ⇒ 自己按 `in → loop → out → queue_remove_entity` 的状态机推进
- ⚠ `spray_set_anim` 改 `sp.name` 时必须**同时把 `sp.ts` 对齐当前 tick**，
  否则新动画按 `(ts - s.ts) * fps` 一上来就是「已播完」= 看不见
- ⚠ 连续攻击复用同一条火舌（只更新 pos/scale/flip_x 并续命），但 **out 阶段不要复用**，
  否则会出现「正在消散的火舌突然又被点燃」

裁这套帧看图时务必注意 KRAB 的坐标基准坑（见技能 `kr-dove-cross-level-resources`
「quad/trim/size 的基准是 a_size」）—— 不乘比例会读成碎片。

## 没有现成美术时：把火团铺成火舌（2026-11-07 实证，兜底方案）

IM 那条长火焰是 Unity `ParticleSystem` 生成的，tk2d 图集里只有单个火团
（`RicochetRangeAttackBehaviourWithReloadAndProjectile.OnProjectileFired` 里就是 `ParticleSystem.Instance.Spawn`）。

替代做法（2D 常规）：拿火团沿「喷口 → 目标」铺 N 个 —
位置等距（间距 ≈ 火团直径）、`time_offset` 逐级变负做出「喷出去」的推进感、
`scale` 两端递增做扩散。7~9 个就能糊成一条连续火舌。

⚠ **判断某组帧是不是「长火舌」，必须把帧烘出来看图**，帧数与命名会骗人：
`mecha_gunslinger_fire_particle_group`(1..7) + `_group_end`(8..13) 看着像「喷射 + 收火」，
实际是一串小火团。看图 30 秒，比后面改三轮便宜。

## 跟踪导弹 / 命中分裂：直接抄本体「龙息导弹」（2026-11-07 实证）

本体现成一套，别自己写：**`tower_bfg` 的 missile 技能**（i18n `TOWER_BFG_MISSILE_NAME_*` = 龙息导弹）。

- 模板骨架：`RT(id, "bullet")` + `main_script.insert/update = scripts.missile.insert/update`
  （`all/scripts.lua:3174`）。**不要用 arrow**（arrow 是直线 + 固定 flight_time，不会拐弯）。
- 参数（`kr1/engineer_towers.lua:131 missile_bfg` 原样）：
  ```lua
  bullet.min_speed = 300          bullet.max_speed = 450
  bullet.turn_speed = 10 * math.pi/180 * 30     -- 每帧转向上限
  bullet.acceleration_factor = 0.1
  bullet.retarget_range = 1e99    -- 目标死了自动换最近敌人 = 「绝对不会失误」
  bullet.damage_radius / damage_flags = F_AREA  -- 命中点小范围溅射
  ```
- ⭐⭐ **命中分裂就挂在 `main_script.remove`**（`kr1/tower_scripts.lua:4366`）：
  ```lua
  main_script.remove = function(this, store)
      local base_r = V.angleTo(this.bullet.speed.x, this.bullet.speed.y)
      for i = 1, 3 do
          local m = E:create_entity(SPLIT_ID)
          m.render.sprites[1].r = base_r + i * math.pi * 2 / 3   -- 120° 均匀散开
          m.pos = V.clone(this.pos)
          m.bullet.damage_min/max = this.bullet.damage_min/max / 3
          m.bullet.from = V.clone(this.pos); m.bullet.target_id = ...; m.bullet.source_id = ...
          m.bullet.to = pos + (cos r, sin r) * 100
          simulation:queue_insert_entity(m)
      end
      return true      -- 返回 true 才放行删除（all/systems/main_script.lua:98 on_remove）
  end
  ```
- ⚠⚠ **`scripts.missile.update` 写死 `U.animation_start_default(this, "flying", ...)`**
  ⇒ 弹丸 sprite 的 `name` 必须是 `flying`，动画键 `<prefix>_flying` 必须存在（烘焙脚本常生成 `_fly`，
  要在插件入口补 `register_animations` 别名），否则**飞行中查不到帧 = 隐形**。
- ⚠ **`scripts.missile.insert` 直接 `E:create_entity(b.particles_name)`**，
  `particles_name` 为 nil 会在 `entity_db.lua:10 quickcopy(nil)` 崩 ⇒ 包一层 `if b.particles_name then`。
- ⚠ 分裂弹模板要 `main_script.remove = nil`，否则子弹出一次也分裂，一枚变 9 枚。
- 「分裂」在本体是**额外伤害**（主弹不减）。想要总伤害守恒，自己乘比例再除 N。

## 薄包装写法（模板级，只影响这一枚弹丸）

```lua
-- 模板里：tt.main_script.update = scripts.my_bullet.update
scripts.my_bullet = {}

function scripts.my_bullet.update(this, store)
    local b = this.bullet
    local radius = b.damage_radius

    if not (radius and radius > 0) then
        return scripts.shotgun.update(this, store)   -- ⚠ 动态查表调用，单测才能换哨兵
    end

    local primary_id = b.target_id
    local impact = V.vclone(b.to)
    local dmin, dmax = b.damage_min, b.damage_max   -- 落点前快照

    scripts.shotgun.update(this, store)             -- 飞行 + 主目标直击 + mod + 暴击 全交给基脚本

    local primary = store.entities[primary_id]      -- 与基脚本同口径判命中
    if not (primary and primary.health and not primary.health.dead) then return end

    b.damage_min, b.damage_max = dmin, dmax         -- 复位：否则基脚本的暴击改分会污染爆炸数值

    local enemies = U.find_enemies_in_range_filter_off(impact, radius,
        b.damage_flags, bit.bor(b.damage_bans, F_FLYING))   -- 禁飞行传第 4 参

    if enemies then
        for i = 1, #enemies do
            local e = enemies[i]
            if e.id ~= primary_id then             -- 排除主目标，避免直击/爆炸双算
                queue_damage(store, SU.create_bullet_damage_without_pops(b, e.id, this.id))
            end
        end
    end

    if E:get_template(FLOOR_FX) and band(primary.vis.flags, F_CLIFF) == 0 then
        local fx = E:create_entity(FLOOR_FX)
        fx.pos.x, fx.pos.y = impact.x, impact.y
        fx.render.sprites[1].ts = store.tick_ts
        queue_insert(store, fx)
    end
end
```

`queue_damage` / `queue_insert` 在插件里自己写两行（它们不是 utils 的公开接口）：
`store.damage_queue[#store.damage_queue + 1] = d`（引擎每帧末交换处理）/ `simulation:queue_insert_entity(e)`。
**不要**自己 `queue_remove` 弹丸（基脚本已经做了）。

## 坑清单

1. **命中判定**：基脚本内部的 `target` 变量拿不到。用"基脚本返回后主目标是否仍存活"近似；目标瞬移/被 `F_RANGED` 禁标时会误判为命中，影响可忽略（弹丸本来就落在那儿）。
2. **伤害数值污染**：基脚本里的 `archer_precision` 暴击会改 `b.damage_min/max`（`all/scripts.lua:3973`）→ 爆炸必须用落点前快照覆盖回去，否则"暴击的那一发爆炸也变大"。
3. **AOE 不打伤害数字**：`SU.create_bullet_damage_without_pops` 故意清掉 pop（引擎 AOE 惯例，避免刷屏）。要数字就自己 `E.assign_damage`。
4. **`find_enemies_in_range_filter_off(origin, range, flags, bans)`**：`flags` 比 `e.vis.bans`、`bans` 比 `e.vis.flags` → **禁飞行把 `F_FLYING` 传第 4 参**。内部 `enemy_filter_simple` 还要求 `nav_path` 有效（离线单测必须打桩）。
5. **地面印记的帧归属要先查**：插件要用某帧前，先 `grep -la "<帧前缀>" _assets/kr1-desktop/images/fullhd/go_*.luac` 定位图集组。**在 `all/game.lua:30-63` 的常驻组里（`go_decals`/`go_enemies_common`/`go_editor`/`go_towers_group1..25`/`go_stage128`/`tower_holders`）就不用管**；否则得走 `required_textures`（游戏本体图集不能走 plugin 通道，见技能 `kr-dove-cross-level-resources`）。已验证：`rocket_gunners_tower_hit_fx_floor_0001..0025`（火箭枪手飞行普攻地面印记）在常驻 `go_towers_group19`。
6. **计数被动的「粒度」由调用点位置决定，不在计数器内部**：计数函数只认"被调用了几次"（`this._xxx = {a=0, b=0}`，**跨连发/跨目标不清零**；"每 N 次之后的下一发"= 周期 **N+1**，并给 `period < 1` 兜底，配置填 0 = 每次触发）。所以"每发"还是"每轮"完全取决于把 `next()` **放在哪**：
   - **每发** → 调用写在 `for si = 1, <连发数> do` **循环体内**（johnny_deadeye 的**霰弹**就是这样：每 4 发后的那 1 发 ×1.5 + 爆炸）。
   - **每整轮普攻** → 调用提到循环**之前**存局部 bool（`local round = next(this, "revolver")`），循环内 `if round then` → **该轮所有子弹一起生效**（johnny_deadeye 的**左轮**：攒满那轮六发全部转真实伤害 ×1.4）。
   ⚠ 同一个 `next()` 两种模式共用、粒度不同时，**务先把粒度写进注释**（这里踩过：先按每发实现、被用户否掉"左轮应该是五个整轮普攻"）。
   - 离线断言补一段**源码结构断言**（`io.open('mods/local/.../hero_scripts.lua')` + `find(..., true)` 比对位置）：断言"左轮调用出现在其 `for` 行之前"、"霰弹调用出现在其 `for` 行之后"、"调用各只出现 1 次"。比跑协程看行为省事、且直击粒度这个要害。
   - 阈值选成"连发数 − 1"就能让**每发**口径的特殊弹稳定落在每轮最后一发（左轮 6→5、霰弹 5→4）。

## 离线断言配方（不需要开游戏）

用技能 `kr-dove-offline-lua-harness` 的 `run_lua.py`。要点：

- 想只测包装层：**把 `scripts.shotgun.update` 换成哨兵**（记录调用次数，可选模拟暴击改 `b.damage_min/max`）。这要求包装里是 `scripts.shotgun.update(...)` 动态查表 —— 写成 local 捕获就测不了。
- 把 `U.find_enemies_in_range_filter_off` 换成**同语义桩**（`U.is_inside_ellipse` + `band(vis.bans, flags)`/`band(vis.flags, bans)` 过滤），同时**记录传参**断言半径/flags/bans/中心点。
- 把 `simulation.queue_insert_entity` 换成收集器，断言特效实体数量、`pos`、`render.sprites[1].name`（比 `template_name` 可靠）、`ts`、`scale`。
- 造几个敌人：主目标（在落点）、近处地面（应中）、远处地面（不应中）、近处飞行（不应中）；再跑一遍"主目标已死""主目标在悬崖""半径改小""缩放改成 2"的变体。
- 计数逻辑记得**挂到 script 表上**（`scripts.<name>.fn`，文件里再 `local fn = scripts.<name>.fn`），否则 local 函数无法断言。参考实现与 34 项断言：`.workbuddy/verify_deadeye_bullseye.lua`（工程 johnny_deadeye）。
