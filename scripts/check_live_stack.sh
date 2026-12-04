#!/usr/bin/env bash
# End-to-end check of the live stack, locally, as Vercel runs it: the API's Vercel entrypoint
# (`api.vercel_app:app`, serverless mode) with its events database under a fresh temporary
# directory (so the first request that needs it builds it, as a cold start does), the web app
# built with `npm run build:live` against that API and served from web/dist by `vite preview`,
# and a real browser (web/scripts/check_live_stack.ts) that plans through the questionnaire,
# reloads, downloads the CSV, then plans the same answers again in a fresh browser to show the
# run cache. Prints each plan request's time and its X-StrideOpt-Cache header.
#
# Usage, from the repository root:
#   scripts/check_live_stack.sh [10k|marathon] [weeks]     (default: 10k, 6 weeks)
#
# Needs `uv sync` and `npm ci` in web/ (with Playwright's Chromium). Uses free ports (never 8000
# or 5173), overwrites web/dist, and stops everything it started, also on failure.
set -euo pipefail

RACE="${1:-10k}"
WEEKS="${2:-6}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d -t strideopt-live-XXXXXX)"
PGIDS=()

cleanup() {
  local status=$?
  for pgid in "${PGIDS[@]}"; do
    kill -TERM -- "-$pgid" 2>/dev/null || true
  done
  for pgid in "${PGIDS[@]}"; do
    for _ in $(seq 1 50); do
      kill -0 -- "-$pgid" 2>/dev/null || break
      sleep 0.1
    done
    kill -KILL -- "-$pgid" 2>/dev/null || true
  done
  if [ "$status" -ne 0 ]; then
    echo "FAILED (exit $status). Last lines of the logs:" >&2
    for log in "$TMP"/*.log; do
      [ -f "$log" ] || continue
      echo "--- $(basename "$log")" >&2
      tail -n 20 "$log" >&2
    done
  fi
  rm -rf "$TMP"
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

free_port() {
  python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0))
print(s.getsockname()[1])'
}

# Starts a command in its own process group, so stopping the group stops its children too
# (uv's python, npx's node).
start() {
  local log="$1"
  shift
  setsid "$@" >"$log" 2>&1 &
  PGIDS+=("$!")
}

wait_for() {
  local url="$1" what="$2" deadline=$((SECONDS + 60))
  until curl -sf -o /dev/null "$url"; do
    if [ "$SECONDS" -ge "$deadline" ]; then
      echo "$what did not answer at $url within 60 s" >&2
      return 1
    fi
    sleep 0.2
  done
}

API_PORT="$(free_port)"
WEB_PORT="$(free_port)"
while [ "$WEB_PORT" = "$API_PORT" ]; do WEB_PORT="$(free_port)"; done
API_URL="http://127.0.0.1:$API_PORT"
SITE_URL="http://127.0.0.1:$WEB_PORT"

echo "API: $API_URL (serverless mode, events database to be built in $TMP)"
cd "$ROOT"
start "$TMP/api.log" env STRIDEOPT_MODE=serverless \
  STRIDEOPT_EVENTS_DB="$TMP/events.sqlite3" \
  STRIDEOPT_CORS_ORIGINS="$SITE_URL" \
  uv run uvicorn api.vercel_app:app --host 127.0.0.1 --port "$API_PORT"
wait_for "$API_URL/api/health" "the API"

echo "web: npm run build:live against $API_URL"
cd "$ROOT/web"
VITE_API_BASE_URL="$API_URL" npm run build:live >"$TMP/build.log" 2>&1
start "$TMP/preview.log" npx vite preview --host 127.0.0.1 --port "$WEB_PORT" --strictPort
wait_for "$SITE_URL/" "vite preview"
echo "site: $SITE_URL"

SITE_URL="$SITE_URL" RACE="$RACE" WEEKS="$WEEKS" node scripts/check_live_stack.ts
echo "PASSED"
