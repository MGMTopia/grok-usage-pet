# Token 用量统计设计

状态：v0.4.1 已实现 CSV 和每日预算。v0.4.2 可离线估算 API 等价费用，并支持 Grok Build 本机金额和可选的 Cursor 用量采集与导入。

实现采用 UTC 分钟粒度并在报表中按小时汇总，以支持半小时、45 分钟时区和昨日同时刻比较。去重身份的摘要随账本保留，以支持长会话重写后的完整去重。采集器将超过 8 MiB 的候选记录计入无法识别项。

相关文档：[路线图](../ROADMAP.zh-CN.md) · [UI 设计语言规范](UI-LANGUAGE.zh-CN.md) · [架构](../ARCHITECTURE.md)

## 1. 目标与边界

回答两个问题：**我今天用了多少 token？主要花在哪个工具、模型和项目上？**

做：

- 读取 Claude Code 与 Codex 写在本机的会话日志，统计 token 用量。
- 读取 Grok Build 已落盘的逐轮 Token 和美元金额。报表默认显示全部已有花费历史，单独标记金额缺失的轮次。
- 在「设置 → 用量 → 导入 Cursor 用量 CSV」选择 Cursor Usage 导出的文件。桌宠离线读取 UTC 日期时间、用量类型、模型、Token 和金额，以及按日金额汇总。报表可按日期和模型筛选逐条记录。每次导入替换上一份，避免导入重叠区间时重复累计。导出文件含四列分项时，CSV 行计入趋势、排行和当日总计：`grok-bot` 开头的模型以 `grok_bot` 来源显示为 Grok Bot（同一 Cursor 套餐、独立额度），其余以 `cursor_csv` 来源归入 Grok Build；两者都不参与 API 估算；CSV 覆盖的最后时刻之前的 `cursor_ide` Hook 行不再计入。CSV 行在读取时由 `cursor-usage.json` 生成，不写入用量数据库，因此数据库结构不变。
- Cursor 桌面采集已停用：实测 Cursor 3.x 的 `stop` 事件不含 Token 字段（类型定义里是可选字段，服务端不下发），本地 `state.vscdb` 中的 `tokenCount` 也全为 0。`afterAgentResponse` 会附带回复正文，读取它违背“不读对话内容”，因此不采用。已安装的 `stop` Hook 在打包版启动时移除；旧配置调用 `--cursor-usage-hook` 时立即退出。以前写入的 `cursor_ide` 行继续显示。
- Grok Bot 额度仍来自 `GetSandUsageStatus`。接口失败时，读取 Grok Bot 桌面端自己缓存的周额度读数（`%APPDATA%\Grok Bot\sand-client-persistence` 中文件名 base32 解码后以 `.weekly-usage.cache` 结尾的那一个文件，24 小时内有效），并在额度行注明来源；不打开对话等其他缓存文件。
- 小窗口和报表的「今日花费 / 花费与来源」按工具逐行展示金额，Grok Build 可展开查看终端、Cursor CSV，以及以前桌面采集留下的记录（有记录时才显示）。只有本机装有 Grok Build 或导入过 CSV 时才出现 Grok Build 的行；没有 Grok Build 且未开启估算时整块不显示。报表中这一块放在用量概览之后。桌面 Hook 只提供 Token。终端逐轮金额与 Cursor CSV 的金额缺少共享标识，在界面中各自展示，避免将可能重叠的金额相加。Token 去重使用各自的来源标识。
- 按小时汇总并长期保存在本机；在气泡里给出今日概况，在本地 HTML 报表里给出详细分析。
- 分阶段提供日界线设置、CSV 导出、每日预算提醒和费用估算。

不做：

- 不联网、不调用任何用量接口，不需要登录。
- 不读取、不保存对话内容、提示词、代码或文件名，只保存数字、模型名和项目标签。
- 不统计本机日志里没有的用量：网页与桌面聊天、Cursor 未采集的 Token 历史、Grok Bot 云端任务、各家 API 直连调用。
- 不把估算费用当成账单。

## 2. 分期范围

| 版本 | 内容 |
|------|------|
| v0.4.0 | 数据层（Claude Code、Codex）；气泡“用量”板块；本地 HTML 报表；日界线可调；清除用量数据 |
| v0.4.1 | CSV 导出；每日预算提醒 |
| v0.4.2 | 费用估算（默认关闭） |
| 以后 | 其他命令行工具（如 Gemini CLI）；Codex 压缩归档会话的补扫 |

所有阶段只使用 Python 标准库（`sqlite3`、`json`、`pathlib` 等）和项目已有依赖，不引入付费组件或服务。

## 3. 数据来源

以下格式已在 2026-12-10 用本机真实日志核对。两者都是各工具的内部格式，没有兼容承诺，解析必须防御性处理（见第 4.5 节）。

### 3.1 Claude Code

- 位置：`~/.claude/projects/<项目目录编码>/<会话 uuid>.jsonl`。若设置了环境变量 `CLAUDE_CONFIG_DIR`，以它代替 `~/.claude`。
- 有效行：`type == "assistant"` 且 `message.usage` 存在。
- 需要的字段：

| 字段 | 用途 |
|------|------|
| `timestamp` | 时间（UTC ISO 8601） |
| `message.id`、`requestId` | 去重键 |
| `message.model` | 模型名 |
| `cwd` | 项目标签来源 |
| `message.usage.input_tokens` | 未命中缓存的输入（不含缓存部分） |
| `message.usage.cache_creation_input_tokens` | 缓存写入 |
| `message.usage.cache_read_input_tokens` | 缓存读取 |
| `message.usage.output_tokens` | 输出（含思考） |
| `message.usage.output_tokens_details.thinking_tokens` | 其中的思考部分（可能缺失） |

- **必须去重**：同一条回复的每个内容块会各写一行，并带着同一份 usage。本机样本中 1842 行 usage 只对应 792 条回复，不去重会多算约 2.3 倍。去重键为 `(message.id, requestId)`；同一键出现多次时取 `output_tokens` 最大的那一行（流式写入时较早的行可能偏小）。
- 子代理（sidechain）会话同样计入，归属到父会话的项目。
- **30 天清理**：Claude Code 默认清理 30 天前的会话记录（用户可在 Claude Code 设置里调整 `cleanupPeriodDays`）。本功能必须自己保存汇总，首次扫描前已被清理的历史无法找回，报表需显示“最早可用日期”。

### 3.2 Codex

- 位置：`~/.codex/sessions/<年>/<月>/<日>/rollout-<时间>-<会话 uuid>.jsonl`。若设置了 `CODEX_HOME`，以它代替 `~/.codex`。
- 相关行：
  - `type == "session_meta"`：`payload.cwd` 作为项目标签来源。
  - `type == "turn_context"`：`payload.model` 为此后各轮的模型名，同一会话中可能变化。
  - `type == "event_msg"` 且 `payload.type == "token_count"`：`payload.info.total_token_usage` 为会话累计用量，`payload.info` 可能为空。
- 字段口径：`input_tokens` **包含** `cached_input_tokens`（与 Claude 相反）；`output_tokens` 包含 `reasoning_output_tokens`。
- **必须按累计值求差**：`token_count` 事件会重复上报同一累计值（本机样本中 121 个事件里有 1 次重复），直接累加 `last_token_usage` 会多算。规则：本次增量 = 本次累计 − 上次累计；增量为 0 时忽略；累计值变小（会话被压缩或重置）时，以本次 `last_token_usage` 作为增量。
- **归档会话**：`~/.codex/archived_sessions/` 下的文件为 `.jsonl.zst` 压缩格式，Python 3.12 标准库无法解压。v0.4.0 不读取归档；会话在归档前若已被扫描，其用量已入库，不受影响。以会话 uuid（而不是路径）识别会话，文件移动不会造成重复计数。
- 体量：本机 `sessions` 目录约 857 MB，单行可能包含很大的内容（如图片），必须增量扫描并先做字符串预筛（第 4.3 节）。

### 3.3 统一口径

两个来源统一换算为以下字段：

| 统一字段 | 含义 | Claude Code | Codex |
|----------|------|-------------|-------|
| `input` | 未命中缓存的输入 | `input_tokens` | `input_tokens − cached_input_tokens` |
| `cache_write` | 缓存写入 | `cache_creation_input_tokens` | `cache_write_input_tokens`（缺失记 0） |
| `cache_read` | 缓存读取 | `cache_read_input_tokens` | `cached_input_tokens` |
| `output` | 输出（含思考/推理） | `output_tokens` | `output_tokens` |
| `reasoning` | 其中的思考/推理（仅参考） | `thinking_tokens`（缺失记 0） | `reasoning_output_tokens` |
| `calls` | 调用次数 | 去重后的回复数 | 有效增量事件数 |

**主数字口径**：界面上的“今日 token” = `input + cache_write + output`，**不含** `cache_read`。

理由：缓存读取通常是真实输入的几十倍（本机样本中一次调用缓存读取约 4 万、输出约 300），计入后数字会大到失去参考意义；而且各家对缓存读取的计价和额度消耗都远低于普通输入。缓存读取作为第二个数字“缓存命中”单独显示，报表中完整展示四类构成。此口径需在界面的说明文字里写清楚。

## 4. 数据层设计（`token_ledger.py`）

### 4.1 结构

```text
token_ledger.py
├── collectors        各来源一个采集器：发现文件、增量读取、解析为统一记录
│   ├── ClaudeCodeCollector
│   └── CodexCollector
├── store             SQLite 读写：游标、小时汇总
└── queries           按日界线聚合：今日、近 N 天、按模型/项目/小时分布
```

采集器接口（后续接入新来源只需新增一个类）：

```python
class Collector(Protocol):
    source_id: str                       # "claude_code" / "codex"
    def discover(self) -> Iterable[SourceFile]: ...
    def read_new(self, f: SourceFile, cursor: Cursor) -> tuple[list[UsageRecord], Cursor]: ...
```

### 4.2 存储

位置：`%LOCALAPPDATA%\GrokUsagePet\token_ledger.sqlite`（与现有数据目录一致，跟随 `fetch_usage.app_data_name()` 的跨平台规则）。

版本与升级（2026-12-11 起）：数据库用 `PRAGMA user_version` 记录结构版本，当前为 1（v0.4.0–v0.4.2 未写版本，视为 0，打开时自动升级）。结构只能“只增不改”：新增表或索引并配套迁移，不改名、不删除、也不给已有表加列，因为更新失败回滚后的旧版本仍会读取这些表；版本号只升不降。文件无法读取时移到 `token_ledger.sqlite.corrupt-<时间>`（保留最近两份），并从命令行日志重新扫描重建；数据库被占用不算损坏。规则见 [DEVELOPMENT.md](../DEVELOPMENT.md#upgrade-safety)，由 `tests/test_upgrade_safety.py` 守护。

```sql
-- 每个会话文件的读取进度
CREATE TABLE cursor (
  source      TEXT NOT NULL,
  session_id  TEXT NOT NULL,     -- 会话 uuid，不用路径
  path        TEXT NOT NULL,     -- 最近一次所在路径
  size        INTEGER NOT NULL,
  mtime_ns    INTEGER NOT NULL,
  offset      INTEGER NOT NULL,  -- 已处理到的字节位置（总在完整行末尾）
  state       TEXT NOT NULL,     -- JSON：Codex 上次累计值与当前模型；Claude 最近的去重键
  PRIMARY KEY (source, session_id)
);

-- 按小时汇总（UTC）
CREATE TABLE hourly (
  hour_utc    TEXT NOT NULL,     -- 如 2026-12-10T10
  source      TEXT NOT NULL,
  model       TEXT NOT NULL,
  project     TEXT NOT NULL,     -- 项目标签，见 4.6
  input       INTEGER NOT NULL DEFAULT 0,
  cache_write INTEGER NOT NULL DEFAULT 0,
  cache_read  INTEGER NOT NULL DEFAULT 0,
  output      INTEGER NOT NULL DEFAULT 0,
  reasoning   INTEGER NOT NULL DEFAULT 0,
  calls       INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (hour_utc, source, model, project)
);

CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);  -- schema 版本、首次扫描时间等
```

- 按 **UTC 小时**保存，“一天”在查询时再按本地时区和日界线计算。修改日界线或时区后，历史数据会自动按新规则重新归日，无需迁移。
- 数据量很小：一年约 8760 小时 × 少量模型和项目组合，通常只有几 MB。不设自动过期；“清除用量数据”和卸载时删除整个文件。
- 一次扫描的所有写入放在同一个事务里，游标与汇总同时提交，中途退出不会出现“汇总已加、游标未前进”的重复计数。
- `.gitignore` 已忽略 `*.sqlite`。

### 4.3 增量扫描

1. `discover()` 列出会话文件，用会话 uuid 查游标。
2. 文件大小和修改时间都没变：跳过。
3. 文件变大：从 `offset` 继续读。
4. 文件变小或 uuid 对应的文件被替换：视为重写，按以下规则处理：Claude 从头重读并依靠去重键避免重复；Codex 从头重读并依靠累计值求差避免重复。
5. 只处理以换行结尾的完整行；最后一行若未写完，不推进 `offset`，留到下次。
6. **字符串预筛**：先检查行中是否含 `"usage"`（Claude）或 `"token_count"`、`"turn_context"`、`"session_meta"`（Codex），不含则跳过，不做 JSON 解析。大行的读取也以字节流方式进行，避免整文件读入内存。
7. 节流：单次扫描设读取上限（初定 64 MB），超出部分留到下一轮；首次扫描分多轮在后台完成，界面显示“正在统计历史用量…”。

扫描时机：用量模块启用时每 5 分钟一次；打开用量板块或报表时立即补扫一次。扫描在后台线程进行，沿用现有刷新线程的边界规则（`tests/test_thread_boundary.py`），界面只读查询结果。

### 4.4 Claude 去重状态

去重键只需在同一会话内比对。游标的 `state` 中保存该会话最近 200 个去重键及各自已计入的 `output_tokens`；遇到已有键且新值更大时，只补计差额。

### 4.5 防御性解析

- 任何字段缺失、类型不对或数值为负：跳过该行并计入“无法识别”计数，不抛异常、不中断扫描。
- 一个文件里无法识别的行占比过高（初定 > 20% 且 > 50 行）时，判定该来源格式可能已变化：停止计入该来源，在板块中提示“Claude Code 日志格式已变化，统计暂停”，已有数据保留。宁可不算，也不能算错。
- 时间戳无法解析时使用文件修改时间所在小时，并计入“时间推断”计数。

### 4.6 项目标签

- 取会话 `cwd` 的最后一级文件夹名作为标签，不保存完整路径。
- 同名文件夹会被合并，这是有意的取舍：少存信息比精确区分更重要。
- 报表提供“隐藏项目名”开关（默认关闭），开启后导出与报表中显示为“项目 1、项目 2…”。

### 4.7 模块接入

`UsageStatsModule` 按现有 `info_modules.InfoModule` 协议实现，注册到 `ModuleHost`：

- 模块 id：`usage`；设置位置：`modules.usage.enabled`，默认值见第 8 节。
- 权限说明（`ModulePermission`）：读取本机 Claude Code 与 Codex 会话日志中的用量数字；不联网；本地保存按小时汇总的数字、模型名和项目文件夹名。
- 禁用后不再启动扫描线程、不读取任何日志文件。
- 采集器异常只影响自身来源，不影响额度、时钟和桌宠主循环。

## 5. 气泡“用量”板块（v0.4.0）

与“额度”“时钟”并列，展开后通过顶部切换。布局遵循 [UI 设计语言规范](UI-LANGUAGE.zh-CN.md)。

```text
┌───────────────────────────────┐
│ 额度 · 时钟 · [用量]            │
│                               │
│ 今日  1.28M          ↑ 23%    │  主数字 + 与昨日同一时刻对比
│ 缓存命中 18.4M                 │
│ ▁▃▂▅▇▃█                       │  近 7 天主数字迷你柱图，今天高亮
│ Claude Code 0.91M · Codex 0.37M│
│                    打开报表 ›  │
└───────────────────────────────┘
```

- 对比基准是“昨日同一时刻之前的用量”，而不是昨日全天，避免早上总显示大幅下降。
- 数字格式：小于 1000 原样显示；之后用 `k`、`M`、`B`，保留三位有效数字。中英文界面一致。
- 鼠标停在迷你柱上显示该日日期和主数字；停在来源行上显示四类构成。
- 首次扫描未完成时显示进度文案；某来源无日志时该来源不显示；两个来源都没有时显示一句引导说明。

## 6. 本地 HTML 报表（v0.4.0）

- 点击“打开报表”时，把查询结果写成一个自包含的 HTML 文件（`%LOCALAPPDATA%\GrokUsagePet\report\usage.html`），数据以 JSON 内嵌，用默认浏览器打开。
- 不起本地服务、不占端口、不引用任何外部脚本、字体或图片；图表用内嵌的少量原生 JavaScript 绘制 SVG。
- 颜色、字号、圆角等来自同一套设计变量，导出为 CSS 变量，报表跟随当前皮肤。
- 内容：
  1. 概览：今日、近 7 天、近 30 天主数字与缓存命中；最早可用日期。
  2. 每日趋势：堆叠柱图（`input` / `cache_write` / `output`），可切换按来源分色；`cache_read` 用独立折线或开关显示。
  3. 模型占比与来源占比。
  4. 24 小时分布：近 30 天按小时的热力图。
  5. 项目排行：前 10 个项目，支持“隐藏项目名”。
- 范围切换：7 天 / 30 天 / 90 天 / 全部。
- 报表文件只在用户点击时生成；“清除用量数据”和卸载会一并删除。

## 7. 后续阶段

### 7.1 日界线（v0.4.0）

- 设置项“一天从几点开始”，可选 0:00–6:00，默认 0:00。用于经常熬夜的用户，例如选 4:00 后，凌晨 3 点的用量仍算前一天。
- 因按 UTC 小时存储，修改后立即对全部历史生效。

### 7.2 CSV 导出（v0.4.1）

- 入口在报表页和设置中，导出所选范围的每日汇总。
- 列：`date, source, model, project, input, cache_write, cache_read, output, reasoning, calls`；启用费用估算后追加 `est_cost_usd`。
- UTF-8 带 BOM，Excel 直接打开不乱码；“隐藏项目名”开启时同样生效。
- 设置页导出已保存的汇总。报表页按当前范围和隐私选项在浏览器本地生成 CSV。

### 7.3 每日预算提醒（v0.4.1）

- 用户设置每日 token 上限（按主数字口径），默认不设置。
- 达到 80% 和 100% 时各提醒一次：气泡数字变为提醒色，桌宠播放一次受控反应。反应优先级低于拖动等直接操作，遵循现有 `resolve_animation_state()` 的模块反应层，不打断用户。
- 当天可一键静音；跨过日界线后自动复位。
- 提醒判断在扫描完成后进行，最长延迟一个扫描周期（约 5 分钟），说明文字中注明。
- 同一轮扫描跨过两个阈值时合并提示。提醒记录随设置保存，重启后按日去重。当天静音时跨过的阈值会记为已处理。

### 7.4 费用估算（v0.4.2）

- 默认关闭，开启时显示一次说明：这是按 API 公开价格估算的等价费用，订阅用户的实际费用不按 token 计算。
- 价格表随程序发布，存放为仓库内的 `pricing.json`：每个模型包含输入、输出、缓存写入、缓存读取四项单价（每百万 token），以及生效日期和来源链接。不在运行时联网更新。
- 模型名优先精确匹配，再匹配已登记模型的日期后缀版本；匹配不到时显示“无价格”，不按 0 计算，并在报表中列出未定价模型。
- 用价格表快照回算历史。按标准基础费率估算，缓存写入采用短时单价；账本缺少长上下文、加速档和地区等计费信息。
- 小窗口显示当天估算，报表显示全部已保留的历史估算，CSV 根据所选范围逐行估算。价格表过旧（生效日期超过 180 天）时在报表中提示。
- 发版检查项加入“核对 pricing.json”。

## 8. 设置与默认值

| 设置 | 默认 | 说明 |
|------|------|------|
| 用量统计 `modules.usage.enabled` | 检测到任一来源的日志目录时开启，否则关闭 | 首次开启时在气泡中提示正在统计历史 |
| 一天从几点开始 | 0:00 | 0:00–6:00 |
| 隐藏项目名 | 关 | 影响报表和导出 |
| 每日预算 | 不设置 | v0.4.1 |
| 费用估算 | 关 | v0.4.2 |
| 清除用量数据 | — | 删除数据库和报表文件；不影响额度、时钟和皮肤设置 |

设置写入 `pet_state.json` 的 `modules.usage` 分层，沿用 `pet_settings.py` 的迁移规则；旧版本读取时忽略该字段。

## 9. 隐私与安全

- 只读本机文件，不发起任何网络请求；测试中加入“用量模块不导入网络库、不调用 urllib/socket”的检查，沿用 `tests/test_security.py` 的做法。
- 解析时只取第 3 节列出的字段，其余内容（包括对话文本）读入后立即丢弃，不写日志、不进数据库。
- 数据库与报表只在本地数据目录；README 与 SECURITY.md 补充说明读取范围。
- 卸载流程删除数据库和报表文件。

## 10. 测试计划

全部为离线测试，使用 `tests/fixtures/usage/` 下伪造的 jsonl 样本，不依赖真实日志：

- 解析：两个来源的字段映射与统一口径；Codex 输入含缓存的换算。
- 去重：Claude 同一回复多行、流式过程中 `output_tokens` 变大；Codex 累计值重复、累计值回退。
- 增量：文件追加、未写完的最后一行、文件截断重写、会话文件移动路径。
- 事务：扫描中途抛异常后重扫，结果不重复。
- 格式变化：缺字段、类型错误、大比例无法识别时暂停该来源。
- 时间：时区与日界线切换后归日正确；跨午夜、跨月。
- 性能：生成约 500 MB 的合成样本，验证预筛与节流下的首扫耗时和内存上限（作为手动或慢速测试）。
- 隐私：数据库中不出现样本里的对话文本与完整路径。
- 模块：禁用后不读取文件；采集器异常不影响其他模块。

发布前在本机真实日志上做一次人工核对：随机抽取一天，与手工脚本统计结果比对。

## 11. 待定问题

- 首次扫描是否需要上限（例如只回溯 90 天）以缩短首扫时间，还是全部扫描。倾向全部扫描、分轮后台完成。
- 是否在 v0.4.0 就在气泡中加入“本周”数字，还是只放在报表中。倾向只放报表，保持气泡简洁。
- Codex 压缩归档的补扫：Python 3.14 起标准库支持 zstd，可在运行时升级到 3.14 后再提供。
