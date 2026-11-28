#!/bin/bash

# Script to set up a local Nextcloud test environment with required apps.
# Also used by CI (.github/workflows/ci.yml). Only test data, no real instance.

set -euo pipefail
cd "$(dirname "$0")"

NC_CONTAINER="nextcloud-test"
NC_LOCAL_URL="http://localhost:8080"
ANCHOR_GROUP="${NC_ANCHOR_GROUP:-Anchor_group}"
WAIT_TIMEOUT="${WAIT_TIMEOUT:-600}"

occ() {
    docker exec -u www-data "$NC_CONTAINER" php occ "$@"
}

echo "🚀 Starting Nextcloud test environment..."

# Start Docker Compose
docker compose up -d

echo "⏳ Waiting for Nextcloud to be ready (max ${WAIT_TIMEOUT}s)..."
deadline=$((SECONDS + WAIT_TIMEOUT))
until curl -s "$NC_LOCAL_URL/status.php" | grep -q '"installed":true'; do
    if (( SECONDS >= deadline )); then
        echo "❌ Nextcloud did not become ready in time"
        docker compose logs --tail=100 nextcloud || true
        exit 1
    fi
    sleep 3
done

echo "✅ Nextcloud is ready!"

# Enable required apps (downloads them from the app store if not bundled)
echo "🔧 Enabling required Nextcloud apps..."
for app in groupfolders circles collectives spreed; do
    occ app:enable "$app" || true
done

occ app:list --output=json | python3 -c '
import json, sys
enabled = json.load(sys.stdin)["enabled"]
missing = [a for a in sys.argv[1:] if a not in enabled]
if missing:
    sys.exit("❌ Apps not enabled: " + ", ".join(missing))
print("✅ All required apps enabled")
' groupfolders circles collectives spreed

# Create anchor user (idempotent)
echo "Creating anchor_user..."
if ! occ user:info anchor_user >/dev/null 2>&1; then
    docker exec -u www-data --env NC_PASS=anchoruser123 "$NC_CONTAINER" \
        php occ user:add anchor_user --password-from-env --group=admin
fi

# Create the anchor group used for administrative access to all WG folders
echo "Creating anchor group '$ANCHOR_GROUP'..."
occ group:add "$ANCHOR_GROUP" >/dev/null 2>&1 || true
occ group:adduser "$ANCHOR_GROUP" anchor_user

# Create test users
echo "Creating test users..."
for i in {1..10}; do
    if ! occ user:info "test$i" >/dev/null 2>&1; then
        docker exec -u www-data --env NC_PASS='testMe!1234567' "$NC_CONTAINER" \
            php occ user:add "test$i" --password-from-env
    fi
done

echo ""
echo "✅ Test environment is ready!"
echo ""
echo "📝 Configuration for test-environment:"
echo "   NC_URL=$NC_LOCAL_URL"
echo "   NC_ANCHOR_USER=anchor_user"
echo "   NC_ANCHOR_APP_PW=anchoruser123"
echo ""
echo "🌐 Access Nextcloud at: $NC_LOCAL_URL"
echo "👤 Admin credentials: admin / admin123"
echo "👤 Anchor credentials: anchor_user / anchoruser123"
echo "👤 Test users: test1-test10 / testMe!1234567"
echo ""
echo "To stop the environment: docker compose down"
echo "To view logs: docker compose logs -f"
