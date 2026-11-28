"""Connection test with plain-language results.

Every check returns (level, text_key, params) with level "ok", "warn" or
"fail"; the UI turns text keys into sentences (see texts.py).
"""
from urllib.parse import quote

import requests

OCS_HEADERS = {"OCS-APIRequest": "true", "Accept": "application/json"}
TIMEOUT = 15

# Nextcloud apps the toolkit uses, with the text key that names the feature
APPS = [
    ("groupfolders", "app_groupfolders"),
    ("calendar", "app_calendar"),
    ("collectives", "app_collectives"),
    ("circles", "app_circles"),
    ("spreed", "app_talk"),
]


def check(values):
    """Run all checks. Stops after the first failure, because later checks depend on it."""
    url = values.get("server_url", "").rstrip("/")
    user = values.get("admin_user", "")
    pw = values.get("app_password", "")
    results = []

    # 1. Is there a Nextcloud at this address?
    try:
        resp = requests.get(f"{url}/status.php", timeout=TIMEOUT)
    except requests.exceptions.SSLError:
        return [("fail", "conn_ssl", {"url": url})]
    except requests.exceptions.RequestException:
        return [("fail", "conn_unreachable", {"url": url})]
    try:
        status = resp.json()
    except ValueError:
        status = None
    if resp.status_code != 200 or not isinstance(status, dict) or "versionstring" not in status:
        return [("fail", "conn_not_nextcloud", {"url": url})]
    results.append(("ok", "conn_found", {"version": status.get("versionstring", "?")}))
    if status.get("maintenance"):
        results.append(("warn", "conn_maintenance", {}))

    # 2. Do user name and app password work?
    try:
        resp = requests.get(f"{url}/ocs/v1.php/cloud/user", params={"format": "json"},
                            auth=(user, pw), headers=OCS_HEADERS, timeout=TIMEOUT)
    except requests.exceptions.RequestException:
        return results + [("fail", "conn_unreachable", {"url": url})]
    if resp.status_code == 401 or _ocs_status(resp) in (401, 997):
        return results + [("fail", "conn_login_wrong", {"user": user})]
    data = _ocs_data(resp)
    if data is None:
        return results + [("fail", "conn_unexpected", {"code": resp.status_code})]
    results.append(("ok", "conn_login_ok", {"user": data.get("id", user)}))

    # 3. Is the user an administrator?
    groups = data.get("groups")
    if groups is None:
        groups = _user_groups(url, user, pw)
    is_admin = groups is not None and ("admin" in groups or values.get("admin_group") in groups)
    if is_admin:
        results.append(("ok", "conn_admin_ok", {}))
    else:
        results.append(("warn", "conn_not_admin", {"user": user}))
        return results  # the app list below is admin-only

    # 4. Are the apps the toolkit uses enabled?
    enabled = _enabled_apps(url, user, pw)
    if enabled is None:
        results.append(("warn", "conn_apps_unknown", {}))
    else:
        for app_id, name_key in APPS:
            if app_id in enabled:
                results.append(("ok", "conn_app_ok", {"app": name_key}))
            else:
                results.append(("warn", "conn_app_missing", {"app": name_key}))
    return results


def ok(results):
    return bool(results) and all(level != "fail" for level, _, _ in results)


def group_exists(values, group_name):
    """True/False, or None if it could not be checked."""
    url = values.get("server_url", "").rstrip("/")
    try:
        resp = requests.get(f"{url}/ocs/v1.php/cloud/groups", params={"search": group_name, "format": "json"},
                            auth=(values.get("admin_user"), values.get("app_password")),
                            headers=OCS_HEADERS, timeout=TIMEOUT)
    except requests.exceptions.RequestException:
        return None
    data = _ocs_data(resp)
    if data is None:
        return None
    return group_name in (data.get("groups") or [])


def _ocs_status(resp):
    try:
        return resp.json()["ocs"]["meta"]["statuscode"]
    except (ValueError, KeyError, TypeError):
        return None


def _ocs_data(resp):
    """ocs.data if the call succeeded (OCS v1: 100, v2: 200), else None."""
    if resp.status_code != 200 or _ocs_status(resp) not in (100, 200):
        return None
    data = resp.json()["ocs"].get("data")
    return data if isinstance(data, dict) else None


def _user_groups(url, user, pw):
    try:
        resp = requests.get(f"{url}/ocs/v1.php/cloud/users/{quote(user, safe='')}/groups",
                            params={"format": "json"}, auth=(user, pw), headers=OCS_HEADERS, timeout=TIMEOUT)
    except requests.exceptions.RequestException:
        return None
    data = _ocs_data(resp)
    return None if data is None else data.get("groups", [])


def _enabled_apps(url, user, pw):
    try:
        resp = requests.get(f"{url}/ocs/v1.php/cloud/apps", params={"filter": "enabled", "format": "json"},
                            auth=(user, pw), headers=OCS_HEADERS, timeout=TIMEOUT)
    except requests.exceptions.RequestException:
        return None
    data = _ocs_data(resp)
    return None if data is None else set(data.get("apps", []))
