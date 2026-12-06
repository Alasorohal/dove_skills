# Dove 插件开发技能包

**20 个技能，约 11.3k 行踩坑记录 + 23 个脚本**，外加 `memory/` 下的项目级长期约定。
**纯 Markdown + Python，离线可读、可直接跑**，不依赖任何特定工具。

> 最近一次大更新：**2026-12-06**（对齐本体 2.1.2.0）。上一版是 2026-10-22 的 15 技能快照，缺 `kr-dove-engine-hard-rules` / `kr-dove-damage-internals` / `kr-dove-hero-patch` / `kr-dove-plugin-delivery` / `kr-dove-hero-stats-bulk-add` 五个。

| 我想…… | 去哪 |
|---|---|
| 查某个功能怎么做 | 第三节的分层表，找到对应 `SKILL.md` |
| 先搞清"写插件前必须知道什么" | `kr-dove-engine-hard-rules`（661 行，按症状速查） |
| 查这条规则/坑的来历 | 约定里留的索引，再翻历史开发日志（按日期） |
| 跑校验、生成、拆图 | 第四节的脚本速查 |
| 只想看"绝对不能犯的错" | 第七节 |

> 包里还留着 `sync_skills.py` 和 `SKILL.md` 头部的 `agent_created` 这类痕迹，是导出时带出来的。别人的机器上没有对应环境，**一律可以忽略** —— 见第零节。

---

## 零、如果你不用 WorkBuddy（先读这段）

这一包**不依赖任何特定助手或工具**：

- 20 个目录就是普通文件夹，每个里面一个 `SKILL.md`（纯 Markdown），有的带 `scripts/`（纯 Python）。
- `SKILL.md` 开头的 `---` 块（`name` / `description` / `agent_created`）是给助手做「什么时候该读我」的匹配用的。**人读直接跳过它，从下面的 H1 标题开始看**，正文没有任何工具绑定。
- 脚本只要求 `python3`；离线跑引擎那个（`run_lua.py`）额外要游戏自带的 `lua51.dll` 和 `lupa` 包，属可选项。
- **不需要安装、不需要联网同步**：所有内容已经在这里了。`sync_skills.py` 只对"手里有源技能库副本的人"有意义，其他人当它不存在即可；`memory/` 下的约定同理，是自带的副本。
- 唯一跟工具有关的信息是 `memory/README.md` 末尾那个「8000 字符」附录（某个助手读文件的上限）。用别的工具可以忽略。

## 一、这目录是什么，不是什么

- **是**：可离线查阅的踩坑记录 + 能直接跑的校验脚本。
- **不是**：游戏插件。`mods/` 根本不在插件扫描路径上 —— `plugin/all/plugin_paths.lua:6`
  写的是 `LOCAL_PLUGINS_DIR = "plugins"`（指向 AppData 的 `plugins/`），所以放这里不会被加载，也不刷 log。
  （即便误放进扫描目录，`list_plugin_entries`（同文件 `:95-117`）遇到没有 `config.lua` 的目录只会
  `log.error("跳过不是插件的目录")`；真正 `error()` 的只有「缺 entry 字段」和「目录名 ≠ entry」两种。）

## 二、路径约定

脚本**不写死绝对路径**，一律「自动探测工程根 + 环境变量覆盖」：

| 占位符 | 含义 |
|---|---|
| `<工作区>` | 各版本 KR 目录的父目录，例如 `D:\游戏`（同级的 `Kingdom Rush Genesis`、`base` 都在这层） |
| `<Dove工程>` | `<工作区>\王国保卫战Dove版`（工程根；游戏本体在其下 `KingdomRushDove/`） |
| `<技能包>` | `<Dove工程>\mods\dove_skills`（**注意：不在 `KingdomRushDove/` 里**） |
| `<插件dev源>` | `<Dove工程>\mods\local`（**唯一**插件开发源，其余 mods 子目录都是成品/历史） |

探测逻辑：从脚本所在目录向上最多 12 层，找**含 `KingdomRushDove` 子目录**的那一层。
所以放在工程内零配置即用；挪到工程外（比如本包单独放着）则需设环境变量：

| 变量 | 默认 | 用途 |
|---|---|---|
| `KR_DOVE_PROJECT` | 自动探测 | 指 `<Dove工程>`，探测失败时必设 |
| `KR_DOVE_SKILLS` | `<Dove工程>\mods\dove_skills` | 技能库真源，`sync_skills.py` 用 |
| `KR6_SRC` | `<工作区>\Kingdom Rush Genesis` | KR6 素材/模板源码根 |
| `MAGICK` | `D:\app\ImageMagick-7.1.2-Q16-HDRI\magick.exe` | 图集拆图用 |

> ⚠ Python 不认 Git Bash 的 `/c/...` 风格 —— 传路径一律用 `C:/...`，否则 `FileNotFoundError`。

## 三、20 个技能（按工作流分层）

| 技能 | 层 | 干什么 | 规模 |
|---|---|---|---|
| `kr-remaster-bytecode-decompile` | 取数 | 反编译 KR1/KR2/KR4 的 LuaJIT 字节码；先判 `\x1bLJ` 文件头（KR6 是明文，别反编译） | 119 行 |
| `kr-dove-enemy-data` | 取数 | 按关卡号/模板名出敌方单位全字段表 | 79 行 + 1 脚本 |
| `kr-dove-tech-tree-data` | 取数 | 四棵本体科技树的 key / 中文名 / 等级 / 价格 | 129 行 |
| `kr-dove-tower-port` | 移植 | 塔移植全谱：FL 写法、目标 API 签名、`damage_hooks`、蓄力状态机、**价格链路与 `price_fn`** | 2904 行 |
| `kr-dove-kr6-powers-port` | 移植 | KR6/KR5/KR3/KR2 法术迁入 `kr6_powers`；13 法术、四硬差异、音效撞名 | 1422 行 |
| `iron-marines-hero-port` | 移植 | Unity 素材整链移植（UnityPy → ilspycmd → Dove）；mod 叠层真伪 | 392 行 |
| `kr-dove-stage-hero-port` | 移植 | 舞台英雄转局外可选英雄；`room.available` / `resources` 双 scene / 经验三件套 | 117 行 |
| `kr-dove-hero-patch` | 移植 | 本体英雄加强插件（模板按需注册、包协程、幂等、殿堂 i18n） | 532 行 |
| `kr-dove-hero-stats-bulk-add` | 移植 | 聚合型数值插件批量补英雄；面板一致性 / 百分号陷阱 / 安卓 IME | 79 行 + 5 脚本 |
| `kr-dove-tavern-add-unit` | 移植 | 酒馆新增召唤单位的 7 触点 checklist | 64 行 |
| `kr-dove-mobile-tower` | 移植 | 塔改「可点调集、边走边打」；`motion/nav_rally/nav_grid` 三件套 | 487 行 |
| `kr-dove-level-waves` | 关卡 | 波次帧语义、`DELAY_SPREAD`、路径汇入、自绘地图背景四件套 | 502 行 + 6 脚本 |
| `kr-dove-cross-level-resources` | 表现 | 跨关复用模板/特效的强制加载与防卸载；动画键两侧逐字命中 | 406 行 + 3 脚本 |
| `kr-dove-bullet-aoe-fx` | 表现 | 弹丸 AOE / 真实伤害 / 落地印记的薄包装（`damage_radius` 基脚本不消费） | 215 行 |
| `kr-dove-ui-panel` | 表现 | 手写 UI 面板 + 复用 KR6 图集；`scale` vs `size`、GG9View、数字键盘现状 | 1056 行 + 8 脚本 |
| `kr-dove-plugin-config` | 工程 | 配置面板三档划分 + 逐键探针 + **`__config_ui` 声明式面板（2.1.2.0）** | 831 行 |
| `kr-dove-plugin-delivery` | 工程 | 双端同步、版本号、README、**发布层三字段（含 `release_version`）** | 193 行 |
| `kr-dove-offline-lua-harness` | 工程 | 用自带 `lua51.dll` 不开游戏跑真引擎断言 | 968 行 |
| `kr-dove-damage-internals` | 工程 | 伤害管线真相：`damage_queue` 时机、`on_damage_applied`、叠层/秒杀/降甲 | 155 行 |
| `kr-dove-engine-hard-rules` | 工程 | **写插件前必过**：LuaJIT require、E.Load、协程首帧、动画键三层前缀、**2.1.2.0 破坏面表** | 661 行 |

## 四、脚本速查

| 脚本 | 位置 | 跑法 |
|---|---|---|
| `lua_syntax_check.py` | `kr-dove-level-waves/scripts/`（另有副本在 `hero-stats-bulk-add/scripts/`） | `python lua_syntax_check.py <a.lua> [b.lua...]`（**只接单文件**语义：逐个传） |
| `check_path_connections.py` | `kr-dove-level-waves/scripts/` | `python check_path_connections.py <关卡名>` |
| `verify_wave_counts.py` | 同上 | `python verify_wave_counts.py` |
| `verify_level_bg.py` | 同上 | `python verify_level_bg.py <关卡名>`（默认 SHEN_LIN_KONG_DI） |
| `gen_waves_from_design.py` | 同上 | 生成 Tropical_Loop 16 波（写 dev + AppData 两侧） |
| `set_path_node_width.py` | 同上 | 批量改路径节点宽度 |
| `find_level_atlases.py` / `audit_level_resources.py` / `find_sound_group.py` | `kr-dove-cross-level-resources/scripts/` | 查关卡该带哪些图集/音效组、审资源缺口 |
| `check_kr6_frames.py` | `kr-dove-ui-panel/scripts/` | 查帧名是否真存在于 KRAB 图集 |
| `_krab_check.py` / `_krab_list.py` | 同上 | 解析 `.bin` KRAB 索引（离线 love_stub 不加载本体图集，静态 grep 会假阴性） |
| `_gen_kr6_room_atlas.py` / `_kr6_*.py` | 同上 | 图集重烘与面板预览（下划线开头=内部工具） |
| `extract_enemies.py` | `kr-dove-enemy-data/scripts/` | 出第 17/37 关敌方数据 JSON |
| `gen_hero_stats_new.py` / `apply_generated.py` / `verify_runtime.py` / `sync_plugin.py` | `kr-dove-hero-stats-bulk-add/scripts/` | 批量补英雄的生成→插入→离线压测→同步四连 |

> `run_lua.py`、`verify_config_mapping.py`、`compare_plugin_sync.py` 这几个**不在本包内**（属开发者工程工具），
> 需要时去 `<Dove工程>/.dsh/` 或 `mods/dove_skills/kr-dove-plugin-config/scripts/` 取。

## 五、同步脚本（只对维护者有意义）

> 你手上没有"源技能库"的话，**整节跳过** —— 本包内容自足，不需要跑任何同步。

`sync_skills.py` 只处理上面 20 个（白名单写死在 `SKILLS`），**对本目录的 `README.md` / 自身 / 其他技能一概不碰**：

1. 源优先级：`KR_DOVE_SKILLS` → `<Dove工程>/mods/dove_skills` → `%USERPROFILE%/.workbuddy/skills`（可用 `--src` 强制指定）
2. 逐个技能比对源与副本（只比内容，忽略 `__pycache__` / `*.pyc`）
3. 有差异则**先删副本目录、再整体拷贝** ⇒ 源里删掉的附件这里也会消失，不留残骸
4. 源里不存在的技能**跳过并告警**，不删本地副本（防误清空）
5. 拒绝在盘符根目录执行
6. `memory/` **默认不动**（见第六节）；要刷新就用 `--memory <文件>` 显式指定源，`--skip-memory` 保留兼容

新增技能时，把目录名加进 `SKILLS` 白名单即可。

## 六、长期约定（`memory/`）

技能管**怎么做**，约定管**不许怎么做**。冲突时以约定为准：

| 文件 | 内容 | 规模 |
|---|---|---|
| `memory/项目级长期约定.md` | 本工程的引擎硬规则、插件范式、移植口径、**2.1.2.0 破坏面** | ~9.3k 字符 / 105 行 |

**这份是完整的**，拿到手就能读，不用去找什么原件。它由开发者在自己环境里维护，**2026-12-06 已按 2.1.2.0 修订**（修掉两条失效结论 + 补版本破坏面）。

- ⚠ **默认不再自动同步 memory/**：自动源是工程 `.workbuddy/memory/MEMORY.md`（某工具 8000 字符上限的注入版，已压缩到 ~5k），照跑会把这份全量版冲成旧稿。要刷就显式 `--memory <文件>`。
- 逐日日志（数十份 / 1 MB+）**没有复制**：它每天都在长，查证据按关键字去开发者工程里 grep。
- 详见 `memory/README.md`。

## 七、几条最容易忘的硬结论

- **资源声明是 scene 化的**：`resources = {game = {...}, map = {...}}`；扁平 `required_textures` / `screen_map_*` 在 2.1.0.9 后被静默忽略（`all/director.lua:40 resources_of`）。
- **英雄解锁是 `room.available = {mode="level", gen="kr1", level=N}`**；`available_level` 已零消费。三张图（`thumb/portrait/icon_image`）必须显式给，**2.1.2.0 起没有 `from_kr` 号段回落**。
- Mod 加载早于 GUI 类定义 ⇒ `rawget` 前必须 `require("game_gui")`；**绝不** require `all-desktop/screen_map`。
- `db_atlas` 是单表、后加载者覆盖 ⇒ 插件帧名必须独占前缀（现有约定 `kr6p_`）。
- 动画键查不到只 `log.error` 后**渲染成隐形、不崩** ⇒ 只能靠 `check_kr6_frames.py` 提前抓。
- `armor/magic_armor` 在 Dove 是 **0~1 比例**，填 40 会被夹成 1.0 = 完全免疫。
- 所有 CD 都要乘 `tower.cooldown_factor`。
- **回血用 `U.heal(target, amt)`**（`all/utils.lua`，clamp 到 hp_max + 返回实际量 + 播治疗数字；溢疗 `U.heal_with_overflow`）。早年那句「没有 U.heal、直改 health.hp」**已作废**，只在"不想播数字 / 按 hp_max 比例回血"时才直改。
- **价格只有两个出口**：`TU.get_upgrade_price` / `TU.get_power_price`；改价挂 `price_fn`（塔传目标模板、技能传实体），UI 与扣费同源。
- **`sm.numeric_keyboard` 已不在 screen_map**（2.1.1.9 起键盘归启动器）；插件面板走 `IS_ANDROID or FORCE_NUMERIC_KEYBOARD` 或系统 IME（`window:set_responder`）。
