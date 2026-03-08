"""Full-featured settings modal for the Session Tracker."""
from __future__ import annotations

import json
import tkinter as tk
from tkinter import colorchooser, filedialog, font as tkfont, messagebox
from pathlib import Path

SETTINGS_PATH = Path.home() / ".session_tracker_settings.json"

DEFAULT_SETTINGS: dict = {
    "appearance": {
        "accent_color": "#c0392b",
        "font_family": "Segoe UI",
        "mono_font": "Consolas",
        "font_size": 10,
        "tree_row_height": 28,
        "sidebar_width": 280,
        "window_width": 1320,
        "window_height": 820,
    },
    "behavior": {
        "poll_interval_ms": 2000,
        "notes_save_delay_ms": 400,
        "confirm_deletes": True,
        "start_page": "checklist",
        "sidebar_expanded": True,
        "show_branch_progress": True,
    },
    "sessions": {
        "stale_timeout_seconds": 300,
        "default_provider": "",
        "default_model": "",
        "default_cwd": "",
        "heartbeat_interval_seconds": 30,
        "auto_close_stale": False,
    },
    "storage": {
        "store_path": str(Path.home() / ".session_tracker.json"),
        "auto_backup": False,
        "max_backups": 5,
    },
}

# -- Colors matching the main app theme -----------------------------------
_BG = "#0f141a"
_BG_PANEL = "#151b22"
_BG_INPUT = "#10161d"
_BG_BTN = "#202731"
_BG_BTN_HOVER = "#2a3340"
_BG_PRIMARY = "#c0392b"
_BG_PRIMARY_HOVER = "#9f2f24"
_BG_DANGER = "#3a1f22"
_FG = "#f9fafb"
_FG2 = "#9ca3af"
_FG3 = "#6b7280"
_FONT = "Segoe UI"


def _deep_merge(base: dict, overrides: dict) -> dict:
    merged = dict(base)
    for key, val in overrides.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(val, dict):
            merged[key] = _deep_merge(merged[key], val)
        else:
            merged[key] = val
    return merged


def load_settings() -> dict:
    if not SETTINGS_PATH.exists():
        return _deep_copy(DEFAULT_SETTINGS)
    try:
        raw = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return _deep_copy(DEFAULT_SETTINGS)
        return _deep_merge(DEFAULT_SETTINGS, raw)
    except Exception:
        return _deep_copy(DEFAULT_SETTINGS)


def save_settings(settings: dict) -> None:
    SETTINGS_PATH.write_text(json.dumps(settings, indent=2), encoding="utf-8")


def _deep_copy(d: dict) -> dict:
    return json.loads(json.dumps(d))


class SettingsModal(tk.Toplevel):
    """A tabbed settings dialog that persists preferences."""

    def __init__(self, parent: tk.Tk, settings: dict, on_apply=None) -> None:
        super().__init__(parent)
        self.transient(parent)
        self.title("Settings")
        self.configure(bg=_BG)
        self.resizable(True, True)
        self.geometry("660x580")
        self.minsize(560, 480)

        self.settings = _deep_copy(settings)
        self.original = _deep_copy(settings)
        self.on_apply = on_apply
        self.vars: dict[str, tk.Variable] = {}
        self.tab_buttons: list[tk.Button] = []
        self.tab_frames: list[tk.Frame] = []
        self.active_tab = 0

        self._build()
        self.grab_set()
        self.focus_force()
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)

    # -- Layout ------------------------------------------------------------

    def _build(self) -> None:
        # Tab bar
        tab_bar = tk.Frame(self, bg=_BG_PANEL)
        tab_bar.pack(fill="x", padx=16, pady=(16, 0))

        tab_names = ["Appearance", "Behavior", "Sessions", "Storage"]
        for i, name in enumerate(tab_names):
            btn = tk.Button(
                tab_bar, text=name, command=lambda idx=i: self._show_tab(idx),
                bg=_BG_BTN, fg=_FG, activebackground=_BG_BTN_HOVER, activeforeground=_FG,
                relief="flat", bd=0, padx=16, pady=8, cursor="hand2",
                font=(_FONT, 10, "bold"),
            )
            btn.pack(side="left", padx=(0, 2))
            self.tab_buttons.append(btn)

        # Tab content area
        self.tab_container = tk.Frame(self, bg=_BG)
        self.tab_container.pack(fill="both", expand=True, padx=16, pady=(12, 0))

        self._build_appearance_tab()
        self._build_behavior_tab()
        self._build_sessions_tab()
        self._build_storage_tab()

        # Bottom action bar
        actions = tk.Frame(self, bg=_BG)
        actions.pack(fill="x", padx=16, pady=16)

        self._modal_btn(actions, "Reset to Defaults", self._on_reset_defaults,
                        bg=_BG_DANGER).pack(side="left")
        self._modal_btn(actions, "Cancel", self._on_cancel).pack(side="right", padx=(8, 0))
        self._modal_btn(actions, "Apply & Close", self._on_apply,
                        bg=_BG_PRIMARY).pack(side="right")

        self._show_tab(0)

    def _show_tab(self, idx: int) -> None:
        self.active_tab = idx
        for i, (btn, frame) in enumerate(zip(self.tab_buttons, self.tab_frames)):
            if i == idx:
                btn.configure(bg=_BG_PRIMARY, activebackground=_BG_PRIMARY_HOVER)
                frame.pack(fill="both", expand=True)
            else:
                btn.configure(bg=_BG_BTN, activebackground=_BG_BTN_HOVER)
                frame.pack_forget()

    # -- Tab builders ------------------------------------------------------

    def _build_appearance_tab(self) -> None:
        frame = self._make_tab()
        s = self.settings["appearance"]

        self._section_label(frame, "Colors")
        self._color_row(frame, "Accent color", "accent_color", s["accent_color"])

        self._section_label(frame, "Typography")
        available_fonts = sorted(set(tkfont.families()))
        self._dropdown_row(frame, "UI font family", "font_family", s["font_family"],
                           available_fonts)
        self._dropdown_row(frame, "Monospace font", "mono_font", s["mono_font"],
                           available_fonts)
        self._spin_row(frame, "Base font size", "font_size", s["font_size"], 8, 20)

        self._section_label(frame, "Layout")
        self._spin_row(frame, "Tree row height (px)", "tree_row_height",
                       s["tree_row_height"], 20, 48)
        self._spin_row(frame, "Sidebar width (px)", "sidebar_width",
                       s["sidebar_width"], 200, 500)
        self._spin_row(frame, "Default window width", "window_width",
                       s["window_width"], 800, 2560)
        self._spin_row(frame, "Default window height", "window_height",
                       s["window_height"], 500, 1600)

    def _build_behavior_tab(self) -> None:
        frame = self._make_tab()
        s = self.settings["behavior"]

        self._section_label(frame, "Auto-save & Polling")
        self._spin_row(frame, "Store poll interval (ms)", "poll_interval_ms",
                       s["poll_interval_ms"], 500, 30000)
        self._spin_row(frame, "Notes save delay (ms)", "notes_save_delay_ms",
                       s["notes_save_delay_ms"], 100, 5000)

        self._section_label(frame, "UX Preferences")
        self._check_row(frame, "Confirm before deleting items", "confirm_deletes",
                        s["confirm_deletes"])
        self._check_row(frame, "Show branch progress column", "show_branch_progress",
                        s["show_branch_progress"])
        self._dropdown_row(frame, "Start page", "start_page", s["start_page"],
                           ["checklist", "sessions"])
        self._check_row(frame, "Sidebar expanded on launch", "sidebar_expanded",
                        s["sidebar_expanded"])

    def _build_sessions_tab(self) -> None:
        frame = self._make_tab()
        s = self.settings["sessions"]

        self._section_label(frame, "Timeouts")
        self._spin_row(frame, "Stale timeout (seconds)", "stale_timeout_seconds",
                       s["stale_timeout_seconds"], 30, 3600)
        self._spin_row(frame, "Heartbeat interval (seconds)", "heartbeat_interval_seconds",
                       s["heartbeat_interval_seconds"], 5, 300)
        self._check_row(frame, "Auto-close sessions marked stale", "auto_close_stale",
                        s["auto_close_stale"])

        self._section_label(frame, "Defaults for New Sessions")
        self._entry_row(frame, "Default provider", "default_provider", s["default_provider"])
        self._entry_row(frame, "Default model", "default_model", s["default_model"])
        self._path_row(frame, "Default working directory", "default_cwd", s["default_cwd"])

    def _build_storage_tab(self) -> None:
        frame = self._make_tab()
        s = self.settings["storage"]

        self._section_label(frame, "Data File")
        self._path_row(frame, "Store file path", "store_path", s["store_path"])

        self._section_label(frame, "Backups")
        self._check_row(frame, "Auto-backup before import / reset", "auto_backup",
                        s["auto_backup"])
        self._spin_row(frame, "Max backup files to keep", "max_backups",
                       s["max_backups"], 1, 50)

        self._section_label(frame, "Info")
        info_frame = tk.Frame(frame, bg=_BG_PANEL)
        info_frame.pack(fill="x", pady=(0, 8))
        tk.Label(info_frame, text=f"Settings file:  {SETTINGS_PATH}", bg=_BG_PANEL,
                 fg=_FG3, font=(_FONT, 9), wraplength=580, justify="left",
                 anchor="w").pack(fill="x", padx=12, pady=8)

    # -- Field widgets -----------------------------------------------------

    def _make_tab(self) -> tk.Frame:
        wrapper = tk.Frame(self.tab_container, bg=_BG)

        canvas = tk.Canvas(wrapper, bg=_BG, highlightthickness=0)
        scrollbar = tk.Scrollbar(wrapper, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=_BG)

        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=inner, anchor="nw", tags="inner")
        canvas.configure(yscrollcommand=scrollbar.set)

        def _resize_inner(event):
            canvas.itemconfigure("inner", width=event.width)
        canvas.bind("<Configure>", _resize_inner)

        # Mouse wheel scrolling (Linux uses Button-4/5, others use MouseWheel)
        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        def _on_button4(event):
            canvas.yview_scroll(-3, "units")
        def _on_button5(event):
            canvas.yview_scroll(3, "units")

        canvas.bind_all("<MouseWheel>", _on_mousewheel)
        canvas.bind_all("<Button-4>", _on_button4)
        canvas.bind_all("<Button-5>", _on_button5)

        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        self.tab_frames.append(wrapper)
        return inner

    def _section_label(self, parent: tk.Frame, text: str) -> None:
        tk.Label(parent, text=text.upper(), bg=_BG, fg=_FG3,
                 font=(_FONT, 9, "bold")).pack(anchor="w", pady=(16, 6), padx=4)

    def _field_frame(self, parent: tk.Frame, label: str) -> tk.Frame:
        row = tk.Frame(parent, bg=_BG_PANEL)
        row.pack(fill="x", pady=(0, 6))
        tk.Label(row, text=label, bg=_BG_PANEL, fg=_FG2, font=(_FONT, 9),
                 width=30, anchor="w").pack(side="left", padx=(12, 8), pady=8)
        return row

    def _entry_row(self, parent, label, key, value) -> None:
        row = self._field_frame(parent, label)
        var = tk.StringVar(value=value)
        self.vars[key] = var
        entry = tk.Entry(row, textvariable=var, bg=_BG_INPUT, fg=_FG,
                         insertbackground=_FG, relief="flat", font=(_FONT, 10))
        entry.pack(side="left", fill="x", expand=True, padx=(0, 12), pady=8)

    def _spin_row(self, parent, label, key, value, lo, hi) -> None:
        row = self._field_frame(parent, label)
        var = tk.IntVar(value=value)
        self.vars[key] = var
        spin = tk.Spinbox(
            row, textvariable=var, from_=lo, to=hi, width=8,
            bg=_BG_INPUT, fg=_FG, insertbackground=_FG, relief="flat",
            buttonbackground=_BG_BTN, font=(_FONT, 10),
        )
        spin.pack(side="left", padx=(0, 12), pady=8)

    def _check_row(self, parent, label, key, value) -> None:
        row = self._field_frame(parent, label)
        var = tk.BooleanVar(value=value)
        self.vars[key] = var
        cb = tk.Checkbutton(
            row, variable=var, bg=_BG_PANEL, fg=_FG, selectcolor=_BG_INPUT,
            activebackground=_BG_PANEL, activeforeground=_FG,
            font=(_FONT, 10), relief="flat", bd=0,
        )
        cb.pack(side="left", padx=(0, 12), pady=8)

    def _dropdown_row(self, parent, label, key, value, options) -> None:
        row = self._field_frame(parent, label)
        var = tk.StringVar(value=value)
        self.vars[key] = var
        menu = tk.OptionMenu(row, var, *options)
        menu.configure(
            bg=_BG_INPUT, fg=_FG, activebackground=_BG_BTN_HOVER, activeforeground=_FG,
            relief="flat", font=(_FONT, 10), highlightthickness=0,
        )
        menu["menu"].configure(bg=_BG_INPUT, fg=_FG, activebackground=_BG_PRIMARY,
                               activeforeground=_FG, font=(_FONT, 9))
        menu.pack(side="left", padx=(0, 12), pady=8)

    def _color_row(self, parent, label, key, value) -> None:
        row = self._field_frame(parent, label)
        var = tk.StringVar(value=value)
        self.vars[key] = var
        swatch = tk.Frame(row, bg=value, width=28, height=28, relief="solid", bd=1)
        swatch.pack(side="left", padx=(0, 8), pady=8)
        swatch.pack_propagate(False)
        hex_label = tk.Label(row, textvariable=var, bg=_BG_PANEL, fg=_FG,
                             font=(_FONT, 10))
        hex_label.pack(side="left", padx=(0, 8), pady=8)

        def pick_color():
            result = colorchooser.askcolor(color=var.get(), title="Choose accent color",
                                           parent=self)
            if result and result[1]:
                var.set(result[1])
                swatch.configure(bg=result[1])

        pick_btn = tk.Button(
            row, text="Pick", command=pick_color, bg=_BG_BTN, fg=_FG,
            activebackground=_BG_BTN_HOVER, activeforeground=_FG,
            relief="flat", bd=0, padx=10, pady=4, cursor="hand2",
            font=(_FONT, 9, "bold"),
        )
        pick_btn.pack(side="left", padx=(0, 12), pady=8)

    def _path_row(self, parent, label, key, value) -> None:
        row = self._field_frame(parent, label)
        var = tk.StringVar(value=value)
        self.vars[key] = var
        entry = tk.Entry(row, textvariable=var, bg=_BG_INPUT, fg=_FG,
                         insertbackground=_FG, relief="flat", font=(_FONT, 10))
        entry.pack(side="left", fill="x", expand=True, padx=(0, 4), pady=8)

        def browse():
            if key == "store_path":
                path = filedialog.asksaveasfilename(
                    parent=self, title="Choose store file",
                    defaultextension=".json", filetypes=[("JSON", "*.json")],
                    initialfile=Path(var.get()).name if var.get() else "session_tracker.json",
                )
            else:
                path = filedialog.askdirectory(parent=self, title="Choose directory",
                                               initialdir=var.get() or str(Path.home()))
            if path:
                var.set(path)

        browse_btn = tk.Button(
            row, text="Browse", command=browse, bg=_BG_BTN, fg=_FG,
            activebackground=_BG_BTN_HOVER, activeforeground=_FG,
            relief="flat", bd=0, padx=10, pady=4, cursor="hand2",
            font=(_FONT, 9, "bold"),
        )
        browse_btn.pack(side="left", padx=(0, 12), pady=8)

    def _modal_btn(self, parent, text, command, bg=_BG_BTN) -> tk.Button:
        hover = _BG_PRIMARY_HOVER if bg == _BG_PRIMARY else _BG_BTN_HOVER
        return tk.Button(
            parent, text=text, command=command, bg=bg, fg="#ffffff",
            activebackground=hover, activeforeground="#ffffff",
            relief="flat", bd=0, padx=16, pady=8, cursor="hand2",
            font=(_FONT, 10, "bold"),
        )

    # -- Actions -----------------------------------------------------------

    def _collect(self) -> dict:
        """Read all widget vars back into the settings dict."""
        s = _deep_copy(self.settings)
        # Appearance
        for key in ("accent_color", "font_family", "mono_font"):
            if key in self.vars:
                s["appearance"][key] = self.vars[key].get()
        for key in ("font_size", "tree_row_height", "sidebar_width",
                     "window_width", "window_height"):
            if key in self.vars:
                s["appearance"][key] = self.vars[key].get()
        # Behavior
        for key in ("poll_interval_ms", "notes_save_delay_ms"):
            if key in self.vars:
                s["behavior"][key] = self.vars[key].get()
        for key in ("confirm_deletes", "show_branch_progress", "sidebar_expanded"):
            if key in self.vars:
                s["behavior"][key] = self.vars[key].get()
        if "start_page" in self.vars:
            s["behavior"]["start_page"] = self.vars["start_page"].get()
        # Sessions
        for key in ("stale_timeout_seconds", "heartbeat_interval_seconds"):
            if key in self.vars:
                s["sessions"][key] = self.vars[key].get()
        for key in ("default_provider", "default_model", "default_cwd"):
            if key in self.vars:
                s["sessions"][key] = self.vars[key].get()
        if "auto_close_stale" in self.vars:
            s["sessions"]["auto_close_stale"] = self.vars["auto_close_stale"].get()
        # Storage
        if "store_path" in self.vars:
            s["storage"]["store_path"] = self.vars["store_path"].get()
        if "auto_backup" in self.vars:
            s["storage"]["auto_backup"] = self.vars["auto_backup"].get()
        if "max_backups" in self.vars:
            s["storage"]["max_backups"] = self.vars["max_backups"].get()
        return s

    def _on_apply(self) -> None:
        collected = self._collect()
        save_settings(collected)
        if self.on_apply:
            self.on_apply(collected)
        self.destroy()

    def _on_cancel(self) -> None:
        self.destroy()

    def _on_reset_defaults(self) -> None:
        if not messagebox.askyesno(
            "Reset Settings",
            "Reset all settings to factory defaults?\n\nThis cannot be undone.",
            parent=self,
        ):
            return
        defaults = _deep_copy(DEFAULT_SETTINGS)
        save_settings(defaults)
        if self.on_apply:
            self.on_apply(defaults)
        self.destroy()
