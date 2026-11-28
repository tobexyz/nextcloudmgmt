"""Tests for the guided tool (toolkit/). No server is contacted."""
import json
import os
import stat

import pytest
import requests

from toolkit import connection, plain
from toolkit import settings as st
from toolkit.menu import Menu
from toolkit.texts import TEXTS, Translator

T_EN = Translator("en")


# --- settings ---------------------------------------------------------------

def test_defaults_take_existing_env_vars():
    values = st.defaults({"NC_URL": "https://cloud.example.org", "NC_QUOTA_GB": "25"})
    assert values["server_url"] == "https://cloud.example.org"
    assert values["quota_gb"] == "25"
    assert values["subfolders"] == "Public,Internal,Archive"


def test_save_and_load_round_trip(tmp_path):
    path = tmp_path / "settings.yaml"
    values = st.defaults({})
    values.update(server_url="https://cloud.example.org", admin_user="anchor", app_password="a: b #c")
    st.save(values, path)
    loaded, exists = st.load(path, environ={})
    assert exists
    assert loaded == values
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_load_missing_file(tmp_path):
    values, exists = st.load(tmp_path / "nope.yaml", environ={})
    assert not exists
    assert st.missing(values) == ["server_url", "admin_user", "app_password"]


def test_script_env_maps_settings_to_nc_variables():
    values = st.defaults({})
    values.update(server_url="https://cloud.example.org", admin_user="anchor", app_password="pw")
    env = st.script_env(values, base={"PATH": "/bin", "NC_URL": "old"})
    assert env["NC_URL"] == "https://cloud.example.org"
    assert env["NC_ANCHOR_USER"] == "anchor"
    assert env["NC_ANCHOR_APP_PW"] == "pw"
    assert env["NC_SUBFOLDERS"] == "Public,Internal,Archive"
    assert env["PATH"] == "/bin"
    assert "language" not in env and "rules_folder" not in env


@pytest.mark.parametrize("raw, expected", [
    ("cloud.example.org", "https://cloud.example.org"),
    (" https://cloud.example.org/ ", "https://cloud.example.org"),
    ("http://localhost:8080", "http://localhost:8080"),
])
def test_normalize_url(raw, expected):
    assert st.normalize_url(raw) == expected


def test_problems():
    values = st.defaults({})
    values.update(server_url="u", admin_user="a", app_password="p")
    assert st.problems(values) == []
    values.update(quota_gb="ten", public_subfolder="Shared")
    assert ("quota_gb", "problem_number") in st.problems(values)
    assert ("public_subfolder", "problem_public_not_in_list") in st.problems(values)


def test_subfolder_names_match_setup_script():
    values = st.defaults({})
    assert st.subfolder_names(values, "WG") == [
        ("01_WG_Public", True), ("02_WG_Internal", False), ("02_WG_Archive", False)]


def test_every_text_exists_in_both_languages():
    assert set(TEXTS["en"]) == set(TEXTS["de"])
    for field in st.FIELDS:
        assert f"label_{field.key}" in TEXTS["en"]
        assert f"ask_{field.key}" in TEXTS["en"] or field.key == "language"


# --- connection test --------------------------------------------------------

class FakeResponse:
    def __init__(self, status=200, payload=None):
        self.status_code = status
        self._payload = payload

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


def ocs(data, code=100):
    return FakeResponse(200, {"ocs": {"meta": {"statuscode": code}, "data": data}})


VALUES = dict(st.defaults({}), server_url="https://cloud.example.org", admin_user="anchor", app_password="pw")


def fake_get(responses):
    def get(url, **kwargs):
        for part, resp in responses.items():
            if url.endswith(part):
                if isinstance(resp, Exception):
                    raise resp
                return resp
        raise AssertionError(url)
    return get


def levels(results):
    return [(level, key) for level, key, _ in results]


def test_connection_all_good(monkeypatch):
    monkeypatch.setattr(connection.requests, "get", fake_get({
        "/status.php": FakeResponse(200, {"versionstring": "31.0.1", "maintenance": False}),
        "/cloud/user": ocs({"id": "anchor", "groups": ["admin"]}),
        "/cloud/apps": ocs({"apps": ["groupfolders", "calendar", "collectives", "circles"]}),
    }))
    results = connection.check(VALUES)
    assert connection.ok(results)
    assert ("warn", "conn_app_missing") in levels(results)  # Talk (spreed) is missing
    assert ("ok", "conn_admin_ok") in levels(results)


def test_connection_unreachable(monkeypatch):
    monkeypatch.setattr(connection.requests, "get", fake_get({
        "/status.php": requests.exceptions.ConnectionError()}))
    assert levels(connection.check(VALUES)) == [("fail", "conn_unreachable")]


def test_connection_bad_certificate(monkeypatch):
    monkeypatch.setattr(connection.requests, "get", fake_get({
        "/status.php": requests.exceptions.SSLError()}))
    assert levels(connection.check(VALUES)) == [("fail", "conn_ssl")]


def test_connection_not_nextcloud(monkeypatch):
    monkeypatch.setattr(connection.requests, "get", fake_get({"/status.php": FakeResponse(200, None)}))
    assert levels(connection.check(VALUES)) == [("fail", "conn_not_nextcloud")]


def test_connection_wrong_password(monkeypatch):
    monkeypatch.setattr(connection.requests, "get", fake_get({
        "/status.php": FakeResponse(200, {"versionstring": "31.0.1"}),
        "/cloud/user": FakeResponse(401, None)}))
    results = connection.check(VALUES)
    assert not connection.ok(results)
    assert levels(results)[-1] == ("fail", "conn_login_wrong")


def test_connection_not_admin(monkeypatch):
    monkeypatch.setattr(connection.requests, "get", fake_get({
        "/status.php": FakeResponse(200, {"versionstring": "31.0.1"}),
        "/cloud/user": ocs({"id": "anchor", "groups": ["staff"]})}))
    results = connection.check(VALUES)
    assert connection.ok(results)
    assert levels(results)[-1] == ("warn", "conn_not_admin")


# --- plain language -----------------------------------------------------------

def test_group_name_rules():
    assert plain.check_group_name("ab") == "create_name_short"
    assert plain.check_group_name("WG/Climate") == "create_name_chars"
    assert plain.check_group_name("WG_Climate") is None


def test_group_plan_lists_everything():
    lines = plain.group_plan(st.defaults({}), "WG", T_EN)
    text = "\n".join(lines)
    assert "01_WG_Public" in text and "all_users" in text
    assert "02_WG_Archive" in text
    assert "10 GB" in text
    assert "Talk room" in text and "calendar" in text and "wiki" in text


def test_rights_summary_of_example_file():
    lines = plain.rights_summary(plain.example_rights_file(), T_EN)
    text = "\n".join(lines)
    assert "Folder 'GroupA/01_GroupA_Public':" in text
    assert "can only read: all_users" in text
    assert "no access: GroupA" in text


def test_rights_summary_rejects_broken_file(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("groupfolders: [unclosed")
    with pytest.raises(ValueError):
        plain.rights_summary(bad, T_EN)


def test_permission_words():
    assert plain.permissions_words("perm=31", T_EN) == "full access"
    assert plain.permissions_words("perm=1", T_EN) == "read only"
    assert plain.permissions_words("user=x, mask=31, perm=0", T_EN) == "user=x, mask=31, no access"
    assert plain.permissions_words("perm=3", T_EN) == "read, edit"


FINDINGS = [
    {"category": "group_folder", "resource": "GroupA", "component": "share", "path": "01_GroupA_Public",
     "group": "all_users", "expected": "perm=1", "actual": "perm=31", "status": "DRIFT", "severity": "violation"},
    {"category": "calendar", "resource": "GroupA", "component": "calendar_share", "path": "",
     "group": "GroupB", "expected": "absent", "actual": "read", "status": "EXCESS", "severity": "warning"},
    {"category": "unverified", "resource": "GroupB", "component": "subfolder_acl", "path": "x", "group": "N/A",
     "expected": "readable", "actual": "HTTP 500", "status": "UNVERIFIED", "severity": "unverified"},
]


def test_finding_text():
    assert plain.finding_text(FINDINGS[0], T_EN) == (
        "Share for 'all_users' differs. Planned: read only. Found: full access.")
    assert plain.finding_text(FINDINGS[2], T_EN) == "Rights on the subfolder could not be read: HTTP 500."


def test_findings_sorted_and_counted():
    assert plain.count(FINDINGS) == (1, 1, 1)
    assert [plain.severity(f) for f in plain.sort_findings(FINDINGS[::-1])] == ["violation", "unverified", "warning"]


def test_findings_html_escapes_and_summarizes():
    findings = FINDINGS + [dict(FINDINGS[1], resource="<script>")]
    page = plain.findings_html(findings, ["rights.yaml"], T_EN)
    assert "<script>" not in page and "&lt;script&gt;" in page
    assert "Found 1 problem(s)" in page
    assert plain.findings_html([], ["rights.yaml"], Translator("de")).count("Alles in Ordnung") == 1


# --- menu flow ------------------------------------------------------------------

def make_menu(tmp_path, answers, check=None, run=None):
    answers = iter(answers)
    output = []
    calls = []

    def fake_run(script, args, values):
        calls.append((script, [str(a) for a in args]))
        return run(script, args, values) if run else 0

    menu = Menu(settings_path=tmp_path / "settings.yaml", input_fn=lambda prompt: next(answers),
                secret_fn=lambda prompt: "app-pw", out=output.append, run=fake_run,
                check=check or (lambda values: [("ok", "conn_login_ok", {"user": "anchor"})]),
                open_url=lambda url: None)
    return menu, output, calls


def test_first_start_saves_settings_and_exits(tmp_path):
    menu, output, calls = make_menu(tmp_path, ["1", "cloud.example.org", "anchor", "", "0"])
    menu.main_loop()
    values, exists = st.load(tmp_path / "settings.yaml", environ={})
    assert exists
    assert values["server_url"] == "https://cloud.example.org"
    assert values["app_password"] == "app-pw"
    assert values["language"] == "en"
    assert calls == []
    assert output[-1] == "Goodbye!"


def saved_menu(tmp_path, answers, **kwargs):
    values = dict(st.defaults({}), server_url="https://cloud.example.org", admin_user="anchor",
                  app_password="pw", language="en", rules_folder=str(tmp_path / "rules"))
    st.save(values, tmp_path / "settings.yaml")
    return make_menu(tmp_path, answers, **kwargs)


def test_create_group_runs_setup_only_after_confirmation(tmp_path, monkeypatch):
    monkeypatch.setattr(connection, "group_exists", lambda values, name: False)
    menu, output, calls = saved_menu(tmp_path, ["1", "ab", "WG_Test", "n", "", "1", "WG_Test", "y", "", "0"])
    menu.main_loop()
    assert calls == [("setup_working_group.py", ["WG_Test"])]
    assert "The name needs at least 3 characters." in "\n".join(output)
    assert any("Done! The working group 'WG_Test' is ready." in line for line in output)


def test_rights_without_files_offers_example(tmp_path):
    menu, output, calls = saved_menu(tmp_path, ["2", "y", "", "0"])
    menu.main_loop()
    assert (tmp_path / "rules" / "example-rights.yaml").exists()
    assert calls == []


def test_apply_rights_runs_script_with_file(tmp_path):
    rules = tmp_path / "rules"
    rules.mkdir()
    (rules / "a.yaml").write_text(plain.example_rights_file().read_text())
    menu, output, calls = saved_menu(tmp_path, ["2", "y", "", "0"])
    menu.main_loop()
    assert calls == [("setup_folder_permissions.py", [str(rules / "a.yaml")])]


def test_check_rights_summarizes_report(tmp_path, monkeypatch):
    rules = tmp_path / "rules"
    rules.mkdir()
    (rules / "a.yaml").write_text("groupfolders: []\n")
    reports = tmp_path / "reports"
    reports.mkdir()
    monkeypatch.setattr(plain, "REPORTS", reports)

    def run(script, args, values):
        (reports / "compliance_check_1.json").write_text(json.dumps(FINDINGS))
        return 1

    menu, output, calls = saved_menu(tmp_path, ["3", "", "0"], run=run)
    menu.main_loop()
    text = "\n".join(output)
    assert calls == [("check_compliance.py", ["--config-dir", str(rules)])]
    assert "Found 1 problem(s) that need attention and 1 note(s)." in text
    assert "[Problem] GroupA/01_GroupA_Public: Share for 'all_users' differs." in text
    assert (reports / "compliance_check_1.html").exists()


def test_actions_blocked_until_settings_complete(tmp_path):
    values = dict(st.defaults({}), language="en")
    st.save(values, tmp_path / "settings.yaml")
    menu, output, calls = make_menu(tmp_path, ["6", "", "0"])
    menu.main_loop()
    assert calls == []
    assert "The tool is not set up yet. Please complete the settings first." in output
