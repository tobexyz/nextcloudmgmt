"""Tests for serverinfo parsing and report generation (no server needed)."""
import copy
import json

import pytest
from conftest import FIXTURES

import generate_usage_report as gur


@pytest.fixture
def sample():
    return json.loads((FIXTURES / "serverinfo_sample.json").read_text())


def test_parse_stats(sample):
    assert gur.parse_stats(sample) == {
        "active_24h": 7,
        "num_users": 12,
        "num_files": 3456,
        "freespace_gb": 50.0,
        "db_size_gb": 0.25,
    }


def test_parse_stats_accepts_numeric_strings(sample):
    sample["ocs"]["data"]["nextcloud"]["storage"]["num_users"] = "12"
    assert gur.parse_stats(sample)["num_users"] == 12


@pytest.mark.parametrize("mutate,exc", [
    (lambda d: d["ocs"]["data"].pop("activeUsers"), KeyError),
    (lambda d: d["ocs"].update(data=None), TypeError),
    (lambda d: d["ocs"]["data"]["server"]["database"].update(size="n/a"), ValueError),
])
def test_parse_stats_rejects_incomplete_payload(sample, mutate, exc):
    broken = copy.deepcopy(sample)
    mutate(broken)
    with pytest.raises(exc):
        gur.parse_stats(broken)


@pytest.mark.parametrize("name,expected", [
    ("/remote.php/dav/files/u/Stats/stats_raw_2026-05-30_06-00-00.json", "2026-05-30 06:00"),
    ("stats_raw_2026-12-01_23-59-10.json", "2026-12-01 23:59"),
    ("something_else.json", "something_else.json"),
])
def test_parse_timestamp(name, expected):
    assert gur.parse_timestamp(name) == expected


def test_generate_html_embeds_data():
    html = gur.generate_html(["2026-01-01 06:00"], [3], [10], [100], [1.5], [0.1])
    assert html.startswith("<!DOCTYPE html>")
    assert 'const labels = ["2026-01-01 06:00"];' in html
    assert "Data points: 1" in html
