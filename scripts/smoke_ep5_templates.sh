#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

BASE_URL="${BASE_URL:-http://127.0.0.1:8000}"
MAILHOG_URL="${MAILHOG_URL:-http://127.0.0.1:8025}"
EMAIL="templates-smoke-$(date +%s)@example.com"
PASSWORD="password12345"

extract_token_from_mailhog() {
  curl -sf "${MAILHOG_URL}/api/v2/messages" | python3 -c "
import json, sys, re
data = json.load(sys.stdin)
items = data.get('items', [])
if not items:
    raise SystemExit('no mailhog messages')
body = items[0]['Content']['Body']
match = re.search(r'token=([A-Za-z0-9_-]+)', body)
if not match:
    raise SystemExit('token not found in email')
print(match.group(1))
"
}

register_verify_login() {
  curl -s -X POST "${BASE_URL}/api/auth/register/" \
    -H "Content-Type: application/json" \
    -d "{\"email\":\"${EMAIL}\",\"password\":\"${PASSWORD}\",\"password_confirm\":\"${PASSWORD}\"}" >/dev/null
  sleep 1
  local verify_token
  verify_token="$(extract_token_from_mailhog)"
  curl -s -X POST "${BASE_URL}/api/auth/verify-email/" \
    -H "Content-Type: application/json" \
    -d "{\"token\":\"${verify_token}\"}" >/dev/null
  curl -s -X POST "${BASE_URL}/api/auth/login/" \
    -H "Content-Type: application/json" \
    -d "{\"email\":\"${EMAIL}\",\"password\":\"${PASSWORD}\"}" >/tmp/templates_smoke_login.json
}

echo "==> EP5 import template smoke"
if command -v docker >/dev/null 2>&1; then
  docker compose up -d db redis mailhog django celery 2>/dev/null || docker compose up -d db redis mailhog
  sleep 5
fi

register_verify_login
ACCESS="$(python3 -c "import json; print(json.load(open('/tmp/templates_smoke_login.json'))['access'])")"

curl -sf -X POST "${BASE_URL}/api/workspaces/" \
  -H "Authorization: Bearer ${ACCESS}" \
  -H "Content-Type: application/json" \
  -d '{"name":"Template Smoke WS"}' >/tmp/templates_smoke_ws.json
WORKSPACE_ID="$(python3 -c "import json; print(json.load(open('/tmp/templates_smoke_ws.json'))['id'])")"

curl -sf -X POST "${BASE_URL}/api/workspaces/${WORKSPACE_ID}/jira-connections/" \
  -H "Authorization: Bearer ${ACCESS}" \
  -H "Content-Type: application/json" \
  -d '{"name":"Smoke Jira","base_url":"https://example.atlassian.net","email":"admin@example.com","api_token":"dummy-token-for-smoke","project_key":"PROJ"}' \
  >/tmp/templates_smoke_conn.json
CONNECTION_ID="$(python3 -c "import json; print(json.load(open('/tmp/templates_smoke_conn.json'))['id'])")"

echo "==> create template"
curl -sf -X POST "${BASE_URL}/api/workspaces/${WORKSPACE_ID}/import-templates/" \
  -H "Authorization: Bearer ${ACCESS}" \
  -H "Content-Type: application/json" \
  -d "{\"name\":\"Smoke template\",\"jira_connection_id\":\"${CONNECTION_ID}\",\"note\":\"smoke\"}" \
  >/tmp/templates_smoke_tpl.json

python3 - << 'PY'
import json
data = json.load(open("/tmp/templates_smoke_tpl.json"))
assert data["latest_version"]["status"] == "draft"
assert data["latest_version"]["version_number"] == 1
assert data["jira_project_key"] == "PROJ"
open("/tmp/templates_smoke_ids.txt", "w").write(
    f"{data['id']} {data['latest_version']['id']}\n"
)
print("template", data["id"], "version", data["latest_version"]["id"])
PY

read -r TEMPLATE_ID VERSION_ID < /tmp/templates_smoke_ids.txt

echo "==> replace rules"
curl -sf -X PUT "${BASE_URL}/api/workspaces/${WORKSPACE_ID}/import-templates/${TEMPLATE_ID}/versions/${VERSION_ID}/rules/" \
  -H "Authorization: Bearer ${ACCESS}" \
  -H "Content-Type: application/json" \
  -d '{"rules":[{"client_key":"story","name":"Story","issue_type_id":"10001","issue_type_name":"Story","row_filter":{"match":"all"},"mappings":[{"jira_field_key":"summary","source_kind":"column","config":{"column":"Summary"}}]}]}' \
  >/tmp/templates_smoke_rules.json

python3 - << 'PY'
import json
data = json.load(open("/tmp/templates_smoke_rules.json"))
assert data["rules"][0]["mappings"][0]["jira_field_key"] == "summary"
print("rules", len(data["rules"]))
PY

echo "==> validate before metadata sync"
curl -sf -X POST "${BASE_URL}/api/workspaces/${WORKSPACE_ID}/import-templates/${TEMPLATE_ID}/versions/${VERSION_ID}/validate/" \
  -H "Authorization: Bearer ${ACCESS}" >/tmp/templates_smoke_validate.json

python3 - << 'PY'
import json
data = json.load(open("/tmp/templates_smoke_validate.json"))
assert data["valid"] is False
assert data["dry_run_allowed"] is False
assert any(item["code"] == "METADATA_NOT_READY" for item in data["issues"])
print("validation blocked without metadata")
PY

echo "EP5 template smoke passed"
