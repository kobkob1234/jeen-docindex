#!/usr/bin/env bash
# Run the support flow over HTTP POST, as an external system would.
#
#   ./part2/run_flow.sh <flow-id> "What's the status of my account-access request?" [session-id]
#
# Needs LANGFLOW_API_KEY in the environment or in .env.langflow (Langflow: Settings > API Keys).
# LANGFLOW_URL defaults to http://127.0.0.1:7860.
set -euo pipefail

FLOW_ID="${1:?usage: run_flow.sh <flow-id> <message> [session-id]}"
MESSAGE="${2:?usage: run_flow.sh <flow-id> <message> [session-id]}"
SESSION_ID="${3:-http-demo-$(date +%s)}"
LANGFLOW_URL="${LANGFLOW_URL:-http://127.0.0.1:7860}"

if [[ -z "${LANGFLOW_API_KEY:-}" && -f .env.langflow ]]; then
  LANGFLOW_API_KEY="$(grep -E '^LANGFLOW_API_KEY=' .env.langflow | cut -d= -f2- | tr -d '"')"
fi
: "${LANGFLOW_API_KEY:?set LANGFLOW_API_KEY or add it to .env.langflow}"

BODY="$(jq -n --arg m "$MESSAGE" --arg s "$SESSION_ID" \
  '{input_value: $m, input_type: "chat", output_type: "chat", session_id: $s}')"

echo "POST $LANGFLOW_URL/api/v1/run/$FLOW_ID  (session $SESSION_ID)"
RESPONSE="$(curl -sS -w '\n%{http_code}' -X POST "$LANGFLOW_URL/api/v1/run/$FLOW_ID" \
  -H "Content-Type: application/json" -H "x-api-key: $LANGFLOW_API_KEY" -d "$BODY")"
STATUS="$(tail -n1 <<<"$RESPONSE")"
JSON="$(sed '$d' <<<"$RESPONSE")"

echo "HTTP $STATUS"
if [[ "$STATUS" != "200" ]]; then
  echo "$JSON"
  exit 1
fi
jq -r '.outputs[0].outputs[0].results.message.text' <<<"$JSON"
