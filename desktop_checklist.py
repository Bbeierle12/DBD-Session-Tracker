#!/usr/bin/env python3
from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import checklist_store
from checklist_store import (
    APP_TITLE,
    HEARTBEAT_TIMEOUT_SECONDS,
    SAVE_PATH,
    active_session_count,
    branch_counts,
    count_items,
    default_state,
    ensure_node_shape,
    ensure_session_shape,
    find_node,
    find_session,
    load_state,
    make_node,
    make_session,
    now_iso,
    save_state,
    session_effective_status,
    session_last_activity,
    set_checked_recursive,
    set_collapsed_recursive,
    touch_session,
)
from settings_modal import SettingsModal, load_settings

# -- Colors ----------------------------------------------------------------
BG_ROOT = "#0f141a"
BG_PANEL = "#151b22"
BG_SIDEBAR = "#121820"
BG_INPUT = "#10161d"
BG_BTN = "#202731"
BG_BTN_HOVER = "#2a3340"
BG_PRIMARY = "#c0392b"
BG_PRIMARY_HOVER = "#9f2f24"
BG_DANGER = "#3a1f22"
BG_DANGER_HOVER = "#53262b"
FG_PRIMARY = "#f9fafb"
FG_SECONDARY = "#9ca3af"
FG_MUTED = "#6b7280"
ACCENT = "#c0392b"
FONT_FAMILY = "Segoe UI"
FONT_MONO = "Consolas"

SIDEBAR_EXPANDED_WIDTH = 280
SIDEBAR_COLLAPSED_WIDTH = 48

# -- Paper theme -----------------------------------------------------------
PAPER_BG = "#faf8f3"
PAPER_TEXT = "#1a1a1a"
PAPER_MUTED = "#8a857e"
PAPER_DONE = "#c0b8ac"
PAPER_RULE = "#e8e3db"
PAPER_RULE_HEAVY = "#d5cec4"
PAPER_SELECTED = "#f0ebe2"
PAPER_BORDER = "#d0c9bf"


class ChecklistApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(APP_TITLE)
        self.settings = load_settings()
        self._apply_settings_globals(self.settings)

        w = self.settings["appearance"]["window_width"]
        h = self.settings["appearance"]["window_height"]
        self.root.geometry(f"{w}x{h}")
        self.root.minsize(900, 580)

        self.state = load_state()
        self.title_var = tk.StringVar(value=self.state["title"])
        self.total_var = tk.StringVar(value="0")
        self.complete_var = tk.StringVar(value="0")
        self.progress_var = tk.StringVar(value="0%")
        self.saved_var = tk.StringVar(value="Never")
        self.session_count_var = tk.StringVar(value="0")
        self.active_session_var = tk.StringVar(value="0")
        self.selection_var = tk.StringVar(value="No checklist item selected")
        self.session_summary_var = tk.StringVar(value="No session selected")
        self.session_path_var = tk.StringVar(value=str(SAVE_PATH))
        self.notes_dirty_after_id: str | None = None
        self.loading_notes = False
        self.last_loaded_mtime = self.store_mtime()
        self.tool_dir = Path(__file__).resolve().parent
        self.current_page = tk.StringVar(value=self.settings["behavior"]["start_page"])
        self.sidebar_expanded = self.settings["behavior"]["sidebar_expanded"]
        self.sidebar_sections: dict[str, dict[str, object]] = {}
        self.page_buttons: dict[str, tk.Button] = {}
        self.page_frames: dict[str, tk.Frame] = {}
        self.selected_node_id: str | None = None

        self.build_ui()
        self.refresh()

        poll_ms = self.settings["behavior"]["poll_interval_ms"]
        self.root.after(poll_ms, self.poll_store)

        if not self.sidebar_expanded:
            self.toggle_sidebar()

    # -- UI construction ---------------------------------------------------

    def build_ui(self) -> None:
        self.root.configure(bg=BG_ROOT)
        self._configure_treeview_style()

        outer = tk.Frame(self.root, bg=BG_ROOT)
        outer.pack(fill="both", expand=True, padx=12, pady=12)

        shell = tk.Frame(outer, bg=BG_ROOT)
        shell.pack(fill="both", expand=True)

        # Sidebar
        self.sidebar_frame = tk.Frame(
            shell, bg=BG_SIDEBAR, bd=1, relief="solid",
            width=SIDEBAR_EXPANDED_WIDTH,
        )
        self.sidebar_frame.pack(side="left", fill="y", padx=(0, 12))
        self.sidebar_frame.pack_propagate(False)

        # Content
        content = tk.Frame(shell, bg=BG_ROOT)
        content.pack(side="left", fill="both", expand=True)

        self._build_sidebar()
        self._build_pages(content)
        self.show_page("checklist")

        # Footer
        footer = tk.Frame(outer, bg=BG_ROOT)
        footer.pack(fill="x", pady=(8, 0))
        tk.Label(footer, textvariable=self.saved_var, bg=BG_ROOT, fg=FG_MUTED,
                 font=(FONT_FAMILY, 9)).pack(side="left")
        tk.Label(footer, textvariable=self.session_path_var, bg=BG_ROOT, fg=FG_MUTED,
                 font=(FONT_FAMILY, 9)).pack(side="right")

    def _configure_treeview_style(self) -> None:
        style = ttk.Style()
        style.theme_use("clam")
        row_h = self.settings["appearance"]["tree_row_height"]
        style.configure(
            "Treeview", rowheight=row_h,
            fieldbackground=BG_PANEL, background=BG_PANEL, foreground=FG_PRIMARY,
        )
        style.configure("Treeview.Heading", background="#1f2731", foreground=FG_PRIMARY)

    # -- Sidebar -----------------------------------------------------------

    def _build_sidebar(self) -> None:
        sb = self.sidebar_frame

        # Collapse / expand toggle
        toggle_bar = tk.Frame(sb, bg=BG_SIDEBAR)
        toggle_bar.pack(fill="x")
        self.sidebar_toggle_btn = tk.Button(
            toggle_bar, text="\u25c0", command=self.toggle_sidebar,
            bg=BG_SIDEBAR, fg=FG_SECONDARY, activebackground=BG_SIDEBAR,
            activeforeground=FG_PRIMARY, relief="flat", bd=0,
            font=(FONT_FAMILY, 12), cursor="hand2", width=3,
        )
        self.sidebar_toggle_btn.pack(anchor="e", padx=4, pady=4)

        # Scrollable sidebar content
        self.sidebar_content = tk.Frame(sb, bg=BG_SIDEBAR)
        self.sidebar_content.pack(fill="both", expand=True)

        # Title
        title_card = tk.Frame(self.sidebar_content, bg=BG_PANEL)
        title_card.pack(fill="x", padx=10, pady=(4, 10))
        tk.Label(title_card, text="Session Tracker", bg=BG_PANEL, fg=FG_PRIMARY,
                 font=(FONT_FAMILY, 14, "bold")).pack(anchor="w", padx=12, pady=(10, 2))
        tk.Label(title_card, text="Workspace Title", bg=BG_PANEL, fg=FG_SECONDARY,
                 font=(FONT_FAMILY, 8, "bold")).pack(anchor="w", padx=12, pady=(6, 0))
        title_entry = tk.Entry(
            title_card, textvariable=self.title_var, bg=BG_INPUT, fg=FG_PRIMARY,
            insertbackground=FG_PRIMARY, relief="flat", font=(FONT_FAMILY, 12, "bold"),
        )
        title_entry.pack(fill="x", padx=12, pady=(4, 10))
        title_entry.bind("<KeyRelease>", self.on_title_change)

        # Page navigation
        nav_section = self._sidebar_section(self.sidebar_content, "Pages")
        self.page_buttons["checklist"] = self._btn(
            nav_section, "Checklist Focus", lambda: self.show_page("checklist"), primary=True,
        )
        self.page_buttons["checklist"].pack(fill="x", pady=(0, 6))
        self.page_buttons["sessions"] = self._btn(
            nav_section, "Sessions & Notes", lambda: self.show_page("sessions"),
        )
        self.page_buttons["sessions"].pack(fill="x")

        # Launch section
        launch_section = self._sidebar_section(self.sidebar_content, "Launch Sessions")
        for label, handler in [
            ("Launch Codex", self.launch_codex),
            ("Launch Claude", self.launch_claude),
            ("Launch Ollama", self.launch_ollama),
            ("Launch Custom", self.launch_custom),
        ]:
            self._btn(launch_section, label, handler, primary=True).pack(fill="x", pady=(0, 6))

        # Data section
        data_section = self._sidebar_section(self.sidebar_content, "Data")
        self._btn(data_section, "Reload Store", self.reload_from_disk).pack(fill="x", pady=(0, 6))
        self._btn(data_section, "Export JSON", self.export_json).pack(fill="x", pady=(0, 6))
        self._btn(data_section, "Import JSON", self.import_json).pack(fill="x", pady=(0, 6))
        self._btn(data_section, "Settings", self.open_settings).pack(fill="x", pady=(0, 6))
        self._btn(data_section, "Reset Workspace", self.reset_state, danger=True).pack(fill="x")

    def _sidebar_section(self, parent: tk.Frame, title: str) -> tk.Frame:
        wrapper = tk.Frame(parent, bg=BG_PANEL)
        wrapper.pack(fill="x", padx=10, pady=(0, 10))
        tk.Label(wrapper, text=title.upper(), bg=BG_PANEL, fg=FG_MUTED,
                 font=(FONT_FAMILY, 8, "bold")).pack(anchor="w", padx=12, pady=(10, 6))
        body = tk.Frame(wrapper, bg=BG_PANEL)
        body.pack(fill="x", padx=10, pady=(0, 10))
        return body

    def toggle_sidebar(self) -> None:
        self.sidebar_expanded = not self.sidebar_expanded
        if self.sidebar_expanded:
            self.sidebar_frame.configure(width=SIDEBAR_EXPANDED_WIDTH)
            self.sidebar_content.pack(fill="both", expand=True)
            self.sidebar_toggle_btn.configure(text="\u25c0")
        else:
            self.sidebar_content.pack_forget()
            self.sidebar_frame.configure(width=SIDEBAR_COLLAPSED_WIDTH)
            self.sidebar_toggle_btn.configure(text="\u25b6")

    # -- Settings ----------------------------------------------------------

    def _apply_settings_globals(self, s: dict) -> None:
        """Push settings into module-level constants and store config."""
        global BG_PRIMARY, BG_PRIMARY_HOVER, ACCENT, FONT_FAMILY, FONT_MONO
        global SIDEBAR_EXPANDED_WIDTH

        ACCENT = s["appearance"]["accent_color"]
        BG_PRIMARY = ACCENT
        # Darken accent for hover
        try:
            r, g, b = int(ACCENT[1:3], 16), int(ACCENT[3:5], 16), int(ACCENT[5:7], 16)
            BG_PRIMARY_HOVER = f"#{max(r-30,0):02x}{max(g-30,0):02x}{max(b-30,0):02x}"
        except Exception:
            BG_PRIMARY_HOVER = "#9f2f24"
        FONT_FAMILY = s["appearance"]["font_family"]
        FONT_MONO = s["appearance"]["mono_font"]
        SIDEBAR_EXPANDED_WIDTH = s["appearance"]["sidebar_width"]

        # Push stale timeout into the store module
        checklist_store.HEARTBEAT_TIMEOUT_SECONDS = s["sessions"]["stale_timeout_seconds"]

        # Push store path if changed
        new_path = Path(s["storage"]["store_path"])
        if new_path != checklist_store.SAVE_PATH:
            checklist_store.SAVE_PATH = new_path
            self.session_path_var.set(str(new_path)) if hasattr(self, "session_path_var") else None

    def open_settings(self) -> None:
        SettingsModal(self.root, self.settings, on_apply=self._on_settings_applied)

    def _on_settings_applied(self, new_settings: dict) -> None:
        self.settings = new_settings
        self._apply_settings_globals(new_settings)

        # Re-apply treeview style with new row height
        self._configure_treeview_style()

        # Update session path display
        self.session_path_var.set(str(checklist_store.SAVE_PATH))

        # Reload state from potentially new path
        self.state = load_state()
        self.title_var.set(self.state["title"])
        self.last_loaded_mtime = self.store_mtime()

        # Refresh page button colors with new accent
        self._refresh_page_buttons()

        # Re-render everything
        self.render()

    # -- Pages -------------------------------------------------------------

    def _build_pages(self, parent: tk.Frame) -> None:
        stack = tk.Frame(parent, bg=BG_ROOT)
        stack.pack(fill="both", expand=True)
        stack.grid_rowconfigure(0, weight=1)
        stack.grid_columnconfigure(0, weight=1)

        checklist_page = tk.Frame(stack, bg=BG_ROOT)
        sessions_page = tk.Frame(stack, bg=BG_ROOT)
        checklist_page.grid(row=0, column=0, sticky="nsew")
        sessions_page.grid(row=0, column=0, sticky="nsew")

        self.page_frames["checklist"] = checklist_page
        self.page_frames["sessions"] = sessions_page

        self._build_checklist_page(checklist_page)
        self._build_sessions_page(sessions_page)

    def _build_checklist_page(self, parent: tk.Frame) -> None:
        panel = tk.Frame(parent, bg=BG_PANEL, bd=1, relief="solid")
        panel.pack(fill="both", expand=True)

        # Header
        header = tk.Frame(panel, bg=BG_PANEL)
        header.pack(fill="x", padx=18, pady=(16, 0))
        tk.Label(header, text="Checklist Focus", bg=BG_PANEL, fg=FG_PRIMARY,
                 font=(FONT_FAMILY, 20, "bold")).pack(side="left")

        # Stats row
        stats = tk.Frame(panel, bg=BG_PANEL)
        stats.pack(fill="x", padx=18, pady=(10, 0))
        for label, var in [
            ("Items", self.total_var), ("Done", self.complete_var),
            ("Progress", self.progress_var), ("Sessions", self.session_count_var),
            ("Active", self.active_session_var),
        ]:
            self._stat_badge(stats, label, var).pack(side="left", padx=(0, 8))

        # Progress bar
        self.progress_canvas = tk.Canvas(panel, height=6, bg=BG_PANEL, highlightthickness=0)
        self.progress_canvas.pack(fill="x", padx=18, pady=(10, 0))

        # Toolbar
        toolbar = tk.Frame(panel, bg=BG_PANEL)
        toolbar.pack(fill="x", padx=18, pady=(10, 0))
        for label, handler, opts in [
            ("+ Category", self.add_root, {"primary": True}),
            ("+ Child", self.add_child, {}),
            ("+ Sibling", self.add_sibling, {}),
            ("Rename", self.rename_selected, {}),
            ("Toggle Done", self.toggle_selected, {}),
            ("Expand All", self.expand_all, {}),
            ("Collapse All", self.collapse_all, {}),
            ("Delete", self.delete_selected, {"danger": True}),
        ]:
            self._btn(toolbar, label, handler, **opts).pack(side="left", padx=(0, 6))

        # Selection info
        tk.Label(panel, textvariable=self.selection_var, bg=BG_PANEL, fg=FG_SECONDARY,
                 font=(FONT_FAMILY, 9)).pack(anchor="w", padx=18, pady=(8, 0))

        # Paper area
        paper_frame = tk.Frame(panel, bg=PAPER_BORDER, bd=1, relief="solid")
        paper_frame.pack(fill="both", expand=True, padx=18, pady=(8, 18))

        self.paper_canvas = tk.Canvas(paper_frame, bg=PAPER_BG, highlightthickness=0)
        paper_scroll = ttk.Scrollbar(paper_frame, orient="vertical",
                                      command=self.paper_canvas.yview)
        self.paper_inner = tk.Frame(self.paper_canvas, bg=PAPER_BG)
        self.paper_inner.bind(
            "<Configure>",
            lambda e: self.paper_canvas.configure(
                scrollregion=self.paper_canvas.bbox("all")),
        )
        self.paper_canvas.create_window((0, 0), window=self.paper_inner,
                                         anchor="nw", tags="paper")
        self.paper_canvas.configure(yscrollcommand=paper_scroll.set)

        def _resize_paper(event):
            self.paper_canvas.itemconfigure("paper", width=event.width)
        self.paper_canvas.bind("<Configure>", _resize_paper)
        self._bind_scroll(self.paper_canvas)

        paper_scroll.pack(side="right", fill="y")
        self.paper_canvas.pack(side="left", fill="both", expand=True)

    # -- Paper checklist rendering -----------------------------------------

    def _bind_scroll(self, widget) -> None:
        widget.bind("<Button-4>",
                     lambda e: self.paper_canvas.yview_scroll(-3, "units"))
        widget.bind("<Button-5>",
                     lambda e: self.paper_canvas.yview_scroll(3, "units"))
        widget.bind("<MouseWheel>",
                     lambda e: self.paper_canvas.yview_scroll(
                         int(-1 * (e.delta / 120)), "units"))

    def _render_paper(self) -> None:
        for w in self.paper_inner.winfo_children():
            w.destroy()

        pad = tk.Frame(self.paper_inner, bg=PAPER_BG, height=8)
        pad.pack(fill="x")
        self._bind_scroll(pad)

        if not self.state["items"]:
            msg = tk.Label(self.paper_inner,
                           text="Add a category to get started.",
                           bg=PAPER_BG, fg=PAPER_MUTED,
                           font=(FONT_FAMILY, 11))
            msg.pack(pady=40)
            self._bind_scroll(msg)
        else:
            self._render_paper_nodes(self.state["items"], depth=0)

        pad_b = tk.Frame(self.paper_inner, bg=PAPER_BG, height=16)
        pad_b.pack(fill="x")
        self._bind_scroll(pad_b)

    def _render_paper_nodes(self, nodes: list[dict], depth: int) -> None:
        for i, node in enumerate(nodes):
            self._render_paper_node(node, depth)

            if node.get("children") and not node.get("collapsed"):
                self._render_paper_nodes(node["children"], depth + 1)

            if i < len(nodes) - 1:
                if depth == 0:
                    sep = tk.Frame(self.paper_inner, bg=PAPER_RULE_HEAVY,
                                   height=2)
                    sep.pack(fill="x", padx=20, pady=(8, 6))
                else:
                    indent = 28 + depth * 28
                    sep = tk.Frame(self.paper_inner, bg=PAPER_RULE, height=1)
                    sep.pack(fill="x", padx=(indent, 20), pady=(3, 3))
                self._bind_scroll(sep)

    def _render_paper_node(self, node: dict, depth: int) -> None:
        node_id = node["id"]
        is_sel = node_id == self.selected_node_id
        is_checked = node.get("checked", False)
        has_children = bool(node.get("children"))
        is_collapsed = node.get("collapsed", False)
        is_root = depth == 0

        bg = PAPER_SELECTED if is_sel else PAPER_BG
        indent = 24 + depth * 28
        top_pad = 10 if is_root else 5

        # Row container
        row = tk.Frame(self.paper_inner, bg=bg)
        row.pack(fill="x")
        row.bind("<Button-1>",
                 lambda e, nid=node_id: self._paper_select(nid))
        self._bind_scroll(row)

        # Main content line
        main = tk.Frame(row, bg=bg)
        main.pack(fill="x", padx=(indent, 20), pady=(top_pad, 0))
        main.bind("<Button-1>",
                  lambda e, nid=node_id: self._paper_select(nid))
        self._bind_scroll(main)

        # Left: arrow + checkbox
        left = tk.Frame(main, bg=bg)
        left.pack(side="left")
        self._bind_scroll(left)

        if has_children:
            arrow_char = "\u25be" if not is_collapsed else "\u25b8"
            arrow = tk.Label(left, text=arrow_char, bg=bg, fg=PAPER_MUTED,
                             font=(FONT_FAMILY, 12), cursor="hand2", width=2)
            arrow.pack(side="left")
            arrow.bind("<Button-1>",
                       lambda e, nid=node_id: self._paper_toggle_collapse(nid))
            self._bind_scroll(arrow)
        else:
            spacer = tk.Label(left, text="", bg=bg, width=2,
                              font=(FONT_FAMILY, 12))
            spacer.pack(side="left")
            self._bind_scroll(spacer)

        check_char = "\u2611" if is_checked else "\u2610"
        check_fg = ACCENT if is_checked else PAPER_MUTED
        check = tk.Label(left, text=check_char, bg=bg, fg=check_fg,
                         font=(FONT_FAMILY, 14), cursor="hand2")
        check.pack(side="left", padx=(0, 10))
        check.bind("<Button-1>",
                   lambda e, nid=node_id: self._paper_toggle_check(nid))
        self._bind_scroll(check)

        # Right: title + details
        right = tk.Frame(main, bg=bg)
        right.pack(side="left", fill="x", expand=True)
        right.bind("<Button-1>",
                   lambda e, nid=node_id: self._paper_select(nid))
        self._bind_scroll(right)

        title_row = tk.Frame(right, bg=bg)
        title_row.pack(fill="x")
        title_row.bind("<Button-1>",
                       lambda e, nid=node_id: self._paper_select(nid))
        self._bind_scroll(title_row)

        title_text = node.get("title", "Untitled")
        if is_root:
            if is_checked:
                title_font = (FONT_FAMILY, 13, "bold overstrike")
            else:
                title_font = (FONT_FAMILY, 13, "bold")
        else:
            if is_checked:
                title_font = (FONT_FAMILY, 11, "overstrike")
            else:
                title_font = (FONT_FAMILY, 11)
        title_fg = PAPER_DONE if is_checked else PAPER_TEXT

        title_lbl = tk.Label(title_row, text=title_text, bg=bg, fg=title_fg,
                             font=title_font, anchor="w", cursor="hand2")
        title_lbl.pack(side="left", fill="x", expand=True)
        title_lbl.bind("<Button-1>",
                       lambda e, nid=node_id: self._paper_select(nid))
        title_lbl.bind("<Double-Button-1>",
                       lambda e, nid=node_id: self._paper_rename(nid))
        self._bind_scroll(title_lbl)

        if has_children:
            bt, bc = branch_counts(node)
            prog_fg = PAPER_DONE if bc == bt else PAPER_MUTED
            prog = tk.Label(title_row, text=f"{bc}/{bt}", bg=bg, fg=prog_fg,
                            font=(FONT_MONO, 9))
            prog.pack(side="right", padx=(8, 0))
            prog.bind("<Button-1>",
                      lambda e, nid=node_id: self._paper_select(nid))
            self._bind_scroll(prog)

        detail_parts = self._node_detail_parts(node)
        if detail_parts:
            detail_text = " \u00b7 ".join(detail_parts)
            detail_lbl = tk.Label(right, text=detail_text, bg=bg,
                                  fg=PAPER_MUTED, font=(FONT_FAMILY, 8),
                                  anchor="w")
            detail_lbl.pack(fill="x", pady=(1, 0))
            detail_lbl.bind("<Button-1>",
                            lambda e, nid=node_id: self._paper_select(nid))
            self._bind_scroll(detail_lbl)

    def _node_detail_parts(self, node: dict) -> list[str]:
        parts: list[str] = []
        created = node.get("created_at", "")
        if created and len(created) >= 10:
            try:
                y, m, d = created[:10].split("-")
                months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
                parts.append(f"{months[int(m) - 1]} {int(d)}")
            except (ValueError, IndexError):
                pass
        children = node.get("children", [])
        if children:
            bt, bc = branch_counts(node)
            n = len(children)
            parts.append(f"{n} item{'s' if n != 1 else ''}")
            if bc == bt and bt > 0:
                parts.append("Complete")
            elif bc > 0:
                parts.append(f"{round(bc / bt * 100)}%")
        prio = node.get("priority", "")
        if prio and prio not in ("", "none"):
            parts.append(prio.title())
        notes = node.get("notes", "")
        if notes:
            preview = notes.replace("\n", " ")[:50]
            if len(notes) > 50:
                preview += "\u2026"
            parts.append(preview)
        return parts

    def _paper_select(self, node_id: str) -> None:
        if self.selected_node_id != node_id:
            self.selected_node_id = node_id
            self.selection_var.set(self._selection_text())
            self._render_paper()

    def _paper_toggle_check(self, node_id: str) -> None:
        ref = find_node(self.state["items"], node_id)
        if ref is None:
            return
        self.selected_node_id = node_id
        set_checked_recursive(ref.node, not ref.node.get("checked", False))
        self.refresh()

    def _paper_toggle_collapse(self, node_id: str) -> None:
        ref = find_node(self.state["items"], node_id)
        if ref is None:
            return
        self.selected_node_id = node_id
        ref.node["collapsed"] = not ref.node.get("collapsed", False)
        self.refresh()

    def _paper_rename(self, node_id: str) -> None:
        ref = find_node(self.state["items"], node_id)
        if ref is None:
            return
        self.selected_node_id = node_id
        title = self.prompt("Rename item:", ref.node["title"])
        if not title:
            return
        ref.node["title"] = title.strip()
        self.refresh()

    def _build_sessions_page(self, parent: tk.Frame) -> None:
        panel = tk.Frame(parent, bg=BG_PANEL, bd=1, relief="solid")
        panel.pack(fill="both", expand=True)

        # Header
        header = tk.Frame(panel, bg=BG_PANEL)
        header.pack(fill="x", padx=18, pady=(16, 0))
        tk.Label(header, text="Sessions & Notes", bg=BG_PANEL, fg=FG_PRIMARY,
                 font=(FONT_FAMILY, 20, "bold")).pack(side="left")

        # Toolbar — session actions on the page itself
        toolbar = tk.Frame(panel, bg=BG_PANEL)
        toolbar.pack(fill="x", padx=18, pady=(10, 0))
        for label, handler, opts in [
            ("+ Session", self.add_session, {"primary": True}),
            ("Edit", self.edit_session, {}),
            ("Mark Active", self.mark_session_active, {}),
            ("Close", self.close_session, {}),
            ("Delete", self.delete_session, {"danger": True}),
        ]:
            self._btn(toolbar, label, handler, **opts).pack(side="left", padx=(0, 6))

        # Paned layout: session list on top, details on bottom
        session_layout = tk.PanedWindow(panel, orient="vertical", bg=BG_PANEL, sashwidth=6)
        session_layout.pack(fill="both", expand=True, padx=18, pady=(10, 18))

        top_panel = tk.Frame(session_layout, bg=BG_PANEL)
        bottom_panel = tk.Frame(session_layout, bg=BG_PANEL)
        session_layout.add(top_panel, minsize=200)
        session_layout.add(bottom_panel, minsize=200)

        # Session tree
        tree_wrap = tk.Frame(top_panel, bg=BG_PANEL)
        tree_wrap.pack(fill="both", expand=True)

        self.sessions_tree = ttk.Treeview(
            tree_wrap, columns=("provider", "status"),
            show="tree headings", selectmode="browse",
        )
        self.sessions_tree.heading("#0", text="Session")
        self.sessions_tree.heading("provider", text="Provider / Model / PID")
        self.sessions_tree.heading("status", text="Status")
        self.sessions_tree.column("#0", width=260, stretch=True)
        self.sessions_tree.column("provider", width=340, stretch=True)
        self.sessions_tree.column("status", width=120, anchor="center", stretch=False)
        self.sessions_tree.pack(side="left", fill="both", expand=True)

        scroll = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.sessions_tree.yview)
        scroll.pack(side="right", fill="y")
        self.sessions_tree.configure(yscrollcommand=scroll.set)
        self.sessions_tree.bind("<<TreeviewSelect>>", self.on_session_select)

        # Session details
        details = tk.Frame(bottom_panel, bg=BG_PANEL)
        details.pack(fill="both", expand=True)
        tk.Label(details, text="Session Details", bg=BG_PANEL, fg=FG_PRIMARY,
                 font=(FONT_FAMILY, 11, "bold")).pack(anchor="w", pady=(0, 4))
        tk.Label(details, textvariable=self.session_summary_var, bg=BG_PANEL, fg=FG_SECONDARY,
                 justify="left", anchor="w", wraplength=860,
                 font=(FONT_FAMILY, 9)).pack(fill="x", pady=(0, 10))

        tk.Label(details, text="Session Notes", bg=BG_PANEL, fg=FG_PRIMARY,
                 font=(FONT_FAMILY, 11, "bold")).pack(anchor="w", pady=(0, 4))
        self.notes_text = tk.Text(
            details, bg=BG_INPUT, fg=FG_PRIMARY, insertbackground=FG_PRIMARY,
            relief="flat", wrap="word", height=12, font=(FONT_MONO, 10),
        )
        self.notes_text.pack(fill="both", expand=True)
        self.notes_text.bind("<KeyRelease>", self.on_notes_change)

    # -- Shared widgets ----------------------------------------------------

    def _btn(self, parent, text, command, primary=False, danger=False) -> tk.Button:
        if primary:
            bg, abg = BG_PRIMARY, BG_PRIMARY_HOVER
        elif danger:
            bg, abg = BG_DANGER, BG_DANGER_HOVER
        else:
            bg, abg = BG_BTN, BG_BTN_HOVER
        return tk.Button(
            parent, text=text, command=command, bg=bg, fg="#ffffff",
            activebackground=abg, activeforeground="#ffffff",
            relief="flat", bd=0, padx=10, pady=6, cursor="hand2",
            font=(FONT_FAMILY, 9, "bold"),
        )

    def _stat_badge(self, parent, label, variable) -> tk.Frame:
        frame = tk.Frame(parent, bg="#1a222c")
        tk.Label(frame, text=label, bg="#1a222c", fg=FG_SECONDARY,
                 font=(FONT_FAMILY, 8, "bold")).pack(side="left", padx=(8, 4), pady=6)
        tk.Label(frame, textvariable=variable, bg="#1a222c", fg=FG_PRIMARY,
                 font=(FONT_FAMILY, 11, "bold")).pack(side="left", padx=(0, 8), pady=6)
        return frame

    # -- Page switching ----------------------------------------------------

    def show_page(self, page: str) -> None:
        if page not in self.page_frames:
            return
        self.current_page.set(page)
        self.page_frames[page].tkraise()
        self._refresh_page_buttons()

    def _refresh_page_buttons(self) -> None:
        for name, button in self.page_buttons.items():
            active = name == self.current_page.get()
            button.configure(
                bg=BG_PRIMARY if active else BG_BTN,
                activebackground=BG_PRIMARY_HOVER if active else BG_BTN_HOVER,
            )

    # -- Data helpers ------------------------------------------------------

    def store_mtime(self) -> float | None:
        try:
            return SAVE_PATH.stat().st_mtime
        except FileNotFoundError:
            return None

    def current_selection_ids(self) -> tuple[str | None, str | None]:
        session_id = (self.sessions_tree.selection()[0]
                      if self.sessions_tree.selection() else None)
        return self.selected_node_id, session_id

    def restore_selection(self, checklist_id: str | None, session_id: str | None) -> None:
        if checklist_id:
            self.selected_node_id = checklist_id
        if session_id and session_id in self.sessions_tree.get_children():
            self.sessions_tree.selection_set(session_id)

    def save(self) -> None:
        self.flush_notes()
        self.state["title"] = self.title_var.get().strip() or "Build Checklist"
        save_state(self.state)
        self.last_loaded_mtime = self.store_mtime()

    # -- Refresh / render --------------------------------------------------

    def refresh_stats(self) -> None:
        total, complete = count_items(self.state["items"])
        percent = 0 if total == 0 else round((complete / total) * 100)
        sessions = self.state.get("sessions", [])

        self.total_var.set(str(total))
        self.complete_var.set(str(complete))
        self.progress_var.set(f"{percent}%")
        self.session_count_var.set(str(len(sessions)))
        self.active_session_var.set(str(active_session_count(sessions)))
        self.saved_var.set(f"Last saved: {self.state.get('last_saved_at') or 'Never'}")

        # Progress bar
        self.progress_canvas.delete("all")
        self.progress_canvas.update_idletasks()
        w = self.progress_canvas.winfo_width()
        self.progress_canvas.create_rectangle(0, 0, w, 6, fill="#1a222c", outline="")
        if total > 0:
            fill_w = max(2, int(w * complete / total))
            self.progress_canvas.create_rectangle(0, 0, fill_w, 6, fill=ACCENT, outline="")

    def refresh_checklist_tree(self) -> None:
        self._render_paper()

    def refresh_sessions_tree(self) -> None:
        current = self.sessions_tree.selection()
        selected_id = current[0] if current else None
        self.sessions_tree.delete(*self.sessions_tree.get_children())

        for session in self.state.get("sessions", []):
            parts = [p for p in [session.get("provider"), session.get("model")] if p]
            provider_model = " / ".join(parts)
            pid = session.get("pid")
            if pid:
                provider_model = f"{provider_model or '-'} / pid:{pid}"
            self.sessions_tree.insert(
                "", "end", iid=session["id"],
                text=session.get("title", "Untitled Session"),
                values=(provider_model or "-", session_effective_status(session)),
            )

        if selected_id and selected_id in self.sessions_tree.get_children():
            self.sessions_tree.selection_set(selected_id)
        self.sync_session_details()

    def render(self) -> None:
        self.refresh_stats()
        self.refresh_checklist_tree()
        self.refresh_sessions_tree()
        self.selection_var.set(self._selection_text())

    def refresh(self) -> None:
        cid, sid = self.current_selection_ids()
        self.save()
        self.render()
        self.restore_selection(cid, sid)

    # -- Event handlers ----------------------------------------------------

    def _selection_text(self) -> str:
        ref = self.current_ref()
        if ref is None:
            return "No checklist item selected"
        bt, bc = branch_counts(ref.node)
        return f"Selected: {ref.node['title']}  \u2502  Branch: {bc}/{bt}"

    def current_ref(self):
        if not self.selected_node_id:
            return None
        return find_node(self.state["items"], self.selected_node_id)

    def current_session_ref(self):
        sel = self.sessions_tree.selection()
        return find_session(self.state.get("sessions", []), sel[0]) if sel else None

    def sync_session_details(self) -> None:
        ref = self.current_session_ref()
        self.loading_notes = True
        self.notes_text.delete("1.0", tk.END)

        if ref is None:
            self.session_summary_var.set("No session selected")
            self.loading_notes = False
            return

        s = ref.session
        eff = session_effective_status(s)
        last = session_last_activity(s)
        last_text = last.isoformat(timespec="seconds") if last else "-"
        summary = (
            f"Provider: {s.get('provider') or '-'}  |  "
            f"Model: {s.get('model') or '-'}  |  "
            f"Terminal: {s.get('terminal') or '-'}\n"
            f"Status: {eff}  |  "
            f"PID: {s.get('pid') or '-'}  |  "
            f"Source: {s.get('source') or '-'}\n"
            f"CWD: {s.get('cwd') or '-'}\n"
            f"Command: {s.get('command') or '-'}\n"
            f"Opened: {s.get('opened_at') or '-'}  |  "
            f"Heartbeat: {s.get('last_heartbeat_at') or '-'}  |  "
            f"Last activity: {last_text}\n"
            f"Closed: {s.get('closed_at') or '-'}  |  "
            f"Exit: {s.get('exit_code') if s.get('exit_code') is not None else '-'}"
        )
        self.session_summary_var.set(summary)
        self.notes_text.insert("1.0", s.get("notes", ""))
        self.loading_notes = False

    def flush_notes(self) -> None:
        if self.loading_notes:
            return
        ref = self.current_session_ref()
        if ref is None:
            return
        ref.session["notes"] = self.notes_text.get("1.0", tk.END).rstrip()

    def schedule_notes_save(self) -> None:
        if self.notes_dirty_after_id is not None:
            self.root.after_cancel(self.notes_dirty_after_id)
        delay = self.settings["behavior"]["notes_save_delay_ms"]
        self.notes_dirty_after_id = self.root.after(delay, self._commit_notes)

    def _commit_notes(self) -> None:
        self.notes_dirty_after_id = None
        cid, sid = self.current_selection_ids()
        self.save()
        self.render()
        self.restore_selection(cid, sid)

    def on_title_change(self, _event=None) -> None:
        self.state["title"] = self.title_var.get().strip() or "Build Checklist"
        self.refresh()

    def on_notes_change(self, _event=None) -> None:
        if self.loading_notes:
            return
        self.flush_notes()
        self.schedule_notes_save()

    def on_session_select(self, _event=None) -> None:
        self.sync_session_details()

    # -- Store polling -----------------------------------------------------

    def reload_from_disk(self) -> None:
        cid, sid = self.current_selection_ids()
        self.state = load_state()
        self.title_var.set(self.state["title"])
        self.last_loaded_mtime = self.store_mtime()
        self.render()
        self.restore_selection(cid, sid)

    def poll_store(self) -> None:
        try:
            mt = self.store_mtime()
            if (
                mt is not None
                and self.last_loaded_mtime is not None
                and mt > self.last_loaded_mtime
                and self.notes_dirty_after_id is None
            ):
                self.reload_from_disk()
        finally:
            poll_ms = self.settings["behavior"]["poll_interval_ms"]
            self.root.after(poll_ms, self.poll_store)

    # -- Checklist actions -------------------------------------------------

    def prompt(self, prompt: str, initial: str = "") -> str | None:
        return simpledialog.askstring(APP_TITLE, prompt, initialvalue=initial, parent=self.root)

    def add_root(self) -> None:
        title = self.prompt("Main category name:", "New Main Category")
        if not title:
            return
        self.state["items"].append(make_node(title.strip()))
        self.refresh()

    def add_child(self) -> None:
        ref = self.current_ref()
        if ref is None:
            messagebox.showinfo(APP_TITLE, "Select a checklist item first.")
            return
        title = self.prompt("Child item name:", "New Subitem")
        if not title:
            return
        ref.node.setdefault("children", []).append(make_node(title.strip()))
        ref.node["collapsed"] = False
        self.selected_node_id = ref.node["id"]
        self.refresh()

    def add_sibling(self) -> None:
        ref = self.current_ref()
        if ref is None:
            messagebox.showinfo(APP_TITLE, "Select a checklist item first.")
            return
        title = self.prompt("Sibling item name:", "New Item")
        if not title:
            return
        ref.siblings.insert(ref.index + 1, make_node(title.strip()))
        self.refresh()

    def rename_selected(self) -> None:
        ref = self.current_ref()
        if ref is None:
            messagebox.showinfo(APP_TITLE, "Select a checklist item first.")
            return
        title = self.prompt("Rename item:", ref.node["title"])
        if not title:
            return
        ref.node["title"] = title.strip()
        self.refresh()

    def toggle_selected(self) -> None:
        ref = self.current_ref()
        if ref is None:
            messagebox.showinfo(APP_TITLE, "Select a checklist item first.")
            return
        set_checked_recursive(ref.node, not ref.node.get("checked", False))
        self.selected_node_id = ref.node["id"]
        self.refresh()

    def delete_selected(self) -> None:
        ref = self.current_ref()
        if ref is None:
            messagebox.showinfo(APP_TITLE, "Select a checklist item first.")
            return
        if self.settings["behavior"]["confirm_deletes"]:
            if not messagebox.askyesno(
                APP_TITLE, f"Delete '{ref.node['title']}' and all children?", parent=self.root,
            ):
                return
        ref.siblings.pop(ref.index)
        self.selected_node_id = None
        self.refresh()

    def expand_all(self) -> None:
        set_collapsed_recursive(self.state["items"], False)
        self.refresh()

    def collapse_all(self) -> None:
        set_collapsed_recursive(self.state["items"], True)
        self.refresh()

    # -- Session actions ---------------------------------------------------

    def add_session(self) -> None:
        title = self.prompt("Session title:", "New AI Session")
        if not title:
            return
        sd = self.settings["sessions"]
        provider = self.prompt("Provider / tool:", sd["default_provider"]) or ""
        model = self.prompt("Model:", sd["default_model"]) or ""
        terminal = self.prompt("Terminal command:", "") or ""
        command = self.prompt("Command:", terminal) or ""
        default_cwd = sd["default_cwd"] or str(Path.cwd())
        cwd = self.prompt("Working directory:", default_cwd) or ""
        session = make_session(
            title=title.strip(), provider=provider.strip(), model=model.strip(),
            terminal=terminal.strip(), command=command.strip(), cwd=cwd.strip(),
            source="manual",
        )
        self.state.setdefault("sessions", []).insert(0, session)
        self.refresh()
        self.sessions_tree.selection_set(session["id"])
        self.sync_session_details()

    def edit_session(self) -> None:
        ref = self.current_session_ref()
        if ref is None:
            messagebox.showinfo(APP_TITLE, "Select a session first.")
            return
        s = ref.session
        title = self.prompt("Session title:", s.get("title", ""))
        if not title:
            return
        provider = self.prompt("Provider:", s.get("provider", "")) or ""
        model = self.prompt("Model:", s.get("model", "")) or ""
        terminal = self.prompt("Terminal:", s.get("terminal", "")) or ""
        command = self.prompt("Command:", s.get("command", "")) or ""
        cwd = self.prompt("Working directory:", s.get("cwd", "")) or ""
        s["title"] = title.strip()
        s["provider"] = provider.strip()
        s["model"] = model.strip()
        s["terminal"] = terminal.strip()
        s["command"] = command.strip()
        s["cwd"] = cwd.strip()
        touch_session(s)
        self.refresh()
        self.sessions_tree.selection_set(s["id"])
        self.sync_session_details()

    def mark_session_active(self) -> None:
        ref = self.current_session_ref()
        if ref is None:
            messagebox.showinfo(APP_TITLE, "Select a session first.")
            return
        ref.session["status"] = "active"
        ref.session["closed_at"] = None
        ref.session["exit_code"] = None
        touch_session(ref.session)
        self.refresh()

    def close_session(self) -> None:
        ref = self.current_session_ref()
        if ref is None:
            messagebox.showinfo(APP_TITLE, "Select a session first.")
            return
        ref.session["status"] = "closed"
        stamp = now_iso()
        ref.session["closed_at"] = stamp
        ref.session["updated_at"] = stamp
        self.refresh()

    def delete_session(self) -> None:
        ref = self.current_session_ref()
        if ref is None:
            messagebox.showinfo(APP_TITLE, "Select a session first.")
            return
        if self.settings["behavior"]["confirm_deletes"]:
            if not messagebox.askyesno(
                APP_TITLE, f"Delete session '{ref.session['title']}'?", parent=self.root,
            ):
                return
        self.state["sessions"].pop(ref.index)
        self.refresh()

    # -- Launchers ---------------------------------------------------------

    def default_launch_cwd(self) -> str:
        ref = self.current_session_ref()
        if ref and ref.session.get("cwd"):
            return ref.session["cwd"]
        return self.settings["sessions"]["default_cwd"] or str(Path.cwd())

    def detect_terminal_emulator(self) -> list[str] | None:
        for binary, cmd in [
            ("x-terminal-emulator", ["x-terminal-emulator", "-e"]),
            ("gnome-terminal", ["gnome-terminal", "--"]),
            ("konsole", ["konsole", "-e"]),
            ("kitty", ["kitty", "-e"]),
            ("alacritty", ["alacritty", "-e"]),
            ("xfce4-terminal", ["xfce4-terminal", "-x"]),
            ("xterm", ["xterm", "-e"]),
        ]:
            if shutil.which(binary):
                return cmd
        return None

    def launch_wrapped_session(self, *, title, provider, model, terminal, command, cwd, notes=""):
        terminal_cmd = self.detect_terminal_emulator()
        if terminal_cmd is None:
            messagebox.showerror(APP_TITLE, "No supported terminal emulator found.", parent=self.root)
            return

        register_script = self.tool_dir / "register_ai_session.py"
        wrapper = [
            sys.executable, str(register_script), "wrap",
            "--title", title, "--provider", provider, "--model", model,
            "--terminal", terminal, "--cwd", cwd,
        ]
        if notes:
            wrapper.extend(["--notes", notes])
        wrapper.append("--")
        wrapper.extend(command)

        shell_command = " ".join(shlex.quote(p) for p in wrapper)
        spawn = terminal_cmd + ["bash", "-lc", shell_command]

        try:
            subprocess.Popen(spawn, cwd=cwd, start_new_session=True)
        except Exception as exc:
            messagebox.showerror(APP_TITLE, f"Could not launch session:\n{exc}", parent=self.root)
            return
        self.root.after(1200, self.reload_from_disk)

    def launch_codex(self) -> None:
        title = self.prompt("Session title:", "Codex Session")
        if not title:
            return
        cwd = self.prompt("Working directory:", self.default_launch_cwd())
        if not cwd:
            return
        self.launch_wrapped_session(
            title=title.strip(), provider="Codex", model="GPT-5",
            terminal="codex", command=["codex"], cwd=cwd.strip(),
        )

    def launch_claude(self) -> None:
        title = self.prompt("Session title:", "Claude Session")
        if not title:
            return
        model = self.prompt("Model label:", "Sonnet") or "Sonnet"
        cwd = self.prompt("Working directory:", self.default_launch_cwd())
        if not cwd:
            return
        self.launch_wrapped_session(
            title=title.strip(), provider="Claude", model=model.strip(),
            terminal="claude", command=["claude"], cwd=cwd.strip(),
        )

    def launch_ollama(self) -> None:
        title = self.prompt("Session title:", "Ollama Session")
        if not title:
            return
        model = self.prompt("Ollama model:", "mistral")
        if not model:
            return
        cwd = self.prompt("Working directory:", self.default_launch_cwd())
        if not cwd:
            return
        self.launch_wrapped_session(
            title=title.strip(), provider="Ollama", model=model.strip(),
            terminal=f"ollama run {model.strip()}", command=["ollama", "run", model.strip()],
            cwd=cwd.strip(),
        )

    def launch_custom(self) -> None:
        title = self.prompt("Session title:", "Custom Session")
        if not title:
            return
        provider = self.prompt("Provider / tool:", "Custom") or "Custom"
        model = self.prompt("Model label:", "") or ""
        terminal = self.prompt("Terminal label:", provider) or provider
        command_text = self.prompt("Command to run:", "")
        if not command_text:
            return
        cwd = self.prompt("Working directory:", self.default_launch_cwd())
        if not cwd:
            return
        notes = self.prompt("Notes:", "") or ""
        try:
            cmd_parts = shlex.split(command_text)
        except ValueError as exc:
            messagebox.showerror(APP_TITLE, f"Invalid command:\n{exc}", parent=self.root)
            return
        if not cmd_parts:
            messagebox.showerror(APP_TITLE, "Command cannot be empty.", parent=self.root)
            return
        self.launch_wrapped_session(
            title=title.strip(), provider=provider.strip(), model=model.strip(),
            terminal=terminal.strip(), command=cmd_parts, cwd=cwd.strip(), notes=notes.strip(),
        )

    # -- Data operations ---------------------------------------------------

    def _auto_backup(self) -> None:
        """Create a numbered backup of the store file if auto_backup is enabled."""
        if not self.settings["storage"]["auto_backup"]:
            return
        store = Path(checklist_store.SAVE_PATH)
        if not store.exists():
            return
        max_backups = self.settings["storage"]["max_backups"]
        backup_dir = store.parent
        stem = store.stem
        suffix = store.suffix
        # Rotate existing backups
        for i in range(max_backups, 1, -1):
            older = backup_dir / f"{stem}.backup{i-1}{suffix}"
            newer = backup_dir / f"{stem}.backup{i}{suffix}"
            if older.exists():
                older.rename(newer)
        # Create backup #1
        first = backup_dir / f"{stem}.backup1{suffix}"
        try:
            import shutil as _shutil
            _shutil.copy2(str(store), str(first))
        except Exception:
            pass
        # Prune beyond max
        for i in range(max_backups + 1, max_backups + 10):
            stale = backup_dir / f"{stem}.backup{i}{suffix}"
            if stale.exists():
                stale.unlink()

    def export_json(self) -> None:
        slug = self.state["title"].strip().replace(" ", "-").lower() or "dbd-workspace"
        target = filedialog.asksaveasfilename(
            parent=self.root, title="Export workspace",
            defaultextension=".json", filetypes=[("JSON files", "*.json")],
            initialfile=f"{slug}.json",
        )
        if not target:
            return
        self.flush_notes()
        Path(target).write_text(json.dumps(self.state, indent=2), encoding="utf-8")
        messagebox.showinfo(APP_TITLE, f"Exported to:\n{target}", parent=self.root)

    def import_json(self) -> None:
        source = filedialog.askopenfilename(
            parent=self.root, title="Import workspace",
            filetypes=[("JSON files", "*.json")],
        )
        if not source:
            return
        self._auto_backup()
        try:
            raw = json.loads(Path(source).read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
                raise ValueError("Invalid workspace JSON")
            self.state = {
                "title": raw.get("title", "Imported Checklist"),
                "last_saved_at": None,
                "items": [ensure_node_shape(n) for n in raw["items"]],
                "sessions": [ensure_session_shape(s) for s in raw.get("sessions", [])],
            }
            self.title_var.set(self.state["title"])
            self.refresh()
        except Exception as exc:
            messagebox.showerror(APP_TITLE, f"Import failed:\n{exc}", parent=self.root)

    def reset_state(self) -> None:
        if not messagebox.askyesno(
            APP_TITLE, "Reset workspace to default template?", parent=self.root,
        ):
            return
        self._auto_backup()
        self.state = default_state()
        self.title_var.set(self.state["title"])
        self.refresh()


def main() -> None:
    root = tk.Tk()
    ChecklistApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
