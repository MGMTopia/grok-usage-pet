# 额度说明 / Quota FAQ

[English](#english) · [中文](#中文)

## 中文

桌宠默认显示 Codex 和 Claude Code 的 5 小时及周额度。旧 Grok、Grok Bot 和 Cursor 额度仅在「设置 → 额度板块」手动启用后读取。**The X Subscription 共享周额度暂不支持自动查询**，请点设置里的「打开 Grok 官方用量页」。

| 我用的是什么套餐？ | 桌宠该显示什么？ |
|---|---|
| 用 ChatGPT 套餐登录 Codex | 通过 `codex login` 登录后，显示服务提供的 5 小时和周额度。纯 API Key 登录没有可显示的订阅额度。 |
| 用 Claude 订阅登录 Claude Code | 在 Claude Code 中使用 `/login` 登录后，显示服务提供的 5 小时和周额度。纯 API Key、Bedrock、Vertex 或 Foundry 没有可显示的订阅额度。 |
| 尚未迁移的旧 Cursor | 一个 Cursor 开关和一行双层月额度，左边是自有模型，右边是其他模型；悬停可看名称和重置时间。两项独立计量，缺少其他模型读数时显示「—」。 [旧 Cursor 套餐](https://docs.grok.com/build/agents-window/account/pricing/legacy-cursor-plans) |
| 尚未迁移的旧 SuperGrok | Grok 产品共用的周额度。旧 Grok Bot 即使通过 SuperGrok 获得权益，也按 Bot 自己的表计显示。 [SuperGrok 周额度](https://grok.com/help/usage-and-limits/how-do-supergroks-weekly-usage-limits-work) · [Grok Bot FAQ](https://docs.grok.com/grok-bot/faq) |
| 旧 Grok Bot 权益 | Bot 的独立周表计。关联 SuperGrok 或 X Premium+ 不会叠加权益；额外的按量费用也不计入这条剩余额度。 [Grok Bot 计费说明](https://grok.com/help/grok-bot/plans) |
| The X Subscription | 在 [Grok 官方用量页](https://grok.com/dashboard/usage) 看共享周额度和重置时间。第三方模型或超额用量可能从预付余额扣费；预付余额与周额度分别管理。 [官方额度规则](https://docs.grok.com/x-subscription/usage-limits) |

- **Grok Build 改名或 CLI 升级后，要开启旧额度吗？** 先查账号实际套餐。客户端名称和 CLI 版本无法判定是否已迁移。统一套餐用户可以保持旧开关关闭。
- **为什么没看到旧额度条？** 默认关闭；从旧设置升级也会关闭一次。确认仍是兼容旧套餐后，只打开需要的项目。手动选择会保存，自启开关另行设置。已发布的 v0.3.22 ZIP 仍可能显示旧条，可手动关闭。
- **旧套餐在哪里登录？** 旧 SuperGrok 使用旧 Grok CLI 的登录；旧 Cursor 和旧 Grok Bot 使用与官方表计相同的 Cursor 账号。登录后可在桌宠右键 → 刷新再试。若旧客户端的官方页面就没有该额度，桌宠也不能补出这个表计。
- **打开后为什么没有百分比？** 悬停先看提示。可能是没有可读取的登录、套餐不提供该项、或者接口未返回可识别的读数。关闭再开启不会新增套餐权益。缺失值不会显示成 0% 或 100%；如果实际报告已用 0%，剩余才是 100%。
- **为什么有 `~`，或者重置时间未知？** `~` 表示上次成功读数。服务未提供有效的带时区重置时间时，桌宠会标为未知。百分比与官网不一致时，以对应套餐的官方表计为准。
- **读数如何计算？** 兼容的旧接口提供已用百分比，桌宠按 `max(0, 100 − 已用百分比)` 换算；不会相加、平均或用某个账户的读数覆盖另一个账户。Cursor 套餐账单和按量开关有可识别的数据时才显示。
- **已经验证到哪一步？** 官方资料和离线测试支持上述规则。旧 Cursor／已关联旧 SuperGrok 的 Bot 仍缺本次真实账号对表；The X Subscription 也没有通过真实周余额和重置时间的自动读取验收。本次未验证新版 Grok Build 的 Windows 自启联动。
- **如何报告差异？** 给出桌宠版本、确切套餐、哪条表计、官方与桌宠显示的百分比／重置时间、是否有 `~`。截图请遮住账号标识。无需附上凭据、数据库、原始快照或完整日志。

## English

Codex and Claude Code five-hour and weekly meters are on by default. Enable legacy Grok, Grok Bot, or Cursor meters in Settings → Quota panel only if you still use the corresponding legacy plan. **The X Subscription is not supported for automatic quota lookup.** Open the [official Grok usage dashboard](https://grok.com/dashboard/usage) from Settings.

| Plan or question | What to expect |
|---|---|
| Codex signed in with a ChatGPT plan | Use `codex login`. The pet shows five-hour and weekly subscription quota when reported. API-key sign-in does not provide those readings. |
| Claude Code signed in with a Claude subscription | Use `/login` inside Claude Code. The pet shows five-hour and weekly quota when reported. API keys, Bedrock, Vertex and Foundry do not provide subscription readings in the pet. |
| Legacy Cursor | One switch and one row. The first-party and other-model meters each reset monthly and remain separate; an unreported meter is shown as “—”. Hover for labels and the reset time. [Legacy Cursor plans](https://docs.grok.com/build/agents-window/account/pricing/legacy-cursor-plans) |
| Legacy SuperGrok and Grok Bot | SuperGrok's weekly pool covers Grok products. The legacy Bot meter stays separate even when a linked SuperGrok subscription grants Bot access; those grants do not stack. [SuperGrok weekly limits](https://grok.com/help/usage-and-limits/how-do-supergroks-weekly-usage-limits-work) · [Bot billing](https://grok.com/help/grok-bot/plans) |
| The X Subscription | One shared weekly pool for eligible first-party use. Prepaid credit for paid usage is separate. App names and CLI versions do not identify your billing plan. [X Subscription usage rules](https://docs.grok.com/x-subscription/usage-limits) |
| A row is missing or blank | Legacy switches reset once on upgrade and can be enabled again for eligible plans. Hover over a blank row for its status. Missing values are not shown as 0% or 100%. The published v0.3.22 ZIP may still show legacy rows; you can turn them off. |
| Which sign-in does the legacy reader need? | Use the old Grok CLI session for legacy SuperGrok and the matching Cursor account for legacy Cursor or Grok Bot. After signing in, use Refresh from the pet's menu. |
| A reading begins with `~` or has no reset date | `~` marks a previous successful reading. A reset time with missing or invalid timezone information is shown as unknown. If numbers differ, use the official meter for your plan. |
| What has been tested? | We checked official plan rules and ran offline tests for the legacy conversion and handling of missing data. Live linked legacy accounts, automated X Subscription readings, and launch integration with the new Windows Grok Build remain unverified in this review. |
| How do I report a mismatch? | Include the app version, plan, meter, displayed percentages and reset times, and whether the row had a `~` marker. Remove account identifiers and omit credentials, databases, raw snapshots, and full logs. |
