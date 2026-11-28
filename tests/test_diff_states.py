"""Tests for diff_states: comparing expected vs. actual server state."""
import copy

import pytest

import check_compliance as cc

ANCHOR = cc.NC_ANCHOR_GROUP
ALL = cc.NC_ALL_MEMBERS_GROUP
ADMIN = cc.NC_ADMIN_GROUP


@pytest.fixture
def expected():
    config = {"groupfolders": [{
        "name": "GroupA",
        "folders": [
            {"path": "01_GroupA_Public", "read": [ALL]},
            {"path": "02_GroupA_Private"},
        ],
    }]}
    return cc.build_expected_state(config)


def compliant_actual(expected):
    """Build an actual state that matches `expected` exactly."""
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
    actual["calendars"] = copy.deepcopy(expected["calendars"])
    actual["collectives"] = copy.deepcopy(expected["collectives"])
    return actual


def only(findings, **match):
    return [f for f in findings if all(f.get(k) == v for k, v in match.items())]


def test_compliant_state_has_no_findings(expected):
    assert cc.diff_states(expected, compliant_actual(expected)) == []


@pytest.mark.parametrize("actual", [None, {}, {"group_folders": {}, "calendars": {}, "collectives": {}}])
def test_unreachable_server_is_a_violation(expected, actual):
    findings = cc.diff_states(expected, actual)
    assert len(findings) == 1
    assert findings[0]["status"] == "ERROR"
    assert findings[0]["severity"] == "violation"


def test_missing_membership_is_warning(expected):
    actual = compliant_actual(expected)
    del actual["group_folders"]["GroupA"]["membership"][ANCHOR]
    [f] = cc.diff_states(expected, actual)
    assert (f["component"], f["group"], f["status"], f["severity"]) == ("membership", ANCHOR, "MISSING", "warning")


def test_lower_membership_is_warning_higher_is_violation():
    exp = {"group_folders": {"G": {"membership": {"G": 15}}}}
    low = cc.diff_states(exp, {"group_folders": {"G": {"membership": {"G": 1}}}})
    high = cc.diff_states(exp, {"group_folders": {"G": {"membership": {"G": 31}}}})
    assert [(f["status"], f["severity"]) for f in low] == [("DRIFT", "warning")]
    assert [(f["status"], f["severity"]) for f in high] == [("DRIFT", "violation")]


def test_admin_group_still_member_is_violation(expected):
    actual = compliant_actual(expected)
    actual["group_folders"]["GroupA"]["membership"][ADMIN] = 31
    [f] = cc.diff_states(expected, actual)
    assert (f["group"], f["status"], f["severity"]) == (ADMIN, "EXCESS", "violation")


@pytest.mark.parametrize("perm,severity", [(31, "violation"), (1, "warning")])
def test_unexpected_member_group(expected, perm, severity):
    actual = compliant_actual(expected)
    actual["group_folders"]["GroupA"]["membership"]["Stranger"] = perm
    [f] = cc.diff_states(expected, actual)
    assert (f["group"], f["status"], f["severity"]) == ("Stranger", "EXCESS", severity)


def test_root_acl_drift_to_more_rights_is_violation(expected):
    actual = compliant_actual(expected)
    actual["group_folders"]["GroupA"]["root_acl"][0]["permissions"] = 31
    [f] = cc.diff_states(expected, actual)
    assert (f["component"], f["status"], f["severity"]) == ("root_acl", "DRIFT", "violation")


def test_missing_subfolder_acl_is_warning(expected):
    actual = compliant_actual(expected)
    sub = actual["group_folders"]["GroupA"]["subfolders"]["02_GroupA_Private"]
    sub["acl"] = [a for a in sub["acl"] if a["group"] != ANCHOR]
    [f] = cc.diff_states(expected, actual)
    assert (f["component"], f["path"], f["status"]) == ("subfolder_acl", "02_GroupA_Private", "MISSING")


@pytest.mark.parametrize("perm,severity", [(31, "violation"), (1, "warning")])
def test_excess_subfolder_group_acl(expected, perm, severity):
    actual = compliant_actual(expected)
    actual["group_folders"]["GroupA"]["subfolders"]["02_GroupA_Private"]["acl"].append(
        {"type": "group", "group": "Stranger", "mask": 31, "permissions": perm})
    [f] = cc.diff_states(expected, actual)
    assert (f["group"], f["status"], f["severity"]) == ("Stranger", "EXCESS", severity)


def test_user_acl_is_flagged(expected):
    actual = compliant_actual(expected)
    actual["group_folders"]["GroupA"]["subfolders"]["02_GroupA_Private"]["acl"].append(
        {"type": "user", "group": "test1", "mask": 31, "permissions": 31})
    [f] = cc.diff_states(expected, actual)
    assert (f["component"], f["group"], f["severity"]) == ("user_acl", "test1", "warning")


def test_missing_public_share_and_share_drift(expected):
    actual = compliant_actual(expected)
    shares = actual["group_folders"]["GroupA"]["subfolders"]["01_GroupA_Public"]["shares"]
    shares[0]["permissions"] = 31        # all_users can now write
    del shares[1]                        # WG share gone
    findings = cc.diff_states(expected, actual)
    assert {(f["group"], f["status"], f["severity"]) for f in findings} == {
        (ALL, "DRIFT", "violation"),
        ("GroupA", "MISSING", "warning"),
    }


def test_user_share_needs_review(expected):
    actual = compliant_actual(expected)
    actual["group_folders"]["GroupA"]["subfolders"]["02_GroupA_Private"]["shares"].append(
        {"share_with": "test1", "share_type": 0, "permissions": 1})
    findings = cc.diff_states(expected, actual)
    assert only(findings, component="user_share", group="test1", severity="warning")


@pytest.mark.parametrize("link,severity,expected_text", [
    ({}, "violation", "password required"),
    ({"has_password": True}, "warning", "expiration date set"),
])
def test_public_link_rules(expected, link, severity, expected_text):
    actual = compliant_actual(expected)
    actual["group_folders"]["GroupA"]["subfolders"]["02_GroupA_Private"]["shares"].append(
        {"share_with": None, "share_type": 3, "permissions": 1, "label": "link", **link})
    [f] = only(cc.diff_states(expected, actual), component="public_link")
    assert (f["severity"], f["expected"]) == (severity, expected_text)


def test_public_link_with_password_and_expiration_is_ok(expected):
    actual = compliant_actual(expected)
    actual["group_folders"]["GroupA"]["subfolders"]["02_GroupA_Private"]["shares"].append(
        {"share_with": None, "share_type": 3, "permissions": 1, "has_password": True,
         "expiration": "2030-01-01 00:00:00"})
    assert only(cc.diff_states(expected, actual), component="public_link") == []


def test_discovered_subfolder_not_in_yaml_is_checked_for_links(expected):
    actual = compliant_actual(expected)
    actual["group_folders"]["GroupA"]["subfolders"]["02_GroupA_Private/Extra"] = {
        "acl": [{"type": "user", "group": "test2", "mask": 31, "permissions": 31}],
        "shares": [{"share_with": None, "share_type": 3, "permissions": 1}],
    }
    findings = only(cc.diff_states(expected, actual), path="02_GroupA_Private/Extra")
    assert {(f["component"], f["severity"]) for f in findings} == {
        ("user_acl", "warning"), ("public_link", "violation")}


def test_calendar_writable_for_all_users_is_violation(expected):
    actual = compliant_actual(expected)
    actual["calendars"]["GroupA"]["shares"][1]["writable"] = True
    [f] = cc.diff_states(expected, actual)
    assert (f["category"], f["group"], f["severity"]) == ("calendar", ALL, "violation")


def test_calendar_extra_share_is_warning(expected):
    actual = compliant_actual(expected)
    actual["calendars"]["GroupA"]["shares"].append({"group": "Stranger", "writable": False})
    [f] = cc.diff_states(expected, actual)
    assert (f["category"], f["status"], f["severity"]) == ("calendar", "EXCESS", "warning")


def test_collective_level_too_high_is_violation(expected):
    actual = compliant_actual(expected)
    actual["collectives"]["GroupA"]["members"][1]["level"] = 4
    [f] = cc.diff_states(expected, actual)
    assert (f["category"], f["status"], f["severity"]) == ("collective", "DRIFT", "violation")


def test_collectives_skipped_when_app_unavailable(expected):
    actual = compliant_actual(expected)
    actual["collectives"] = {}
    assert only(cc.diff_states(expected, actual), category="collective") == []
