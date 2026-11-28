"""Tests for YAML config loading and merging in check_compliance."""
from conftest import FIXTURES, ROOT

import check_compliance as cc


def _folders(merged, name):
    gf = next(g for g in merged["groupfolders"] if g["name"] == name)
    return {f["path"]: f for f in gf["folders"]}


def test_load_single_file():
    merged = cc.load_config_files([FIXTURES / "config_part1.yaml"])
    assert merged["global_groups"] == ["all_users", "GroupA"]
    assert [g["name"] for g in merged["groupfolders"]] == ["GroupA"]
    assert set(_folders(merged, "GroupA")) == {"01_GroupA_Public", "02_GroupA_Private"}


def test_merge_multiple_files_later_file_wins_per_path():
    merged = cc.load_config_files([FIXTURES / "config_part1.yaml", FIXTURES / "config_part2.yaml"])

    assert merged["global_groups"] == ["all_users", "GroupA", "GroupB"]
    assert [g["name"] for g in merged["groupfolders"]] == ["GroupA", "GroupB"]

    folders = _folders(merged, "GroupA")
    assert set(folders) == {"01_GroupA_Public", "02_GroupA_Private", "02_GroupA_Archive"}
    # second file replaced the whole folder entry
    assert folders["02_GroupA_Private"] == {
        "path": "02_GroupA_Private", "block": ["all_users"], "write": ["GroupA"]
    }


def test_empty_file_is_ignored():
    merged = cc.load_config_files([FIXTURES / "empty.yaml", FIXTURES / "config_part1.yaml"])
    assert [g["name"] for g in merged["groupfolders"]] == ["GroupA"]


def test_no_files_gives_empty_config():
    assert cc.load_config_files([]) == {"global_groups": [], "groupfolders": []}


def test_glob_configs_finds_yaml_and_yml_sorted(tmp_path):
    for name in ["b.yml", "a.yaml", "c.txt"]:
        (tmp_path / name).write_text("global_groups: []\n")
    found = cc.glob_configs(str(tmp_path))
    assert [p.rsplit("/", 1)[-1] for p in found] == ["a.yaml", "b.yml"]


def test_sample_permissions_yaml_from_test_setup_loads():
    merged = cc.load_config_files([ROOT / "test-setup" / "sample-permissions.yaml"])
    assert {g["name"] for g in merged["groupfolders"]} == {"GroupA", "GroupB"}
    assert len(_folders(merged, "GroupA")) == 7
