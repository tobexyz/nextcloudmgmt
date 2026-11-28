"""Offline tests for generate_group_report.py (no server needed)."""
import generate_group_report as gr

DAY = 86400
NOW = 1_800_000_000


def _folder(**kw):
    base = {"mount_point": "GroupA", "groups": {"GroupA": 31, "Anchor_Group": 31}, "quota": 10 * 1024**3, "size": 1024**3}
    base.update(kw)
    return base


def _member(uid, days_ago):
    return {"id": uid, "enabled": True, "last_login": 0 if days_ago is None else (NOW - days_ago * DAY) * 1000}


def test_active_group():
    row = gr.build_group_row(_folder(), [_member("u1", 1), _member("u2", 200)], NOW - 5 * DAY, NOW - 10 * DAY, NOW, 90)
    assert row["members"] == 2 and row["members_active"] == 1
    assert row["quota_percent"] == 10.0
    assert row["last_activity"] == NOW - 5 * DAY
    assert not row["inactive"]
    assert "inactive_member_ids" not in row  # no user IDs unless asked


def test_inactive_group_reasons():
    row = gr.build_group_row(_folder(quota=-3), [_member("u1", None)], None, NOW - 100 * DAY, NOW, 90,
                             list_inactive_members=True)
    assert row["inactive"]
    assert len(row["inactive_reasons"]) == 2
    assert row["quota_bytes"] is None and row["members_never_logged_in"] == 1
    assert row["inactive_member_ids"] == ["u1"]


def test_wg_group_guess_for_renamed_folder():
    assert gr.wg_group_for_folder(_folder(mount_point="FolderA", groups={"GroupA": 31, "Anchor_Group": 31})) == "GroupA"


def test_snapshot_has_no_user_ids_and_history():
    row = gr.build_group_row(_folder(), [_member("u1", 1)], None, NOW, NOW, 90, list_inactive_members=True)
    snap = gr.snapshot_from_rows([row], NOW)
    assert "u1" not in str(snap)
    labels, series = gr.storage_history([snap, gr.snapshot_from_rows([dict(row, size_bytes=2 * 1024**3)], NOW + DAY)])
    assert len(labels) == 2 and series["GroupA"] == [1.0, 2.0]


def test_html_renders():
    row = gr.build_group_row(_folder(), [], None, None, NOW, 90)
    out = gr.generate_html([row], ["a", "b"], {"GroupA": [1, 2]}, 90, "now")
    assert "GroupA" in out and "inactive" in out and "chart.js" in out
