---
name: kr-dove-plugin-delivery
description: 《王国保卫战 Dove 版》插件交付与双端同步的成套做法：dev 源在 mods/local/ 而游戏只认 %APPDATA%/LOVE/kingdom_rush_dove/plugins/（require 走 LOVE 虚拟 FS ⇒ 解析到 AppData 不是 dev）、改一个文件必须两侧都改、版本号升不上去玩家就收不到（管理器用 version_lt 严格大于判定）、AppData 的 config.lua 会带 last_used_at 属正常回写、README 只写玩家内容、打包与版本号由用户定、插件目录名必须等于 config.entry、数值三档与面板两套存储。触发词：插件不更新、玩家收不到更新、改了没生效、双端同步、dev 和游戏里不一致、版本号、readme、打包 zip、compare_plugin_sync。
agent_created: true
---

# 插件交付与双端同步（kr-dove-plugin-delivery）

---

## 1. 两侧目录，都必须改

| 角色 | 路径 |
|---|---|
| dev 源（唯一的编辑对象） | `<工程根>/mods/local/<Plugin>/` |
| 游戏真正加载 | `%APPDATA%/LOVE/kingdom_rush_dove/plugins/<Plugin>/` |
| 管理器存档 | 同上目录的 `<entry>_config.lua`（面板点过「应用」才有） |

- 插件里的 `require("xxx")` 走 **LOVE 虚拟 FS**，解析到 **AppData**，不是 dev ⇒ 只改 dev 等于没改。
- 核对：`python .workbuddy/compare_plugin_sync.py <插件名>`（默认只读，逐文件 MD5）。
  ⚠ 脚本实际在 `.workbuddy/`，按 `AGENTS.md` 里写的路径会 404。
  ⚠ 技能包里另有一份归档副本 `kr-dove-plugin-config/scripts/compare_plugin_sync.py`（2026-10-23 起，DSH 侧用这份、不依赖 `.workbuddy/`）。
  ⚠ `--push` **不做备份**，推之前自己 `cp`。

### 正常出现的 DIFF（别当成漏同步）

- `config.lua`：AppData 侧被管理器重写过 —— 键按字母排序、多一行 `last_used_at`。**推 config 只改 version 那一行**，别整个覆盖（会丢 `last_used_at` 与排序，不影响功能但看着像大改）。
- `<entry>_config.lua`：AppData 侧是面板「应用」后的重写版 —— 多 `__default_config` 快照、注释被抹、键排序。用「逐键比数值」而不是 diff 判断一致性。

---

## 2. 版本号：不升 = 玩家收不到

- 管理器用 `version_lt` **严格大于** 判定可更新 ⇒ 内容改了但版本没升，玩家永远收不到。
- `min_version` 只拦「安装/更新」，**不拦已安装的运行**。
- 版本号可能写在**多处**，改之前 `grep` 一遍：
  ```bash
  grep -rn "1\.0\.6" mods/local/<Plugin>/ "$APPDATA/LOVE/kingdom_rush_dove/plugins/<Plugin>/"
  ```
  常见第二处：`scripts/<plugin>_constants.lua` 的 `XXX.VERSION`。
- **版本号数值由用户定**（这是项目铁律），不要自作主张跳大版本。
- **格式口径（用户 2026-10-30 定）**：统一 **三段 `X.Y.Z`**，禁四段；已有的四段插件不受约束。
  两段号（如 `1.35`、`1.25`）要连格式一起补齐 —— bug 修复按「末位 +1」补成 `1.35.1`、`1.25.1`，
  不是补 `.0`（补 `.0` 版本没动，管理器判不出更新）。
- 同一批插件一起发时，逐个 `+1`，不要顺手统一成同一个号（不同插件各走各的版本线）。

---

## 2.5 发布层：三个可选字段 + 打包排除（2026-12-06 按官方 wiki/更新历史复核）

| 字段 | 作用 | 注意 |
|---|---|---|
| `min_version` | 本体 `version.lua:id` 严格低于它 ⇒ 管理器拒绝下载/更新并弹窗 | 逐段比较（四段也支持）；**只拦安装/更新，不拦已装运行** |
| `branch` | `"master"` 正式 / `"dev"` 预览，服务端两套命名空间（同 entry 互不覆盖） | dev 条目下载量恒 0，评论/点赞/封面沿用 master；⚠ 在配置合并 preserve 键表里（2.1.2.0 = `plugin_manager_view.lua:419`，与 `__default_config`/`key_label_map`/`key_order_list`/`__config_ui` 并列），**别写进 `<entry>_config.lua`** |
| `release_version`（2.1.1.9+） | **仅 dev 生效**：本体正式版 ≥ 该值且 dev 版本高于同名 master 时，服务端测完自动转正（包内 `branch` 改为 `"master"`、擦掉本字段），dev 条目保留 | 不通过就下次重试；省略 = 永不自动转正 |

- **上传打包排除**：`.git/`、`.backup/`、`.tmp/`、`cover.*`、**`.gitignore` 列出的文件/目录**（2.1.1.9+ 新增，别把测试产物写进 `.gitignore` 以外的地方指望自动排除）。
- **dev 上传交互**：先问「转为 master 并上传」还是「继续以 dev 上传」；master 上传才问要不要带 `cover.*`。
- **dev 渠道不压缩**（`41ccb61b` 2026-12-05，只在 master 压缩）⇒ dev 包里是源码，可用来对照玩家环境。
- 插件目录名必须 **逐字等于** `config.entry`，管理器会拒绝加载（不是"可能怪怪的"，是直接拒）。

---

## 3. README 面向玩家

- 只写：玩法、数值、技能、版本日志。
- **不写**：探针、源码行号、设计偏离、内部机制吐槽（这些留在技能与工作日志里）。
- 每次升版本在「版本说明」顶部加一节 `### vX.Y.Z`，写玩家能感知的变化（"修复 MOD 加载失败被自动禁用" 而不是 "修 hero_scripts 索引 nil"）。

---

## 4. 数值三档（决定一个数值写在哪）

| 档 | 放哪 | 例子 |
|---|---|---|
| ① 强度项（玩家可能想调） | 配置面板 + `<entry>_config.lua` | 伤害倍率、冷却 |
| ② 开发期常量（调参用但不给玩家） | `balance` 固定值区 | 内部阈值 |
| ③ 一次性/纯观感 | 模板写死 | 特效偏移 |

配套：改配置 = **六处联动**（模板字面量 / balance `DEFAULTS` / `apply()` / config 三件 / probe / README）。
⚠ 面板默认值取 **balance 字面量**、运行时取 **config.lua** ⇒ 两处会分叉，改一处必须同步另一处。

细节见 `kr-dove-plugin-config`。

---

## 5. 插件骨架的硬约束

- 目录名必须 == `config.entry`，入口文件 = `<entry>.lua` 且 **return table/an object**（通常是 `hook`）；不匹配 = `error()` 直接崩。
- `config.lua`：`by = "作者"`（不是 `author`）、`enabled`、`game_version = {"kr1"}`、`version`、`name`、`desc`、`priority`。
- 入口里用 `hook_utils:new()` + `HOOK(...)`；`hook:init` 只跑一次，`hook.E.load` 每关跑。

---

## 6. 交付 checklist

- [ ] `lua_syntax_check.py` 全通过（dev + AppData 双侧文件都跑）
- [ ] 离线探针 PASS，且**注入原 bug 会 FAIL**（恒真断言=没测）
- [ ] `compare_plugin_sync.py` 逐文件 MD5 一致（剩下的 DIFF 已确认是 `last_used_at` / 面板重写）

- [ ] ⭐ **投放目录 `mods/商店修复版/` 必须一起镜像**：每个插件是「`<entry>/` 目录 + 同名
      `<entry>.zip`」成对存在，是上传用的源。修完 dev / 归档只更新那两处 ⇒ 从投放目录打包上传
      等于继续发旧包。2026-11-13 实测：`boss_bull_king_hero`（1.0.9）与 `boss_crocs_hero`（1.3.8）
      在投放目录里仍是含 `kr1.template_groups` 旧路径的版本，整代落后。
      做法：文件名集合一致时直接整目录镜像（备份 → 逐文件 MD5 覆盖 → 删多余 → 重打 zip →
      回读 zip 核 `version` 与根层 `config.lua`）。投放 zip 与 `mods/local/<entry>/<entry>.zip` 都要重打。

- [ ] 版本号所有出现处都升了

- [ ] ⭐⭐ **多副本先确认哪条才是「发布版本线」，别只认用户给的路径**：2026-12-06 `all_talents_active` 实测——用户给的 `mods/local/` 是**过时旧分支 3.1.x**，正确发布线是 `mods/商店修复版/` 的 **3.21.2**（文件集完全不同：多 native_*/power_*/ui_lifecycle/upgrade_layout，带 `min_version`、category=upgrade、README 版本历史连续）。照 local 改完并上传 = 改错版本，得回滚重传。判断依据：①文件集完整度（旧分支常缺模块）②版本号高低（逐段比，3.21.2 > 3.1.13）③有无 `min_version`/`branch` 等元数据 ④README 版本历史是否延续。拿不准就先只读列差异给用户确认，别直接改+传。
- [ ] ⭐ **多副本场景先对齐 `config.lua` 四字段再谈升位**：`version` / `min_version` / `branch` /
      `release_version` 逐副本列一张表（工作区 dev、AppData、归档、预览版 dev）。dev 侧常年落后
      （历史上只跟了 AppData/归档）——2026-11-13 `boss_bull_king_hero` 实测：dev 两份 `1.0.9` +
      `min_version 2.1.0.4` + 无 `branch`，AppData/归档 `1.1.0` + `2.1.0.9` + `branch="master"`。
      对齐 = 把 dev 拉到**已存在的那个号**（不是新造号，不违反「版本号由用户定」）；
      对齐后四份 `config.lua` 应字节相同（MD5 一致）。
- [ ] ⚠ 从 zip 里读版本号别用 `version = "..."` 裸正则：会先命中 `min_version`，
      把 `2.1.0.4` 当成插件版本号。用 `(?:^|\n)\s*version\s*=` 或先剥掉 `min_version` 行。

- [ ] README 加了 changelog
- [ ] AppData 的 `config.lua` 若曾 `enabled = false`（插件报错自禁用），改回 `true`
- [ ] 备份放在 `.workbuddy/backup/<Plugin>/`（dev）与 `..._appdata/`
- [ ] **打包与发布归用户**：不重建 zip、不分发
- [ ] 交付目录（如 `mods/商店修复版/`）按用户口径来：要「仅目录」时，`cp -r` 后必须
      **清掉插件目录里自带的旧 `<entry>.zip`**（那是历史快照，混进去会被当成最新包）；
      删之前先 `diff -q` 确认与源目录那份字节一致，再 `rm` 副本。

- [ ] ⭐ **交付物必须是「完整插件」**，不是散文件归档：只有 `config.lua` + 改动 lua 的目录
      **不能打包上传**。从 dev 补全套资源时**只补目标里不存在的文件**，目标已有的
      `config.lua` / 改动 lua 一律不覆盖 —— `robocopy /E`、`cp -r` 只比时间大小，
      会把改好的新 config（新字段 + 升好的版本号）盖回旧版，且**不报错**。
      排除 `.git/ .backup/ .tmp/`、`.DS_Store`、插件自带 `<entry>.zip`；**保留 `cover.*`**（上传封面要用）。
      补完必查：入口 `<entry>.lua` 在、config 字段与版本号没被盖、改动 lua 的标记还在、
      补入文件与 dev 逐字节一致、目录内 0 个 zip。
- [ ] **全量 Lua 语法检查会捞到「素材目录下的伪 lua」**：作者有时把数据表片段命名成 `.lua`
      丢在 `_assets/images/`（例：`alien_bug_nest_mod/.../reaperddd.lua`，带 BOM、
      以 `xxx = {` 开头、无 `return`），它不是模块、单独 luac 会 FAIL。删除前判三条：
      ① 全插件 grep 文件名 0 命中；② 无 `enumerate`/`getDirectoryItems` 目录遍历批量加载；
      ③ dev 源原件仍在（可恢复）。三条满足才从**交付包单份**移除，别动 dev 源。
      移除后重跑全量语法检查应 0 failed，并同步更新 README 里的文件数/校验结论。
- [ ] 判定「改动 lua 是否被覆盖」前先搞清**源文件是不是本来就是修复版**：修复若在 dev 做的，
      归档 lua 与 dev 逐字节相同是**预期**，按「相同=被覆盖」会误报。真正该不同的是 config。
- [ ] **整目录推送 AppData（运行区实测）**：config 整份同步时**把 AppData 原 `last_used_at`
      原值写回**；`<entry>_config.lua` 是面板「应用」后的存档，**一律不覆盖**；AppData 独有文件
      （`_dig` 素材、旧 zip、运行区侧垃圾）**只保留不删**。校验面：关键字段 / 改动 lua / 资源
      MD5 / 面板存档未动 / 独有文件数不变，外加运行区侧全量 lua 语法检查。
- [ ] **用户自打的 `<entry>.zip` 上传包要核验**：包内 `config.lua` 在根层（层级 0）、关键字段
      与磁盘归档一致、无嵌套 zip / 垃圾文件（`_write_test.txt` 之类）。核验用 zipfile 读包，
      别只信磁盘状态——打包时间早于最后一次改动就是过时包。
- [ ] ⚠ **`branch="master"` ⇒ `release_version` 成死字段**（服务端只对 dev 生效）：
      自动转正失效、master 直接发正式渠道。字段留无害但脏，删不删由用户定。

---

## 7. 发布渠道字段：`branch` / `release_version` / `min_version`

官方文档：<https://krdovedownload4.crazyspotteddove.top/wiki/plugin_guide>（开发者模式见 `/developer`）。

三个都是 `config.lua` 的**可选元数据字段**，字段名是 `min_version`（**不是 `min_vision`**）。

| 字段 | 管什么 | 谁消费 |
|---|---|---|
| `min_version` | 本体版本 `<` 该值就拒绝**下载/更新** | 客户端 `plugin_manager_view.lua:2294 / 4465 / 2259`；**不拦运行**，加载器全库不读 |
| `branch` | `"master"` 正式 / `"dev"` 预览；决定上传进哪个渠道、商店是否可见 | 客户端上传时 `:3355` 取 `config.branch or "master"` → `X-Plugin-Branch`；**不影响本地加载** |
| `release_version` | dev 插件在正式本体达到该版本后**自动转正式** | **纯服务端**，本体全库 grep 为 0 |

### `release_version` 的硬规则（最容易漏）

- **只对 `branch = "dev"` 生效**；master 上传时忽略，省略/留空 = 永不自动转正。
  只写 `release_version` 而不写 `branch = "dev"` ⇒ 纯摆设。
- 触发点在**服务端**：本体 master 分支收到更新推送时，筛 `branch=dev` + 有该字段 + 推送后本体版本 ≥ 该值
  ⇒ 跑初始化测试（关卡插件会进关实跑）⇒ 通过则把**服务端包内** config 的 `branch` 改 `"master"`、
  删 `release_version`、作为正式更新包发到 master 渠道；dev 发布**不删除**，只擦掉该字段防重复晋升；
  测试失败保持原样，下次本体 master 推送再试。
- **服务端转正改的是服务端那份包**，本地 config 不会自己变，仍保留 `branch="dev"` + `release_version`。

### 两条上传路径，别混

- **网站直传打包**（用户常用）：服务端直接读包里 `config.lua`，三个字段照写即可。
  依据：客户端全量上传走 `zip.create_from_dir(plugin_dir)` **整目录打包**、`config.lua` 原样进包、
  **没有字段白名单** ⇒ 字段一定能传到服务端。
- **游戏内上传**：dev 插件会弹「上传为 master / 上传为 dev」且**默认按钮是「上传为 master」**
  （`:3084` `_upload_pending_convert_master = is_dev`、`:3262` `_convert_plugin_branch_to_master`），
  点了就**手动转正**，绕过自动机制；该函数只把 `disk_cfg.branch = "master"`，**不删**
  `release_version`，会留下 `branch=master` + `release_version` 的无用组合（不报错，但脏）。
  `write_lua_table` 用 `persistence.serialize_to_string` 整表序列化，未知字段不会丢。

### 配套约定

- 三者同值（如都 `2.1.0.9`）是常见组合：`min_version` 挡老本体下载、`release_version` 等正式本体到位转正。
- 归档副本只改归档目录时，记得在 README 写明「`mods/local` 与 AppData 同名 config 未同步」，
  否则以后覆盖回去会误判成漏推。

