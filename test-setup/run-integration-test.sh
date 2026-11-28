#!/bin/bash
#
# End-to-end test against the local docker test instance (test-setup/).
#
#   1. starts Nextcloud via setup.sh (pinned image, test users only)
#   2. creates a working group with setup_working_group.py
#   3. runs check_compliance.py on the fresh group (baseline)
#   4. injects a known violation (admin group back on the group folder)
#      and asserts that check_compliance.py reports it and exits with 1
#
# Uses only the test credentials from test-environment. Reports are written
# to $REPORT_DIR (default: test-setup/integration-reports).
#
# Env:
#   PYTHON            python interpreter with requirements.txt installed (default: python3)
#   TEST_GROUP        name of the working group to create (default: CITest)
#   STRICT_BASELINE   1 = fail if the baseline check finds violations (default: 0)
#   SKIP_SETUP        1 = assume setup.sh already ran

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
PYTHON="${PYTHON:-python3}"
TEST_GROUP="${TEST_GROUP:-CITest}"
STRICT_BASELINE="${STRICT_BASELINE:-0}"
REPORT_DIR="${REPORT_DIR:-$SCRIPT_DIR/integration-reports}"
NC_CONTAINER="nextcloud-test"

occ() {
    docker exec -u www-data "$NC_CONTAINER" php occ "$@"
}

# shellcheck source=/dev/null
source "$SCRIPT_DIR/test-environment"

if [[ "${SKIP_SETUP:-0}" != "1" ]]; then
    "$SCRIPT_DIR/setup.sh"
fi

rm -rf "$REPORT_DIR"
mkdir -p "$REPORT_DIR/baseline" "$REPORT_DIR/violation"

echo "::group::Create working group '$TEST_GROUP'"
# setup_working_group.py reads the group name with input() and the account
# password with getpass(). setsid drops the controlling terminal so that
# getpass falls back to stdin, which makes this work locally as well as in CI.
printf '%s\n%s\n' "$TEST_GROUP" "$NC_ANCHOR_APP_PW" \
    | setsid -w "$PYTHON" "$REPO_DIR/setup_working_group.py"
echo "::endgroup::"

# Expected state for the freshly created group: the subfolders that
# setup_working_group.py creates from NC_SUBFOLDERS / NC_PUBLIC_SUBFOLDER.
CONFIG="$REPORT_DIR/ci-config.yaml"
{
    echo "groupfolders:"
    echo "  - name: \"$TEST_GROUP\""
    echo "    folders:"
    IFS=',' read -ra subs <<<"$NC_SUBFOLDERS"
    for sub in "${subs[@]}"; do
        sub="$(echo "$sub" | xargs)"
        if [[ "$sub" == "$NC_PUBLIC_SUBFOLDER" ]]; then
            echo "      - path: \"${NC_PUB_FOLDER_PREFIX}_${TEST_GROUP}_${sub}\""
        else
            echo "      - path: \"${NC_PRIV_FOLDER_PREFIX}_${TEST_GROUP}_${sub}\""
        fi
    done
} >"$CONFIG"
echo "Generated config:"
cat "$CONFIG"

# Runs check_compliance.py in its own directory; prints the exit code.
# Fails hard if the script crashed (no JSON report written).
run_check() {
    local dir="$1"
    local rc=0
    (cd "$dir" && "$PYTHON" "$REPO_DIR/check_compliance.py" "$CONFIG") >"$dir/output.log" 2>&1 || rc=$?
    cat "$dir/output.log" >&2
    if ! ls "$dir"/reports/compliance_check_*.json >/dev/null 2>&1; then
        echo "❌ check_compliance.py did not write a report (exit $rc)" >&2
        exit 1
    fi
    echo "$rc"
}

summarize() {
    "$PYTHON" - "$1" <<'EOF'
import collections, glob, json, sys
path = sorted(glob.glob(f"{sys.argv[1]}/reports/compliance_check_*.json"))[-1]
findings = json.load(open(path))
counts = collections.Counter(f.get("severity") for f in findings)
print(f"{len(findings)} finding(s): {dict(counts)}")
for f in findings:
    print(f"  [{f.get('severity')}] {f.get('status')} {f.get('category')}/{f.get('component')} "
          f"{f.get('resource')} {f.get('path')} group={f.get('group')} "
          f"expected={f.get('expected')} actual={f.get('actual')}")
EOF
}

echo "::group::Baseline compliance check"
baseline_rc="$(run_check "$REPORT_DIR/baseline")"
summarize "$REPORT_DIR/baseline"
echo "::endgroup::"
echo "Baseline exit code: $baseline_rc"
if [[ "$baseline_rc" != "0" && "$STRICT_BASELINE" == "1" ]]; then
    echo "❌ Baseline check found violations and STRICT_BASELINE=1"
    exit 1
fi

echo "::group::Inject violation: admin group back on the group folder"
folder_id="$(occ groupfolders:list --output=json | "$PYTHON" -c '
import json, sys
folders = json.load(sys.stdin)
if isinstance(folders, dict):
    folders = list(folders.values())
name = sys.argv[1]
print(next(f["id"] for f in folders if f["mount_point"] == name))
' "$TEST_GROUP")"
echo "Group folder id: $folder_id"
occ groupfolders:group "$folder_id" "$NC_ADMIN_GROUP" read write share delete
echo "::endgroup::"

echo "::group::Compliance check with injected violation"
violation_rc="$(run_check "$REPORT_DIR/violation")"
summarize "$REPORT_DIR/violation"
echo "::endgroup::"

"$PYTHON" - "$REPORT_DIR/violation" "$NC_ADMIN_GROUP" "$TEST_GROUP" <<'EOF'
import glob, json, sys
report_dir, admin_group, wg = sys.argv[1:]
findings = json.load(open(sorted(glob.glob(f"{report_dir}/reports/compliance_check_*.json"))[-1]))
hit = [f for f in findings
       if f.get("resource") == wg and f.get("component") == "membership"
       and f.get("group") == admin_group and f.get("status") == "EXCESS"
       and f.get("severity") == "violation"]
if not hit:
    sys.exit(f"❌ Injected violation (group '{admin_group}' on folder '{wg}') was not reported")
print("✅ Injected violation was reported")
EOF

if [[ "$violation_rc" != "1" ]]; then
    echo "❌ Expected exit code 1 with a violation, got $violation_rc"
    exit 1
fi

echo "✅ Integration test passed (baseline exit code: $baseline_rc)"
