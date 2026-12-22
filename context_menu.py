"""The pet's right-click menu.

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


def rebuild_menu(app) -> None:
    host = _host(app)
    menu = getattr(app, "menu", None)
    if menu is None or not hasattr(menu, "delete") or not hasattr(menu, "add_command"):
        return
    try:
        menu.delete(0, "end")
        lang = getattr(app, "language", "zh-CN")
        _t = lambda key, zh, **values: host.tr(lang, key, zh, **values)
        items: list[tuple[str, str, object, str]] = []

        def add(label: str, command, role: str = "normal") -> None:
            items.append(("command", label, command, role))
            menu.add_command(label=label, command=command)

        def separator() -> None:
            items.append(("separator", "", None, "normal"))
            menu.add_separator()

        add(_t("menu.pin", "固定 / 取消固定面板"), app.toggle_expand)
        add(_t("menu.settings", "设置…"), app.open_settings, "primary")
        available = app.available_panels()
        if app.active_panel() == "usage":
            if "clock" in available:
                add(_t("menu.to_clock", "切换到时钟"), lambda: app._set_info_panel("clock"))
            if "quota" in available:
                add(_t("menu.to_quota", "切换到额度"), lambda: app._set_info_panel("quota"))
        elif "quota" in available and "clock" in available:
            other = "clock" if app.active_panel() == "quota" else "quota"
            add(
                _t("menu.to_clock", "切换到时钟") if other == "clock" else _t("menu.to_quota", "切换到额度"),
                lambda p=other: app._set_info_panel(p),
            )
        if "usage" in available and app.active_panel() != "usage":
            add(_t("menu.to_usage", "切换到用量"), lambda: app._set_info_panel("usage"))
        if "usage" in available:
            add(_t("menu.open_usage_report", "打开用量报表"), app._open_usage_report)
        if getattr(app, "clock_enabled", {}).get("timer") and app.active_panel() == "clock":
            state = host.clock_module.normalize_clock_state(getattr(app, "clock_state", {}))
            running = bool(state.get("timer_running"))
            ringing = bool(state.get("timer_ringing"))
            timer_label = _t("menu.stop_alarm", "关掉铃声") if ringing else (_t("menu.pause_timer", "暂停闹钟") if running else _t("menu.start_timer", "开始闹钟"))
            add(timer_label, app._toggle_timer)
            add(_t("menu.reset_timer", "计时归零"), app._reset_timer)
        if host.quota_sources_enabled(getattr(app, "enabled", host.DEFAULT_ENABLED)):
            add(_t("menu.refresh", "刷新额度"), app.refresh_now)
        add(_t("menu.shortcut", "创建桌面快捷方式"), app.install_shortcut)
        separator()
        add(_t("menu.data", "打开数据目录"), app.open_data_dir)
        add(_t("menu.exit", "退出宠物"), app.quit, "danger")
        app._menu_items = items
        ui = host.style()
        colors = ui_tokens.theme(ui).colors
        menu.configure(
            bg=colors["surface_inner"],
            fg=colors["text_inner"],
            activebackground=colors["accent_fill"],
            activeforeground=colors["accent_text"],
            font=ui["font_ui"],
            bd=0,
            relief="flat",
        )
    except tk.TclError:
        return



def dismiss_context_menu(app, _event=None, *, restore_focus: bool = True) -> None:
    popup = getattr(app, "_context_menu", None)
    app._context_menu = None
    if popup is not None:
        try:
            focused = popup.focus_displayof()
            return_to = popup._previous_focus if focused is not None and focused.winfo_toplevel() == popup else None
            popup.destroy()
            if restore_focus and return_to is not None and not getattr(app, "_closing", False):
                app.root.after_idle(lambda: return_to.focus_force() if return_to.winfo_exists() else None)
        except tk.TclError:
            pass
    if popup is not None and not getattr(app, "_closing", False) and not getattr(app, "pinned", False):
        try:
            app._schedule_collapse()
        except (AttributeError, tk.TclError):
            pass



def show_context_menu(app, x: int, y: int) -> bool:
    host = _host(app)
    if not getattr(app, "_menu_items", None) or not hasattr(getattr(app, "root", None), "winfo_screenwidth"):
        return False
    app._dismiss_context_menu()
    skin = ui_tokens.theme(host.style())
    colors = skin.colors
    popup = tk.Toplevel(app.root)
    popup._previous_focus = app.root.focus_get() or app.canvas
    app._context_menu = popup
    popup.withdraw()
    popup.overrideredirect(True)
    popup.attributes("-topmost", True)
    shell = tk.Frame(popup, bg=colors["surface_inner"], highlightbackground=colors["outline"], highlightthickness=1)
    shell.pack(fill="both", expand=True)
    header = tk.Frame(shell, bg=colors["surface"])
    header.pack(fill="x")
    logo = app._skin_icon_photo(app.skin_id, 28)
    tk.Label(header, image=logo or "", bg=colors["surface"]).pack(side="left", padx=8, pady=4)
    tk.Label(header, text=host.tr(app.language, "menu.title", "宠物菜单"), bg=colors["surface"],
             fg=colors["text_strong"], font=skin.font("title"), anchor="w").pack(side="left", fill="x", expand=True)
    area = window_geometry.work_area(popup, x, y)
    viewport, body = ui_kit.scrollable(shell, popup, skin, width=240, height=1, background=colors["surface_inner"])
    buttons = []

    def run(command) -> None:
        app._dismiss_context_menu(restore_focus=False)
        command()

    for kind, label, command, role in app._menu_items:
        if kind == "separator":
            tk.Frame(body, height=1, bg=colors["outline"]).pack(fill="x", padx=8, pady=4)
            continue
        button = ui_kit.settings_button(body, skin, label, lambda action=command: run(action),
                                        primary=role == "primary", danger=role == "danger",
                                        anchor="w", justify="left", wraplength=max(72, min(216, area.width - 56)))
        button.pack(fill="x", padx=4, pady=1)
        buttons.append(button)
    popup.bind("<Escape>", app._dismiss_context_menu)
    def dismiss_without_focus():
        if app._context_menu is popup and popup.focus_get() is None:
            app._dismiss_context_menu()

    popup.bind("<FocusOut>", lambda _e=None: popup.after(80, dismiss_without_focus))
    popup.update_idletasks()
    viewport.configure(height=max(1, min(body.winfo_reqheight(), area.height - header.winfo_reqheight() - 2)))
    popup.update_idletasks()
    width, height, px, py = area.fit(x, y, popup.winfo_reqwidth(), popup.winfo_reqheight())
    popup.geometry(window_geometry.geometry(width, height, px, py))
    popup.deiconify()
    popup.lift()
    if buttons:
        buttons[0].focus_force()
    return True
