# AI Quota Pet / AI 额度桌宠使用说明

AI Quota Pet 是 Windows 10/11 上的非官方透明桌宠，默认显示 Codex 和 Claude Code 订阅的额度与重置时间。旧 SuperGrok、Grok Bot 和 Cursor 的额度默认关闭。

## 安装

1. 从 GitHub Releases 下载当前 Windows x64 ZIP（`GrokUsagePet-v0.3.22-Windows-x64.zip`）。
2. 解压整个文件夹，不要只复制 EXE。
3. 至少登录一个数据来源：
   - Codex：本机 ChatGPT 登录过 Codex（不要用纯 API Key 模式）；
   - Claude：Claude Code 订阅登录（不要用纯 API Key、Bedrock、Vertex 或 Foundry）。
4. 双击 `GrokUsagePet.exe`。

首次运行未签名版本时，Windows SmartScreen 可能要求选择“仍要运行”。
从网上下载的压缩包请先右键 → 属性 → 勾选“解除锁定”。程序不会关闭杀毒
或自动添加排除项。若无法创建桌面快捷方式，可在 Windows 安全中心的受控
文件夹访问中允许本程序，或把程序目录里生成的 `.lnk` 拖到桌面。

## 使用

- 鼠标靠近宠物：展开额度条；
- 悬停额度：查看重置时间；
- 鼠标离开：收起额度条；
- 拖动宠物：移动位置；
- 双击：固定或取消固定额度条（仅本次运行，重启后默认收起）；
- 右键：刷新、设置主题、创建桌面快捷方式或退出。
- 右键菜单、设置、提示和倒计时提醒会继承当前皮肤的气泡颜色、描边、强调色与文字颜色；自定义窗口栏可拖动，主操作、次操作和危险操作层级清晰。
- 设置使用分类下拉菜单，一次聚焦一个板块；可在简体中文与 English 间即时切换，选择会保存。皮肤切换会先显示进度反馈，再原位无闪烁替换完整窗口。
- 设置 → 时钟板块 / 额度板块：分开开关。展开后点顶部「时钟 / 额度」切换。
  时钟含主题闹钟：秒表或倒计时（1/5/10/25 分）。时间到会切到时钟面板、弹出「时间到」、跳跃并响短提示音。
- 设置可让桌宠随 Grok Build、Cursor、ChatGPT 或 Claude 启动。ChatGPT 和 Claude 开关默认关闭，只识别进程名。Claude Code 与 Claude 桌面版同名，也可能触发启动。右键退出后，可重启关联应用或手动打开桌宠。
- 设置 → 更新：开关「启动后检查 GitHub 新版本」（默认开，约每天一次）；
  「现在检查」立刻查询；exe 可点「下载并安装」，校验 SHA256 后替换。
  源码运行只会打开发布页，不会改源码目录。不会静默安装。

程序约每 60 秒刷新一次。如果只有一个服务已登录，另一个服务空白属于
正常情况。所有来源都失败时会保留上一次有效快照，不会用空数据覆盖。

仅仍使用兼容旧套餐的用户需要到「设置 → 额度板块」开启旧来源。旧 Cursor 用一个开关和一行月额度分别显示两种模型的剩余量，旧 SuperGrok 与旧 Grok Bot 各自显示周额度。从旧设置升级时，旧套餐开关会重置一次。
**The X Subscription 的共享周额度暂不支持自动查询**，请到 [Grok 用量页](https://grok.com/dashboard/usage) 查看。已发布的 v0.3.22 ZIP 仍可能显示旧额度条，使用统一套餐时可手动关闭。
如果接口明确返回统一套餐或不兼容的额度格式，桌宠会清掉受影响的旧读数。
设置中可直接打开 Grok 官方用量页。额度前的 `~` 表示上次成功读数，重置时间缺失时显示未知。更多套餐区别、空白原因和已验证范围见[额度常见问题](QUOTA-FAQ.md#中文)。

## 隐私与安全

程序使用已有本地登录，不需要单独注册账号：

- 读取 Grok 的 `auth.json`；过期时可能通过 OIDC 刷新并原子写回 token；
- 以只读方式打开 Cursor 的 `state.vscdb`；若登录令牌已加密，在 Windows 上用本机 `Local State` 密钥解密后再请求额度；
- 只访问配置的 Grok OIDC issuer、`cli-chat-proxy.grok.com`、
  `api2.cursor.sh`、ChatGPT 登录 Codex 时的 OpenAI 额度接口、
  Claude Code 订阅的 `api.anthropic.com` 与 `console.anthropic.com`，以及
  （若打开更新检查）本仓库的 GitHub Releases API 与官方 zip / SHA256；
- 不上传源码、项目文件、聊天或提示词；
- 没有遥测或广告。更新检查可关闭；安装必须手动点「下载并安装」。

本地额度快照可能包含 Cursor 邮箱、套餐和错误信息，应视为私人数据。
完整说明见 [SECURITY.md](../SECURITY.md)。

## 主题

- `旧壳寄居蟹 / CRT Crab`：新装默认主题，适用于包含这套皮肤的版本；
- `Original / Pip`：经典原创机器人主题；
- `布偶猫初九`（`skins/chujiu`）：项目原创布偶猫主题；
- `Megumi Kato`：非官方同人主题，不属于 MIT 代码许可证。

从旧可爱版升级时，v0.3 首次运行会在新目录没有同名文件的前提下，从
`%LOCALAPPDATA%\GrokUsagePetKawaii` 复制设置和最近额度快照到
`%LOCALAPPDATA%\GrokUsagePet`；旧目录不会被删除。

主题和角色素材边界见 [ASSETS_NOTICE.md](../ASSETS_NOTICE.md)。

## 卸载

正式便携包可在设置 → 卸载 →「完整卸载并退出」，或运行
`GrokUsagePet.exe --uninstall`。它会停止宠物和后台 watcher，删除自启、
桌面快捷方式、本地额度数据，并在退出后删除整个正式程序文件夹；不会退出
Grok / Cursor / Codex / Claude，也不会删除它们的登录。为避免误删，改名、缺少安装
标记、含链接/重解析点的目录不会自动删除。源码 clone 可运行
`python pet.py --uninstall` 清理集成和数据，仓库目录仍由你自行保留或删除。
