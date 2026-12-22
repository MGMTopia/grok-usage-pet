# AI Quota Pet · AI 额度桌宠

**See Claude Code and Codex subscription quota and local token usage on your Windows desktop.**

[**Download for Windows**](https://github.com/MGMTopia/ai-quota-pet/releases/latest) · [Supported plans](#supported-plans) · [**简体中文版与中文界面截图**](README.zh-CN.md)

鼠标靠近旧壳寄居蟹，即可在 Windows 桌面查看 Claude Code 和 Codex 的剩余额度、重置时间和本机 Token 用量。

<p align="center">
  <img src="docs/preview-en.png" width="350" alt="English screenshot of CRT Crab and the Windows usage panel with sample Codex and Claude Code quotas" />
</p>

Hover over **CRT Crab** to see how much of your five-hour and weekly subscription allowance is left. Hover over a quota row to see when it resets. Double-click the crab to pin the panel for the current session. The screenshot shows the Windows app with sample data.

Choose **Lizhu**, the brown panda, in **Settings → Appearance**. [Lizhu's animations](docs/art/lizhu/README.md)

## Is it safe to run?

To ask for your quota, the app reads the sign-in that Claude Code or Codex already saved on this PC. For Claude this can mean decrypting the token Claude Desktop stored for your Windows account. When a token has expired, the app renews it with the provider and saves it back where it came from. The optional legacy sources read Grok and Cursor sign-ins in a similar way.

- **Where tokens go:** only to the provider they belong to. With default settings the app contacts Anthropic, OpenAI, and GitHub for update checks. This project runs no server and collects no telemetry or analytics. [Every address it contacts](SECURITY.md#network-access)
- **What you download:** release ZIPs are built by GitHub Actions from the tagged source, with a SHA256 file and build provenance. With the GitHub CLI, run `gh attestation verify <zip> --owner MGMTopia`.
- **SmartScreen:** the build is not code-signed, so Windows may warn on first run. If you prefer not to run a downloaded binary, [build it yourself](docs/PACKAGING.md).

<a name="安装"></a>

## Install

1. Download the Windows ZIP from the [latest release](https://github.com/MGMTopia/ai-quota-pet/releases/latest). The v0.6.10 package is **`GrokUsagePet-v0.6.10-Windows-x64.zip`**. Windows 10/11 x64 can run the portable build without Python.
2. Extract the **entire folder**, including `_internal`, and open `GrokUsagePet.exe`.
3. Sign in locally to the tool you use. Use `codex login` with your ChatGPT account, or enter `/login` in Claude Code with your Claude subscription. Right-click the crab and choose **Refresh** after signing in.

AI Quota Pet uses your existing local sign-in to query the provider. It does not need a separate account and does not upload your code or prompts. [Data and credentials](SECURITY.md)

## Local token usage

Choose **Usage** to see today's tokens, cache reads and the seven-day trend. **Today's spend** lists each tool on the same row in the panel and the report: Grok Build amounts recorded locally, and Claude Code and Codex API estimates when you turn them on. If you use Grok Build, expand it to see the terminal, the desktop source (formerly Cursor) and a legacy Cursor CSV import; terminal and CSV amounts are listed separately and never added. Users who only run Claude Code and Codex do not see Grok Build or Cursor rows. Export a date range from the report or from **Settings → Token usage**. In the same settings section, set a daily budget to receive reminders at 80% and 100%. The usage panel can mute reminders until the next day boundary. Optional API-equivalent estimates use bundled rates and are labeled separately. [Local token usage privacy](SECURITY.md#local-token-usage)

## Supported plans

| Quota source | What the app shows |
| --- | --- |
| **Claude Code subscription** | Five-hour and weekly remaining allowance when the provider reports it. |
| **Codex with a ChatGPT plan** | Five-hour and weekly remaining allowance when the provider reports it. |
| **Compatible legacy SuperGrok, Grok Bot and Cursor plans** | Off by default. Enable the matching source under **Settings → Quota panel** if you still have an eligible plan. Legacy Cursor shows two independent monthly meters in one row. |
| **The X Subscription** | Automatic lookup is unavailable. Use the [official Grok usage dashboard](https://grok.com/dashboard/usage) for the shared weekly pool. |

API-key sign-ins and Claude Code via Bedrock, Vertex or Foundry do not provide a subscription quota reading in the pet. Gemini and China-based AI tools are candidates for future evaluation, with no support or release date announced. [Quota FAQ](docs/QUOTA-FAQ.md#english) · [Roadmap (Chinese)](docs/ROADMAP.zh-CN.md)

## More than the quota panel

- CRT Crab is the default on fresh installs. Switch skins in Settings → Appearance. Existing skin choices carry forward.
- The clock, stopwatch and countdown can run independently of quota.
- Right-click the pet to refresh, change settings, create a shortcut or check for updates.

## Help and project links

- If the app closes immediately, check that the whole ZIP was extracted, including `_internal`. The Windows build is unsigned and may trigger SmartScreen. Verify the ZIP against its published SHA256. [Release files](https://github.com/MGMTopia/ai-quota-pet/releases/latest) · [Installation help (Chinese)](docs/USAGE.zh-CN.md#安装)
- If a quota row is blank or marked `~`, see the [quota FAQ](docs/QUOTA-FAQ.md#english). Users upgrading from v0.3.22 or earlier need to turn eligible legacy rows back on once.
- [Usage guide (Chinese)](docs/USAGE.zh-CN.md) · [Changelog](CHANGELOG.md) · [Development and tests](docs/DEVELOPMENT.md) · [Build and verify](docs/PACKAGING.md) · [Theme guide](docs/THEMING.md)
- Report problems in [Issues](https://github.com/MGMTopia/ai-quota-pet/issues) or share ideas in [Discussions](https://github.com/MGMTopia/ai-quota-pet/discussions). Remove credentials, account identifiers and quota snapshots before posting. [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

AI Quota Pet is unofficial. Its code is [MIT-licensed](LICENSE). Character art and dependency licenses are documented separately. [Art notices](ASSETS_NOTICE.md) · [Third-party notices](THIRD_PARTY_NOTICES.md)

The project was first called grok-usage-pet. The executable, ZIP names and local data folder (`%LOCALAPPDATA%\GrokUsagePet`) keep that name so existing installs can upgrade in place.
