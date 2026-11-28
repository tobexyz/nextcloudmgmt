"""Failed API calls must be reported as "could not verify", never as compliant."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
for _key, _value in {
    "NC_URL": "http://nextcloud.invalid",
    "NC_ANCHOR_USER": "anchor_user",
    "NC_ANCHOR_APP_PW": "not-a-real-password",
}.items():
    os.environ.setdefault(_key, _value)

import check_compliance as cc  # noqa: E402

ALL = cc.NC_ALL_MEMBERS_GROUP


def expected_state():
    config = {"groupfolders": [{
        "name": "GroupA",
        "folders": [
            {"path": "01_GroupA_Public", "read": [ALL]},
            {"path": "02_GroupA_Private"},
        ],
    }]}
    return cc.build_expected_state(config)


def compliant_actual(expected):
    actual = {"group_folders": {}, "calendars": {}, "collectives": {}}
    for name, gf in expected["group_folders"].items():
        actual["group_folders"][name] = {
            "membership": dict(gf["membership"]),
            "root_acl": [dict(a, type="group") for a in gf["root_acl"]],
            "subfolders": {
                path: {
                    "acl": [dict(a, type="group") for a in sub["acl"]],
                    "shares": [dict(s) for s in sub["shares"]],
                }
                for path, sub in gf["subfolders"].items()
            },
        }
    actual["calendars"] = {k: {"shares": [dict(s) for s in v["shares"]]} for k, v in expected["calendars"].items()}
    actual["collectives"] = {k: {"members": [dict(m) for m in v["members"]]} for k, v in expected["collectives"].items()}
    return actual


def test_unreadable_shares_are_unverified_not_compliant():
    expected = expected_state()
    actual = compliant_actual(expected)
    actual["group_folders"]["GroupA"]["subfolders"]["01_GroupA_Public"]["shares"] = None
    cc.add_unverified(actual, "group_folder", "GroupA", "share", "01_GroupA_Public", "reading shares failed")

    findings = cc.diff_states(expected, actual)

    assert [(f["status"], f["severity"], f["path"]) for f in findings] == [
        ("UNVERIFIED", "unverified", "01_GroupA_Public")
    ]
    assert cc.exit_code(findings) == 2


def test_unreadable_acl_does_not_produce_missing_findings():
    expected = expected_state()
    actual = compliant_actual(expected)
    actual["group_folders"]["GroupA"]["root_acl"] = None
    actual["group_folders"]["GroupA"]["subfolders"]["02_GroupA_Private"]["acl"] = None
    cc.add_unverified(actual, "group_folder", "GroupA", "root_acl", "", "reading ACLs failed")
    cc.add_unverified(actual, "group_folder", "GroupA", "subfolder_acl", "02_GroupA_Private", "reading ACLs failed")

    findings = cc.diff_states(expected, actual)

    assert {f["status"] for f in findings} == {"UNVERIFIED"}
    assert len(findings) == 2


def test_unreadable_calendars_and_members_are_unverified():
    expected = expected_state()
    actual = compliant_actual(expected)
    actual["calendars"] = None
    actual["collectives"]["GroupA"]["members"] = None
    cc.add_unverified(actual, "calendar", "*", "calendars", "", "listing calendars failed")
    cc.add_unverified(actual, "collective", "GroupA", "collective_member", "", "reading members failed")

    findings = cc.diff_states(expected, actual)

    assert [f["component"] for f in findings] == ["calendars", "collective_member"]
    assert {f["status"] for f in findings} == {"UNVERIFIED"}


def test_violation_wins_over_unverified_in_exit_code():
    expected = expected_state()
    actual = compliant_actual(expected)
    actual["group_folders"]["GroupA"]["membership"][cc.NC_ADMIN_GROUP] = 31
    actual["calendars"] = None
    cc.add_unverified(actual, "calendar", "*", "calendars", "", "listing calendars failed")

    findings = cc.diff_states(expected, actual)

    assert cc.exit_code(findings) == 1


def test_compliant_state_exits_zero():
    expected = expected_state()
    assert cc.exit_code(cc.diff_states(expected, compliant_actual(expected))) == 0


def test_report_lists_unverified_parts():
    expected = expected_state()
    actual = compliant_actual(expected)
    actual["calendars"] = None
    cc.add_unverified(actual, "calendar", "*", "calendars", "", "listing calendars failed")

    report = cc.generate_report(cc.diff_states(expected, actual), ["test.yaml"])

    assert "**Status:** INCOMPLETE" in report
    assert "### Could not verify" in report
    assert "listing calendars failed" in report


class _Resp:
    def __init__(self, status_code, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def test_fetch_records_failed_share_request(monkeypatch):
    expected = {"group_folders": {"GroupA": {"subfolders": {"02_GroupA_Private": {}}}},
                "calendars": {}, "collectives": {}}
    folders = {"ocs": {"data": {"1": {"id": 1, "mount_point": "GroupA", "groups": {"GroupA": 31}}}}}

    def fake_get(url, **kwargs):
        if url.endswith("/apps/groupfolders/folders"):
            return _Resp(200, folders)
        if "files_sharing" in url:
            return _Resp(500)
        return _Resp(404)

    monkeypatch.setattr(cc.requests, "get", fake_get)
    monkeypatch.setattr(cc, "propfind_acl", lambda path: [])
    monkeypatch.setattr(cc, "discover_subfolders", lambda name: set())
    monkeypatch.setattr(cc.time, "sleep", lambda s: None)

    class _NoCalendars:
        def __init__(self, *a, **k):
            raise RuntimeError("no caldav in tests")

    monkeypatch.setattr(cc.caldav, "DAVClient", _NoCalendars)

    actual = cc.fetch_actual_state(expected)

    assert actual["group_folders"]["GroupA"]["subfolders"]["02_GroupA_Private"]["shares"] is None
    components = {(u["component"], u["path"]) for u in actual["unverified"]}
    assert ("share", "02_GroupA_Private") in components
    assert ("calendars", "") in components
    # Collectives app answered 404: treated as not installed, not as unverified
    assert actual["collectives"] == {}


def test_groupfolders_ocs_error_with_http_200_is_unverified(monkeypatch):
    error = {"ocs": {"meta": {"status": "failure", "statuscode": 997, "message": "Unauthorised"}, "data": []}}
    monkeypatch.setattr(cc.requests, "get", lambda url, **k: _Resp(200, error))

    class _NoCalendars:
        def __init__(self, *a, **k):
            raise RuntimeError("no caldav in tests")

    monkeypatch.setattr(cc.caldav, "DAVClient", _NoCalendars)
    expected = {"group_folders": {"GroupA": {}}, "calendars": {}, "collectives": {}}

    actual = cc.fetch_actual_state(expected)

    assert actual["group_folders"] is None
    assert ("group_folders", "") in {(u["component"], u["path"]) for u in actual["unverified"]}
