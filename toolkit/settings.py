"""Settings file (local/settings.yaml) that replaces the shell environment variables.

The file lives in the git-ignored ``local/`` folder, so real server names and
passwords never end up in the public repository. The existing scripts still
read ``NC_*`` environment variables; ``script_env()`` builds them from the
settings, so the scripts themselves do not need to know about the file.
"""
import os
import stat
from dataclasses import dataclass
from typing import Optional
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PATH = ROOT / "local" / "settings.yaml"


@dataclass(frozen=True)
class Field:
    key: str          # name in the settings file
    env: Optional[str]  # NC_* variable the scripts read (None = only used by the tool)
    default: str
    basic: bool = False   # asked on first start; the others are "advanced"
    secret: bool = False


FIELDS = [
    Field("language", None, "", basic=True),
    Field("server_url", "NC_URL", "", basic=True),
    Field("admin_user", "NC_ANCHOR_USER", "", basic=True),
    Field("app_password", "NC_ANCHOR_APP_PW", "", basic=True, secret=True),
    Field("everyone_group", "NC_ALL_MEMBERS_GROUP", "all_users"),
    Field("admin_group", "NC_ADMIN_GROUP", "admin"),
    Field("anchor_group", "NC_ANCHOR_GROUP", "Anchor_Group"),
    Field("quota_gb", "NC_QUOTA_GB", "10"),
    Field("subfolders", "NC_SUBFOLDERS", "Public,Internal,Archive"),
    Field("public_subfolder", "NC_PUBLIC_SUBFOLDER", "Public"),
    Field("public_prefix", "NC_PUB_FOLDER_PREFIX", "01"),
    Field("private_prefix", "NC_PRIV_FOLDER_PREFIX", "02"),
    Field("rules_folder", None, "local/configs"),
    Field("stats_folder", "NC_STATS_DIR", "Reports/stats"),
    Field("inactive_days", "NC_INACTIVE_DAYS", "90"),
    Field("collectives_folder", "NC_COLLECTIVES_FOLDER", "Collectives"),
    Field("backup_folder", "NC_COLLECTIVES_BACKUP_FOLDER", "Backup/Collectives"),
    Field("backup_count", "NC_COLLECTIVES_BACKUP_COUNT", "10"),
]
FIELDS_BY_KEY = {f.key: f for f in FIELDS}
REQUIRED = ("server_url", "admin_user", "app_password")


def default_language():
    lang = (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "")
    return "de" if lang.lower().startswith("de") else "en"


def defaults(environ=None):
    """Defaults for a new settings file: existing NC_* variables win over built-in defaults,
    so people who used .envrc before do not have to type everything again."""
    environ = os.environ if environ is None else environ
    values = {}
    for f in FIELDS:
        values[f.key] = environ.get(f.env, f.default) if f.env else f.default
    values["language"] = default_language()
    return values


def normalize_url(url):
    url = (url or "").strip().rstrip("/")
    if url and "://" not in url:
        url = "https://" + url
    return url


def load(path=DEFAULT_PATH, environ=None):
    """Return (settings, exists). Missing keys are filled with defaults."""
    values = defaults(environ)
    path = Path(path)
    if not path.exists():
        return values, False
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a valid settings file")
    for key, value in data.items():
        if key in FIELDS_BY_KEY and value is not None:
            values[key] = str(value)
    return values, True


_COMMENTS = {
    "language": "Language of the tool: de or en",
    "server_url": "Address of your Nextcloud, e.g. https://cloud.example.org",
    "admin_user": "Technical admin user that owns the resources (the 'anchor user')",
    "app_password": "App password of that user (Nextcloud: Settings > Security). Keep this file private!",
    "everyone_group": "Group that contains every member of the organisation",
    "admin_group": "Nextcloud admin group",
    "anchor_group": "Group with admin access to all working group folders",
    "quota_gb": "Storage limit per working group folder in GB",
    "subfolders": "Subfolders of every working group folder, separated by commas",
    "public_subfolder": "Which of the subfolders everyone may read (must be in the list above)",
    "public_prefix": "Prefix of the public subfolder name",
    "private_prefix": "Prefix of the private subfolder names",
    "rules_folder": "Folder on this computer with the rights files (*.yaml)",
    "stats_folder": "Folder in Nextcloud for daily usage numbers; reports go to its parent folder",
    "inactive_days": "A group counts as inactive after this many days without activity",
    "collectives_folder": "Folder in Nextcloud that holds the wikis (Collectives)",
    "backup_folder": "Folder in Nextcloud for the wiki backups",
    "backup_count": "How many wiki backups to keep",
}


def dump(values):
    lines = ["# Settings for nextcloud_tool.py. Created by the setup wizard.",
             "# This file is in local/ and never committed. It contains a password: keep it private.", ""]
    for f in FIELDS:
        lines.append(f"# {_COMMENTS[f.key]}")
        lines.append(yaml.safe_dump({f.key: str(values.get(f.key, f.default))},
                                    allow_unicode=True, default_flow_style=False).strip())
        lines.append("")
    return "\n".join(lines)


def save(values, path=DEFAULT_PATH):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump(values), encoding="utf-8")
    try:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)  # only the owner may read the password
    except OSError:
        pass


def missing(values):
    return [k for k in REQUIRED if not values.get(k)]


def script_env(values, base=None):
    """Environment for running the scripts: base environment plus NC_* from the settings."""
    env = dict(os.environ if base is None else base)
    for f in FIELDS:
        if f.env and values.get(f.key) not in (None, ""):
            env[f.env] = str(values[f.key])
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"  # emoji output must not fail on Windows pipes
    return env


def rules_dir(values):
    folder = Path(values.get("rules_folder") or "local/configs").expanduser()
    return folder if folder.is_absolute() else ROOT / folder


def subfolder_names(values, group_name):
    """Folder names exactly as setup_working_group.py creates them: (name, is_public)."""
    public = (values.get("public_subfolder") or "").strip()
    result = []
    for sub in [s.strip() for s in (values.get("subfolders") or "").split(",") if s.strip()]:
        if sub == public:
            result.append((f"{values.get('public_prefix')}_{group_name}_{sub}", True))
        else:
            result.append((f"{values.get('private_prefix')}_{group_name}_{sub}", False))
    return result


def problems(values):
    """Settings that would make a script fail, as (key, code) pairs. Codes are text keys."""
    found = []
    for key in REQUIRED:
        if not values.get(key):
            found.append((key, "problem_missing"))
    for key in ("quota_gb", "inactive_days", "backup_count"):
        if not str(values.get(key, "")).strip().isdigit():
            found.append((key, "problem_number"))
    subs = [s.strip() for s in (values.get("subfolders") or "").split(",") if s.strip()]
    if not subs:
        found.append(("subfolders", "problem_missing"))
    elif values.get("public_subfolder") and values["public_subfolder"].strip() not in subs:
        found.append(("public_subfolder", "problem_public_not_in_list"))
    return found
