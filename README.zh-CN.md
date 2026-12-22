# AI 额度桌宠 · AI Quota Pet

**在 Windows 桌面查看 Claude Code 与 Codex 的订阅额度和本机 Token 用量。**

[**下载 Windows 版**](https://github.com/MGMTopia/ai-quota-pet/releases/latest) · [支持的套餐](#支持的套餐) · [English](README.md)

<p align="center">
  <img src="docs/preview-zh-CN.png" width="350" alt="Windows 桌宠简体中文实拍，旧壳寄居蟹展开额度面板，显示 Codex 和 Claude Code 的示例读数" />
</p>

鼠标靠近**旧壳寄居蟹**，就能看到 5 小时和周额度还剩多少。停在一行上看重置时间，双击寄居蟹可以在本次运行中固定面板。上图截自 Windows 本地应用，额度为示例数据。

在 **设置 → 外观** 可以选用棕色大熊猫 **栗竹**。 [查看栗竹动作表](docs/art/lizhu/README.md)

## 运行它安全吗

为了查询额度，桌宠会读取 Claude Code 或 Codex 已经保存在本机的登录信息。对 Claude 来说，这可能包括解密 Claude Desktop 为你的 Windows 账户保存的令牌。令牌过期时，桌宠会向对应服务续期，并写回原处。可选的旧套餐来源也以类似方式读取 Grok 和 Cursor 的登录信息。

- **令牌发给谁**：只发给签发它的服务。默认设置下只连 Anthropic、OpenAI，以及用于检查更新的 GitHub。本项目没有自己的服务器，不做遥测和统计分析。[全部访问地址](SECURITY.md#network-access)
- **下载到的是什么**：发布包由 GitHub Actions 从打了标签的源码构建，附 SHA256 文件和构建来源证明。装有 GitHub CLI 时可运行 `gh attestation verify <zip> --owner MGMTopia` 校验。
- **SmartScreen**：安装包没有代码签名，首次运行时 Windows 可能提醒。不想运行下载的程序，可以[自己构建](docs/PACKAGING.md)。

## 安装

1. 从[最新版发布页](https://github.com/MGMTopia/ai-quota-pet/releases/latest)下载 Windows ZIP。v0.6.10 包名为 **`GrokUsagePet-v0.6.10-Windows-x64.zip`**，支持 Windows 10/11 x64，无需安装 Python。
2. 解压**整个文件夹**（含 `_internal`），双击 `GrokUsagePet.exe`。
3. 在本机登录你使用的工具。Codex 用 `codex login` 登录 ChatGPT 账号，Claude Code 在会话中输入 `/login` 登录 Claude 订阅账号。登录后可右键寄居蟹选择「刷新」。

桌宠复用本机登录向对应服务查询额度，无需另注册账号，也不会上传你的代码或提示词。[数据与凭据说明](SECURITY.md)

## 本地 Token 用量

顶部「用量」显示 Claude Code 和 Codex CLI 本机日志的今日 Token、缓存读取和近 7 天趋势。点「打开报表」可离线查看工具、模型、项目和小时分布。「设置 → Token 用量」可以调整日界线、隐藏报表中的项目名、暂停统计和清除数据。[统计口径与操作说明](docs/USAGE.zh-CN.md#本地-token-用量)

「今日花费」在小窗口和报表中按工具逐行列出：Grok Build 显示本机记录的金额，Claude Code 和 Codex 在开启估算后显示 API 等价估算。使用 Grok Build 时可展开查看终端、桌面（原 Cursor）和旧 Cursor CSV；终端与 CSV 金额分开列出、不相加。只用 Claude Code 和 Codex 时不显示 Grok Build 和 Cursor 相关的行。API 等价费用估算可单独开启，使用内置价格表。报表与设置均可按日期范围导出 CSV。每日预算达到 80% 或 100% 时会提醒，用量板块可以静音到下一个日界线。

## 支持的套餐

| 额度来源 | 桌宠显示什么 |
| --- | --- |
| **Claude Code 订阅** | 服务返回的 5 小时和周额度剩余百分比。 |
| **通过 ChatGPT 套餐登录的 Codex** | 服务返回的 5 小时和周额度剩余百分比。 |
| **兼容的旧 SuperGrok、Grok Bot 和 Cursor 套餐** | 默认关闭。仍在用兼容套餐的用户可到「设置 → 额度板块」手动开启。旧 Cursor 的两项月额度在同一行独立显示。 |
| **The X Subscription** | 暂不支持自动读取共享周额度，请到 [Grok 官方用量页](https://grok.com/dashboard/usage)查看。 |

纯 API Key 模式，以及通过 Bedrock、Vertex 或 Foundry 使用 Claude Code 的场景，桌宠没有可显示的订阅额度。Gemini 和国产 AI 工具列入后续评估，接入范围和时间待定。[额度常见问题](docs/QUOTA-FAQ.md#中文) · [路线图](docs/ROADMAP.zh-CN.md)

## 寄居蟹还能做什么

- 旧壳寄居蟹是新装默认形象。可在「设置 → 形象」切换皮肤，升级会保留已有选择。
- 时钟、秒表和倒计时独立于额度板块，可单独开启。
- 右键可刷新、打开设置、创建快捷方式或检查更新。

## 帮助与项目链接

- 如果启动后马上退出，先确认已完整解压（含 `_internal`）。Windows 包未签名，可能触发 SmartScreen，可用发布页的 SHA256 校验 ZIP。[下载与校验文件](https://github.com/MGMTopia/ai-quota-pet/releases/latest) · [安装说明](docs/USAGE.zh-CN.md#安装)
- 额度空白或带 `~` 标记时，查看[额度常见问题](docs/QUOTA-FAQ.md#中文)。从 v0.3.22 或更早版本升级后，仍适用的旧套餐开关需要手动开启一次。
- [用法、自动启动与卸载](docs/USAGE.zh-CN.md) · [更新记录](CHANGELOG.md) · [开发与测试](docs/DEVELOPMENT.md) · [构建与校验](docs/PACKAGING.md) · [主题制作](docs/THEMING.md)
- 到 [Issues](https://github.com/MGMTopia/ai-quota-pet/issues)反馈问题，或在 [Discussions](https://github.com/MGMTopia/ai-quota-pet/discussions)分享想法。发帖前请移除凭据、账号标识和额度快照。[贡献指南](CONTRIBUTING.md) · [安全说明](SECURITY.md)

AI 额度桌宠是非官方项目，代码采用 [MIT 协议](LICENSE)。角色素材和第三方依赖各有授权说明。[素材授权](ASSETS_NOTICE.md) · [第三方依赖授权](THIRD_PARTY_NOTICES.md)

项目最早叫 grok-usage-pet。程序文件名、ZIP 包名和本地数据目录（`%LOCALAPPDATA%\GrokUsagePet`）沿用旧名，便于已安装版本原地升级。
