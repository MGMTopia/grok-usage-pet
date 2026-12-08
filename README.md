# AI Quota Pet / AI 额度桌宠

**A skin-themed AI quota companion for Windows** · [中文](#安装) · [English](#install)

<p align="center">
  <img src="docs/preview.gif" alt="CRT Crab opens a sample quota panel showing Codex and Claude Code five-hour and weekly limits" />
</p>

Windows 上的非官方额度桌宠，默认显示 Codex 和 Claude Code 订阅的 5 小时及周额度。程序代码采用 MIT；角色素材见 [ASSETS_NOTICE.md](ASSETS_NOTICE.md)。

新装默认形象是 **旧壳寄居蟹**。靠近它展开额度，停在额度条上看重置时间。也可以单独启用时钟、秒表和倒计时。已有皮肤选择会保留。上方演示使用示例数据。

设置可让桌宠随 Grok Build、Cursor、ChatGPT 或 Claude 启动。ChatGPT 和 Claude 的开关默认关闭，仅按进程名识别。Claude Code 与 Claude 桌面版同名，也可能触发启动。

**The X Subscription 暂不支持自动查询。** 已迁移或新开通统一套餐的用户请到 [Grok 用量页](https://grok.com/dashboard/usage) 查看共享周额度。旧 SuperGrok、Grok Bot 和 Cursor 的额度开关默认关闭；确认还在用兼容的旧套餐后，可在「设置 → 额度」手动启用。新版 Grok Build 的应用名称或 CLI 版本不代表账号已换套餐。

[额度常见问题](docs/QUOTA-FAQ.md#中文)解释两项 Cursor 旧额度、Grok Bot 计费、空白读数和缓存标记。

更完整的中文说明：[使用说明.txt](使用说明.txt) · [README.zh-CN.md](README.zh-CN.md)

## 安装

当前版本：**0.3.22**（`v0.3.22`）。

从 [GitHub Release](https://github.com/MGMTopia/grok-usage-pet/releases/latest) 下载 **`GrokUsagePet-v0.3.22-Windows-x64.zip`**。不必装 Python。

1. 解压**整个文件夹**，不要只拷贝 exe。
2. 本机先登录一次（登哪个就显示哪条）：
   - Codex：ChatGPT 套餐的 `codex login`（不要用纯 API Key）
   - Claude：Claude Code 订阅登录（`claude /login`）。纯 API Key、Bedrock、Vertex、Foundry 没有剩余百分比
3. 双击 `GrokUsagePet.exe`。

已发布的 v0.3.22 ZIP 仍可能显示旧额度条。使用 The X Subscription 的用户请在「设置 → 额度板块」关闭这些旧来源。新版首次升级会重置旧套餐开关，旧套餐用户可重新启用。新版旧 Cursor 用一个开关控制两项月额度，余额各自显示。

Windows 10/11。数据在 `%LOCALAPPDATA%\GrokUsagePet`。设置 → 卸载，或 `--uninstall`，只清本机集成，不动 Grok / Cursor / Codex / Claude 登录。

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

## Install

An unofficial Windows desktop pet that shows Codex and Claude Code five-hour and weekly subscription limits by default.

Download **`GrokUsagePet-v0.3.22-Windows-x64.zip`** from the
[latest GitHub Release](https://github.com/MGMTopia/grok-usage-pet/releases/latest).
Python is not required.

1. Unzip the **whole folder**. Do not copy only the exe.
2. To see quota, sign in to Codex with a ChatGPT plan (`codex login`) or to Claude Code with a subscription (`/login`).
3. Double-click `GrokUsagePet.exe`.

**CRT Crab** is the default for fresh installs and stars in the demo above, which uses sample data. Saved skin choices carry forward. Other themes are available in Settings → Appearance.

Hover over the pet to open the quota panel, then hover over a row to see its reset time. The clock, stopwatch, and countdown can be used independently of quota. Settings can start the pet with Grok Build, Cursor, ChatGPT, or Claude. The ChatGPT and Claude switches are off until enabled and detect only process names. Claude Code can trigger the Claude switch because it shares the process name.

**The X Subscription quota is not supported.** Use the [Grok usage dashboard](https://grok.com/dashboard/usage) for its shared weekly allowance. In Settings → Quota, users with compatible legacy SuperGrok, Grok Bot, or Cursor plans can turn on the corresponding rows. These switches are off by default and reset once when upgrading from an older settings format. The already-published v0.3.22 ZIP can still show the old rows; turn them off in Settings if you have The X Subscription.

See the [quota FAQ](docs/QUOTA-FAQ.md#english) for plan differences, blank rows, and cached readings.

Windows 10/11.

Right-click the pet to open a readable custom menu that inherits the active skin instead of using the platform's default styling. **Settings…**, notices, countdown alerts, and uninstall confirmation use draggable custom title bars and surfaces derived from the quota bubble's fill, outline, accent, and text colors. Titles, content cards, secondary actions, primary actions, and destructive actions have a consistent hierarchy. The settings window uses a compact category menu so only one section is shown at a time. Use **Language** to switch the settings, context menu, quota panel, clock, timer, update status, and common dialogs between Simplified Chinese and English. The choice is saved locally and takes effect immediately.

Skin changes keep the Settings window in the same position. The replacement is fully built while hidden and swapped in one step, with immediate themed progress feedback and per-skin frame caching to avoid partial-window flashes and repeated decoding work.

### If something looks stuck

| What you see | What to do |
|--------------|------------|
| Double-click does nothing, or the window flashes and exits | Unzip the **whole folder** (including `_internal`). Do not copy only the exe. For a download, right-click the zip/exe → Properties → Unblock. |
| SmartScreen: “Windows protected your PC” | The build is unsigned. Choose **More info** → **Run anyway**. |
| Antivirus quarantines the exe, or “create desktop shortcut” fails | This app **does not** turn off antivirus or add exclusions. Allow `GrokUsagePet.exe` in Windows Security. If Controlled Folder Access blocks the desktop, drag the `.lnk` from the program folder onto the desktop, or right-click the exe → Send to → Desktop. |
| Some quota rows are blank | Only signed-in sources appear. API-key Codex or Claude has no remaining percentage; use the subscription login. |
| SuperGrok is empty after sleep | It usually refreshes the local token by itself. If it still says the login expired, run `grok login` again. |
| You quit the pet and the linked app is still open | Restart the linked app or open the pet manually. |
| Every source failed this round | The last successful snapshot is kept. Empty data is not written over it. |
| The zip will not open as an app on macOS | This is a Windows build, not a `.app`. On a Mac, run from source or use `pack-mac.sh`. |

## Run from source

```text
pythonw pet.py
```

Fetching does not require Grok Build, Cursor, Codex, or Claude Code to be running. SuperGrok, ChatGPT-login Codex, and Claude Code subscription sessions can refresh their local OAuth credentials when needed. API-key Codex or Claude mode has no subscription quota percentage. Settings can enable a local clock panel (weekday and time, plus countdown or stopwatch) separately from quota. When a countdown finishes, the pet switches to the clock, shows a topmost “Time's up” banner in English mode, jumps, and plays a short beep.

## Test

Tests do not open Tk, use the network, or read real Grok/Cursor credentials.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\run-tests.ps1
```

## Build the Windows release

The verified toolchain is Python 3.12, Pillow 12.3.0, PyInstaller 6.22.2, and pyinstaller-hooks-contrib 2026.7. Most people should use the Release zip above instead of compiling.

```powershell
python -m pip install --require-hashes -r requirements-build.lock
powershell -NoProfile -ExecutionPolicy Bypass -File .\pack-windows.ps1
```

`GrokUsagePet.spec` is the single source of truth for PyInstaller resources. The packaging script runs tests, builds the executable, runs smoke tests, checks required skins and sensitive content, includes exact third-party license files, and creates a versioned ZIP with SHA256 verification. GitHub release builds also publish a verifiable provenance attestation.

For a deterministic GUI lifecycle check without credentials or network access:

```powershell
.\dist\GrokUsagePet\GrokUsagePet.exe --visual-smoke-test
```

The preview renders fixed sample quotas and exits after three seconds without saving state.

## Packs in `release/`

| Zip | What |
|-----|------|
| `GrokUsagePet-v0.3.22-Windows-x64.zip` | Current release (`GrokUsagePet.exe`). Rebuild with `pack-windows.ps1`. |
| `GrokUsagePet-kawaii.zip` | Legacy v0.2.0 compatibility archive; not the current release. |

Do not copy `auth.json`, Claude `.credentials.json`, Cursor `state.vscdb`, or `pet_state.json` into a zip.

## Snapshot contract

- `complete`: at least one configured source returned usable quota data.
- `partial`: retained for compatibility with older snapshots.
- `failed`: neither source returned usable data. The previous usable snapshot is retained.
- CLI exit codes: `0` for complete/partial, `1` for failed, and `2` for an internal error.

## Layout

- `pet.py` — Tk controller, animation, and hover panels
- `fetch_usage.py` — Grok/Cursor/Codex/Claude fetching and aggregation
- `usage_model.py` — pure snapshot status and text formatting
- `snapshot_store.py` — atomic public snapshot persistence
- `cursor_hooks.py` — safe shared Cursor hook management
- `skin_catalog.py` — skin discovery and manifest defaults
- `pet_view_model.py` — pure UI quota mapping
- `pet_settings.py` — layered `pet_state.json` with v0.3 flat aliases
- `info_modules.py` — optional module host (refresh and permissions)
- `quota_module.py` — quota as an optional information module
- `clock_module.py` — local clock panel and themed alarm
- `app_update.py` — GitHub Release check and verified zip install
- `tests/` — offline unit and smoke tests
- `skins/megumi-kato/` — complete example skin
- `skins/crt-crab/` — default CRT Crab skin ([art source and rebuild guide](docs/art/crt-crab/README.md))
- `skins/original/` — classic Original/Pip skin
- `skins/chujiu/` — complete 布偶猫初九 skin
- `packaging/windows/` — portable launcher and watcher registration files
- `docs/preview.gif` — README animation, regenerated with `docs/make_preview_gif.py`

Version changes are recorded in [CHANGELOG.md](CHANGELOG.md). Code licensing is in [LICENSE](LICENSE), packaged dependency terms are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), and artwork redistribution boundaries are documented separately.

The public product name is **AI Quota Pet / AI 额度桌宠**. For safe in-place upgrades, v0.x keeps the established `GrokUsagePet.exe`, `%LOCALAPPDATA%\GrokUsagePet`, GitHub repository URL, and updater channel. See the [roadmap](docs/ROADMAP.zh-CN.md) for the compatibility plan and future companion/module direction.

## Feedback and contributions

Use this GitHub repository's **Issues**, **Discussions**, and **Security advisories** tabs. Do not paste tokens or quota snapshots.

Before posting, remove email addresses, tokens, `auth.json`, `state.vscdb`, quota snapshots, and full logs. See [CONTRIBUTING.md](CONTRIBUTING.md) for the project scope and test requirements.
