"""Guided terminal menu for people who do not work with command lines every day."""
import getpass
import shutil
import sys
import time
import webbrowser
from pathlib import Path

from . import connection, plain
from . import settings as st
from .runner import run_script
from .texts import LANGUAGES, Translator

LINE = "─" * 60


class Menu:
    def __init__(self, settings_path=st.DEFAULT_PATH, input_fn=input, secret_fn=getpass.getpass,
                 out=print, run=run_script, check=connection.check, open_url=webbrowser.open):
        self.path = Path(settings_path)
        self.input = input_fn
        self.secret = secret_fn
        self.out = out
        self.run = run
        self.check = check
        self.open_url = open_url
        self.values, self.exists = st.load(self.path)
        self.t = Translator(self.values.get("language"))
        self.connected = None  # None = not tested, True/False = last result

    # --- small helpers -------------------------------------------------------

    def heading(self, text):
        self.out("")
        self.out(LINE)
        self.out(f"  {text}")
        self.out(LINE)

    def ask(self, question, default=""):
        hint = f"\n  ({self.t('keep_value', value=default)})" if default else ""
        answer = self.input(f"{question}{hint}\n> ").strip()
        return answer or default

    def confirm(self, question, default=False):
        suffix = self.t("yes_no_default_yes" if default else "yes_no_default_no")
        answer = self.input(f"{question} {suffix} ").strip().lower()
        if not answer:
            return default
        return answer in self.t("yes_letters").split(",")

    def choose(self, options, heading=None):
        """options: list of (label, value). Returns the value; 0 is always the last 'back/exit' entry."""
        if heading:
            self.out(heading)
        for i, (label, _) in enumerate(options[:-1], start=1):
            self.out(f"  {i}  {label}")
        self.out(f"  0  {options[-1][0]}")
        while True:
            answer = self.input(f"{self.t('choose')}: ").strip()
            if answer == "0":
                return options[-1][1]
            if answer.isdigit() and 1 <= int(answer) < len(options):
                return options[int(answer) - 1][1]
            self.out(self.t("invalid_choice"))

    def pause(self):
        self.input(f"\n{self.t('press_enter')}")

    def say(self, level, text):
        mark = {"ok": "✔", "warn": "!", "fail": "✘", "info": "•"}[level]
        self.out(f"  {mark} {text}")

    def run_with_details(self, script, args):
        self.out(f"\n{self.t('details_below')}\n")
        code = self.run(script, args, self.values)
        self.out(f"\n{self.t('details_end')}\n")
        return code

    def show_file(self, path):
        try:
            self.open_url(Path(path).resolve().as_uri())
        except Exception:
            pass
        self.out(self.t("opened_in_browser", path=path))

    # --- settings ------------------------------------------------------------

    def ask_field(self, key):
        field = st.FIELDS_BY_KEY[key]
        question = self.t(f"ask_{key}")
        current = self.values.get(key, "")
        if field.secret:
            hint = f" ({self.t('keep_value', value=self.t('hidden_password'))})" if current else ""
            answer = self.secret(f"{question}{hint}\n> ").strip()
            value = answer or current
        else:
            value = self.ask(question, current)
        if key == "server_url":
            value = st.normalize_url(value)
        self.values[key] = value

    def ask_language(self):
        answer = self.input(f"{self.t('language_question')}\n> ").strip()
        if answer in ("1", "2"):
            self.values["language"] = LANGUAGES[int(answer) - 1]
            self.t = Translator(self.values["language"])

    def save(self):
        st.save(self.values, self.path)
        self.exists = True
        self.say("ok", self.t("settings_saved", path=self.path))

    def edit_basic(self):
        for key in ("server_url", "admin_user", "app_password"):
            self.ask_field(key)
        self.save()
        self.test_connection()

    def edit_advanced(self):
        for f in st.FIELDS:
            if not f.basic:
                self.ask_field(f.key)
        self.show_problems()
        self.save()

    def show_problems(self):
        found = st.problems(self.values)
        if found:
            self.out(self.t("settings_problems"))
            for key, code in found:
                self.say("fail", self.t(code, label=self.t(f"label_{key}")))
        return not found

    def show_settings(self):
        for f in st.FIELDS:
            value = self.values.get(f.key, "")
            if f.secret and value:
                value = self.t("hidden_password")
            elif f.key == "language":
                value = {"de": "Deutsch", "en": "English"}.get(value, value)
            self.out(f"  {self.t('label_' + f.key)}: {value}")

    def test_connection(self):
        self.out(self.t("conn_testing", url=self.values.get("server_url")))
        results = self.check(self.values)
        for level, key, params in results:
            params = {k: (self.t(v) if k == "app" else v) for k, v in params.items()}
            self.say(level, self.t(key, **params))
        self.connected = connection.ok(results)
        self.out(self.t("conn_all_good") if self.connected else self.t("conn_fix_hint"))
        return self.connected

    def first_start(self):
        self.heading(self.t("title"))
        self.ask_language()
        self.out(self.t("welcome_first"))
        self.out("")
        self.edit_basic()
        if self.confirm(self.t("settings_advanced_offer")):
            self.edit_advanced()

    def settings_menu(self):
        while True:
            self.heading(self.t("settings_heading"))
            choice = self.choose([(self.t("settings_basic"), "basic"), (self.t("settings_advanced"), "advanced"),
                                  (self.t("settings_test"), "test"), (self.t("settings_show"), "show"),
                                  (self.t("settings_language"), "language"), (self.t("settings_back"), None)])
            if choice is None:
                return
            if choice == "basic":
                self.edit_basic()
            elif choice == "advanced":
                self.edit_advanced()
            elif choice == "test":
                self.test_connection()
            elif choice == "show":
                self.show_settings()
            elif choice == "language":
                self.ask_language()
                self.save()
            if choice in ("test", "show"):
                self.pause()

    def ready(self):
        """True if the settings allow running scripts; explains the problem otherwise."""
        if st.missing(self.values):
            self.out(self.t("need_settings"))
            return False
        return self.show_problems()

    # --- actions -------------------------------------------------------------

    def create_group(self):
        self.heading(self.t("create_heading"))
        while True:
            name = self.ask(self.t("create_ask_name"))
            if not name:
                self.out(self.t("cancelled"))
                return
            problem = plain.check_group_name(name)
            if not problem:
                break
            self.say("fail", self.t(problem))
        exists = connection.group_exists(self.values, name)
        if exists:
            self.say("warn", self.t("create_exists", name=name))
        elif exists is None:
            self.say("warn", self.t("create_exists_unknown", name=name))
        self.out(self.t("create_plan"))
        for line in plain.group_plan(self.values, name, self.t):
            self.say("info", line)
        self.out("")
        self.out(self.t("create_password_note", user=self.values.get("admin_user")))
        if not self.confirm(self.t("create_confirm")):
            self.out(self.t("cancelled"))
            return
        if self.run_with_details("setup_working_group.py", [name]) == 0:
            self.say("ok", self.t("create_done", name=name))
        else:
            self.say("fail", self.t("create_failed"))

    def pick_rights_file(self):
        files = plain.rights_files(self.values)
        folder = st.rules_dir(self.values)
        if not files:
            self.out(self.t("rights_none", folder=folder))
            if self.confirm(self.t("rights_copy_example"), default=True):
                folder.mkdir(parents=True, exist_ok=True)
                target = folder / "example-rights.yaml"
                shutil.copyfile(plain.example_rights_file(), target)
                self.say("ok", self.t("rights_copied", path=target))
            return None
        if len(files) == 1:
            return files[0]
        return self.choose([(p.name, p) for p in files] + [(self.t("settings_back"), None)],
                           heading=self.t("rights_choose"))

    def apply_rights(self):
        self.heading(self.t("rights_heading"))
        path = self.pick_rights_file()
        if path is None:
            return
        try:
            lines = plain.rights_summary(path, self.t)
        except ValueError as e:
            self.say("fail", self.t("rights_invalid", error=e))
            return
        for line in lines:
            self.out(f"  {line}")
        self.out("")
        if not self.confirm(self.t("rights_confirm")):
            self.out(self.t("cancelled"))
            return
        if self.run_with_details("setup_folder_permissions.py", [path]) == 0:
            self.say("ok", self.t("rights_done"))
        else:
            self.say("fail", self.t("rights_failed"))

    def check_rights(self):
        self.heading(self.t("check_heading"))
        files = plain.rights_files(self.values)
        folder = st.rules_dir(self.values)
        if not files:
            self.out(self.t("check_none", folder=folder))
            return
        self.out(self.t("check_files", count=len(files), folder=folder))
        self.out(self.t("check_running"))
        started = time.time() - 1
        code = self.run_with_details("check_compliance.py", ["--config-dir", folder])
        report = plain.latest_report("compliance_check_*.json", since=started)
        if code not in (0, 1, 2) or report is None:
            self.say("fail", self.t("check_failed"))
            return
        findings = plain.load_findings(report)
        self.summarize_findings(findings)
        page = report.with_suffix(".html")
        page.write_text(plain.findings_html(findings, files, self.t), encoding="utf-8")
        self.show_file(page)

    def summarize_findings(self, findings):
        violations, warnings, unverified = plain.count(findings)
        if not findings:
            self.say("ok", self.t("check_all_good"))
            return
        self.say("fail" if violations else "warn", self.t("check_problems", violations=violations, warnings=warnings))
        if unverified:
            self.say("warn", self.t("check_unverified", count=unverified))
        ordered = plain.sort_findings(findings)
        self.out(self.t("check_top"))
        for f in ordered[:5]:
            self.out(f"  - [{self.t('severity_' + plain.severity(f))}] {plain.finding_where(f)}: "
                     f"{plain.finding_text(f, self.t)}")
        if len(ordered) > 5:
            self.out(f"  {self.t('check_more', count=len(ordered) - 5)}")

    def group_report(self):
        self.heading(self.t("group_report_heading"))
        self.out(self.t("group_report_intro"))
        args = []
        if self.values.get("stats_folder") and self.confirm(
                self.t("group_report_upload", folder=self.values["stats_folder"])):
            args.append("--upload")
        started = time.time() - 1
        code = self.run_with_details("generate_group_report.py", args)
        report = plain.latest_report("group_report_*.html", since=started)
        if code != 0 or report is None:
            self.say("fail", self.t("group_report_failed"))
            return
        self.show_file(report)

    def usage_report(self):
        self.heading(self.t("usage_heading"))
        folder = self.values.get("stats_folder", "")
        self.out(self.t("usage_intro", folder=folder))
        if not self.confirm(self.t("usage_confirm"), default=True):
            self.out(self.t("cancelled"))
            return
        if self.run_with_details("generate_usage_report.py", []) == 0:
            parent = "/".join(folder.rstrip("/").split("/")[:-1])
            url = f"{self.values['server_url']}/apps/files/?dir=/{parent}"
            self.say("ok", self.t("usage_done", url=url))
        else:
            self.say("fail", self.t("usage_failed", folder=folder))

    def backup(self):
        self.heading(self.t("backup_heading"))
        target = self.values.get("backup_folder")
        self.out(self.t("backup_intro", source=self.values.get("collectives_folder"), target=target,
                        count=self.values.get("backup_count")))
        if not self.confirm(self.t("backup_confirm"), default=True):
            self.out(self.t("cancelled"))
            return
        if self.run_with_details("collectives_backup.py", []) == 0:
            self.say("ok", self.t("backup_done", target=target))
        else:
            self.say("fail", self.t("backup_failed"))

    # --- main loop -----------------------------------------------------------

    def main_loop(self):
        if not self.exists:
            self.first_start()
        elif not st.missing(self.values):
            self.heading(self.t("title"))
            self.test_connection()
        actions = {"create": self.create_group, "rights": self.apply_rights, "check": self.check_rights,
                   "group_report": self.group_report, "usage_report": self.usage_report, "backup": self.backup}
        while True:
            self.heading(self.t("title"))
            if self.connected:
                self.out(self.t("status_connected", url=self.values.get("server_url"),
                                user=self.values.get("admin_user")))
            elif self.connected is False:
                self.out(self.t("status_problem"))
            self.out("")
            choice = self.choose([(self.t(f"menu_{k}"), k) for k in actions] +
                                 [(self.t("menu_settings"), "settings"), (self.t("menu_exit"), None)],
                                 heading=self.t("menu_heading"))
            if choice is None:
                self.out(self.t("goodbye"))
                return
            if choice == "settings":
                self.settings_menu()
                continue
            if not self.ready():
                self.pause()
                continue
            actions[choice]()
            self.pause()


def main():
    menu = None
    try:
        menu = Menu()
        menu.main_loop()
    except (KeyboardInterrupt, EOFError):
        print("\n" + (menu.t("goodbye") if menu else "Goodbye!"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
