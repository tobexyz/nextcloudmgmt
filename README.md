# Nextcloud Working Group Management Toolkit

## Project Overview

This project provides automation tools for managing Nextcloud instances in an NGO environment, specifically designed to create and maintain working group (WG) structures with appropriate permission controls.

## Core Principles

**"Internal matters remain protected, knowledge is shared."**

The toolkit implements a permission structure that:
- Allows WGs to work autonomously with their own resources
- Maintains transparency for the broader organization
- Protects sensitive internal discussions
- Shares knowledge and public outputs

## Key Components

| Component | Purpose | Status |
|-----------|---------|--------|
| `setup_working_group.py` | Creates complete WG infrastructure (folders, calendars, collectives, talk rooms) | ✅ Active |
| `setup_folder_permissions.py` | Sets detailed ACL permissions on subfolders via WebDAV | ✅ Active |
| `check_compliance.py` | Config-driven rights compliance checker — least-privilege enforcement | ✅ Active |
| `generate_usage_report.py` | Generates HTML usage dashboard from daily serverinfo statistics | ✅ Active |
| `generate_group_report.py` | Per-group report: members, storage vs. quota, last activity, inactive groups | 🧪 New |
| `save_serverinfo.py` | Daily cron job — fetches Nextcloud serverinfo API and stores JSON to WebDAV | ✅ Active |
| `collectives_backup.py` | Backs up WG collectives (wikis) to prevent data loss | ✅ Active |
| `nextcloud-tool` / `nextcloud-tool.bat` | Guided menu for everyday use, no command line knowledge needed (English/German) | 🧪 New |
| `nextcloud-web` / `nextcloud-web.bat` | The same as a local web page in the browser, with a table for folder rights | 🧪 New |
| `nextcloud-desktop` / `.bat` / `.command` | The same as a desktop window (Tkinter) | 🧪 New |
| `prepare.sh` | Environment setup script for dependencies | ✅ Active |

## Technology Stack

- **Language**: Python 3
- **APIs**: Nextcloud OCS API, WebDAV, CalDAV
- **Dependencies**: requests, caldav, webdavclient3, pyyaml

## Quick Start: the guided menu

For people who do not work with command lines every day. Everything below
("Getting Started" for scripts and cron jobs) is optional for them.

1. Install Python 3 (https://www.python.org/downloads/) if it is not there yet.
2. Start the tool:
   - Linux/macOS: open a terminal in this folder and type `./nextcloud-tool`
   - Windows: double-click `nextcloud-tool.bat`

   The first start prepares everything it needs (takes a minute).
3. The tool asks for the language, the address of your Nextcloud, the admin
   user and an app password (Nextcloud: Settings > Security > Devices &
   sessions), and tests the connection right away. It says in plain words what
   is wrong, e.g. a wrong address or password, or a missing Nextcloud app.
4. Pick what you want to do from the menu:

   ```
     1  Create a new working group
     2  Apply folder rights from a rights file
     3  Check whether all rights are correct
     4  Report: groups, members and storage
     5  Report: usage of the whole Nextcloud
     6  Back up the wikis (Collectives)
     7  Settings and connection test
     0  Exit
   ```

   Before anything is changed in Nextcloud, the tool lists in plain words what
   it will do and asks for confirmation. Reports open in the web browser; the
   rights check also gets a readable page with problems first.

### The same in the browser

`./nextcloud-web` (Windows: double-click `nextcloud-web.bat`) opens the tool as
a web page in your browser instead of the terminal menu. It offers the same
actions with forms and buttons, plus a table to change folder rights: one row
per folder, one column per group, and in each cell "read", "edit", "no access"
or "–" (as in the folder above). Saving only changes the rights file;
"Apply in Nextcloud" then sets the rights. Script output is shown under
"Details", the result in plain words above it.

The page is only reachable from your own computer (127.0.0.1). The start link
contains a secret that is kept in a cookie, and every form carries it, so
other web sites cannot use the tool. Keep the start window open while you use
the page; "Quit" on the page ends it. Only one task runs at a time. The normal
password asked when creating a working group is passed to the script through a
pipe and never stored.

### The same as a desktop window

`./nextcloud-desktop` opens the tool in a normal program window. On Windows
double-click `nextcloud-desktop.bat`, on macOS `nextcloud-desktop.command`.
It has the same actions as the web page, including the rights table, and
needs no browser. Script output appears under "Details", the result in plain
words above it.

The window uses Tkinter, which comes with Python on Windows and with the
python.org installer on macOS. On Linux install it once with
`sudo apt install python3-tk` (Debian/Ubuntu) or the matching package of your
distribution; Homebrew Python on macOS needs `brew install python-tk`.

### Where things are stored

The answers are stored in `local/settings.yaml` (git-ignored, readable only by
you). It replaces `.envrc` for the menu; when that file does not exist yet,
values from existing `NC_*` environment variables are offered as suggestions.
Rights files are read from `local/configs/` (changeable in the settings); the
menu can copy the example file there for you.

The code lives in `toolkit/` (settings, connection test, plain-language texts)
and only calls the existing scripts, so cron jobs and direct script calls keep
working as before.

## Getting Started

### 1. Environment Setup

Run `./prepare.sh` to set up the virtual environment.

### 2. Configuration

Copy `envrc.example` to `.envrc` and configure:
- `NC_URL` - Nextcloud server URL
- `NC_ANCHOR_USER` - Technical admin user
- `NC_ANCHOR_APP_PW` - App password for the anchor user
- `NC_ALL_MEMBERS_GROUP` - Group for organization-wide access
- `NC_ADMIN_GROUP` - Admin group name
- `NC_ANCHOR_GROUP` - Anchor group for administration (default: "Anchor_Group")
- `NC_QUOTA_GB` - Default quota for group folders
- `NC_PUBLIC_SUBFOLDER` - Name of public subfolder (default: "Public")
- `NC_SUBFOLDERS` - Comma-separated list of subfolders
- `NC_PUB_FOLDER_PREFIX` - Prefix for public folders (default: "01")
- `NC_PRIV_FOLDER_PREFIX` - Prefix for private folders (default: "02")
- `NC_COLLECTIVES_FOLDER`, `NC_COLLECTIVES_BACKUP_FOLDER`, `NC_COLLECTIVES_BACKUP_COUNT` - Collectives backup source, target and number of backups to keep
- `NC_STATS_DIR` - Folder for serverinfo snapshots used by the reports

### 3. Running Scripts

#### Create Working Group
```bash
./setup_working_group.py <group_name>   # without a name it asks for one
```

#### Set Folder Permissions
```bash
./setup_folder_permissions.py <config.yaml>
```

## Anchor Group Concept

The `Anchor_Group` is a dedicated group for administrative access to all working group folders. Unlike the old approach where `anchor_user` was added to each working group (giving inherited permissions), the anchor group:

- Is created once and added to each working group folder
- Gets explicit full access (mask 31, permissions 31) via ACLs
- Can access all folders for administration without being a member of each working group
- Provides better security and clearer permission boundaries

**Note**: The `anchor_user` is still added to each working group as a safety net for direct access when needed.

## Test Environment

A Docker-based test environment is available in `test-setup/`:

```bash
cd test-setup
./setup.sh
```

The test environment includes:
- Nextcloud 34.0.6 (pinned in `docker-compose.yml`; override with `NEXTCLOUD_IMAGE=nextcloud:<tag>`)
- Pre-configured anchor user, anchor group and test users
- Sample configuration files

To reset the test environment:
```bash
docker compose down -v
```

## Tests and CI

Unit tests cover the logic that needs no server: YAML loading/merging,
`build_expected_state`, `diff_states` and the serverinfo parsing of the usage report.

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest
```

`test-setup/run-integration-test.sh` runs an end-to-end test against the docker
test instance: it starts Nextcloud, creates a working group with
`setup_working_group.py`, runs `check_compliance.py`, then injects a known
violation (admin group back on the group folder) and asserts it is reported.
It needs Docker and internet access to the Nextcloud app store.

GitHub Actions (`.github/workflows/ci.yml`) runs both on every push to `main`
and on pull requests. Compliance reports of the integration run are attached
as a build artifact and shown in the job summary. Only test data is used.

## Working Group Infrastructure

### 1. File Directories (Group Folders)

The folder structure is designed to allow the WG to work autonomously while maintaining transparency for the rest of the organization.

* **Main Directory (WG-Name):**
  * **Admin Group:** Full access via group folder permissions
  * **Anchor Group:** Full access via ACL
  * **WG-Members:** Full access via group folder permissions
  * **Rest of the organization (users):** No access
* **Subfolder `01_<WG-Name>_Public`:**
  * **Read access for everyone** via share
  * **WG-Members:** Full access via ACL
* **Subfolders `02_<WG-Name>_Private` / `02_<WG-Name>_Archive`:**
  * **WG-Members:** Full access via ACL
  * **Rest of the organization:** Hidden via ACL mask 0

### 2. Knowledge & Documentation (Collectives / Wiki)

The Wiki serves as the central memory of the working group.

* **Access Type:** Public Circle (Type 2).
* **WG-Members:** Have **Contributor** status within the Circle; they can create, edit, and delete pages.
* **Rest of the organization:** Assigned the **Member** role. They can access the Collective via the app and read all content but cannot make changes. This promotes knowledge exchange within the NGO.

### 3. Schedules & Planning (Calendar)

Each WG receives its own calendar to provide transparency regarding meetings and deadlines.

* **Owner:** The `anchor_user` (technical administrator).
* **WG-Members:** Receive a share with **read-write** permissions. They can create and reschedule appointments.
* **Rest of the organization:** Receives an automatic **read-only** share. This allows everyone to see when a WG meets without interfering with the schedule.

### 4. Talk Channel

Each WG has a channel in Talk. The room is open for every registered user but initially only the WG is member of the channel.

## Technical Permission Logic (Bitmasks)

The scripts utilize Nextcloud bitmasks to strictly enforce these rules:

| Component | Target Audience | Permission (Technical) | Effect |
| :--- | :--- | :--- | :--- |
| **Group Folder** | Admin | 31 | Full Access |
| **Group Folder** | Anchor_Group | 31 | Full Access (via ACL) |
| **Group Folder** | WG-Members | 31 | Full Access |
| **Internal Folder** | Everyone (users) | 0 | Invisible |
| **Internal Folder** | WG-Members | 31 | Full Access |
| **Public Subfolder** | Everyone (users) | 1 | Read Only (via share) |
| **Public Subfolder** | WG-Members | 31 | Full Access (via ACL) |
| **Calendar** | WG-Group | read-write | Editing enabled |
| **Calendar** | Everyone (users) | read | View appointments only |
| **Collective** | Circle-Member (WG-Group) | Moderator | Edit Wiki |
| **Collective** | Circle-Member (Group All) | Member | Read  |
| **Talk WG-Group channel** | WG-Member | isMember | joinable NGO wide |
| **Talk WG-Group channel** | Everyone (users) | can join if wanted | joinable NGO wide |

## Configuration Files

### sample-permissions.yaml

Example configuration for `setup_folder_permissions.py`:

```yaml
global_groups:
 - all_users
 - GroupC
 - GroupC_Lead
 - GroupC_Subgroup1

groupfolders:
 - name: "GroupC"
   folders:
   - path: "01_GroupC_Public"
     block: []
     read: ["all_users"]
     write: ["GroupC", "Anchor_Group"]
   - path: "02_GroupC_Private"
     block: []
     read: ["GroupC"]
     write: ["GroupC","Anchor_Group"]
```

## Rights Compliance Checker

The `check_compliance.py` script implements a least-privilege compliance process. It compares the actual Nextcloud permission state against the expected state derived from:

1. **Implicit WG model** (from `setup_working_group.py`) — base permissions every WG should have
2. **YAML config files** (same format as `setup_folder_permissions.py`) — fine-grained overrides

The script automatically discovers **all group folders** on the server and checks them against the implicit model. YAML configs add detailed subfolder ACL checks for the groups they cover.

### What it checks

| Category | Checks |
|----------|--------|
| Group Folder Membership | Correct groups with correct permissions; admin group absent |
| Root ACL | WG group denied on root (forces subfolder access) |
| Subfolder ACLs | Expected ACLs present; no excess group permissions |
| User ACLs | Direct user permissions flagged for review |
| Shares | Correct share types and permissions per subfolder |
| User Shares | Direct user shares flagged for review |
| Public Links | No password → violation; no expiry → warning |
| Calendar Shares | WG group writable; all_users read-only |
| Collective Membership | Skipped gracefully if app is disabled |
| Talk Rooms | Room exists once; group room (public link without password → violation); listable for registered users only (guests → violation); WG group is participant; extra groups flagged. Skipped if Talk is disabled |

### YAML Config Format

Same format as `setup_folder_permissions.py`. Supports a `group` override for cases where the internal group ID differs from the folder name:

```yaml
groupfolders:
  - name: "GroupA"
    group: "GroupA-ID"  # optional: actual group ID if renamed
    talk_room: "GroupA"   # optional: Talk room name if it differs from the folder name
    folders:
      - path: "01_GroupA_Public"
        block: []
        read: ["all_users"]
        write: ["GroupA-ID"]
```

### Usage

```bash
# Check against one config file
python3 check_compliance.py permissions.yaml

# Check against multiple config files
python3 check_compliance.py local/configs/*.yaml

# Check against a directory of configs
python3 check_compliance.py --config-dir local/configs/

# Preview expected state without contacting the server
python3 check_compliance.py --dry-run permissions.yaml

# Upload report to Nextcloud after generation
python3 check_compliance.py permissions.yaml --upload
```

### Output

- **Markdown report** — saved to `reports/` and optionally uploaded to Nextcloud (viewable in Text app)
- **JSON report** — saved to `reports/` for machine processing
- **Exit code** — 0 if compliant, 1 if violations found, 2 if there are no violations but some parts could not be verified (useful for cron alerting)

### Finding Types

| Status | Meaning | Severity |
|--------|---------|----------|
| OK | Actual matches expected | — |
| DRIFT | Permission exists but differs from expected | violation (more permissive) or warning (less) |
| MISSING | Expected permission not found on server | warning |
| EXCESS | Permission exists but not in any config | violation (write/full) or warning (read) |
| UNVERIFIED | Could not read this part from the server (API call failed), so its compliance is unknown. The report status is then INCOMPLETE instead of PASS | unverified |

### Periodic Execution

Add to cron for continuous least-privilege enforcement:

```bash
# Daily compliance check at 7:00 AM
0 7 * * * cd /path/to/project && source venv/bin/activate && python3 check_compliance.py local/configs/*.yaml --upload
```

## Usage Statistics Dashboard

The `save_serverinfo.py` script fetches Nextcloud server statistics daily via the serverinfo API and stores them as JSON files on the server via WebDAV. The `generate_usage_report.py` script processes these files into a visual HTML dashboard.

### Data Collection

`save_serverinfo.py` runs daily via cron and stores files as `stats_raw_YYYY-MM-DD_HH-MM-SS.json` in the configured `NC_STATS_DIR`.

### Report Generation

`generate_usage_report.py` downloads all stored stats files, extracts metrics, and generates a self-contained HTML page with Chart.js charts:

- **Users Over Time** — active users (24h) and total registered users
- **Storage Growth** — total files and database size
- **Free Disk Space** — remaining disk space trend

### Usage

```bash
# Generate and upload the usage report
python3 generate_usage_report.py
```

The report is uploaded as `usage_report.html` to the parent folder of `NC_STATS_DIR`.

### Periodic Execution

```bash
# Daily stats collection at 6:00 AM
0 6 * * * cd /path/to/project && source venv/bin/activate && python3 save_serverinfo.py

# Generate report at 6:05 AM (after stats are collected)
5 6 * * * cd /path/to/project && source venv/bin/activate && python3 generate_usage_report.py
```

### Environment Variables

Both scripts use the same env vars: `NC_URL`, `NC_ANCHOR_USER`, `NC_ANCHOR_APP_PW`, `NC_STATS_DIR`.

## Keeping instance data out of this repo

This repository is public. Real group names, domains, host names, configs,
stats and reports of a concrete Nextcloud instance must never be committed.

- Put real files into `local/` (git-ignored, see `local/README.md`), e.g.
  `local/configs/*.yaml`. Use the neutral `GroupA`/`GroupB` examples from
  `test-setup/` for anything you commit.
- `scripts/check_private_terms.py` fails if a blocked term appears in a
  tracked file, a file name or a commit message, or if something looks like a
  real app password. It also fails on e-mail addresses in files or commit
  messages that are not no-reply/example addresses, and on commits whose
  author or committer e-mail is not a no-reply address (use your
  `…@users.noreply.github.com` address). The terms themselves are never stored in the repo:
  - CI reads them from the repository secret `BLOCKED_TERMS` (one per line),
    see `.github/workflows/privacy-check.yml`.
  - Locally they are read from `local/blocked-terms.txt`.
- Optional pre-commit hook:
  ```bash
  printf '#!/bin/sh\nexec python3 scripts/check_private_terms.py --staged\n' > .git/hooks/pre-commit
  chmod +x .git/hooks/pre-commit
  ```

## Per-Group Report

`generate_group_report.py` gives one row per group folder (working group):

| Column | Source |
|--------|--------|
| Members (active / total) | `cloud/groups/<group>/users/details`, active = logged in within the threshold |
| Storage used / quota | group folder `size` and `quota` from the groupfolders API |
| Last file change | `getlastmodified` of the group folder root (changes propagate upwards) |
| Last Talk message | `lastActivity` of the Talk room with the same name |
| Status | **inactive** if there was no file change and no Talk message within the threshold, the group has no members, or no member logged in within the threshold |

The anchor user needs admin rights to read group members.

```bash
# Local report in reports/ (HTML + JSON)
python3 generate_group_report.py

# Also store a snapshot in NC_STATS_DIR and upload group_report.html next to usage_report.html
python3 generate_group_report.py --upload

# Change the inactivity threshold (default: NC_INACTIVE_DAYS or 90)
python3 generate_group_report.py --inactive-days 60
```

With `--upload` every run stores `group_stats_YYYY-MM-DD_HH-MM-SS.json` in `NC_STATS_DIR`, like `save_serverinfo.py`, and the report draws the storage growth per group from all stored snapshots.

**Privacy:** snapshots and the default report contain counts only. `--list-inactive-members` adds the IDs of members without a recent login to the report (not to the snapshot); only use it where your data protection rules allow it.

```bash
# Weekly group report, Monday 6:10 AM
10 6 * * 1 cd /path/to/project && source venv/bin/activate && python3 generate_group_report.py --upload
```

## Tests

Offline unit tests (no server needed):

```bash
pip install pytest
python3 -m pytest tests
```

## Documentation

- `README.md` - This file
- `sample-permissions.yaml` - Example configuration
- `test-setup/README-TEST.md` - Test environment documentation
