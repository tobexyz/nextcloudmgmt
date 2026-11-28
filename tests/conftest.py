"""Shared pytest setup.

The scripts live in the repository root and read their configuration from
environment variables at import time, so we put the root on sys.path and set
neutral test values before any test module imports them. No real server is
contacted by the unit tests.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"

sys.path.insert(0, str(ROOT))

_TEST_ENV = {
    "NC_URL": "http://nextcloud.invalid",
    "NC_ANCHOR_USER": "anchor_user",
    "NC_ANCHOR_APP_PW": "not-a-real-password",
    "NC_ALL_MEMBERS_GROUP": "all_users",
    "NC_ADMIN_GROUP": "admin",
    "NC_ANCHOR_GROUP": "Anchor_Group",
    "NC_PUB_FOLDER_PREFIX": "01",
    "NC_PRIV_FOLDER_PREFIX": "02",
}
for key, value in _TEST_ENV.items():
    os.environ[key] = value
