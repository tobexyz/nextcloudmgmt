"""Local web page for the toolkit: the same actions as the menu, in the browser.

Runs only on this computer (127.0.0.1). Opening it needs a secret token that
is part of the start link; it is then kept in a cookie. Forms carry the same
token, so other web sites cannot send requests to the tool.
"""
import html
import json
import secrets
import shutil
import threading
import time
import webbrowser
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from . import connection, plain, rights
from . import settings as st
from .jobs import JobManager
from .texts import Translator

COOKIE = "nctool"
LEVEL_CLASS = {"ok": "ok", "warn": "warn", "fail": "fail", "info": "info"}


def esc(value):
    return html.escape(str(value), quote=True)


class App:
    """State and pages. Independent of the HTTP plumbing, so it can be tested directly."""

    def __init__(self, settings_path=st.DEFAULT_PATH, token=None, jobs=None, check=connection.check):
        self.path = Path(settings_path)
        self.values, self.exists = st.load(self.path)
        self.token = token or secrets.token_urlsafe(24)
        self.jobs = jobs or JobManager()
        self.check = check
        self.connection = None   # last connection test results
        self.lock = threading.Lock()

    @property
    def t(self):
        return Translator(self.values.get("language"))

    # --- layout --------------------------------------------------------------

    def page(self, title, body, refresh=False):
        t = self.t
        return f"""<!doctype html>
<html lang="{t.language}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(t("title"))}</title>
<style>{CSS}</style></head><body>
<header><a class="brand" href="/">{esc(t("title"))}</a>
<nav><a href="/settings">{esc(t("menu_settings"))}</a>
<form method="post" action="/quit" class="inline">{self.csrf()}<button class="link">{esc(t("web_quit"))}</button></form></nav>
</header>
<main><h1>{esc(title)}</h1>
{body}
</main></body></html>"""

    def csrf(self):
        return f'<input type="hidden" name="csrf" value="{esc(self.token)}">'

    def notice(self, level, text):
        return f'<p class="notice {LEVEL_CLASS[level]}">{esc(text)}</p>'

    def results_list(self, results):
        t = self.t
        items = []
        for level, key, params in results:
            params = {k: (t(v) if k == "app" else v) for k, v in params.items()}
            items.append(f'<li class="{LEVEL_CLASS[level]}">{esc(t(key, **params))}</li>')
        return f'<ul class="checks">{"".join(items)}</ul>'

    def button_form(self, action, label, fields="", primary=True):
        cls = "primary" if primary else ""
        return (f'<form method="post" action="{action}">{self.csrf()}{fields}'
                f'<button class="{cls}">{esc(label)}</button></form>')

    def needs_setup(self):
        return bool(st.missing(self.values))

    def blocked(self):
        """Body explaining why actions cannot run yet, or None."""
        t = self.t
        if self.needs_setup():
            return self.notice("warn", t("need_settings")) + f'<p><a class="button primary" href="/settings">{esc(t("menu_settings"))}</a></p>'
        found = st.problems(self.values)
        if found:
            items = "".join(f"<li>{esc(t(code, label=t('label_' + key)))}</li>" for key, code in found)
            return (self.notice("fail", t("settings_problems")) + f"<ul>{items}</ul>"
                    f'<p><a class="button primary" href="/settings">{esc(t("menu_settings"))}</a></p>')
        if self.jobs.busy():
            running = [j for j in self.jobs.jobs.values() if j.running][0]
            return self.notice("warn", t("web_busy")) + f'<p><a href="/job/{running.id}">{esc(running.title)}</a></p>'
        return None

    # --- pages ---------------------------------------------------------------

    def home(self):
        t = self.t
        if self.needs_setup():
            return None  # caller redirects to settings
        if self.connection is None:
            self.test_connection()
        if connection.ok(self.connection):
            status = self.notice("ok", t("status_connected", url=self.values["server_url"], user=self.values["admin_user"]))
        else:
            status = self.notice("fail", t("status_problem")) + self.results_list(self.connection)
        cards = []
        for key, href in (("create", "/create"), ("rights", "/rights"), ("check", "/check"),
                          ("group_report", "/reports"), ("usage_report", "/reports"), ("backup", "/backup")):
            cards.append(f'<a class="card" href="{href}"><strong>{esc(t("menu_" + key))}</strong>'
                         f'<span>{esc(t("web_card_" + key))}</span></a>')
        return self.page(t("menu_heading"), status + f'<div class="cards">{"".join(cards)}</div>')

    def test_connection(self):
        self.connection = self.check(self.values)
        return self.connection

    def settings_page(self, message="", results=None, errors=None):
        t = self.t
        v = self.values
        intro = self.notice("info", t("web_welcome")) if self.needs_setup() and not message else ""
        lang = "".join(f'<option value="{code}"{" selected" if v.get("language") == code else ""}>{name}</option>'
                       for code, name in (("de", "Deutsch"), ("en", "English")))

        def field(key):
            f = st.FIELDS_BY_KEY[key]
            label = esc(t("label_" + key))
            hint = esc(t("ask_" + key))
            if f.secret:
                keep = f'<small>{esc(t("web_password_keep"))}</small>' if v.get(key) else ""
                return (f'<label>{label}<input type="password" name="{key}" autocomplete="off">'
                        f'<small>{hint}</small>{keep}</label>')
            return (f'<label>{label}<input name="{key}" value="{esc(v.get(key, ""))}">'
                    f'<small>{hint}</small></label>')

        basic = "".join(field(k) for k in ("server_url", "admin_user", "app_password"))
        advanced = "".join(field(f.key) for f in st.FIELDS if not f.basic)
        err = ""
        if errors:
            err = self.notice("fail", t("settings_problems")) + "<ul>" + "".join(
                f"<li>{esc(t(code, label=t('label_' + key)))}</li>" for key, code in errors) + "</ul>"
        body = f"""{intro}{message}{err}{self.results_list(results) if results else ""}
<form method="post" action="/settings" class="stack">{self.csrf()}
<label>{esc(t("label_language"))}<select name="language">{lang}</select></label>
<fieldset><legend>{esc(t("web_basic"))}</legend>{basic}</fieldset>
<details{" open" if errors else ""}><summary>{esc(t("web_advanced"))}</summary><p class="muted">{esc(t("web_advanced_hint"))}</p>{advanced}</details>
<p><button class="primary">{esc(t("web_save_test"))}</button></p>
</form>"""
        return self.page(t("settings_heading"), body)

    def save_settings(self, form):
        for f in st.FIELDS:
            if f.key not in form:
                continue
            value = form[f.key].strip()
            if f.secret and not value:
                continue
            if f.key == "server_url":
                value = st.normalize_url(value)
            self.values[f.key] = value
        errors = st.problems(self.values)
        st.save(self.values, self.path)
        self.exists = True
        message = self.notice("ok", self.t("settings_saved_short"))
        results = None
        if not st.missing(self.values):
            results = self.test_connection()
            message += self.notice("ok" if connection.ok(results) else "fail",
                                   self.t("conn_all_good") if connection.ok(results) else self.t("conn_fix_hint"))
        return self.settings_page(message, results, errors)

    # create a working group

    def create_page(self, name="", error=""):
        t = self.t
        blocked = self.blocked()
        if blocked:
            return self.page(t("create_heading"), blocked)
        body = f"""{self.notice("fail", t(error)) if error else ""}
<form method="post" action="/create/preview" class="stack">{self.csrf()}
<label>{esc(t("web_name"))}<input name="name" value="{esc(name)}" required minlength="3" autofocus>
<small>{esc(t("web_name_hint"))}</small></label>
<p><button class="primary">{esc(t("web_preview"))}</button></p></form>"""
        return self.page(t("create_heading"), body)

    def create_preview(self, form):
        t = self.t
        name = form.get("name", "").strip()
        problem = plain.check_group_name(name)
        if problem:
            return self.create_page(name, problem)
        warning = ""
        exists = connection.group_exists(self.values, name)
        if exists:
            warning = self.notice("warn", t("create_exists", name=name))
        elif exists is None:
            warning = self.notice("warn", t("create_exists_unknown", name=name))
        items = "".join(f"<li>{esc(line)}</li>" for line in plain.group_plan(self.values, name, t))
        user = self.values.get("admin_user")
        body = f"""{warning}<p>{esc(t("create_plan"))}</p><ul class="plan">{items}</ul>
<form method="post" action="/create/run" class="stack">{self.csrf()}
<input type="hidden" name="name" value="{esc(name)}">
<label>{esc(t("web_confirm_password", user=user))}<input type="password" name="password" required autocomplete="current-password">
<small>{esc(t("web_confirm_password_hint"))}</small></label>
<p><button class="primary">{esc(t("web_create_go"))}</button> <a href="/create">{esc(t("web_cancel"))}</a></p></form>"""
        return self.page(t("create_heading"), body)

    def create_run(self, form):
        t = self.t
        name = form.get("name", "").strip()
        if plain.check_group_name(name):
            return None
        title = f'{t("create_heading")}: {name}'

        def done(job, code):
            return ("ok", t("create_done", name=name), None) if code == 0 else ("fail", t("create_failed"), None)

        return self.jobs.start(title, "setup_working_group.py", [name], self.values, done,
                               stdin_text=form.get("password", "") + "\n",
                               extra_env={"NC_CONFIRM_PASSWORD_STDIN": "1"})

    # rights files

    def rights_file(self, name):
        """Path of a rights file by name, only inside the rights folder."""
        if not rights.valid_file_name(name or ""):
            return None
        for p in plain.rights_files(self.values):
            if p.name == name:
                return p
        return None

    def rights_page(self, message=""):
        t = self.t
        blocked = self.blocked()
        if blocked:
            return self.page(t("rights_heading"), blocked)
        files = plain.rights_files(self.values)
        rows = []
        for p in files:
            try:
                summary = "".join(f"<li>{esc(line)}</li>" for line in plain.rights_summary(p, t)[1:])
                summary = f'<details><summary>{esc(t("rights_summary", file=p.name))}</summary><ul class="summary">{summary}</ul></details>'
            except ValueError as e:
                summary = self.notice("fail", t("rights_invalid", error=e))
            q = quote(p.name)
            rows.append(f'<section class="file"><h2>{esc(p.name)}</h2>{summary}<p class="actions">'
                        f'<a class="button" href="/rights/edit?file={q}">{esc(t("rights_edit_btn"))}</a> '
                        f'<a class="button primary" href="/rights/apply?file={q}">{esc(t("rights_apply_btn"))}</a></p></section>')
        if not files:
            rows.append(self.notice("info", t("rights_none", folder=st.rules_dir(self.values))))
        new = f"""<section class="file"><h2>{esc(t("rights_new"))}</h2>
<form method="post" action="/rights/new" class="row">{self.csrf()}
<label>{esc(t("rights_new_name"))}<input name="file" value="rights.yaml" required></label>
<button>{esc(t("web_save"))}</button></form></section>"""
        return self.page(t("rights_heading"), message + "".join(rows) + new)

    def rights_new(self, form):
        t = self.t
        name = form.get("file", "").strip()
        if name and "." not in name:
            name += ".yaml"
        if not rights.valid_file_name(name):
            return self.rights_page(self.notice("fail", t("rights_bad_name"))), None
        folder = st.rules_dir(self.values)
        target = folder / name
        if target.exists():
            return self.rights_page(self.notice("fail", t("rights_new_exists"))), None
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(plain.example_rights_file(), target)
        return None, f"/rights/edit?file={quote(name)}"

    def rights_edit_page(self, name, message=""):
        t = self.t
        path = self.rights_file(name)
        if path is None:
            return None
        try:
            config = rights.load(path)
        except ValueError as e:
            return self.page(name, self.notice("fail", t("rights_invalid", error=e)))
        groups, rows = rights.grid(config)
        head = "".join(f'<th scope="col"><span>{esc(g)}</span><input type="hidden" name="g{k}" value="{esc(g)}"></th>'
                       for k, g in enumerate(groups))
        body_rows = []
        last_gi = None
        for row in rows:
            if row["gi"] != last_gi:
                last_gi = row["gi"]
                body_rows.append(f'<tr class="gf"><th colspan="{len(groups) + 2}"><span>{esc(row["name"])}</span></th></tr>')
            cells = []
            for k, g in enumerate(groups):
                current = row["cells"][g]
                opts = "".join(f'<option value="{lv}"{" selected" if lv == current else ""}>{esc(t("rights_level_" + lv))}</option>'
                               for lv in rights.LEVELS)
                cells.append(f'<td class="lv-{current or "none"}"><select name="c_{row["gi"]}_{row["fi"]}_{k}" '
                             f'aria-label="{esc(row["path"])} / {esc(g)}">{opts}</select></td>')
            body_rows.append(f'<tr><th scope="row">{esc(row["path"])}</th>{"".join(cells)}'
                             f'<td><input type="checkbox" name="del_{row["gi"]}_{row["fi"]}" aria-label="{esc(t("rights_col_delete"))}"></td></tr>')
        add_folders = "".join(
            f'<label>{esc(t("rights_add_folder", name=gf.get("name", "")))}<input name="nf_{gi}" placeholder="02_..."></label>'
            for gi, gf in enumerate(config["groupfolders"]))
        body = f"""{message}<p class="muted">{esc(t("rights_legend"))}</p>
<form method="post" action="/rights/save" class="stack">{self.csrf()}
<input type="hidden" name="file" value="{esc(path.name)}">
<div class="scroll"><table class="grid"><thead><tr><th>{esc(t("rights_col_folder"))}</th>{head}<th>{esc(t("rights_col_delete"))}</th></tr></thead>
<tbody>{"".join(body_rows)}</tbody></table></div>
{add_folders}
<label>{esc(t("rights_add_group"))}<input name="newgroup"></label>
<p><button class="primary">{esc(t("web_save"))}</button> <a href="/rights">{esc(t("web_back"))}</a></p></form>"""
        return self.page(path.name, body)

    def rights_save(self, form):
        path = self.rights_file(form.get("file", ""))
        if path is None:
            return None
        config = rights.load(path)
        groups = []
        k = 0
        while f"g{k}" in form:
            groups.append(form[f"g{k}"])
            k += 1
        cells, delete, new_folders = {}, [], []
        for key, value in form.items():
            parts = key.split("_")
            if key.startswith("c_") and len(parts) == 4 and all(p.isdigit() for p in parts[1:]) \
                    and value in rights.LEVELS and int(parts[3]) < len(groups):
                cells[(int(parts[1]), int(parts[2]), groups[int(parts[3])])] = value
            elif key.startswith("del_") and len(parts) == 3 and all(p.isdigit() for p in parts[1:]):
                delete.append((int(parts[1]), int(parts[2])))
            elif key.startswith("nf_") and parts[1].isdigit() and value.strip():
                new_folders.append((int(parts[1]), value))
        rights.save(path, rights.update(config, groups, cells, delete, new_folders, form.get("newgroup", "")))
        return self.rights_edit_page(path.name, self.notice("ok", self.t("rights_saved")))

    def rights_apply_page(self, name):
        t = self.t
        blocked = self.blocked()
        if blocked:
            return self.page(t("rights_heading"), blocked)
        path = self.rights_file(name)
        if path is None:
            return None
        try:
            lines = plain.rights_summary(path, t)
        except ValueError as e:
            return self.page(t("rights_heading"), self.notice("fail", t("rights_invalid", error=e)))
        items = "".join(f"<li>{esc(line)}</li>" for line in lines[1:])
        body = (f'<p>{esc(lines[0])}</p><ul class="summary">{items}</ul>'
                f'{self.notice("warn", t("rights_confirm"))}'
                + self.button_form("/rights/apply", t("rights_apply_btn"),
                                   f'<input type="hidden" name="file" value="{esc(path.name)}">'))
        return self.page(t("rights_apply_title", file=path.name), body)

    def rights_apply(self, form):
        t = self.t
        path = self.rights_file(form.get("file", ""))
        if path is None:
            return None

        def done(job, code):
            return ("ok", t("rights_done"), None) if code == 0 else ("fail", t("rights_failed"), None)

        return self.jobs.start(t("rights_apply_title", file=path.name), "setup_folder_permissions.py", [path],
                               self.values, done)

    # compliance check

    def check_page(self):
        t = self.t
        blocked = self.blocked()
        if blocked:
            return self.page(t("check_heading"), blocked)
        files = plain.rights_files(self.values)
        folder = st.rules_dir(self.values)
        if not files:
            body = self.notice("info", t("check_none", folder=folder)) + f'<p><a class="button" href="/rights">{esc(t("menu_rights"))}</a></p>'
        else:
            body = f'<p>{esc(t("check_files", count=len(files), folder=folder))}</p>' + self.button_form("/check/run", t("check_run_btn"))
        return self.page(t("check_heading"), body)

    def check_run(self):
        t = self.t
        files = plain.rights_files(self.values)
        if not files:
            return None
        started = time.time() - 1

        def done(job, code):
            report = plain.latest_report("compliance_check_*.json", since=started)
            if code not in (0, 1, 2) or report is None:
                return ("fail", t("check_failed"), None)
            findings = plain.load_findings(report)
            page = report.with_suffix(".html")
            page.write_text(plain.findings_html(findings, files, t), encoding="utf-8")
            violations, warnings, unverified = plain.count(findings)
            if not findings:
                return ("ok", t("check_all_good"), f"/report-file/{page.name}")
            text = t("check_problems", violations=violations, warnings=warnings)
            if unverified:
                text += " " + t("check_unverified", count=unverified)
            return ("fail" if violations else "warn", text, f"/report-file/{page.name}")

        return self.jobs.start(t("check_heading"), "check_compliance.py",
                               ["--config-dir", st.rules_dir(self.values)], self.values, done)

    # reports

    def reports_page(self):
        t = self.t
        blocked = self.blocked()
        if blocked:
            return self.page(t("menu_group_report"), blocked)
        stats = self.values.get("stats_folder", "")
        upload = (f'<label class="check"><input type="checkbox" name="upload" value="1"> '
                  f'{esc(t("report_upload_label"))}</label>') if stats else ""
        body = (f'<section class="file"><h2>{esc(t("group_report_heading"))}</h2><p>{esc(t("group_report_intro"))}</p>'
                + self.button_form("/reports/group", t("web_run"), upload) + "</section>"
                f'<section class="file"><h2>{esc(t("usage_heading"))}</h2><p>{esc(t("usage_intro", folder=stats))}</p>'
                + self.button_form("/reports/usage", t("web_run")) + "</section>")
        return self.page(t("menu_group_report").split(":")[0], body)

    def group_report_run(self, form):
        t = self.t
        started = time.time() - 1
        args = ["--upload"] if form.get("upload") and self.values.get("stats_folder") else []

        def done(job, code):
            report = plain.latest_report("group_report_*.html", since=started)
            if code != 0 or report is None:
                return ("fail", t("group_report_failed"), None)
            return ("ok", t("file_saved", path=report), f"/report-file/{report.name}")

        return self.jobs.start(t("group_report_heading"), "generate_group_report.py", args, self.values, done)

    def usage_report_run(self):
        t = self.t
        folder = self.values.get("stats_folder", "")
        parent = "/".join(folder.rstrip("/").split("/")[:-1])
        url = f"{self.values['server_url']}/apps/files/?dir=/{quote(parent)}"

        def done(job, code):
            return ("ok", t("usage_done", url=url), url) if code == 0 else ("fail", t("usage_failed", folder=folder), None)

        return self.jobs.start(t("usage_heading"), "generate_usage_report.py", [], self.values, done)

    # backup

    def backup_page(self):
        t = self.t
        blocked = self.blocked()
        if blocked:
            return self.page(t("backup_heading"), blocked)
        v = self.values
        body = (f'<p>{esc(t("backup_intro", source=v.get("collectives_folder"), target=v.get("backup_folder"), count=v.get("backup_count")))}</p>'
                + self.button_form("/backup/run", t("web_run")))
        return self.page(t("backup_heading"), body)

    def backup_run(self):
        t = self.t
        target = self.values.get("backup_folder")

        def done(job, code):
            return ("ok", t("backup_done", target=target), None) if code == 0 else ("fail", t("backup_failed"), None)

        return self.jobs.start(t("backup_heading"), "collectives_backup.py", [], self.values, done)

    # jobs

    def job_status(self, job):
        t = self.t
        result_html = ""
        if not job.running:
            level, text, link = job.result or (("ok", t("web_finished_ok"), None) if job.code == 0
                                               else ("fail", t("web_finished_fail"), None))
            result_html = self.notice(level, text)
            if link:
                label = t("check_result_link") if "compliance" in link else t("report_open")
                result_html += f'<p><a class="button primary" href="{esc(link)}" target="_blank" rel="noopener">{esc(label)}</a></p>'
            result_html += f'<p><a href="/">{esc(t("web_home"))}</a></p>'
        return {"running": job.running, "output": job.output(), "result": result_html}

    def job_page(self, job):
        t = self.t
        status = self.job_status(job)
        running = self.notice("info", t("web_running")) if job.running else ""
        body = f"""<div id="result">{status["result"]}</div><div id="running">{running}</div>
<details{" open" if job.running else ""}><summary>{esc(t("web_details"))}</summary><pre id="log">{esc(status["output"])}</pre></details>
<script>
(function() {{
  var running = {json.dumps(job.running)};
  if (!running) return;
  var log = document.getElementById("log");
  function poll() {{
    fetch("/job/{job.id}/status", {{credentials: "same-origin"}}).then(function(r) {{ return r.json(); }}).then(function(s) {{
      log.textContent = s.output;
      log.scrollTop = log.scrollHeight;
      if (s.running) {{ setTimeout(poll, 1000); }}
      else {{ document.getElementById("result").innerHTML = s.result; document.getElementById("running").innerHTML = ""; log.parentNode.open = false; }}
    }}).catch(function() {{ setTimeout(poll, 3000); }});
  }}
  setTimeout(poll, 1000);
}})();
</script>"""
        return self.page(job.title, body)


CSS = """
:root { --bg:#f6f7f9; --panel:#fff; --fg:#1d2433; --muted:#5b6475; --line:#dfe3ea; --accent:#0b5cad; --accent-fg:#fff;
  --ok:#127a3d; --ok-bg:#e4f5ea; --warn:#8a5a00; --warn-bg:#fff4d6; --fail:#b42318; --fail-bg:#fdecea;
  --info:#1f4f8a; --info-bg:#e8f0fb; }
@media (prefers-color-scheme: dark) { :root { --bg:#111418; --panel:#1a1e24; --fg:#e7e9ee; --muted:#a3aab8; --line:#2d333c;
  --accent:#6aa8f0; --accent-fg:#0b1320; --ok:#7ee2a3; --ok-bg:#173323; --warn:#ffd27a; --warn-bg:#3a2f12;
  --fail:#ff8a80; --fail-bg:#3a1d1b; --info:#9cc3f5; --info-bg:#182a42; } }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--fg); font:16px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif; }
header { display:flex; flex-wrap:wrap; gap:8px 16px; align-items:center; justify-content:space-between; padding:12px 16px;
  background:var(--panel); border-bottom:1px solid var(--line); }
header nav { display:flex; gap:16px; align-items:center; }
.brand { font-weight:700; color:var(--fg); text-decoration:none; }
a { color:var(--accent); }
main { max-width:960px; margin:0 auto; padding:16px; }
h1 { font-size:1.5rem; margin:8px 0 16px; }
h2 { font-size:1.15rem; margin:0 0 8px; }
.muted, small { color:var(--muted); }
small { display:block; font-size:.85rem; margin-top:2px; }
.notice { padding:10px 14px; border-radius:8px; margin:0 0 12px; }
.notice.ok { background:var(--ok-bg); color:var(--ok); } .notice.warn { background:var(--warn-bg); color:var(--warn); }
.notice.fail { background:var(--fail-bg); color:var(--fail); } .notice.info { background:var(--info-bg); color:var(--info); }
ul.checks { list-style:none; padding:0; } ul.checks li { padding:2px 0 2px 24px; position:relative; }
ul.checks li::before { position:absolute; left:0; font-weight:700; }
ul.checks li.ok::before { content:"✔"; color:var(--ok); } ul.checks li.warn::before { content:"!"; color:var(--warn); }
ul.checks li.fail::before { content:"✘"; color:var(--fail); }
.cards { display:grid; grid-template-columns:repeat(auto-fill,minmax(260px,1fr)); gap:12px; }
.card { display:flex; flex-direction:column; gap:4px; padding:16px; background:var(--panel); border:1px solid var(--line);
  border-radius:10px; color:var(--fg); text-decoration:none; }
.card:hover, .card:focus { border-color:var(--accent); }
.card span { color:var(--muted); }
section.file { background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:16px; margin:0 0 12px; }
.stack label, fieldset label, details label { display:block; margin:0 0 14px; font-weight:600; }
input:not([type=checkbox]), select { display:block; width:100%; max-width:480px; margin-top:4px; padding:8px 10px; font:inherit;
  color:var(--fg); background:var(--panel); border:1px solid var(--line); border-radius:6px; }
fieldset { border:1px solid var(--line); border-radius:10px; padding:12px 16px; margin:0 0 12px; background:var(--panel); }
details { margin:0 0 12px; } summary { cursor:pointer; font-weight:600; }
button, .button { display:inline-block; padding:8px 16px; font:inherit; border-radius:6px; border:1px solid var(--line);
  background:var(--panel); color:var(--fg); cursor:pointer; text-decoration:none; }
button.primary, .button.primary { background:var(--accent); border-color:var(--accent); color:var(--accent-fg); }
button.link { border:0; background:none; color:var(--accent); padding:0; text-decoration:underline; }
form.inline { display:inline; } form.row { display:flex; flex-wrap:wrap; gap:8px; align-items:flex-end; }
form.row label { flex:1 1 220px; font-weight:600; }
label.check { display:flex; gap:8px; align-items:center; font-weight:400; margin:0 0 12px; }
.actions { display:flex; flex-wrap:wrap; gap:8px; margin:12px 0 0; }
pre { white-space:pre-wrap; word-break:break-word; background:var(--panel); border:1px solid var(--line); border-radius:8px;
  padding:12px; max-height:420px; overflow:auto; font-size:.85rem; }
.scroll { overflow-x:auto; margin:0 0 16px; border:1px solid var(--line); border-radius:8px; background:var(--panel); }
table.grid { border-collapse:collapse; font-size:.9rem; }
table.grid th, table.grid td { border-bottom:1px solid var(--line); padding:4px 6px; text-align:left; white-space:nowrap; }
table.grid thead th { vertical-align:bottom; }
table.grid tr.gf th { background:var(--bg); }
table.grid tbody th[scope=row], table.grid thead th:first-child { position:sticky; left:0; background:var(--panel); z-index:1; }
table.grid tbody th[scope=row] { white-space:normal; overflow-wrap:anywhere; min-width:9em; max-width:45vw; }
table.grid tr.gf th span { position:sticky; left:6px; }
table.grid select { width:auto; margin:0; padding:4px; }
td.lv-edit select { border-color:var(--ok); } td.lv-read select { border-color:var(--info); }
td.lv-block select { border-color:var(--fail); }
ul.summary li { margin:2px 0; }
"""


def parse_form(body):
    return {k: v[-1] for k, v in parse_qs(body, keep_blank_values=True).items()}


def make_handler(app, server_holder):
    class Handler(BaseHTTPRequestHandler):
        server_version = "nextcloud-tool"

        def log_message(self, format, *args):  # keep the terminal quiet
            pass

        # --- helpers ---------------------------------------------------------

        def send(self, status, body, content_type="text/html; charset=utf-8", headers=None):
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def redirect(self, location, headers=None):
            self.send_response(303)
            self.send_header("Location", location)
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def host_ok(self):
            host = self.headers.get("Host", "")
            port = self.server.server_address[1]
            return host in (f"127.0.0.1:{port}", f"localhost:{port}")

        def authorized(self):
            jar = cookies.SimpleCookie(self.headers.get("Cookie", ""))
            return COOKIE in jar and secrets.compare_digest(jar[COOKIE].value, app.token)

        def not_found(self):
            self.send(404, app.page(app.t("web_not_found"), f'<p><a href="/">{esc(app.t("web_home"))}</a></p>'))

        def forbidden(self):
            self.send(403, app.page(app.t("title"), app.notice("warn", app.t("web_forbidden"))))

        def show(self, body):
            if body is None:
                self.not_found()
            else:
                self.send(200, body)

        def started(self, job):
            if job is None and not app.jobs.busy():
                self.not_found()
            elif job is None:
                self.send(409, app.page(app.t("title"), app.blocked() or app.notice("warn", app.t("web_busy"))))
            else:
                self.redirect(f"/job/{job.id}")

        # --- routes ----------------------------------------------------------

        def do_GET(self):
            if not self.host_ok():
                return self.send(400, "Bad host", "text/plain")
            url = urlsplit(self.path)
            query = {k: v[-1] for k, v in parse_qs(url.query).items()}
            if url.path == "/auth":
                if secrets.compare_digest(query.get("token", ""), app.token):
                    return self.redirect("/", {"Set-Cookie": f"{COOKIE}={app.token}; HttpOnly; SameSite=Strict; Path=/"})
                return self.forbidden()
            if not self.authorized():
                return self.forbidden()
            path = url.path
            with app.lock:
                if path == "/":
                    body = app.home()
                    return self.redirect("/settings") if body is None else self.send(200, body)
                if path == "/settings":
                    return self.show(app.settings_page())
                if path == "/create":
                    return self.show(app.create_page())
                if path == "/rights":
                    return self.show(app.rights_page())
                if path == "/rights/edit":
                    return self.show(app.rights_edit_page(query.get("file", "")))
                if path == "/rights/apply":
                    return self.show(app.rights_apply_page(query.get("file", "")))
                if path == "/check":
                    return self.show(app.check_page())
                if path == "/reports":
                    return self.show(app.reports_page())
                if path == "/backup":
                    return self.show(app.backup_page())
            if path.startswith("/job/"):
                parts = path.split("/")
                job = app.jobs.jobs.get(parts[2]) if len(parts) > 2 else None
                if job is None:
                    return self.not_found()
                if len(parts) == 4 and parts[3] == "status":
                    return self.send(200, json.dumps(app.job_status(job)), "application/json")
                return self.send(200, app.job_page(job))
            if path.startswith("/report-file/"):
                name = path[len("/report-file/"):]
                report = plain.REPORTS / name
                if "/" in name or not name.endswith(".html") or not report.is_file():
                    return self.not_found()
                return self.send(200, report.read_bytes(), headers={"Content-Security-Policy": "default-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net"})
            return self.not_found()

        def do_POST(self):
            if not self.host_ok():
                return self.send(400, "Bad host", "text/plain")
            if not self.authorized():
                return self.forbidden()
            length = int(self.headers.get("Content-Length") or 0)
            form = parse_form(self.rfile.read(length).decode("utf-8", "replace"))
            if not secrets.compare_digest(form.get("csrf", ""), app.token):
                return self.forbidden()
            path = urlsplit(self.path).path
            with app.lock:
                if path == "/settings":
                    return self.send(200, app.save_settings(form))
                if path == "/quit":
                    self.send(200, app.page(app.t("web_quit"), app.notice("ok", app.t("web_quit_done"))))
                    threading.Thread(target=server_holder[0].shutdown, daemon=True).start()
                    return
                if path == "/rights/new":
                    body, location = app.rights_new(form)
                    return self.redirect(location) if location else self.send(200, body)
                if path == "/rights/save":
                    return self.show(app.rights_save(form))
                if path == "/create/preview":
                    if app.blocked():
                        return self.send(200, app.create_page())
                    return self.send(200, app.create_preview(form))
                actions = {"/create/run": lambda: app.create_run(form), "/rights/apply": lambda: app.rights_apply(form),
                           "/check/run": app.check_run, "/reports/group": lambda: app.group_report_run(form),
                           "/reports/usage": app.usage_report_run, "/backup/run": app.backup_run}
                if path not in actions:
                    return self.not_found()
                blocked = app.blocked()
                if blocked:
                    return self.send(409, app.page(app.t("title"), blocked))
                return self.started(actions[path]())

    return Handler


def serve(port=0, open_browser=True, settings_path=st.DEFAULT_PATH):
    app = App(settings_path)
    holder = []
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app, holder))
    holder.append(server)
    url = f"http://127.0.0.1:{server.server_address[1]}/auth?token={app.token}"
    print(app.t("web_started", url=url))
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    print(app.t("goodbye"))
    return 0
