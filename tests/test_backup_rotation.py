"""Tests for the collectives backup rotation (no server needed)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
for _key, _value in {
    "NC_URL": "http://nextcloud.invalid",
    "NC_ANCHOR_USER": "anchor_user",
    "NC_ANCHOR_APP_PW": "not-a-real-password",
    "NC_COLLECTIVES_FOLDER": "Collectives",
    "NC_COLLECTIVES_BACKUP_FOLDER": "Backup/Collectives",
}.items():
    os.environ.setdefault(_key, _value)

import collectives_backup as cb  # noqa: E402

BASE = "/remote.php/dav/files/anchor_user/Backup/Collectives/"


def href(ts):
    return f"{BASE}collectives_backup_{ts}.zip"


def test_oldest_by_name_timestamp_are_deleted():
    hrefs = [
        BASE,
        href("2026-01-02_00-00-00"),
        href("2025-12-31_23-00-00"),
        href("2026-03-01_10-00-00"),
        href("2025-02-15_08-30-00"),
    ]
    assert cb.select_backups_to_delete(hrefs, 2) == [
        href("2025-02-15_08-30-00"),
        href("2025-12-31_23-00-00"),
    ]


def test_month_order_not_alphabetical():
    # lastmodified strings like "Mon, 01 Dec ..." vs "Tue, 02 Jan ..." sort
    # wrongly as text; the name timestamp must sort chronologically.
    hrefs = [href("2026-12-01_00-00-00"), href("2027-01-02_00-00-00")]
    assert cb.select_backups_to_delete(hrefs, 1) == [href("2026-12-01_00-00-00")]


def test_nothing_deleted_within_limit():
    hrefs = [href("2026-01-01_00-00-00"), href("2026-01-02_00-00-00")]
    assert cb.select_backups_to_delete(hrefs, 2) == []


def test_other_files_are_ignored():
    hrefs = [
        f"{BASE}notes.zip",
        f"{BASE}collectives_backup_manual.zip",
        href("2026-01-01_00-00-00"),
    ]
    assert cb.select_backups_to_delete(hrefs, 0) == [href("2026-01-01_00-00-00")]


class _Resp:
    def __init__(self, status_code, text="", content=b""):
        self.status_code = status_code
        self.text = text
        self.content = content


def test_failed_download_raises(monkeypatch, tmp_path):
    listing = (
        '<d:multistatus xmlns:d="DAV:">'
        '<d:response><d:href>/remote.php/dav/files/anchor_user/Collectives/</d:href></d:response>'
        '<d:response><d:href>/remote.php/dav/files/anchor_user/Collectives/page.md</d:href></d:response>'
        '</d:multistatus>'
    )
    monkeypatch.setattr(cb.requests, "request", lambda *a, **k: _Resp(207, listing))
    monkeypatch.setattr(cb.requests, "get", lambda *a, **k: _Resp(500))
    url = f"{cb.NEXTCLOUD_URL}/remote.php/dav/files/anchor_user/Collectives/"
    try:
        cb.download_recursive(url, str(tmp_path / "out"))
    except cb.BackupError:
        pass
    else:
        raise AssertionError("expected BackupError")


def test_failed_listing_raises(monkeypatch, tmp_path):
    monkeypatch.setattr(cb.requests, "request", lambda *a, **k: _Resp(404))
    url = f"{cb.NEXTCLOUD_URL}/remote.php/dav/files/anchor_user/Collectives/"
    try:
        cb.download_recursive(url, str(tmp_path / "out"))
    except cb.BackupError:
        pass
    else:
        raise AssertionError("expected BackupError")
