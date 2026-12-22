"""The settings window.

Moved out of pet.py without behaviour changes. Each function takes the
running ``UsagePet`` as ``app``; helpers that still live in pet.py are
reached through ``_host(app)``, the module that defines the app's class
(``pet``, or ``__main__`` when pet.py is run directly), so tests that
patch ``pet.<name>`` keep working and there is no circular import.
"""

from __future__ import annotations

import sys
import tkinter as tk

import local_usage_sources
import skin_catalog
import ui_kit
import ui_tokens
import window_geometry


def _host(app):
    return sys.modules[type(app).__module__]


def open_settings(app) -> None:
    host = _host(app)
    app._note_activity()
    if app._settings is not None and app._settings.winfo_exists():
        app._sync_setting_vars()
        point = (app._settings.winfo_rootx(), app._settings.winfo_rooty())
        app._place_themed_window(app._settings, app.root, position=point)
        return
    ui = host.style()
    lang = app.language
    _t = lambda key, zh, **values: host.tr(lang, key, zh, **values)
    win = tk.Toplevel(app.root)
    win.withdraw()
    app._settings = win
    window_title = _t("settings.title", f"设置 · v{host.APP_VERSION}", version=host.APP_VERSION)
    win.title(window_title)
    app._apply_app_icon(win)
    win.attributes("-topmost", True)
    win.resizable(False, False)
    skin = ui_tokens.theme(ui)
    colors = skin.colors
    bg, card_bg = colors["surface"], colors["surface_inner"]
    portrait = app._skin_icon_photo(app.skin_id, 32) or app._skin_icon_photo(host.DEFAULT_SKIN_ID, 32)
    window_content = app._themed_window_frame(win, window_title, portrait=portrait)
    window_content.configure(bg=bg)
    app._settings_paints: list = []
    app._skin_chips: dict[str, tk.Button] = {}
    app._skin_var = tk.StringVar(win, value=app.skin_id)

    shell = tk.Frame(window_content, bg=bg)
    shell.pack(fill="both", expand=True, padx=ui_tokens.SPACE[3], pady=ui_tokens.SPACE[3])
    controls = tk.Frame(shell, bg=bg)
    controls.pack(fill="x", pady=(0, ui_tokens.SPACE[2]))

    def themed_dropdown(parent, value, choices, command):
        return ui_kit.settings_select(parent, skin, value, choices, command)

    section_labels = {
        "appearance": _t("section.appearance", "形象"),
        "clock": _t("section.clock", "时钟板块"),
        "quota": _t("section.quota", "额度板块"),
        "usage": _t("section.usage", "Token 用量"),
        "startup": _t("section.startup", "随软件启动"),
        "update": _t("section.update", "更新"),
        "uninstall": _t("section.uninstall", "卸载"),
    }
    selected_category = getattr(app, "_settings_category", "appearance")
    if selected_category not in section_labels:
        selected_category = "appearance"

    for row, key, label in ((0, "category", "设置分类"), (1, "language", "语言")):
        tk.Label(controls, text=_t(f"settings.{key}", label), bg=bg,
                 fg=colors["text"], font=skin.font("body"), anchor="w").grid(
                     row=row, column=0, sticky="w", padx=(0, 12), pady=(0, 4))
    controls.columnconfigure(1, weight=1)
    category_box = themed_dropdown(controls, selected_category, list(section_labels.items()),
                                   lambda selected: show_page(selected))
    category_box.grid(row=0, column=1, sticky="ew", pady=(0, 4))
    language_box = themed_dropdown(controls, app.language, [(key, host.LANGUAGE_NAMES[key]) for key in host.SUPPORTED_LANGUAGES],
                                   lambda selected: change_language(selected))
    language_box.grid(row=1, column=1, sticky="ew")

    viewport, pages_host = ui_kit.scrollable(shell, win, skin, width=440, height=405)
    pages: dict[str, tk.Frame] = {}
    current_page: tk.Frame | None = None

    def heading(key: str) -> None:
        nonlocal current_page
        current_page = tk.Frame(pages_host, bg=bg)
        pages[key] = current_page
        title_row = tk.Frame(current_page, bg=bg)
        title_row.pack(fill="x", pady=(0, 8))
        tk.Frame(title_row, width=4, height=16, bg=colors["accent"]).pack(side="left", padx=(0, 8))
        tk.Label(title_row, text=section_labels[key], bg=bg, fg=colors["text_strong"],
                 font=skin.font("title"), anchor="w").pack(side="left", fill="x", expand=True)

    def hint(text: str) -> None:
        label = tk.Label(current_page, text=text, bg=bg, fg=colors["text_muted"],
                         font=skin.font("small"), justify="left", anchor="w")
        label.bind("<Configure>", lambda event: label.configure(wraplength=max(1, event.width - 4)))
        label.pack(fill="x", pady=(0, 8))

    def card(title: str = "") -> tk.Frame:
        frame = tk.Frame(current_page, bg=card_bg, highlightbackground=colors["outline"], highlightthickness=1)
        frame.pack(fill="x", pady=(0, 8))
        inner = tk.Frame(frame, bg=card_bg)
        inner.pack(fill="x", padx=12, pady=12)
        if title:
            tk.Label(inner, text=title, bg=card_bg, fg=colors["text_strong_inner"],
                     font=skin.font("title"), anchor="w").pack(fill="x")
        return inner

    def add_action(parent, text, command, *, primary=False, danger=False):
        button = ui_kit.settings_button(parent, skin, text, command, primary=primary, danger=danger)
        button.pack(fill="x", pady=4)
        return button

    def add_switch(parent, text, var, command) -> None:
        app._settings_paints.append(ui_kit.settings_switch(parent, skin, text, var, command,
                                                             round_rect=host.canvas_round_rect))

    heading("appearance")
    current_name = skin_catalog.display_name(host.load_skin_spec(app.skin_id), lang)
    hint(_t("settings.theme_active", "当前形象：{name}", name=current_name))
    chips = tk.Frame(current_page, bg=bg)
    chips.pack(fill="x", pady=(0, 8))
    for column in (0, 1):
        chips.grid_columnconfigure(column, weight=1, uniform="skin-card")
    app._skin_card_details = {}
    _compact_cards = None

    def fit_card(widget, compact: bool) -> None:
        widget.configure(compound="left" if compact else "top", pady=4 if compact else 8,
                         wraplength=max(40, min(156, widget.winfo_width() - (62 if compact else 24))))

    def resize_cards(event) -> None:
        nonlocal _compact_cards
        compact = event.height < 150
        if compact == _compact_cards:
            return
        _compact_cards = compact
        for sid, chip in app._skin_chips.items():
            icon = app._skin_icon_photo(sid, 28 if compact else 64)
            chip.configure(image=icon or "")
            fit_card(chip, compact)

    for i, spec in enumerate(host.list_skins()):
        sid = str(spec["id"])
        ready = spec["_ready"]
        icon = app._skin_icon_photo(sid, 64)
        name = skin_catalog.display_name(spec, lang)
        tile = tk.Frame(chips, bg=card_bg, highlightbackground=colors["outline"], highlightthickness=2)
        tile.grid(row=i // 2, column=i % 2, sticky="nsew", padx=(0, 8) if i % 2 == 0 else 0, pady=(0, 8))
        card_button = ui_kit.settings_button(
            tile, skin, name, lambda sid=sid, ready=ready: app._pick_skin(sid, ready),
            image=icon or "", compound="top", wraplength=156, justify="center",
        )
        card_button.pack(fill="both", expand=True)
        card_button.bind("<Configure>", lambda _event, button=card_button: fit_card(button, bool(_compact_cards)))
        app._skin_chips[sid] = card_button
        app._skin_card_details[sid] = name, ready
    viewport.bind("<Configure>", resize_cards, add="+")
    app._paint_skin_chips()
    hint(_t("skin.hint", "选择形象会同时更换角色、配色和标识。"))

    heading("clock")
    inner = card()
    app._clock_vars = {}
    clock_labels = {"time": _t("clock.time", "显示时间"), "timer": _t("clock.timer", "闹钟与秒表")}
    for key in ("time", "timer"):
        var = tk.BooleanVar(value=app.clock_enabled.get(key, True))
        app._clock_vars[key] = var
        add_switch(inner, clock_labels[key], var, lambda k=key: app._on_toggle_clock(k))
    clock_mod = app._modules.get("clock")
    clock_perm = clock_mod.spec.permission_hint() if clock_mod is not None else ""
    permission = f" {clock_perm}。" if lang == "zh-CN" and clock_perm else " " + _t("clock.permission", "")
    hint(_t("clock.hint", "本地功能，不需要账号。展开后点顶部「时钟 / 额度」切换。闹钟按主题绘制，可倒计时或秒表。时间到会弹窗、跳跃，并响一声短提示音。") + permission)

    heading("quota")
    app._enabled_vars = {}
    settings_pools = host.build_pools(None, language=lang)

    def quota_switches(parent, keys, *, legacy=False) -> None:
        suffix = _t("quota.legacy_suffix", "（旧套餐）") if legacy else ""
        for key in keys:
            var = tk.BooleanVar(value=app.enabled.get(key, host.DEFAULT_ENABLED[key]))
            app._enabled_vars[key] = var
            meta = settings_pools[key]
            add_switch(parent, f"{meta['title']}{suffix}  {meta['tag']}", var, lambda k=key: app._on_toggle(k))

    quota_switches(card(), (key for key in host.BUBBLE_ROWS if key not in host.LEGACY_QUOTA_SOURCE_IDS))
    hint(_t("quota.legacy_hint", "以下开关仅适用于旧套餐。旧 Cursor 的两种模型各有月额度，由一个开关控制。"))
    legacy_card = card()
    quota_switches(legacy_card, (key for key in host.LEGACY_QUOTA_SOURCE_IDS if key != host.CURSOR_MODEL_ROWS[1]), legacy=True)
    hint(_t("quota.x_unsupported", "The X Subscription 的共享周额度暂不支持自动查询。"))
    quota_help = card()
    add_action(quota_help, _t("quota.open_grok_usage", "打开 Grok 官方用量页"), lambda: app._open_url(host.GROK_USAGE_URL))
    add_action(quota_help, _t("quota.open_faq", "额度帮助与支持范围"), lambda: app._open_url(host.QUOTA_FAQ_URL))
    quota_mod = app._modules.get("quota")
    perm = quota_mod.spec.permission_hint() if quota_mod is not None else ""
    permission = f" {perm}。" if lang == "zh-CN" and perm else " " + _t("quota.permission", "")
    hint(_t("quota.hint", "可选信息模块。关掉全部来源后不再显示该板块，桌宠仍可单独使用。") + permission)

    heading("usage")
    inner = card(_t("usage.collection_group", "采集与隐私"))
    app._usage_enabled_var = tk.BooleanVar(value=app.usage_state["enabled"])
    hidden = tk.BooleanVar(value=app.usage_state["hide_projects"])
    add_switch(inner, _t("usage.enabled", "显示 Token 用量"), app._usage_enabled_var,
               lambda: app._set_usage_option("enabled", app._usage_enabled_var.get()))
    add_switch(inner, _t("usage.hide_projects", "在报表和 CSV 中隐藏项目名"), hidden,
               lambda: app._set_usage_option("hide_projects", hidden.get()))
    hint(_t("usage.permission", "读取 Claude Code、Codex 和 Grok Build 终端的本机记录。"))
    inner = card(_t("usage.cursor_group", "Grok Build 桌面端与 Grok Bot"))
    add_action(inner, _t("usage.cursor_export", "打开 Cursor 用量导出页"),
               lambda: app._open_url(local_usage_sources.CURSOR_EXPORT_URL))
    add_action(inner, _t("usage.cursor_import", "导入 Cursor 用量 CSV…"), app._import_cursor_usage)
    hint(_t("usage.cursor_import_hint",
            "这两款不在本机记录每轮 Token。在 Cursor 官网 Dashboard → Usage 选好日期范围，点 Export CSV，再在这里导入。"
            "新文件替换上次导入，不会重复计算；超过 7 天未更新时，用量面板会提醒。"))
    inner = card(_t("usage.budget_group", "预算与估算"))
    estimate = tk.BooleanVar(value=app.usage_state.get("estimate_cost", False))
    add_switch(inner, _t("usage.estimate_cost", "显示 API 等价费用估算"), estimate,
               lambda: app._set_usage_estimate(estimate.get()))
    tk.Label(inner, text=_t("usage.day_start", "一天从几点开始"), bg=card_bg,
             fg=colors["text_inner"], font=skin.font("body")).pack(anchor="w")
    choices = [(str(hour), f"{hour}:00") for hour in range(7)]
    timing = tk.Frame(inner, bg=card_bg)
    timing.pack(fill="x", pady=(4, 0))
    themed_dropdown(timing, str(app.usage_state["day_start"]), choices,
                    lambda hour: app._set_usage_option("day_start", int(hour))).pack(side="left", fill="x", expand=True)
    app._usage_budget_button = ui_kit.settings_button(timing, skin, app._usage_budget_button_text(), app._edit_usage_budget)
    app._usage_budget_button.pack(side="right", padx=(8, 0))
    hint(_t("usage.day_start_hint", "这个时间之前的用量算作前一天。"))
    export = card(_t("usage.export_group", "导出"))
    export_row = tk.Frame(export, bg=card_bg)
    export_row.pack(fill="x", pady=(8, 0))
    export_range = tk.StringVar(value="30")
    ranges = [(value, _t(f"report.{key}", caption)) for value, key, caption in
              (("7", "week", "近 7 天"), ("30", "month", "近 30 天"),
               ("90", "quarter", "近 90 天"), ("all", "all", "全部"))]
    themed_dropdown(export_row, export_range.get(), ranges, export_range.set).pack(side="left", fill="x", expand=True)
    ui_kit.settings_button(export_row, skin, _t("usage.csv_export", "导出 CSV…"),
                           lambda: app._export_usage_csv(export_range.get())).pack(side="right", padx=(8, 0))
    add_action(card(), _t("usage.clear", "清除用量数据"), app._confirm_clear_usage, danger=True)

    heading("startup")
    inner = card()
    app._grok_start_var = tk.BooleanVar(value=host.grok_autostart_on())
    app._cursor_start_var = tk.BooleanVar(value=host.cursor_autostart_on())
    app._chatgpt_start_var = tk.BooleanVar(value=host.chatgpt_autostart_on())
    app._claude_start_var = tk.BooleanVar(value=host.claude_autostart_on())
    add_switch(inner, _t("startup.grok", "随 Grok Build 启动"), app._grok_start_var, app._on_toggle_grok_start)
    add_switch(inner, _t("startup.cursor", "随 Cursor 启动"), app._cursor_start_var, app._on_toggle_cursor_start)
    add_switch(inner, _t("startup.chatgpt", "随 ChatGPT 桌面版启动"), app._chatgpt_start_var, app._on_toggle_chatgpt_start)
    add_switch(inner, _t("startup.claude", "随 Claude 桌面版启动"), app._claude_start_var, app._on_toggle_claude_start)
    hint(_t("startup.hint", "打开已勾选的桌面程序后几秒内出现。只看进程名，不读命令行，也不读账号。Claude Code 与桌面版同名，打开命令行时也可能出现。"))

    heading("update")
    inner = card()
    app._check_updates_var = tk.BooleanVar(value=app.check_updates)
    add_switch(inner, _t("update.check_start", "启动后检查 GitHub 新版本"), app._check_updates_var, app._on_toggle_check_updates)
    app._update_status = tk.Label(
        inner,
        text=app._update_status_text(),
        bg=card_bg,
        fg=colors["text_muted_inner"],
        font=skin.font("small"),
        wraplength=360,
        justify="left",
        anchor="w",
    )
    app._update_status.pack(fill="x", pady=(4, 4))
    app._update_check_button = add_action(inner, _t("update.check_now", "现在检查"),
                                           lambda: app._check_update_now(manual=True))
    app._update_install_button = add_action(inner, "", app._apply_update, primary=True)
    app._refresh_update_status()
    hint(_t("update.hint", "只从 GitHub Release 下载官方 zip，校验 SHA256 后才会替换。不会静默安装。源码运行只能打开网页，不会改源码目录。"))

    heading("uninstall")
    inner = card()
    add_action(inner, _t("uninstall.action", "清除本机数据并退出"), app._confirm_purge, danger=True)
    hint(_t("uninstall.hint", "删除自启、桌面快捷方式、额度快照和本地用量数据，然后退出。"))

    def show_page(selected: str) -> None:
        app._settings_category = selected
        for key, page in pages.items():
            page.pack_forget()
            if key == selected:
                page.pack(fill="both", expand=True)
        viewport.yview_moveto(0)

    def change_language(selected: str) -> None:
        if selected == app.language:
            return
        app.language = selected
        app.persist()
        app._rebuild_menu()
        app.draw()
        app._replace_settings_window()

    show_page(selected_category)

    win._theme_close_action = win.destroy
    restore_geometry = getattr(app, "_settings_restore_geometry", None)
    app._settings_restore_geometry = None
    app._place_themed_window(win, app.root, position=restore_geometry)
    win.update_idletasks()
    win.deiconify()
    win.lift()
    category_box.focus_force()
    last_area = window_geometry.work_area(win, win.winfo_rootx(), win.winfo_rooty())
    display_watch = None

    def follow_display():
        nonlocal last_area, display_watch
        point = (win.winfo_rootx(), win.winfo_rooty())
        area = window_geometry.work_area(win, *point)
        if area != last_area:
            last_area = area
            app._place_themed_window(win, app.root, position=point, take_focus=False)
        display_watch = win.after(1000, follow_display)

    def stop_display_watch(event=None):
        if event is not None and event.widget is win and display_watch is not None:
            win.after_cancel(display_watch)

    display_watch = win.after(1000, follow_display)
    win.bind("<Destroy>", stop_display_watch, add="+")


def replace_settings_window(app) -> None:
    old = getattr(app, "_settings", None)
    geometry = None
    if old is not None:
        try:
            if old.winfo_exists():
                geometry = (old.winfo_rootx(), old.winfo_rooty())
        except tk.TclError:
            old = None
    app._settings = None
    app._settings_restore_geometry = geometry
    app.open_settings()
    if old is not None and old is not app._settings:
        try:
            old.destroy()
        except tk.TclError:
            pass


def paint_skin_chips(app) -> None:
    host = _host(app)
    colors = ui_tokens.theme(host.style()).colors
    for sid, chip in getattr(app, "_skin_chips", {}).items():
        if not chip.winfo_exists():
            continue
        name, ready = app._skin_card_details[sid]
        selected = sid == app.skin_id
        status = (host.tr(app.language, "skin.current", "当前使用") if selected else
                  "" if ready else host.tr(app.language, "skin.missing", "素材缺失"))
        chip.configure(text=f"{name}\n{status}" if status else name)
        chip.master.configure(highlightbackground=colors["accent_inner"] if selected else colors["outline"])


def pick_skin(app, skin_id: str, ready: bool) -> None:
    app._skin_var.set(skin_id)
    if not ready:
        app._on_skin()
        app._paint_skin_chips()
        return
    app._on_skin()
    app._paint_skin_chips()


def sync_setting_vars(app) -> None:
    host = _host(app)
    if not hasattr(app, "_grok_start_var"):
        return
    app._grok_start_var.set(host.grok_autostart_on())
    app._cursor_start_var.set(host.cursor_autostart_on())
    if hasattr(app, "_chatgpt_start_var"):
        app._chatgpt_start_var.set(host.chatgpt_autostart_on())
    if hasattr(app, "_claude_start_var"):
        app._claude_start_var.set(host.claude_autostart_on())
    if hasattr(app, "_check_updates_var"):
        app._check_updates_var.set(app.check_updates)
    app._refresh_update_status()
    if hasattr(app, "_skin_var"):
        app._skin_var.set(app.skin_id)
    for key, var in app._enabled_vars.items():
        var.set(app.enabled.get(key, True))
    for key, var in getattr(app, "_clock_vars", {}).items():
        var.set(app.clock_enabled.get(key, True))
    for paint in getattr(app, "_settings_paints", []):
        paint()
    app._paint_skin_chips()
