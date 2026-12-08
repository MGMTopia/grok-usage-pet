# AI Quota Pet / AI 额度桌宠

**会随皮肤变化的 Windows AI 额度桌宠** · [English](README.md) · 中文

<p align="center">
  <img src="docs/preview.gif" alt="旧壳寄居蟹展开示例额度面板，展示 Codex 和 Claude Code 的 5 小时及周额度" />
</p>

Windows 上的非官方透明桌宠，默认显示 Codex 和 Claude Code 订阅的 5 小时及周额度。**The X Subscription 的共享周额度暂不支持自动查询**，请到 [Grok 用量页](https://grok.com/dashboard/usage) 查看。兼容的旧 SuperGrok、Grok Bot 和 Cursor 额度默认关闭，仅旧套餐用户需要到「设置 → 额度」手动启用。

新装默认形象是原创的 **旧壳寄居蟹**。上方演示用示例数据展示它如何展开额度面板。其他皮肤可在设置 → 形象中切换，已有皮肤选择会保留。程序代码采用 MIT，素材说明见 [ASSETS_NOTICE.md](ASSETS_NOTICE.md)。

额度池区别、读数空白和缓存标记见[额度常见问题](docs/QUOTA-FAQ.md#中文)。

## 安装

当前版本：**0.3.22**（GitHub 标签 `v0.3.22`）。

从 [最新 Release](https://github.com/MGMTopia/grok-usage-pet/releases/latest) 下载 **`GrokUsagePet-v0.3.22-Windows-x64.zip`**。不必装 Python，也不用自己编译。

1. 解压**整个文件夹**，不要只拷贝 exe。
2. 本机先登录一次（登哪个就显示哪条，不必一直开着对应软件）：
   - Codex：本机 ChatGPT 登录过 Codex（`codex login`），不要用纯 API Key 模式
   - Claude：Claude Code 订阅登录（`claude /login`）。纯 API Key、Bedrock、Vertex、Foundry 没有剩余百分比
3. 双击 `GrokUsagePet.exe`。

已发布的 v0.3.22 ZIP 仍可能显示旧额度条。使用 The X Subscription 的用户请在「设置 → 额度板块」关闭这些旧来源。新版首次升级会重置旧套餐开关，旧套餐用户可重新启用。旧 Cursor 用一个开关控制两项月额度，余额各自显示。

Windows 10/11。数据在 `%LOCALAPPDATA%\GrokUsagePet`。设置 → 卸载，或 `--uninstall`，只清本机集成和额度数据，不动 Grok / Cursor / Codex / Claude 登录。

### 常见卡住点

| 你会遇到 | 怎么处理 |
|----------|----------|
| 双击没反应，或闪一下就退出 | 必须解压**整个文件夹**（含 `_internal`），不要只拷贝 exe。从网上下载的 zip / exe 先右键 → 属性 → 勾选「解除锁定」。 |
| SmartScreen「Windows 已保护你的电脑」 | 未做代码签名。点「更多信息」→「仍要运行」。 |
| 杀毒隔离 exe，或「创建桌面快捷方式」失败 | 本程序**不会**关闭杀毒或自动加白名单。在 Windows 安全中心允许 `GrokUsagePet.exe`。若受控文件夹访问挡住桌面，把程序目录里的 `.lnk` 拖到桌面，或右键 exe → 发送到 → 桌面快捷方式。 |
| 有的额度条是空的 | 只显示已经登录过的来源。纯 API Key 的 Codex 或 Claude 没有剩余百分比，请用套餐登录。 |
| SuperGrok 睡醒后空白 | 一般会自行用本机 refresh token 续期。仍提示登录过期就再运行一次 `grok login`。 |
| 右键退出后，关联应用还开着，宠物不回来 | 重新启动已启用联动的应用，或手动打开宠物。 |
| 这一次所有来源都没抓到 | 会保留上一次成功额度，不会用空数据覆盖。 |
| macOS 打不开这个 zip | 这是 Windows 包，不是 `.app`。请在 Mac 上用源码运行或执行 `pack-mac.sh`。 |

更完整的操作说明：[使用说明.txt](使用说明.txt)

**AI Quota Pet / AI 额度桌宠**沿用 `GrokUsagePet.exe`、`%LOCALAPPDATA%\GrokUsagePet`、现有仓库地址和更新通道，便于老版本原地升级。后续兼容方案见[路线图](docs/ROADMAP.zh-CN.md)。

## 用法

- 平时只显示角色，窗口其余部分点得过去
- 鼠标靠近角色：展开额度条
- 鼠标停在某一条上：显示重置时间
- 鼠标离开：额度条收起
- 拖动角色移动位置
- 双击：固定 / 取消固定额度条
- 右键：刷新、设置主题、创建桌面快捷方式或退出
- 设置 → 时钟 / 额度：两个板块分开开关，展开后可切换。倒计时结束会切到时钟、弹出「时间到」、跳跃并响提示音
- 设置可让桌宠随 Grok Build、Cursor、ChatGPT 或 Claude 启动。ChatGPT 和 Claude 开关默认关闭，仅识别进程名。Claude Code 与 Claude 桌面版同名，也可能触发启动
- 右键菜单不再使用系统默认样式，会跟随当前皮肤显示清晰的标题、悬停反馈、键盘焦点和危险操作颜色；设置、提示、倒计时提醒与卸载确认采用可拖动的自定义窗口栏，并直接继承额度气泡的填充、描边、强调色和文字颜色
- 设置窗口使用随当前皮肤变化的分类菜单，一次只显示一个板块；标题、菜单、卡片、开关和操作按钮统一继承皮肤配色与视觉语言。顶部语言菜单可即时切换简体中文 / English，并会记住选择
- 切换皮肤时先显示即时主题进度反馈；新设置窗口在隐藏状态完整构建后原位替换旧窗口，并缓存每套皮肤的精灵帧，避免半成品窗口闪现与重复解码卡顿

设置 → 更新：可检查 GitHub 新版本。exe 会校验 SHA256 后再替换；源码运行只会打开网页。

## 反馈

用本仓库的 Issues、Discussions，或私密安全报告。不要贴 token、额度快照、`auth.json` 或完整日志。
