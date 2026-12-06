---
name: kr-dove-damage-internals
description: 《王国保卫战 Dove 版》伤害管线的真相与写伤害的正确姿势：造伤害只能写 store.damage_queue（但 swapper 每帧 clear ⇒ 时机错了永不结算且零报错）、实际伤害只在 health.on_damage_applied（d.value 面板值 / d.damage_applied 结算值）、击杀判定用 band(d.damage_result, DR_KILL)、子弹伤害按塔统计要自己打 d.sdc_tower_id、共享/转移伤害在 on_damage_applied 里回写队列、手搓 damage 时 damage_type=nil 会覆盖默认 DAMAGE_TRUE、秒杀走 DAMAGE_INSTAKILL 而不是 attacks[n].instakill、降甲只有 SU.armor_dec 是真的且 Boss armor_resilience 会减半、叠层只能单实例原地更新。触发词：伤害不生效、写了 damage_queue 没掉血、统计伤害、按塔算伤害、击杀归属、秒杀无效、降甲无效、破甲、伤害被闪避、AOE 可以闪、叠层残留、mod 不消失。
agent_created: true
---

# Dove 伤害管线（kr-dove-damage-internals）

---

## 1. 造伤害：只能进 `store.damage_queue`，但**时机**是命门 ⭐⭐⭐⭐⭐

```lua
-- 引擎每帧：damage_queue 结算 → 然后 swapper 清空（all/health.lua:645 附近）
store.damage_queue[#store.damage_queue + 1] = dmg_entity
```

- 在**结算前**（例如另一个实体的 `on_update`、`main_script.update` 的当帧开头）写进去 ⇒ 正常结算。
- 在**结算后**写进去 ⇒ 被 clear 掉，**永不结算、零报错**。这是「我明明写进去了敌人不掉血」的唯一原因。
- ⇒ 判据不能看「队列里有没有」，必须**跑真 `health:on_update` 比较 hp 前后差值**。

```lua
local d = E:create_entity("damage")
d.damage_type = DAMAGE_PHYSICAL or rawget(_G, "DAMAGE_TRUE")  -- ★ 见 §6
d.value       = 100
d.source_id   = self.id
d.damage_result = DR_NONE
store.damage_queue[#store.damage_queue + 1] = d
```

---

## 1.5 `health.on_damage` 回调的返回值：**truthy = 放行，nil/false = 挡掉** ⭐⭐⭐⭐⭐

`all/systems/health.lua:657` 的闸门（极易读反，2026-11-02 天行者哨所实测踩坑）：

```lua
if not (h.dead or band(h.immune_to, d.damage_type) ~= 0 or h.ignore_damage
        or h.on_damage and not h.on_damage(e, store, d)) then
    -- 结算伤害
end
```

- `on_damage` 返回 **nil（或 false）** ⇒ `not nil` = true ⇒ 整条命中 ⇒ **伤害被跳过**。
- 返回 **truthy（习惯写 `return true`）** ⇒ 放行结算。
- 引擎自己的包装器 `all/utils.lua:3307 update_on_damage` 同口径：无处理器 `return true`，任一处理器返回 false 即整体挡下。原版用法见 `scripts.soldier_blade.on_damage`（ Kr1 剑圣格挡挡刀才返回 false）。
- ⚠ 直觉陷阱：「回调」直觉是「返回 nil = 不干预」——在这里**恰恰相反**，nil = 拦截。反射/反伤类逻辑每条路径都要 `return true`，漏一条就把单位写成免伤。
- 离线探针测不出这个 bug：直接调回调只看返回值/队列，不走引擎闸门 ⇒ 必须在游戏里挨一刀验证。

---

## 2. 「真正扣了多少」只看 `health.on_damage_applied`

| 字段 | 含义 |
|---|---|
| `d.value` | 面板/请求值（会被护甲、闪避、抗性改） |
| `d.damage_applied` | **实际结算值** |
| `d.damage_result` | 结果位掩码（`DR_KILL` / `DR_DODGE` / …） |

- 该函数是**点号定义** ⇒ HOOK 写 `HOOK(H, "on_damage_applied", function(next, store, d, e) ... end)`。
- ⚠ 秒杀 / 吞噬类是**整条血**，按比例算收益（吸血、金币）必须把这些排除，否则一刀回满。
- 击杀归属判 `band(d.damage_result, DR_KILL)`，**别判「现在 hp ≤ 0」**（同一帧多个伤害、复活、无敌都会骗你）。

---

## 3. 按「哪座塔/哪个来源」统计

`d.source_id` 是**子弹实体 id**，不是塔 id。想按塔统计：在命中点打标

```lua
d.sdc_tower_id = b.source_id   -- b 是子弹实体
```

（子弹的 `source_id` 才是塔/施法者。）

---

## 4. 共享 / 转移伤害

在 `on_damage_applied` 里**回写** `store.damage_queue` 是安全的：此时队列正在处理，写进去的会在**下一帧**结算，天然防套娃（不会无限递归）。
⚠ 但要知道它「慢一帧」，做「同帧同步扣血」的联动会算错。

---

## 5. AOE 会被闪避（很多人不知道）

范围伤害**不走** `SU.unit_dodges` 的单体判定路径，反过来：引擎里 `create_bullet_damage_without_pops` 生成的 AOE 伤害**可以被闪避**，表现为「有的怪一点血都不掉」。

要写「必中 AOE」的做法（`kr-dove-bullet-aoe-fx` 里有完整版）：

```lua
HOOK(SU, "create_bullet_damage_without_pops*", function(next, ...) ... end)  -- 按 damage_radius > 0 打标
HOOK(H, "on_update", ...)  -- 扫 damage_queue，命中已打标的令 d.value = 0，自己去 apply
```

---

## 6. 手搓 `damage` 实体的雷

- `damage_type = nil` **会覆盖模板默认的 `DAMAGE_TRUE`**（不是「保持默认」）⇒ 物理伤害莫名变成真实/反之。写 `d.damage_type = X or rawget(_G, "DAMAGE_TRUE")`。
- 敌人 `armor` / `magic_armor` 是 **0~1 比例**（填 `40` = 免疫），不是百分数。
- 秒杀：`attacks[n].instakill` 是**死字段**（无人消费）⇒ 必须 `damage_type = DAMAGE_INSTAKILL` + `d.pop = {"pop_instakill"}`。
- 多段近战按 `melee.order` 遍历，**首个满足条件即 return** ⇒ 想优先打有甲目标要写 `{3,2,1}` 这种倒序。
- `mod_on_kill` 没有消费点 ⇒ 击杀奖励自己轮询 `track_kills`。

---

## 7. 降甲 / 破甲

- 只有 `SU.armor_dec` 是真的（改 `armor`/`magic_armor` 字段）。
- Boss 有 `armor_resilience = 0.5` ⇒ 降甲效果**减半**，算数值时先乘。
- 别直接写 `enemy.health.armor = 0` 后忘了恢复：眩晕结束/来源消失时要还原，否则永久零甲。

---

## 8. 叠层（buff/debuff）只能「单实例原地更新」

- `insert` 先于 `remove` 执行 ⇒ 同一目标第二个同 `resets_same` 的 mod 会被**拒绝**，于是旧的到期移除、新的没生效 ⇒ **永久残留**或直接消失。
- 正确做法：先找现有实例，命中就**原地改 `duration`/`value`**，不要再 insert。
- 遍历 `store.entities` 时**不要边遍历边插新键**（`pairs` 迭代中插键 = UB）⇒ 先收集到数组再应用。

---

## 9. 验证要点

- 「伤害生效」的断言必须跑真 `health:on_update`（或直接调 `H:on_update(store)`）比 hp 差值，**不能**只断言队列里有元素。
- 「不该扣血」类断言注意别被 cap/clamp 抹平（例如 `hp_max` clamp 会让「多扣了」看起来正常）。
- 相关技能：`kr-dove-bullet-aoe-fx`（弹丸 AOE/落地特效）、`kr-dove-tower-port`（damage_hooks 条件加伤）、`kr-dove-offline-lua-harness`（离线跑真 health）。

## 真伤（DAMAGE_TRUE）= 完全无视护甲

- 常量是**位掩码**：`DAMAGE_TRUE=1 / PHYSICAL=2 / MAGICAL=4 / EXPLOSION=8 / RUDE=128 ...`
  （all/constants.lua:108 起）。别按「0=物理、1=魔法」这种顺序猜。
- 结算口径在 `U.calc_protection`（all/utils.lua:1962-1990）：`band(dtype, DAMAGE_TRUE) ~= 0`
  ⇒ `protection = 0`，即伤害原值落地。`DAMAGE_DISINTEGRATE` 也是 0。
- 所以「改成真实伤害」时 `d.reduce_armor` 完全无用 —— 别再跟着写破甲参数，
  也顺手把配置里的「破甲」键删掉（否则玩家调了没反应 = 死开关）。

## 秒杀（DAMAGE_INSTAKILL）与「不可秒杀目标」的判定

- `U.predict_damage`（all/utils.lua:2004）对 `DAMAGE_INSTAKILL / DAMAGE_EAT` 是**特例分支**：
  返回 `hp_max * (1 - health.instakill_resistance)`（damage_factor>1 时再乘），
  **根本不看 d.value、也不走 calc_protection**。⇒ 对 res=0 的 boss 就是一击打满 hp_max。
- 本体判定「这目标不该被秒杀」的正式口径（kr1/tower_scripts.lua:458）：
  `band(e.vis.flags, F_BOSS) ~= 0 or band(e.vis.bans, F_INSTAKILL) ~= 0`。
  `F_MINIBOSS = F_BOSS`（all/constants.lua:294-296 同一个位），判一次即覆盖 miniboss。
  kr1/enemies.lua 里大量敌人用 `tt.vis.bans = bor(F_INSTAKILL, ...)` 免秒杀。
- 完整集合还应加两道引擎闸门：`band(h.immune_to, DAMAGE_INSTAKILL) ~= 0`
  （health.lua:656 直接挡掉伤害）和 `h.instakill_resistance >= 1`（predict_damage 算 0）。
  ⚠ `0 < r < 1` 是**部分抗性**，本体照常打 `(1-r)*hp_max`，别误判成「不可秒杀」。
- 给这类目标做「替代伤害」时用 `DAMAGE_TRUE`（真伤 protection=0），别用物理：
  boss 常带 0.6 护甲，会把小百分比削掉一大半。伤害 = `max(1, floor(hp_max*pct/100+0.5))`。
- 若技能带「处决前摇」的定身 / `health.ignore_damage` 无敌 / 藏血条，**不可秒杀目标
  必须整段跳过**：`ignore_damage` 是全局闸门，会让其他塔在这段时间完全打不动 boss。
  收尾的 `SU.stun_dec` 只在真的 `stun_inc` 过时调用，否则 stun_count 被减成负数。
