"""Read and write rights files (setup_folder_permissions.py format) as a simple grid.

Each cell says what one group may do in one folder:
  "edit"  -> listed under write
  "read"  -> listed under read
  "block" -> listed under block
  ""      -> not listed, the folder keeps what it inherits from its parent
If a file lists a group more than once for a folder, the scripts let write win
over read over block; the grid shows that effective level.
"""
import re
from pathlib import Path

import yaml

LEVELS = ("", "read", "edit", "block")
SAFE_FILE = re.compile(r"^[\w.\- ]+\.ya?ml$")


def load(path):
    try:
        config = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as e:
        raise ValueError(str(e)) from e
    if not isinstance(config, dict) or not isinstance(config.get("groupfolders") or [], list):
        raise ValueError("'groupfolders' list expected")
    config.setdefault("global_groups", [])
    config["groupfolders"] = config.get("groupfolders") or []
    return config


def level(folder, group):
    if group in (folder.get("write") or []):
        return "edit"
    if group in (folder.get("read") or []):
        return "read"
    if group in (folder.get("block") or []):
        return "block"
    return ""


def groups(config):
    """All groups: global_groups first, then any other group used in the file."""
    result = list(config.get("global_groups") or [])
    for gf in config["groupfolders"]:
        for folder in gf.get("folders") or []:
            for key in ("write", "read", "block"):
                for g in folder.get(key) or []:
                    if g not in result:
                        result.append(g)
    return result


def grid(config):
    """(groups, rows) with rows = [{gi, fi, name, path, cells: {group: level}}]."""
    all_groups = groups(config)
    rows = []
    for gi, gf in enumerate(config["groupfolders"]):
        for fi, folder in enumerate(gf.get("folders") or []):
            rows.append({"gi": gi, "fi": fi, "name": gf.get("name", ""), "path": folder.get("path", ""),
                         "cells": {g: level(folder, g) for g in all_groups}})
    return all_groups, rows


def update(config, all_groups, cells, delete=(), new_folders=(), new_group=""):
    """Return a new config.

    cells: {(gi, fi, group): level}; delete: [(gi, fi)]; new_folders: [(gi, path)];
    new_group: name of a group to add as a column (no rights yet).
    """
    all_groups = list(all_groups)
    new_group = (new_group or "").strip()
    if new_group and new_group not in all_groups:
        all_groups.append(new_group)
    result = {k: v for k, v in config.items() if k not in ("global_groups", "groupfolders")}
    result["global_groups"] = all_groups
    result["groupfolders"] = []
    deleted = set(delete)
    for gi, gf in enumerate(config["groupfolders"]):
        new_gf = {k: v for k, v in gf.items() if k != "folders"}
        new_gf["folders"] = []
        for fi, folder in enumerate(gf.get("folders") or []):
            if (gi, fi) in deleted:
                continue
            new_folder = {k: v for k, v in folder.items() if k not in ("block", "read", "write")}
            new_folder.update(block=[], read=[], write=[])
            for g in all_groups:
                value = cells.get((gi, fi, g), level(folder, g))
                key = {"edit": "write", "read": "read", "block": "block"}.get(value)
                if key:
                    new_folder[key].append(g)
            new_gf["folders"].append(new_folder)
        for target, path in new_folders:
            path = path.strip().strip("/")
            if target == gi and path and path not in [f["path"] for f in new_gf["folders"]]:
                new_gf["folders"].append({"path": path, "block": [], "read": [], "write": []})
        result["groupfolders"].append(new_gf)
    return result


def dump(config):
    return yaml.safe_dump(config, allow_unicode=True, sort_keys=False, default_flow_style=None, width=120)


def save(path, config):
    Path(path).write_text(dump(config), encoding="utf-8")


def valid_file_name(name):
    return bool(SAFE_FILE.match(name or "")) and not name.startswith(".")
