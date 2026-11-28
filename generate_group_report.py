#!/usr/bin/env python3
"""
Per-group report for working groups (WGs).

For every group folder on the server it collects:
  - members (count, how many logged in recently)
  - storage used by the group folder vs. its quota
  - last activity (last change in the group folder, last message in the Talk room)
  - whether the group counts as inactive

Like save_serverinfo.py, each run stores a snapshot (group_stats_<timestamp>.json)
in NC_STATS_DIR. Previous snapshots are read back to draw storage trends per group,
the same way generate_usage_report.py builds its charts.

Snapshots and the default report hold counts only, no user IDs. Use
--list-inactive-members to name members who have not logged in recently.
"""

import argparse
import datetime
import html
import json
import os
import sys
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

import requests
from requests.auth import HTTPBasicAuth

NC_URL = os.getenv("NC_URL")
NC_ANCHOR_USER = os.getenv("NC_ANCHOR_USER")
NC_ANCHOR_APP_PW = os.getenv("NC_ANCHOR_APP_PW")
NC_ALL_MEMBERS_GROUP = os.getenv("NC_ALL_MEMBERS_GROUP", "all_users")
NC_ADMIN_GROUP = os.getenv("NC_ADMIN_GROUP", "admin")
NC_ANCHOR_GROUP = os.getenv("NC_ANCHOR_GROUP", "Anchor_Group")
NC_STATS_DIR = os.getenv("NC_STATS_DIR")
NC_INACTIVE_DAYS = int(os.getenv("NC_INACTIVE_DAYS", "90"))

OCS_HEADERS = {"OCS-APIRequest": "true", "Accept": "application/json"}
SNAPSHOT_PREFIX = "group_stats_"
UNLIMITED_QUOTA = -3  # groupfolders uses -3 for "unlimited"


def _auth():
    return HTTPBasicAuth(NC_ANCHOR_USER, NC_ANCHOR_APP_PW)


def ocs_get(path, params=None):
    """OCS GET returning ocs.data, or None on error."""
    url = f"{NC_URL}/ocs/v2.php/{path.lstrip('/')}"
    try:
        resp = requests.get(url, auth=_auth(), headers=OCS_HEADERS, params=params, timeout=30)
        resp.raise_for_status()
        return resp.json().get("ocs", {}).get("data")
    except Exception as e:
        print(f"  Warning: OCS request failed for {path}: {e}")
        return None


# --------------------------------------------------------------------------
# Fetching
# --------------------------------------------------------------------------

def fetch_group_folders():
    """All group folders with groups, quota and size."""
    resp = requests.get(f"{NC_URL}/apps/groupfolders/folders", auth=_auth(), headers=OCS_HEADERS, timeout=30)
    resp.raise_for_status()
    data = resp.json().get("ocs", {}).get("data", {})
    return list(data.values()) if isinstance(data, dict) else data


def fetch_group_members(group_id):
    """Members of a group with lastLogin. Needs admin or subadmin rights."""
    data = ocs_get(f"/cloud/groups/{requests.utils.quote(group_id, safe='')}/users/details")
    if data is None:
        return None
    users = data.get("users", {})
    if isinstance(users, dict):
        users = list(users.values())
    return [
        {
            "id": u.get("id"),
            "enabled": u.get("enabled", True),
            "last_login": u.get("lastLogin") or 0,  # milliseconds since epoch, 0 = never
        }
        for u in users
    ]


def fetch_talk_last_activity():
    """Map room name -> lastActivity (unix seconds) for rooms the anchor user is in.
    Returns None if Talk is not available."""
    rooms = ocs_get("/apps/spreed/api/v4/room")
    if rooms is None:
        return None
    result = {}
    for room in rooms:
        name = room.get("name") or room.get("displayName") or ""
        result[name] = max(result.get(name, 0), int(room.get("lastActivity") or 0))
    return result


def fetch_folder_mtime(mount_point):
    """Last modified time of the group folder root (unix seconds), or None.
    Nextcloud propagates mtime changes from files up to their parent folders."""
    url = f"{NC_URL}/remote.php/dav/files/{NC_ANCHOR_USER}/{requests.utils.quote(mount_point)}"
    body = """<?xml version="1.0" encoding="utf-8"?>
<d:propfind xmlns:d="DAV:"><d:prop><d:getlastmodified/></d:prop></d:propfind>"""
    try:
        resp = requests.request("PROPFIND", url, auth=_auth(),
                                headers={"Depth": "0", "Content-Type": "application/xml"},
                                data=body, timeout=30)
        resp.raise_for_status()
        el = ET.fromstring(resp.text).find(".//{DAV:}getlastmodified")
        if el is None or not el.text:
            return None
        return int(parsedate_to_datetime(el.text).timestamp())
    except Exception as e:
        print(f"  Warning: PROPFIND failed for {mount_point}: {e}")
        return None


# --------------------------------------------------------------------------
# Building the report (pure functions, testable without a server)
# --------------------------------------------------------------------------

def wg_group_for_folder(folder):
    """Guess the WG group of a group folder.

    setup_working_group.py names the folder after the group, so prefer that.
    Otherwise use the only group that is not admin/anchor/all members.
    """
    mount = folder.get("mount_point", "")
    groups = list((folder.get("groups") or {}).keys())
    if mount in groups:
        return mount
    candidates = [g for g in groups if g not in (NC_ADMIN_GROUP, NC_ANCHOR_GROUP, NC_ALL_MEMBERS_GROUP)]
    return candidates[0] if len(candidates) == 1 else mount


def build_group_row(folder, members, talk_activity, folder_mtime, now, inactive_days,
                    list_inactive_members=False):
    """Build one report row from raw data.

    folder: groupfolders entry, members: list from fetch_group_members (or None),
    talk_activity: unix seconds or None, folder_mtime: unix seconds or None,
    now: unix seconds.
    """
    cutoff = now - inactive_days * 86400
    mount = folder.get("mount_point", "")
    quota = int(folder.get("quota", UNLIMITED_QUOTA))
    size = int(folder.get("size", 0))

    row = {
        "name": mount,
        "group": wg_group_for_folder(folder),
        "size_bytes": size,
        "quota_bytes": None if quota < 0 else quota,
        "quota_percent": None if quota <= 0 else round(100 * size / quota, 1),
        "folder_last_modified": folder_mtime,
        "talk_last_activity": talk_activity,
    }

    if members is None:
        row.update({"members": None, "members_active": None, "members_never_logged_in": None})
    else:
        enabled = [m for m in members if m.get("enabled", True)]
        active = [m for m in enabled if m["last_login"] / 1000 >= cutoff]
        never = [m for m in enabled if not m["last_login"]]
        row.update({
            "members": len(enabled),
            "members_disabled": len(members) - len(enabled),
            "members_active": len(active),
            "members_never_logged_in": len(never),
        })
        if list_inactive_members:
            row["inactive_member_ids"] = sorted(m["id"] for m in enabled if m["last_login"] / 1000 < cutoff)

    signals = [t for t in (folder_mtime, talk_activity) if t]
    row["last_activity"] = max(signals) if signals else None

    reasons = []
    if row["last_activity"] is None or row["last_activity"] < cutoff:
        reasons.append(f"no file change or Talk message in {inactive_days} days")
    if row["members"] == 0:
        reasons.append("no members")
    elif row["members"] and row["members_active"] == 0:
        reasons.append(f"no member logged in for {inactive_days} days")
    row["inactive"] = bool(reasons)
    row["inactive_reasons"] = reasons
    return row


def snapshot_from_rows(rows, now):
    """Counts-only snapshot, safe to store long term (no user IDs)."""
    keep = ("name", "group", "size_bytes", "quota_bytes", "members", "members_active", "last_activity", "inactive")
    return {"timestamp": now, "groups": [{k: r.get(k) for k in keep} for r in rows]}


def storage_history(snapshots):
    """From snapshots build (labels, {group: [size_gb or None, ...]})."""
    snapshots = sorted(snapshots, key=lambda s: s["timestamp"])
    labels = [datetime.datetime.fromtimestamp(s["timestamp"]).strftime("%Y-%m-%d %H:%M") for s in snapshots]
    names = sorted({g["name"] for s in snapshots for g in s["groups"]})
    series = {n: [] for n in names}
    for s in snapshots:
        by_name = {g["name"]: g for g in s["groups"]}
        for n in names:
            g = by_name.get(n)
            series[n].append(round(g["size_bytes"] / 1024**3, 3) if g else None)
    return labels, series


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------

def _fmt_bytes(n):
    if n is None:
        return "unlimited"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024


def _fmt_ts(ts):
    if not ts:
        return "never"
    return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d")


def generate_html(rows, history_labels, history_series, inactive_days, generated):
    esc = html.escape
    table_rows = []
    for r in sorted(rows, key=lambda r: (not r["inactive"], r["name"].lower())):
        members = "n/a" if r["members"] is None else f"{r['members_active']} / {r['members']}"
        quota = _fmt_bytes(r["quota_bytes"])
        pct = "" if r["quota_percent"] is None else f" ({r['quota_percent']}%)"
        status = "inactive" if r["inactive"] else "active"
        reasons = "<br>".join(esc(x) for x in r["inactive_reasons"])
        extra = ""
        if r.get("inactive_member_ids"):
            extra = f"<br><small>Inactive: {esc(', '.join(r['inactive_member_ids']))}</small>"
        table_rows.append(
            f"<tr class='{status}'><td>{esc(r['name'])}</td><td>{esc(r['group'])}</td>"
            f"<td class='num'>{members}{extra}</td>"
            f"<td class='num'>{_fmt_bytes(r['size_bytes'])} / {quota}{pct}</td>"
            f"<td>{_fmt_ts(r['folder_last_modified'])}</td><td>{_fmt_ts(r['talk_last_activity'])}</td>"
            f"<td><span class='badge {status}'>{status}</span><br><small>{reasons}</small></td></tr>"
        )
    inactive_count = sum(1 for r in rows if r["inactive"])
    palette = ["#0082c9", "#e67e22", "#27ae60", "#8e44ad", "#e74c3c", "#16a085", "#f39c12", "#2c3e50"]
    datasets = [
        {"label": name, "data": data, "borderColor": palette[i % len(palette)], "tension": 0.3, "spanGaps": True}
        for i, (name, data) in enumerate(history_series.items())
    ]
    chart = ""
    if len(history_labels) > 1:
        chart = f"""<div class="chart-container"><canvas id="storage"></canvas></div>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.7/dist/chart.umd.min.js"></script>
<script>
new Chart(document.getElementById('storage'), {{
  type: 'line',
  data: {{ labels: {json.dumps(history_labels)}, datasets: {json.dumps(datasets)} }},
  options: {{ responsive: true, plugins: {{ title: {{ display: true, text: 'Group folder size (GB)' }} }} }}
}});
</script>"""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Nextcloud Group Report</title>
<style>
  body {{ font-family: sans-serif; margin: 2rem; background: #f5f5f5; }}
  h1 {{ color: #0082c9; }}
  .meta {{ color: #666; font-size: 0.9rem; }}
  .chart-container, table {{ background: white; border-radius: 8px; margin: 1.5rem 0; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
  .chart-container {{ padding: 1rem; }}
  canvas {{ max-height: 320px; }}
  table {{ border-collapse: collapse; width: 100%; }}
  th, td {{ padding: 0.5rem 0.75rem; border-bottom: 1px solid #eee; text-align: left; vertical-align: top; }}
  th {{ background: #0082c9; color: white; }}
  td.num {{ text-align: right; white-space: nowrap; }}
  .badge {{ padding: 0.1rem 0.5rem; border-radius: 4px; font-size: 0.85rem; }}
  .badge.active {{ background: #d4efdf; color: #1e8449; }}
  .badge.inactive {{ background: #fadbd8; color: #c0392b; }}
  small {{ color: #666; }}
</style>
</head>
<body>
<h1>Nextcloud Group Report</h1>
<p class="meta">Generated: {generated} | Groups: {len(rows)} | Inactive: {inactive_count} | Inactivity threshold: {inactive_days} days</p>
<table>
<tr><th>Group folder</th><th>Group</th><th>Members (active / total)</th><th>Storage used / quota</th>
<th>Last file change</th><th>Last Talk message</th><th>Status</th></tr>
{''.join(table_rows)}
</table>
{chart}
</body>
</html>"""


# --------------------------------------------------------------------------
# Snapshot storage (same WebDAV folder as save_serverinfo.py)
# --------------------------------------------------------------------------

def _stats_url(filename=""):
    return f"{NC_URL}/remote.php/dav/files/{NC_ANCHOR_USER}/{NC_STATS_DIR.strip('/')}/{filename}"


def upload(url, data, content_type):
    resp = requests.put(url, data=data, auth=_auth(), headers={"Content-Type": content_type}, timeout=60)
    resp.raise_for_status()


def load_snapshots():
    """Download all group_stats_*.json snapshots from NC_STATS_DIR."""
    resp = requests.request("PROPFIND", _stats_url(), auth=_auth(), headers={"Depth": "1"}, timeout=30)
    resp.raise_for_status()
    snapshots = []
    for href_el in ET.fromstring(resp.text).findall(".//{DAV:}response/{DAV:}href"):
        href = href_el.text or ""
        if SNAPSHOT_PREFIX in href and href.endswith(".json"):
            try:
                r = requests.get(f"{NC_URL}{href}", auth=_auth(), timeout=30)
                r.raise_for_status()
                snapshots.append(r.json())
            except Exception as e:
                print(f"  Skipping {href}: {e}")
    return snapshots


# --------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Per-group report: members, storage, last activity, inactive groups")
    parser.add_argument("--inactive-days", type=int, default=NC_INACTIVE_DAYS,
                        help=f"Days without activity before a group counts as inactive (default {NC_INACTIVE_DAYS})")
    parser.add_argument("--upload", action="store_true",
                        help="Store a snapshot in NC_STATS_DIR and upload group_report.html next to usage_report.html")
    parser.add_argument("--list-inactive-members", action="store_true",
                        help="Name members without a recent login in the report (personal data, off by default)")
    args = parser.parse_args()

    if not (NC_URL and NC_ANCHOR_USER and NC_ANCHOR_APP_PW):
        sys.exit("NC_URL, NC_ANCHOR_USER and NC_ANCHOR_APP_PW must be set")
    if args.upload and not NC_STATS_DIR:
        sys.exit("--upload needs NC_STATS_DIR")

    now = int(datetime.datetime.now().timestamp())
    print("Fetching group folders...")
    folders = fetch_group_folders()
    print("Fetching Talk rooms...")
    talk = fetch_talk_last_activity()
    if talk is None:
        print("  Talk not available, Talk activity will be empty")

    rows = []
    for folder in sorted(folders, key=lambda f: f.get("mount_point", "")):
        name = folder.get("mount_point", "")
        print(f"  {name}...")
        group = wg_group_for_folder(folder)
        rows.append(build_group_row(
            folder,
            fetch_group_members(group),
            (talk or {}).get(name),
            fetch_folder_mtime(name),
            now, args.inactive_days, args.list_inactive_members,
        ))

    snapshot = snapshot_from_rows(rows, now)
    snapshots = [snapshot]
    if args.upload:
        try:
            snapshots = load_snapshots() + [snapshot]
        except Exception as e:
            print(f"  Warning: could not read earlier snapshots: {e}")
    labels, series = storage_history(snapshots)

    generated = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    report = generate_html(rows, labels, series, args.inactive_days, generated)

    os.makedirs("reports", exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    with open(f"reports/group_report_{stamp}.html", "w") as f:
        f.write(report)
    with open(f"reports/group_report_{stamp}.json", "w") as f:
        json.dump(rows, f, indent=2)
    print(f"Report saved to reports/group_report_{stamp}.html")

    if args.upload:
        snap_name = f"{SNAPSHOT_PREFIX}{datetime.datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.json"
        upload(_stats_url(snap_name), json.dumps(snapshot), "application/json")
        parent_dir = "/".join(NC_STATS_DIR.rstrip("/").split("/")[:-1])
        upload(f"{NC_URL}/remote.php/dav/files/{NC_ANCHOR_USER}/{parent_dir}/group_report.html",
               report.encode("utf-8"), "text/html; charset=utf-8")
        print(f"Snapshot {snap_name} and group_report.html uploaded")

    inactive = [r["name"] for r in rows if r["inactive"]]
    print(f"\nSummary: {len(rows)} group(s), {len(inactive)} inactive" + (f": {', '.join(inactive)}" if inactive else ""))


if __name__ == "__main__":
    main()
