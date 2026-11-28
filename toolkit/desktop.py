"""Desktop window for the toolkit (Tkinter, part of Python on Windows and macOS).

Same actions as the menu and the web page, in a normal program window. All
logic comes from the shared modules; this file only builds the widgets.
"""
import shutil
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from . import actions, connection, plain, rights
from . import settings as st
from .jobs import JobManager
from .texts import Translator

COLORS = {"ok": "#127a3d", "warn": "#8a5a00", "fail": "#b42318", "info": "#1f4f8a"}
MARKS = {"ok": "✔", "warn": "!", "fail": "✘", "info": "•"}
LANG_NAMES = {"de": "Deutsch", "en": "English"}


class ScrollFrame(ttk.Frame):
    """A frame whose content scrolls vertically (and horizontally if wide=True)."""

    def __init__(self, parent, wide=False):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        self.inner = ttk.Frame(self.canvas)
        vbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=vbar.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vbar.grid(row=0, column=1, sticky="ns")
        if wide:
            hbar = ttk.Scrollbar(self, orient="horizontal", command=self.canvas.xview)
            self.canvas.configure(xscrollcommand=hbar.set)
            hbar.grid(row=1, column=0, sticky="ew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        if not wide:
            self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.window, width=e.width))
        self.canvas.bind("<Enter>", lambda e: self.canvas.bind_all("<MouseWheel>", self._wheel))
        self.canvas.bind("<Leave>", lambda e: self.canvas.unbind_all("<MouseWheel>"))

    def _wheel(self, event):
        self.canvas.yview_scroll(int(-event.delta / 120) or (-1 if event.delta > 0 else 1), "units")


class DesktopApp:
    def __init__(self, root, settings_path=st.DEFAULT_PATH, jobs=None, check=connection.check,
                 open_url=webbrowser.open, group_exists=None):
        self.root = root
        self.path = Path(settings_path)
        self.values, self.exists = st.load(self.path)
        self.jobs = jobs or JobManager()
        self.check = check
        self.open_url = open_url
        self.group_exists = group_exists or connection.group_exists
        self.connection = None
        self.current_job = None
        self._build()
        if st.missing(self.values):
            self.show_settings()
        else:
            self.show_home()

    @property
    def t(self):
        return Translator(self.values.get("language"))

    # --- frame and helpers -----------------------------------------------------

    def _build(self):
        root = self.root
        root.title(self.t("title"))
        root.minsize(860, 560)
        root.geometry("1120x720")
        style = ttk.Style(root)
        if sys.platform.startswith("linux") and "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Heading.TLabel", font=("TkDefaultFont", 16, "bold"))
        style.configure("Sub.TLabel", font=("TkDefaultFont", 11, "bold"))
        style.configure("Muted.TLabel", foreground="#5b6475")
        style.configure("Nav.TButton", anchor="w", padding=(12, 8))
        style.configure("Primary.TButton", padding=(14, 8))
        for level, color in COLORS.items():
            style.configure(f"{level}.TLabel", foreground=color)
        root.columnconfigure(1, weight=1)
        root.rowconfigure(0, weight=1)
        self.nav = ttk.Frame(root, padding=(8, 12))
        self.nav.grid(row=0, column=0, sticky="ns")
        self.content = ttk.Frame(root, padding=(20, 16))
        self.content.grid(row=0, column=1, sticky="nsew")
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self._build_nav()

    def _build_nav(self):
        for child in self.nav.winfo_children():
            child.destroy()
        t = self.t
        entries = [("web_home", self.show_home), ("menu_create", self.show_create), ("menu_rights", self.show_rights),
                   ("menu_check", self.show_check), ("menu_group_report", self.show_reports),
                   ("menu_backup", self.show_backup), ("menu_settings", self.show_settings), ("web_quit", self.quit)]
        for i, (key, command) in enumerate(entries):
            label = t(key).split(":")[0] if key == "menu_group_report" else t(key)
            ttk.Button(self.nav, text=label, style="Nav.TButton", command=command, width=38).grid(
                row=i, column=0, sticky="ew", pady=2)

    def clear(self, title):
        for child in self.content.winfo_children():
            child.destroy()
        self.content.columnconfigure(0, weight=1)
        for r in range(20):
            self.content.rowconfigure(r, weight=0)
        ttk.Label(self.content, text=title, style="Heading.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 12))
        body = ttk.Frame(self.content)
        body.grid(row=1, column=0, sticky="nsew")
        self.content.rowconfigure(1, weight=1)
        body.columnconfigure(0, weight=1)
        return body

    def text(self, parent, text, row, level=None, style=None, pady=(0, 8)):
        label = ttk.Label(parent, text=f"{MARKS[level]} {text}" if level else text,
                          style=style or (f"{level}.TLabel" if level else "TLabel"), wraplength=600, justify="left")
        label.grid(row=row, column=0, sticky="w", pady=pady)
        return label

    def results(self, parent, results, row):
        t = self.t
        for level, key, params in results:
            params = {k: (t(v) if k == "app" else v) for k, v in params.items()}
            self.text(parent, t(key, **params), row, level, pady=(0, 2))
            row += 1
        return row

    def in_background(self, work, then):
        """Run work() in a thread (network calls), then call then(result) in the window."""
        box = {}

        def run():
            try:
                box["result"] = work()
            except Exception as e:  # shown to the user instead of freezing the window
                box["error"] = e
        thread = threading.Thread(target=run, daemon=True)
        thread.start()

        def poll():
            if thread.is_alive():
                self.root.after(100, poll)
            elif "error" in box:
                messagebox.showerror(self.t("title"), str(box["error"]), parent=self.root)
            else:
                then(box.get("result"))
        self.root.after(100, poll)

    def blocked(self, body):
        """Show why actions cannot run yet. Returns True if blocked."""
        t = self.t
        if st.missing(self.values):
            self.text(body, t("need_settings"), 0, "warn")
            ttk.Button(body, text=t("menu_settings"), command=self.show_settings).grid(row=1, column=0, sticky="w")
            return True
        found = st.problems(self.values)
        if found:
            self.text(body, t("settings_problems"), 0, "fail")
            for i, (key, code) in enumerate(found, start=1):
                self.text(body, t(code, label=t("label_" + key)), i, "fail", pady=(0, 2))
            ttk.Button(body, text=t("menu_settings"), command=self.show_settings).grid(row=len(found) + 1, column=0,
                                                                                        sticky="w", pady=8)
            return True
        if self.jobs.busy():
            self.text(body, t("web_busy"), 0, "warn")
            running = [j for j in self.jobs.jobs.values() if j.running][0]
            ttk.Button(body, text=running.title, command=lambda: self.show_job(running)).grid(row=1, column=0, sticky="w")
            return True
        return False

    def start(self, job):
        if job is None:
            body = self.clear(self.t("title"))
            self.text(body, self.t("web_busy"), 0, "warn")
        else:
            self.show_job(job)

    def open_target(self, target):
        url = target.resolve().as_uri() if isinstance(target, Path) else target
        try:
            self.open_url(url)
        except Exception:
            pass

    # --- start -----------------------------------------------------------------

    def show_home(self):
        t = self.t
        body = self.clear(t("menu_heading"))
        if st.missing(self.values):
            return self.show_settings()
        status = ttk.Frame(body)
        status.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        status.columnconfigure(0, weight=1)

        def show_status(results):
            for child in status.winfo_children():
                child.destroy()
            if connection.ok(results):
                self.text(status, t("status_connected", url=self.values["server_url"], user=self.values["admin_user"]),
                          0, "ok")
            else:
                self.text(status, t("status_problem"), 0, "fail")
                self.results(status, results, 1)

        if self.connection is None:
            self.text(status, t("conn_testing", url=self.values["server_url"]), 0, "info")
            self.in_background(lambda: self.check(self.values), lambda r: (setattr(self, "connection", r), show_status(r)))
        else:
            show_status(self.connection)

        cards = ttk.Frame(body)
        cards.grid(row=1, column=0, sticky="nsew")
        items = [("create", self.show_create), ("rights", self.show_rights), ("check", self.show_check),
                 ("group_report", self.show_reports), ("usage_report", self.show_reports), ("backup", self.show_backup)]
        for i, (key, command) in enumerate(items):
            card = ttk.LabelFrame(cards, padding=12)
            card.grid(row=i // 2, column=i % 2, sticky="nsew", padx=(0, 12), pady=(0, 12))
            ttk.Label(card, text=t("menu_" + key), style="Sub.TLabel", wraplength=300, justify="left").grid(
                row=0, column=0, sticky="w")
            ttk.Label(card, text=t("web_card_" + key), style="Muted.TLabel", wraplength=300, justify="left").grid(
                row=1, column=0, sticky="w", pady=(4, 8))
            ttk.Button(card, text=t("web_open"), command=command).grid(row=2, column=0, sticky="w")
            card.rowconfigure(1, weight=1)
        cards.columnconfigure(0, weight=1, uniform="c")
        cards.columnconfigure(1, weight=1, uniform="c")

    # --- settings ----------------------------------------------------------------

    def show_settings(self, messages=(), results=None, errors=None):
        t = self.t
        body = self.clear(t("settings_heading"))
        body.rowconfigure(0, weight=1)
        scroll = ScrollFrame(body)
        scroll.grid(row=0, column=0, sticky="nsew")
        form = scroll.inner
        form.columnconfigure(0, weight=1)
        row = 0
        if st.missing(self.values) and not messages:
            self.text(form, t("web_welcome"), row, "info")
            row += 1
        for level, text in messages:
            self.text(form, text, row, level)
            row += 1
        if errors:
            self.text(form, t("settings_problems"), row, "fail")
            row += 1
            for key, code in errors:
                self.text(form, t(code, label=t("label_" + key)), row, "fail", pady=(0, 2))
                row += 1
        if results:
            row = self.results(form, results, row)

        self.vars = {}
        lang = tk.StringVar(value=LANG_NAMES.get(self.values.get("language"), "English"))
        ttk.Label(form, text=t("label_language"), style="Sub.TLabel").grid(row=row, column=0, sticky="w", pady=(8, 2))
        ttk.Combobox(form, textvariable=lang, values=list(LANG_NAMES.values()), state="readonly", width=20).grid(
            row=row + 1, column=0, sticky="w")
        row += 2

        def field(parent, key, r):
            f = st.FIELDS_BY_KEY[key]
            ttk.Label(parent, text=t("label_" + key), style="Sub.TLabel").grid(row=r, column=0, sticky="w", pady=(10, 2))
            var = tk.StringVar(value="" if f.secret else self.values.get(key, ""))
            ttk.Entry(parent, textvariable=var, width=60, show="•" if f.secret else "").grid(row=r + 1, column=0, sticky="w")
            hint = t("ask_" + key)
            if f.secret and self.values.get(key):
                hint += " " + t("web_password_keep")
            ttk.Label(parent, text=hint, style="Muted.TLabel", wraplength=640, justify="left").grid(
                row=r + 2, column=0, sticky="w")
            self.vars[key] = var
            return r + 3

        basic = ttk.LabelFrame(form, text=t("web_basic"), padding=12)
        basic.grid(row=row, column=0, sticky="ew", pady=(12, 8))
        r = 0
        for key in ("server_url", "admin_user", "app_password"):
            r = field(basic, key, r)
        row += 1
        advanced = ttk.LabelFrame(form, text=t("web_advanced"), padding=12)
        advanced.grid(row=row, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(advanced, text=t("web_advanced_hint"), style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        r = 1
        for f in st.FIELDS:
            if not f.basic:
                r = field(advanced, f.key, r)
        row += 1

        def save():
            names = {v: k for k, v in LANG_NAMES.items()}
            self.values["language"] = names.get(lang.get(), "en")
            for key, var in self.vars.items():
                value = var.get().strip()
                if st.FIELDS_BY_KEY[key].secret and not value:
                    continue
                self.values[key] = st.normalize_url(value) if key == "server_url" else value
            st.save(self.values, self.path)
            self.exists = True
            self.root.title(self.t("title"))
            self._build_nav()
            errors = st.problems(self.values)
            saved = [("ok", self.t("settings_saved", path=self.path))]
            if st.missing(self.values):
                return self.show_settings(saved, None, errors)

            def tested(results):
                self.connection = results
                summary = ("ok", self.t("conn_all_good")) if connection.ok(results) else ("fail", self.t("conn_fix_hint"))
                self.show_settings(saved + [summary], results, errors)
            self.in_background(lambda: self.check(self.values), tested)

        ttk.Button(form, text=t("web_save_test"), style="Primary.TButton", command=save).grid(
            row=row, column=0, sticky="w", pady=(8, 16))

    # --- create a working group ----------------------------------------------------

    def show_create(self, name="", error=None):
        t = self.t
        body = self.clear(t("create_heading"))
        if self.blocked(body):
            return
        if error:
            self.text(body, t(error), 0, "fail")
        ttk.Label(body, text=t("web_name"), style="Sub.TLabel").grid(row=1, column=0, sticky="w")
        var = tk.StringVar(value=name)
        entry = ttk.Entry(body, textvariable=var, width=40)
        entry.grid(row=2, column=0, sticky="w", pady=(2, 2))
        entry.focus_set()
        ttk.Label(body, text=t("web_name_hint"), style="Muted.TLabel").grid(row=3, column=0, sticky="w")

        def preview(*_):
            name = var.get().strip()
            problem = plain.check_group_name(name)
            if problem:
                return self.show_create(name, problem)
            self.in_background(lambda: self.group_exists(self.values, name), lambda exists: self.show_plan(name, exists))
        entry.bind("<Return>", preview)
        ttk.Button(body, text=t("web_preview"), style="Primary.TButton", command=preview).grid(
            row=4, column=0, sticky="w", pady=12)

    def show_plan(self, name, exists):
        t = self.t
        body = self.clear(t("create_heading"))
        row = 0
        if exists:
            self.text(body, t("create_exists", name=name), row, "warn")
            row += 1
        elif exists is None:
            self.text(body, t("create_exists_unknown", name=name), row, "warn")
            row += 1
        self.text(body, t("create_plan"), row)
        row += 1
        for line in plain.group_plan(self.values, name, t):
            self.text(body, line, row, "info", pady=(0, 2))
            row += 1
        ttk.Label(body, text=t("web_confirm_password", user=self.values.get("admin_user")), style="Sub.TLabel").grid(
            row=row, column=0, sticky="w", pady=(12, 2))
        password = tk.StringVar()
        entry = ttk.Entry(body, textvariable=password, show="•", width=40)
        entry.grid(row=row + 1, column=0, sticky="w")
        entry.focus_set()
        ttk.Label(body, text=t("web_confirm_password_hint"), style="Muted.TLabel").grid(row=row + 2, column=0, sticky="w")
        buttons = ttk.Frame(body)
        buttons.grid(row=row + 3, column=0, sticky="w", pady=12)

        def go(*_):
            if password.get():
                self.start(actions.create_group(self.jobs, self.values, self.t, name, password.get()))
        entry.bind("<Return>", go)
        ttk.Button(buttons, text=t("web_create_go"), style="Primary.TButton", command=go).grid(row=0, column=0)
        ttk.Button(buttons, text=t("web_cancel"), command=self.show_create).grid(row=0, column=1, padx=8)

    # --- rights files ----------------------------------------------------------------

    def show_rights(self, select=None, message=None):
        t = self.t
        body = self.clear(t("rights_heading"))
        if self.blocked(body):
            return
        if message:
            self.text(body, message[1], 0, message[0])
        files = plain.rights_files(self.values)
        pane = ttk.Frame(body)
        pane.grid(row=1, column=0, sticky="nsew")
        body.rowconfigure(1, weight=1)
        pane.columnconfigure(1, weight=1)
        pane.rowconfigure(1, weight=1)
        ttk.Label(pane, text=t("rights_files"), style="Sub.TLabel").grid(row=0, column=0, sticky="w")
        listbox = tk.Listbox(pane, width=28, exportselection=False, activestyle="none")
        listbox.grid(row=1, column=0, sticky="ns", padx=(0, 12))
        for p in files:
            listbox.insert("end", p.name)
        summary = tk.Text(pane, wrap="word", height=20, borderwidth=1, relief="solid", padx=8, pady=8, font="TkDefaultFont")
        summary.grid(row=1, column=1, sticky="nsew")
        buttons = ttk.Frame(pane)
        buttons.grid(row=2, column=0, columnspan=2, sticky="w", pady=10)
        selected = {"path": None}

        def show_summary(*_):
            sel = listbox.curselection()
            summary.configure(state="normal")
            summary.delete("1.0", "end")
            if not sel:
                summary.insert("end", t("desk_select_file") if files else t("rights_none", folder=st.rules_dir(self.values)))
                selected["path"] = None
            else:
                path = files[sel[0]]
                selected["path"] = path
                try:
                    summary.insert("end", "\n".join(plain.rights_summary(path, t)))
                except ValueError as e:
                    summary.insert("end", t("rights_invalid", error=e))
            summary.configure(state="disabled")
        listbox.bind("<<ListboxSelect>>", show_summary)
        if files:
            index = next((i for i, p in enumerate(files) if p.name == select), 0)
            listbox.selection_set(index)
        show_summary()

        def with_selected(func):
            return lambda: selected["path"] and func(selected["path"])
        ttk.Button(buttons, text=t("rights_edit_btn"), command=with_selected(self.show_rights_editor)).grid(row=0, column=0)
        ttk.Button(buttons, text=t("rights_apply_btn"), style="Primary.TButton",
                   command=with_selected(self.show_apply)).grid(row=0, column=1, padx=8)
        ttk.Button(buttons, text=t("rights_new"), command=self.new_rights_file).grid(row=0, column=2)

    def new_rights_file(self):
        t = self.t
        name = simpledialog.askstring(t("desk_new_file_title"), t("rights_new_name"), initialvalue="rights.yaml",
                                      parent=self.root)
        if not name:
            return
        name = name.strip()
        if "." not in name:
            name += ".yaml"
        if not rights.valid_file_name(name):
            return self.show_rights(message=("fail", t("rights_bad_name")))
        folder = st.rules_dir(self.values)
        target = folder / name
        if target.exists():
            return self.show_rights(select=name, message=("fail", t("rights_new_exists")))
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(plain.example_rights_file(), target)
        self.show_rights_editor(target)

    def show_rights_editor(self, path, message=None):
        t = self.t
        body = self.clear(path.name)
        try:
            config = rights.load(path)
        except ValueError as e:
            self.text(body, t("rights_invalid", error=e), 0, "fail")
            return
        groups, rows = rights.grid(config)
        row = 0
        if message:
            self.text(body, message, row, "ok")
            row += 1
        self.text(body, t("rights_legend"), row, style="Muted.TLabel")
        scroll = ScrollFrame(body, wide=True)
        scroll.grid(row=row + 1, column=0, sticky="nsew")
        body.rowconfigure(row + 1, weight=1)
        grid = scroll.inner
        labels = {lv: t("rights_level_" + lv) for lv in rights.LEVELS}
        level_of = {v: k for k, v in labels.items()}
        ttk.Label(grid, text=t("rights_col_folder"), style="Sub.TLabel").grid(row=0, column=0, sticky="w", padx=4)
        for k, g in enumerate(groups):
            ttk.Label(grid, text=g, style="Sub.TLabel").grid(row=0, column=k + 1, sticky="w", padx=4)
        ttk.Label(grid, text=t("rights_col_delete"), style="Sub.TLabel").grid(row=0, column=len(groups) + 1, padx=4)
        cells, deletes = {}, {}
        r = 1
        last = None
        for item in rows:
            if item["gi"] != last:
                last = item["gi"]
                ttk.Label(grid, text=item["name"], style="Sub.TLabel").grid(row=r, column=0, sticky="w", pady=(10, 2))
                r += 1
            ttk.Label(grid, text=item["path"]).grid(row=r, column=0, sticky="w", padx=4)
            for k, g in enumerate(groups):
                var = tk.StringVar(value=labels[item["cells"][g]])
                ttk.Combobox(grid, textvariable=var, values=[labels[lv] for lv in rights.LEVELS], state="readonly",
                             width=12).grid(row=r, column=k + 1, padx=2, pady=1)
                cells[(item["gi"], item["fi"], g)] = var
            dvar = tk.BooleanVar()
            ttk.Checkbutton(grid, variable=dvar).grid(row=r, column=len(groups) + 1)
            deletes[(item["gi"], item["fi"])] = dvar
            r += 1

        extra = ttk.Frame(body)
        extra.grid(row=row + 2, column=0, sticky="ew", pady=(8, 0))
        new_folders = {}
        er = 0
        for gi, gf in enumerate(config["groupfolders"]):
            ttk.Label(extra, text=t("rights_add_folder", name=gf.get("name", ""))).grid(row=er, column=0, sticky="w", padx=(0, 8))
            var = tk.StringVar()
            ttk.Entry(extra, textvariable=var, width=40).grid(row=er, column=1, sticky="w", pady=1)
            new_folders[gi] = var
            er += 1
        ttk.Label(extra, text=t("rights_add_group")).grid(row=er, column=0, sticky="w", padx=(0, 8))
        new_group = tk.StringVar()
        ttk.Entry(extra, textvariable=new_group, width=40).grid(row=er, column=1, sticky="w", pady=1)

        def save():
            changed = {key: level_of[var.get()] for key, var in cells.items()}
            removed = [key for key, var in deletes.items() if var.get()]
            added = [(gi, var.get()) for gi, var in new_folders.items() if var.get().strip()]
            rights.save(path, rights.update(rights.load(path), groups, changed, removed, added, new_group.get()))
            self.show_rights_editor(path, t("rights_saved"))

        buttons = ttk.Frame(body)
        buttons.grid(row=row + 3, column=0, sticky="w", pady=10)
        ttk.Button(buttons, text=t("web_save"), style="Primary.TButton", command=save).grid(row=0, column=0)
        ttk.Button(buttons, text=t("web_back"), command=lambda: self.show_rights(select=path.name)).grid(row=0, column=1, padx=8)

    def show_apply(self, path):
        t = self.t
        body = self.clear(t("rights_apply_title", file=path.name))
        if self.blocked(body):
            return
        try:
            lines = plain.rights_summary(path, t)
        except ValueError as e:
            self.text(body, t("rights_invalid", error=e), 0, "fail")
            return
        box = tk.Text(body, wrap="word", height=18, borderwidth=1, relief="solid", padx=8, pady=8, font="TkDefaultFont")
        box.insert("end", "\n".join(lines))
        box.configure(state="disabled")
        box.grid(row=0, column=0, sticky="nsew")
        body.rowconfigure(0, weight=1)
        self.text(body, t("rights_confirm"), 1, "warn", pady=(10, 4))
        buttons = ttk.Frame(body)
        buttons.grid(row=2, column=0, sticky="w", pady=6)
        ttk.Button(buttons, text=t("rights_apply_btn"), style="Primary.TButton",
                   command=lambda: self.start(actions.apply_rights(self.jobs, self.values, self.t, path))).grid(row=0, column=0)
        ttk.Button(buttons, text=t("web_cancel"), command=lambda: self.show_rights(select=path.name)).grid(row=0, column=1, padx=8)

    # --- check, reports, backup ---------------------------------------------------------

    def show_check(self):
        t = self.t
        body = self.clear(t("check_heading"))
        if self.blocked(body):
            return
        files = plain.rights_files(self.values)
        folder = st.rules_dir(self.values)
        if not files:
            self.text(body, t("check_none", folder=folder), 0, "info")
            ttk.Button(body, text=t("menu_rights"), command=self.show_rights).grid(row=1, column=0, sticky="w")
            return
        self.text(body, t("check_files", count=len(files), folder=folder), 0)
        ttk.Button(body, text=t("check_run_btn"), style="Primary.TButton",
                   command=lambda: self.start(actions.check_rights(self.jobs, self.values, self.t))).grid(
            row=1, column=0, sticky="w", pady=8)

    def show_reports(self):
        t = self.t
        body = self.clear(t("menu_group_report").split(":")[0])
        if self.blocked(body):
            return
        group = ttk.LabelFrame(body, text=t("group_report_heading"), padding=12)
        group.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        self.text(group, t("group_report_intro"), 0)
        upload = tk.BooleanVar()
        if self.values.get("stats_folder"):
            ttk.Checkbutton(group, text=t("report_upload_label"), variable=upload).grid(row=1, column=0, sticky="w")
        ttk.Button(group, text=t("web_run"), style="Primary.TButton",
                   command=lambda: self.start(actions.group_report(self.jobs, self.values, self.t, upload.get()))).grid(
            row=2, column=0, sticky="w", pady=(8, 0))
        usage = ttk.LabelFrame(body, text=t("usage_heading"), padding=12)
        usage.grid(row=1, column=0, sticky="ew")
        self.text(usage, t("usage_intro", folder=self.values.get("stats_folder", "")), 0)
        ttk.Button(usage, text=t("web_run"), style="Primary.TButton",
                   command=lambda: self.start(actions.usage_report(self.jobs, self.values, self.t))).grid(
            row=1, column=0, sticky="w", pady=(8, 0))

    def show_backup(self):
        t = self.t
        body = self.clear(t("backup_heading"))
        if self.blocked(body):
            return
        v = self.values
        self.text(body, t("backup_intro", source=v.get("collectives_folder"), target=v.get("backup_folder"),
                          count=v.get("backup_count")), 0)
        ttk.Button(body, text=t("web_run"), style="Primary.TButton",
                   command=lambda: self.start(actions.backup(self.jobs, self.values, self.t))).grid(
            row=1, column=0, sticky="w", pady=8)

    # --- running jobs ----------------------------------------------------------------------

    def show_job(self, job):
        t = self.t
        self.current_job = job
        body = self.clear(job.title)
        status = ttk.Frame(body)
        status.grid(row=0, column=0, sticky="ew")
        status.columnconfigure(0, weight=1)
        ttk.Label(body, text=t("web_details"), style="Sub.TLabel").grid(row=1, column=0, sticky="w", pady=(12, 2))
        frame = ttk.Frame(body)
        frame.grid(row=2, column=0, sticky="nsew")
        body.rowconfigure(2, weight=1)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        log = tk.Text(frame, wrap="word", height=16, borderwidth=1, relief="solid", padx=8, pady=8,
                      font=("TkFixedFont", 10))
        bar = ttk.Scrollbar(frame, orient="vertical", command=log.yview)
        log.configure(yscrollcommand=bar.set)
        log.grid(row=0, column=0, sticky="nsew")
        bar.grid(row=0, column=1, sticky="ns")
        shown = {"length": -1, "running": None}

        def refresh():
            if self.current_job is not job or not log.winfo_exists():
                return
            output = job.output()
            if len(output) != shown["length"]:
                log.configure(state="normal")
                log.delete("1.0", "end")
                log.insert("end", output)
                log.see("end")
                log.configure(state="disabled")
                shown["length"] = len(output)
            if shown["running"] != job.running:
                shown["running"] = job.running
                for child in status.winfo_children():
                    child.destroy()
                if job.running:
                    self.text(status, t("web_running"), 0, "info")
                    progress = ttk.Progressbar(status, mode="indeterminate", length=300)
                    progress.grid(row=1, column=0, sticky="w")
                    progress.start(12)
                else:
                    level, text, target = job.result or (("ok", t("web_finished_ok"), None) if job.code == 0
                                                         else ("fail", t("web_finished_fail"), None))
                    self.text(status, text, 0, level)
                    if target:
                        label = t("check_result_link") if "compliance" in str(target) else t("report_open")
                        ttk.Button(status, text=label, style="Primary.TButton",
                                   command=lambda: self.open_target(target)).grid(row=1, column=0, sticky="w")
            if job.running:
                self.root.after(400, refresh)
        refresh()

    def quit(self):
        if self.jobs.busy() and not messagebox.askyesno(self.t("web_quit"), self.t("desk_quit_running"), parent=self.root):
            return
        self.root.destroy()


def main(settings_path=st.DEFAULT_PATH):
    root = tk.Tk()
    DesktopApp(root, settings_path)
    root.mainloop()
    return 0
