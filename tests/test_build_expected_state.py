"""Tests for build_expected_state: the implicit working-group rules."""
import pytest

import check_compliance as cc

ANCHOR = cc.NC_ANCHOR_GROUP
ALL = cc.NC_ALL_MEMBERS_GROUP
ADMIN = cc.NC_ADMIN_GROUP


def _config(folders, name="GroupA", **extra):
    return {"global_groups": [], "groupfolders": [{"name": name, "folders": folders, **extra}]}


def _acl(sub):
    return {a["group"]: (a["mask"], a["permissions"]) for a in sub["acl"]}


def test_empty_config():
    assert cc.build_expected_state({}) == {"group_folders": {}, "calendars": {}, "collectives": {}}


def test_group_folder_defaults():
    gf = cc.build_expected_state(_config([]))["group_folders"]["GroupA"]
    assert gf["wg_group"] == "GroupA"
    assert gf["membership"] == {"GroupA": 31, ANCHOR: 31}
    assert gf["membership_absent"] == [ADMIN]
    assert gf["root_acl"] == [{"group": "GroupA", "mask": 30, "permissions": 0}]
    assert gf["subfolders"] == {}


def test_calendar_and_collective_defaults():
    state = cc.build_expected_state(_config([]))
    assert state["calendars"]["GroupA"]["shares"] == [
        {"group": "GroupA", "writable": True},
        {"group": ALL, "writable": False},
    ]
    assert state["collectives"]["GroupA"]["members"] == [
        {"group": "GroupA", "level": 4},
        {"group": ALL, "level": 1},
    ]


def test_subfolder_implicit_acl_only():
    state = cc.build_expected_state(_config([{"path": "02_GroupA_Internal"}]))
    sub = state["group_folders"]["GroupA"]["subfolders"]["02_GroupA_Internal"]
    assert _acl(sub) == {"GroupA": (30, 31), ANCHOR: (31, 31)}
    assert sub["shares"] == []


def test_subfolder_yaml_rules_block_read_write():
    folder = {
        "path": "02_GroupA_Private/Sub",
        "block": ["GroupA"],
        "read": ["Readers"],
        "write": ["Writers"],
    }
    sub = cc.build_expected_state(_config([folder]))["group_folders"]["GroupA"]["subfolders"][folder["path"]]
    assert _acl(sub) == {
        "GroupA": (31, 0),     # block overrides implicit WG write
        "Readers": (31, 1),
        "Writers": (31, 31),
        ANCHOR: (31, 31),
    }


def test_write_wins_over_read_and_block_for_same_group():
    folder = {"path": "02_X", "block": ["G"], "read": ["G"], "write": ["G"]}
    sub = cc.build_expected_state(_config([folder]))["group_folders"]["GroupA"]["subfolders"]["02_X"]
    assert _acl(sub)["G"] == (31, 31)


def test_anchor_group_always_full_access_even_if_blocked():
    folder = {"path": "02_X", "block": [ANCHOR]}
    sub = cc.build_expected_state(_config([folder]))["group_folders"]["GroupA"]["subfolders"]["02_X"]
    assert _acl(sub)[ANCHOR] == (31, 31)


def test_public_folder_gets_shares_private_does_not():
    state = cc.build_expected_state(_config([{"path": "01_GroupA_Public"}, {"path": "02_GroupA_Private"}]))
    subs = state["group_folders"]["GroupA"]["subfolders"]
    assert subs["01_GroupA_Public"]["shares"] == [
        {"share_with": ALL, "share_type": 1, "permissions": 17},
        {"share_with": "GroupA", "share_type": 1, "permissions": 31},
    ]
    assert subs["02_GroupA_Private"]["shares"] == []


def test_group_override_used_for_membership_acl_and_calendar():
    state = cc.build_expected_state(_config([{"path": "01_Folder_Public"}], name="Folder", group="RealGroup"))
    gf = state["group_folders"]["Folder"]
    assert gf["wg_group"] == "RealGroup"
    assert gf["membership"] == {"RealGroup": 31, ANCHOR: 31}
    assert gf["root_acl"][0]["group"] == "RealGroup"
    assert "RealGroup" in _acl(gf["subfolders"]["01_Folder_Public"])
    assert state["calendars"]["Folder"]["shares"][0]["group"] == "RealGroup"


@pytest.mark.xfail(strict=True, reason=(
    "build_expected_state sets the collective members twice; the second block uses "
    "the folder name instead of the 'group' override. Remove this marker once fixed."
))
def test_group_override_used_for_collective():
    state = cc.build_expected_state(_config([], name="Folder", group="RealGroup"))
    assert state["collectives"]["Folder"]["members"][0]["group"] == "RealGroup"
