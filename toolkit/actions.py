"""Start the scripts as background jobs and turn their outcome into a plain result.

Shared by the web page and the desktop app. Each function returns the started
job, or None if another job is still running. When a job ends, job.result is
(level, text, target): level "ok"/"warn"/"fail", a sentence for the user, and
an optional target to open (a Path to a local report or an https URL).
"""
import time

from . import plain
from . import settings as st


def ok_or_fail(t, ok_text, fail_text):
    return lambda job, code: ("ok", ok_text, None) if code == 0 else ("fail", fail_text, None)


def create_group(jobs, values, t, name, password):
    if plain.check_group_name(name):
        return None
    return jobs.start(f'{t("create_heading")}: {name}', "setup_working_group.py", [name], values,
                      ok_or_fail(t, t("create_done", name=name), t("create_failed")),
                      stdin_text=password + "\n", extra_env={"NC_CONFIRM_PASSWORD_STDIN": "1"})


def apply_rights(jobs, values, t, path):
    return jobs.start(t("rights_apply_title", file=path.name), "setup_folder_permissions.py", [path], values,
                      ok_or_fail(t, t("rights_done"), t("rights_failed")))


def check_rights(jobs, values, t):
    files = plain.rights_files(values)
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
            return ("ok", t("check_all_good"), page)
        text = t("check_problems", violations=violations, warnings=warnings)
        if unverified:
            text += " " + t("check_unverified", count=unverified)
        return ("fail" if violations else "warn", text, page)

    return jobs.start(t("check_heading"), "check_compliance.py", ["--config-dir", st.rules_dir(values)], values, done)


def group_report(jobs, values, t, upload=False):
    started = time.time() - 1
    args = ["--upload"] if upload and values.get("stats_folder") else []

    def done(job, code):
        report = plain.latest_report("group_report_*.html", since=started)
        if code != 0 or report is None:
            return ("fail", t("group_report_failed"), None)
        return ("ok", t("file_saved", path=report), report)

    return jobs.start(t("group_report_heading"), "generate_group_report.py", args, values, done)


def nextcloud_folder_url(values):
    from urllib.parse import quote
    folder = values.get("stats_folder", "")
    parent = "/".join(folder.rstrip("/").split("/")[:-1])
    return f"{values['server_url']}/apps/files/?dir=/{quote(parent)}"


def usage_report(jobs, values, t):
    url = nextcloud_folder_url(values)
    folder = values.get("stats_folder", "")

    def done(job, code):
        return ("ok", t("usage_done", url=url), url) if code == 0 else ("fail", t("usage_failed", folder=folder), None)

    return jobs.start(t("usage_heading"), "generate_usage_report.py", [], values, done)


def backup(jobs, values, t):
    return jobs.start(t("backup_heading"), "collectives_backup.py", [], values,
                      ok_or_fail(t, t("backup_done", target=values.get("backup_folder")), t("backup_failed")))
