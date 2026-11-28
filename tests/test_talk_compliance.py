"""Offline tests for the Talk checks in check_compliance.py (no server needed)."""
import check_compliance as cc


def _room(**kw):
    base = {"token": "t1", "name": "GroupA", "type": 2, "listable": 1, "has_password": False,
            "last_activity": 0, "groups": [{"group": "GroupA", "participant_type": 3}], "duplicates": 0}
    base.update(kw)
    return base


def _expected():
    return {"GroupA": cc.expected_talk_room("GroupA", "GroupA")}


def test_compliant_room_has_no_findings():
    assert cc.diff_talk_rooms(_expected(), {"GroupA": _room()}) == []


def test_talk_unavailable_is_skipped():
    assert cc.diff_talk_rooms(_expected(), None) == []


def test_missing_room():
    f = cc.diff_talk_rooms(_expected(), {})
    assert [(x["status"], x["severity"]) for x in f] == [("MISSING", "warning")]


def test_public_room_without_password_is_violation():
    f = cc.diff_talk_rooms(_expected(), {"GroupA": _room(type=3)})
    assert f[0]["severity"] == "violation" and f[0]["group"] == "type"


def test_public_room_with_password_is_warning():
    f = cc.diff_talk_rooms(_expected(), {"GroupA": _room(type=3, has_password=True)})
    assert f[0]["severity"] == "warning"


def test_listable_for_guests_is_violation_and_closed_is_warning():
    wider = cc.diff_talk_rooms(_expected(), {"GroupA": _room(listable=2)})
    narrower = cc.diff_talk_rooms(_expected(), {"GroupA": _room(listable=0)})
    assert wider[0]["severity"] == "violation"
    assert narrower[0]["severity"] == "warning"


def test_group_participants_missing_and_excess():
    f = cc.diff_talk_rooms(_expected(), {"GroupA": _room(groups=[{"group": "GroupB", "participant_type": 3}])})
    assert {(x["group"], x["status"]) for x in f} == {("GroupA", "MISSING"), ("GroupB", "EXCESS")}


def test_group_override_is_kept_when_loading_config(tmp_path):
    cfg = tmp_path / "c.yaml"
    cfg.write_text("groupfolders:\n  - name: FolderA\n    group: GroupA\n    folders: []\n")
    expected = cc.build_expected_state(cc.load_config_files([str(cfg)]))
    assert expected["talk_rooms"]["FolderA"] == cc.expected_talk_room("FolderA", "GroupA")
    assert expected["collectives"]["FolderA"]["members"][0]["group"] == "GroupA"


def test_report_has_talk_section():
    f = cc.diff_talk_rooms(_expected(), {})
    assert "### Talk Room: GroupA" in cc.generate_report(f, ["c.yaml"])
