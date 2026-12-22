"""Themed dialogs, the alarm banner, toasts, the purge confirmation and the first-run guide.

Moved out of pet.py without behaviour changes. Each function takes the
running ``UsagePet`` as ``app``; helpers that still live in pet.py are
reached through ``_host(app)``, the module that defines the app's class
(``pet``, or ``__main__`` when pet.py is run directly), so tests that
patch ``pet.<name>`` keep working and there is no circular import.
"""

from __future__ import annotations

import sys
import tkinter as tk

import ui_kit
import ui_tokens
import window_geometry


def _host(app):
    return sys.modules[type(app).__module__]


def show_first_run(app, choices=None) -> None:
    host = _host(app)
    defaults = {
        "quota": host.quota_sources_enabled(app.enabled),
        "usage": app.usage_state["enabled"],
        "clock": any(app.clock_enabled.values()),
    }
    lang = app.language
    title = host.tr(lang, "first_run.title", "设置桌面宠物")
    dlg, body, skin = app._themed_dialog(title)
    app._onboarding_dialog = dlg
    colors = skin.colors
    bg = colors["surface_inner"]
    detected = host.first_run.detected_tools()
    detection = (host.tr(lang, "first_run.detected", "本机检测到：{tools}", tools=", ".join(detected))
                 if detected else host.tr(lang, "first_run.no_tools", "未检测到支持的工具，仍可选择显示的板块。"))
    for message in (detection, host.tr(lang, "first_run.choose", "选择桌宠要显示的板块。")):
        label = tk.Label(body, text=message, bg=bg, fg=colors["text_inner"], font=skin.font("body"),
                         justify="left", anchor="w", wraplength=280)
        label.pack(fill="x", pady=(0, 8))
        label.bind("<Configure>", lambda event, widget=label: widget.configure(wraplength=max(1, event.width - 4)))

    def set_language(selected: str) -> None:
        if selected != app.language:
            app.language = selected
            next_choices = {key: var.get() for key, var in variables.items()}
            dlg.destroy()
            app._show_first_run(next_choices)

    languages = [(key, host.LANGUAGE_NAMES[key]) for key in host.SUPPORTED_LANGUAGES]
    ui_kit.settings_select(body, skin, lang, languages, set_language).pack(fill="x", pady=(0, 8))
    variables = {}
    for key, label in (
        ("quota", "额度 · 使用现有登录并联网查询"),
        ("usage", "Token 用量 · 读取本机用量记录"),
        ("clock", "时钟 · 显示时间和计时工具"),
    ):
        var = tk.BooleanVar(dlg, value=(choices or defaults)[key])
        variables[key] = var
        ui_kit.settings_switch(body, skin, host.tr(lang, f"first_run.{key}", label), var, lambda: None,
                               round_rect=host.canvas_round_rect)

    def finish(apply: bool) -> None:
        if not app._onboarding_pending:
            return
        if apply:
            if not variables["quota"].get():
                app.enabled.update(dict.fromkeys(app.enabled, False))
            if not variables["clock"].get():
                app.clock_enabled.update(dict.fromkeys(app.clock_enabled, False))
            app.usage_state["enabled"] = variables["usage"].get()
        app.persist()
        app._onboarding_pending = False
        dlg.destroy()
        app._rebuild_menu()
        app._apply_layout()
        app.draw()
        app._start_panel_refreshes()

    ui_kit.settings_button(body, skin, host.tr(lang, "first_run.apply", "应用选择"),
                           lambda: finish(True), primary=True).pack(fill="x", pady=(8, 4))
    skip = ui_kit.settings_button(body, skin, host.tr(lang, "first_run.skip", "保留默认设置"), lambda: finish(False))
    skip.pack(fill="x")
    dlg._theme_close_action = lambda: finish(False)
    dlg.protocol("WM_DELETE_WINDOW", dlg._theme_close_action)
    app._place_themed_window(dlg, app.root)
    dlg.grab_set()
    skip.focus_force()



def themed_dialog(app, title: str, *, parent=None, urgent: bool = False):
    host = _host(app)
    ui = host.style()
    skin = ui_tokens.theme(ui)
    colors = skin.colors
    owner = parent or app.root
    previous_focus = owner.focus_get()
    dlg = tk.Toplevel(owner)
    dlg.withdraw()
    dlg.title(title)
    dlg.attributes("-topmost", True)
    dlg.resizable(False, False)
    app._apply_app_icon(dlg)
    content = app._themed_window_frame(dlg, title, urgent=urgent, portrait=app._skin_icon_photo(app.skin_id, 28))
    card = tk.Frame(content, bg=colors["surface_inner"], highlightbackground=colors["outline"], highlightthickness=1)
    card.pack(fill="both", expand=True, padx=12, pady=12)
    viewport, page = ui_kit.scrollable(card, dlg, skin, width=332, height=1, background=colors["surface_inner"])
    body = tk.Frame(page, bg=colors["surface_inner"])
    body.pack(fill="x", padx=12, pady=12)
    dlg._dialog_scroll = viewport, page

    def dismiss(_event=None):
        active = dlg.focus_displayof()
        was_active = active is not None and active.winfo_toplevel() == dlg
        dlg.destroy()
        if was_active and previous_focus is not None:
            owner.after_idle(lambda: previous_focus.focus_force() if previous_focus.winfo_exists() else None)

    dlg._dismiss_notice = dismiss
    dlg._theme_close_action = dismiss
    dlg.protocol("WM_DELETE_WINDOW", dismiss)
    return dlg, body, skin



def themed_dialog_button(app, parent: tk.Frame, text: str, command, *, primary: bool = False, danger: bool = False) -> tk.Button:
    host = _host(app)
    return ui_kit.settings_button(parent, ui_tokens.theme(host.style()), text, command, primary=primary, danger=danger)



def show_alarm_banner(app) -> None:
    host = _host(app)
    if getattr(app, "_closing", False):
        return
    existing = getattr(app, "_alarm_dlg", None)
    if existing is not None:
        try:
            if existing.winfo_exists():
                existing.lift()
                existing.attributes("-topmost", True)
                return
        except tk.TclError:
            pass
    title = host.tr(app.language, "timer.done", "时间到")
    dlg, body, skin = app._themed_dialog(title, urgent=True)
    tk.Label(
        body,
        text=host.tr(app.language, "timer.done_body", "倒计时结束"),
        bg=skin.colors["surface_inner"],
        fg=skin.colors["danger_inner"],
        font=skin.font("title"),
    ).pack(padx=22, pady=(16, 4))
    tk.Label(
        body,
        text=host.tr(app.language, "timer.done_hint", "点「关掉」或闹钟上的开始按钮即可停止。"),
        bg=skin.colors["surface_inner"],
        fg=skin.colors["text_inner"],
        font=skin.font("body"),
        wraplength=260,
        justify="left",
    ).pack(padx=22, pady=(0, 10))
    def close(_event=None) -> None:
        app._dismiss_alarm_banner()
        if host.clock_module.normalize_clock_state(getattr(app, "clock_state", {})).get("timer_ringing"):
            app._toggle_timer()

    dlg._theme_close_action = close
    btn = app._themed_dialog_button(body, host.tr(app.language, "timer.stop", "关掉"), close, danger=True)
    btn.pack(fill="x", pady=(4, 0))
    dlg.bind("<Return>", close)
    dlg.bind("<Escape>", close)
    dlg.protocol("WM_DELETE_WINDOW", close)
    app._place_themed_window(dlg, app.root)
    app._alarm_dlg = dlg
    dlg.after(12000, lambda: close() if dlg.winfo_exists() else None)



def dismiss_alarm_banner(app) -> None:
    dlg = getattr(app, "_alarm_dlg", None)
    app._alarm_dlg = None
    app._alarm_pulses = 0
    if dlg is None:
        return
    try:
        if dlg.winfo_exists():
            dlg._dismiss_notice()
    except tk.TclError:
        return



def themed_window_frame(app, win: tk.Toplevel, title: str, *, urgent: bool = False, portrait=None) -> tk.Frame:
    """Install draggable custom chrome derived from the active quota bubble."""
    host = _host(app)
    ui = host.style()
    bubble = ui["bubble_fill"]
    outline = ui["bubble_outline"]
    accent = (ui.get("bar_low") or ui["accent"]) if urgent else ui["accent"]
    title_fg = ui.get("pct") or ui["settings_text"]
    mark_fg = "#ffffff" if urgent or ui.get("decoration") != "circuit" else "#10243A"
    mark = "!" if urgent else ("⌁" if ui.get("decoration") == "circuit" else ("♥" if ui.get("decoration") == "bow" else "◆"))
    win.overrideredirect(True)
    win.configure(bg=outline)
    border = tk.Frame(win, bg=ui["settings_bg"], highlightbackground=outline, highlightcolor=outline, highlightthickness=1, bd=0)
    border.pack(fill="both", expand=True, padx=1, pady=1)
    titlebar = tk.Frame(border, bg=bubble, cursor="fleur")
    titlebar.pack(fill="x")
    if urgent:
        mark_label = tk.Label(titlebar, text=mark, bg=accent, fg=ui_tokens.legible(mark_fg, accent),
                              font=(ui["font_title"][0], 12, "bold"), padx=10, pady=7, cursor="fleur")
        mark_label.pack(side="left", fill="y")
    elif portrait is not None:
        mark_label = tk.Label(titlebar, image=portrait, bg=bubble, bd=0, cursor="fleur")
        mark_label.pack(side="left", padx=(8, 0), pady=4)
    else:
        mark_label = app._theme_decoration_mark(titlebar, ui, bg=bubble, cursor="fleur")
        mark_label.pack(side="left", padx=(6, 0), pady=2)
    chrome_skin = ui_tokens.theme(ui)
    settings_skin = chrome_skin if portrait is not None else None
    title_font = settings_skin.font("title") if settings_skin is not None else ui["font_title"]
    title_ink = settings_skin.colors["text_strong"] if settings_skin is not None else title_fg
    title_label = tk.Label(titlebar, text=title, bg=bubble, fg=title_ink, font=title_font, anchor="w", padx=8, pady=8, cursor="fleur")
    title_label.pack(side="left", fill="x", expand=True)
    close = tk.Button(
        titlebar,
        text="×",
        command=lambda: getattr(win, "_theme_close_action", win.destroy)(),
        bg=bubble,
        fg=chrome_skin.colors["text_muted"],
        activebackground=chrome_skin.colors["surface_inner"],
        activeforeground=chrome_skin.colors["text_strong_inner"],
        font=settings_skin.font("title") if settings_skin is not None else (ui["font_title"][0], 13, "bold"),
        relief="flat",
        bd=0,
        highlightthickness=2,
        highlightcolor=chrome_skin.colors["text_strong"],
        highlightbackground=bubble,
        takefocus=True,
        padx=12,
        pady=4,
        cursor="hand2",
    )
    close.pack(side="right", fill="y")
    tk.Frame(border, height=2, bg=accent).pack(fill="x")
    content = tk.Frame(border, bg=ui["settings_bg"])
    content.pack(fill="both", expand=True)
    win._theme_close_action = win.destroy
    drag = {"x": 0, "y": 0}

    def start(event) -> None:
        drag["x"], drag["y"] = event.x_root - win.winfo_x(), event.y_root - win.winfo_y()

    def move(event) -> None:
        area = window_geometry.work_area(win, event.x_root, event.y_root)
        fitted = area.fit(event.x_root - drag["x"], event.y_root - drag["y"],
                          win.winfo_reqwidth(), win.winfo_reqheight())
        win.geometry(window_geometry.geometry(*fitted))

    for widget in (titlebar, mark_label, title_label):
        widget.bind("<ButtonPress-1>", start)
        widget.bind("<B1-Motion>", move)
    win.bind("<Escape>", lambda _e: getattr(win, "_theme_close_action", win.destroy)())
    return content



def place_themed_window(app, win: tk.Toplevel, parent=None, *, position=None, take_focus=True) -> None:
    try:
        win.update_idletasks()
        owner = parent or app._front_parent()
        owner_x, owner_y = owner.winfo_rootx(), owner.winfo_rooty()
        area_point = position or (owner_x + owner.winfo_width() // 2, owner_y + owner.winfo_height() // 2)
        area = window_geometry.work_area(win, *area_point)
        if hasattr(win, "_dialog_scroll"):
            viewport, page = win._dialog_scroll
            chrome = win.winfo_reqheight() - viewport.winfo_reqheight()
            viewport.configure(height=max(1, min(page.winfo_reqheight(), area.height - chrome - 8)))
            win.update_idletasks()
        width, height = win.winfo_reqwidth(), win.winfo_reqheight()
        x, y = position or (owner_x + max(12, (owner.winfo_width() - width) // 2), owner_y + 48)
        win.geometry(window_geometry.geometry(*area.fit(x, y, width, height)))
        win.deiconify()
        win.lift()
        win.attributes("-topmost", True)
        if take_focus:
            win.focus_force()
    except tk.TclError:
        pass



def toast(app, text: str) -> None:
    host = _host(app)
    title = host.tr(app.language, "generic.notice", "提示")
    parent = app._front_parent()
    dlg, body, skin = app._themed_dialog(title, parent=parent)
    message = tk.Label(
        body,
        text=text,
        bg=skin.colors["surface_inner"],
        fg=skin.colors["text_inner"],
        font=skin.font("body"),
        wraplength=280,
        justify="left",
    )
    message.pack(fill="x", pady=(0, 12))
    message.bind("<Configure>", lambda event: message.configure(wraplength=max(1, event.width - 4)))
    btn = app._themed_dialog_button(body, host.tr(app.language, "generic.ok", "好"), dlg._dismiss_notice, primary=True)
    btn.pack(fill="x")
    dlg.bind("<Return>", dlg._dismiss_notice)
    dlg.transient(parent)
    app._place_themed_window(dlg, parent)



def confirm_purge(app) -> None:
    host = _host(app)
    remove_program = host.validated_self_delete_dir() is not None
    parent = app._settings if app._settings is not None and app._settings.winfo_exists() else app.root
    title = host.tr(app.language, "purge.title", "清除本机数据")
    dlg, body, skin = app._themed_dialog(title, parent=parent, urgent=True)
    message = tk.Label(
        body,
        text=host.tr(app.language, "purge.body_portable" if remove_program else "purge.body_source", (
            "将删除自启、桌面快捷方式、额度快照和本地用量数据，然后退出宠物。\n"
            "不会动 Grok / Cursor / Codex / Claude 的登录。\n"
            + (
                "退出后会自动删除整个便携程序文件夹。"
                if remove_program
                else "源码 clone 或未验证目录请自行删除。"
            )
        )),
        bg=skin.colors["surface_inner"],
        fg=skin.colors["text_inner"],
        font=skin.font("body"),
        wraplength=300,
        justify="left",
    )
    message.pack(fill="x", pady=(0, 14))
    message.bind("<Configure>", lambda event: message.configure(wraplength=max(1, event.width - 4)))
    row = tk.Frame(body, bg=skin.colors["surface_inner"])
    row.pack(fill="x")

    def cancel() -> None:
        dlg._dismiss_notice()

    def confirm() -> None:
        dlg.destroy()
        app._run_purge()

    dlg._theme_close_action = cancel
    cancel_button = app._themed_dialog_button(row, host.tr(app.language, "generic.cancel", "取消"), cancel)
    cancel_button.pack(fill="x", pady=(0, 8))
    confirm_text = host.tr(app.language, "purge.full", "完整卸载并退出") if remove_program else host.tr(app.language, "purge.clear", "清除并退出")
    app._themed_dialog_button(row, confirm_text, confirm, danger=True).pack(fill="x")
    dlg.bind("<Escape>", lambda _e: cancel())
    dlg.transient(parent)
    app._place_themed_window(dlg, parent)
    dlg.grab_set()
    cancel_button.focus_force()
