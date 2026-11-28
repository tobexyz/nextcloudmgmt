"""Plain-language previews and summaries. No input/output here, so a web page can reuse it."""
import datetime
import html
import json
import re
from pathlib import Path

import yaml

from . import settings as st

ROOT = st.ROOT
REPORTS = ROOT / "reports"
FORBIDDEN_NAME_CHARS = set('/\\:*?"<>|')
SEVERITY_ORDER = {"violation": 0, "unverified": 1, "warning": 2}


# --- create a working group -------------------------------------------------

def check_group_name(name):
    """Return a text key for the problem with the name, or None if it is fine."""
    if len(name) < 3:
        return "create_name_short"
    if FORBIDDEN_NAME_CHARS & set(name):
        return "create_name_chars"
    return None


def group_plan(values, name, t):
    """What setup_working_group.py will create, one sentence per item."""
    everyone = values.get("everyone_group")
    lines = [t("plan_group", name=name), t("plan_folder", name=name, quota=values.get("quota_gb"))]
    for folder, public in st.subfolder_names(values, name):
        key = "plan_sub_public" if public else "plan_sub_private"
        lines.append(t(key, folder=folder, name=name, everyone=everyone))
    lines += [t("plan_wiki", name=name), t("plan_calendar", name=name), t("plan_talk", name=name)]
    return lines


# --- rights files -----------------------------------------------------------

def rights_files(values):
    folder = st.rules_dir(values)
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in (".yaml", ".yml") and p.is_file())


def example_rights_file():
    return ROOT / "test-setup" / "sample-permissions.yaml"


def rights_summary(path, t):
    """Lines describing a rights file in plain words. Raises ValueError if it cannot be read."""
    try:
        config = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as e:
        raise ValueError(str(e)) from e
    if not isinstance(config, dict) or not isinstance(config.get("groupfolders", []), list):
        raise ValueError("'groupfolders' list expected")

    def names(groups):
        return ", ".join(groups) if groups else t("rights_nobody")

    lines = [t("rights_summary", file=Path(path).name)]
    for gf in config.get("groupfolders") or []:
        for folder in gf.get("folders") or []:
            write = list(folder.get("write") or [])
            read_only = [g for g in (folder.get("read") or []) if g not in write]
            block = list(folder.get("block") or [])
            lines.append(t("rights_folder", folder=f"{gf.get('name')}/{folder.get('path')}"))
            lines.append("    " + t("rights_edit", groups=names(write)))
            lines.append("    " + t("rights_read", groups=names(read_only)))
            if block:
                lines.append("    " + t("rights_block", groups=names(block)))
    return lines


# --- compliance findings ----------------------------------------------------

def latest_report(pattern, since=None):
    """Newest file in reports/ matching the pattern, optionally only files written after `since`."""
    files = [p for p in REPORTS.glob(pattern) if since is None or p.stat().st_mtime >= since]
    return max(files, key=lambda p: p.stat().st_mtime) if files else None


def load_findings(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def count(findings):
    violations = sum(1 for f in findings if f.get("severity") == "violation" or f.get("status") == "ERROR")
    unverified = sum(1 for f in findings if f.get("status") == "UNVERIFIED")
    warnings = sum(1 for f in findings if f.get("severity") == "warning")
    return violations, warnings, unverified


def severity(finding):
    if finding.get("status") == "ERROR":
        return "violation"
    return finding.get("severity") if finding.get("severity") in SEVERITY_ORDER else "warning"


def sort_findings(findings):
    return sorted(findings, key=lambda f: SEVERITY_ORDER[severity(f)])


def permissions_words(value, t):
    """'perm=31' -> 'full access' etc., so nobody has to know Nextcloud bitmasks."""
    def repl(match):
        bits = int(match.group(1))
        if bits == 0:
            return t("perm_none")
        if bits == 1:
            return t("perm_read")
        if bits & 31 == 31:
            return t("perm_full")
        names = [t(k) for bit, k in ((1, "perm_read_name"), (2, "perm_update_name"), (4, "perm_create_name"),
                                     (8, "perm_delete_name"), (16, "perm_share_name")) if bits & bit]
        return ", ".join(names)
    return re.sub(r"\bperm(?:issions)?=(\d+)", repl, str(value))


def finding_where(f):
    return f"{f.get('resource', '')}/{f['path']}" if f.get("path") else str(f.get("resource", ""))


def finding_text(f, t):
    component = t(f"comp_{f.get('component')}")
    if component.startswith("comp_"):
        component = str(f.get("component", ""))
    group = f.get("group")
    for_group = t("finding_for_group", group=group) if group not in (None, "", "-", "N/A") else ""
    params = dict(component=component, for_group=for_group,
                  expected=permissions_words(f.get("expected", ""), t),
                  actual=permissions_words(f.get("actual", ""), t))
    key = {"MISSING": "finding_missing", "EXCESS": "finding_excess", "DRIFT": "finding_drift",
           "UNVERIFIED": "finding_unverified", "ERROR": "finding_error"}.get(f.get("status"), "finding_drift")
    return t(key, **params)


def findings_html(findings, config_files, t):
    """Self-contained HTML page for the compliance findings."""
    violations, warnings, unverified = count(findings)
    if not findings:
        headline = t("check_all_good")
    else:
        headline = t("check_problems", violations=violations, warnings=warnings)
        if unverified:
            headline += " " + t("check_unverified", count=unverified)
    rows = []
    for f in sort_findings(findings):
        sev = severity(f)
        rows.append(f'<tr class="{sev}"><td><span class="badge">{html.escape(t("severity_" + sev))}</span></td>'
                    f'<td>{html.escape(finding_where(f))}</td><td>{html.escape(finding_text(f, t))}</td></tr>')
    created = t("report_created", date=datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                files=", ".join(Path(p).name for p in config_files))
    table = ""
    if rows:
        table = (f'<table><thead><tr><th>{html.escape(t("report_col_level"))}</th>'
                 f'<th>{html.escape(t("report_col_where"))}</th><th>{html.escape(t("report_col_what"))}</th>'
                 f'</tr></thead><tbody>{"".join(rows)}</tbody></table>')
    state = "good" if not violations and not unverified else ("bad" if violations else "unknown")
    return f"""<!doctype html>
<html lang="{t.language}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(t("report_title"))}</title>
<style>
:root {{ --bg:#fff; --fg:#1d2433; --muted:#5b6475; --line:#e3e6ec;
  --red:#b42318; --red-bg:#fdecea; --yellow:#8a5a00; --yellow-bg:#fff4d6; --grey:#475467; --grey-bg:#eef0f3;
  --green:#127a3d; --green-bg:#e4f5ea; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#14171c; --fg:#e7e9ee; --muted:#a3aab8; --line:#2b3038;
  --red:#ff8a80; --red-bg:#3a1d1b; --yellow:#ffd27a; --yellow-bg:#3a2f12; --grey:#c3c8d2; --grey-bg:#262a31;
  --green:#7ee2a3; --green-bg:#173323; }} }}
body {{ background:var(--bg); color:var(--fg); font:16px/1.5 system-ui,sans-serif; margin:0 auto; max-width:1000px; padding:24px 16px; }}
h1 {{ font-size:1.6rem; margin:0 0 4px; }}
.meta {{ color:var(--muted); margin:0 0 20px; }}
.headline {{ padding:14px 16px; border-radius:8px; font-weight:600; margin-bottom:20px; }}
.headline.good {{ background:var(--green-bg); color:var(--green); }}
.headline.bad {{ background:var(--red-bg); color:var(--red); }}
.headline.unknown {{ background:var(--grey-bg); color:var(--grey); }}
table {{ width:100%; border-collapse:collapse; }}
th, td {{ text-align:left; padding:8px; border-bottom:1px solid var(--line); vertical-align:top; }}
td:nth-child(2) {{ min-width:8em; overflow-wrap:anywhere; }}
.badge {{ display:inline-block; padding:2px 8px; border-radius:999px; font-size:.85rem; white-space:nowrap; }}
.violation .badge {{ background:var(--red-bg); color:var(--red); }}
.warning .badge {{ background:var(--yellow-bg); color:var(--yellow); }}
.unverified .badge {{ background:var(--grey-bg); color:var(--grey); }}
</style></head><body>
<h1>{html.escape(t("report_title"))}</h1>
<p class="meta">{html.escape(created)}</p>
<div class="headline {state}">{html.escape(headline)}</div>
{table}
</body></html>
"""
