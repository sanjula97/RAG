#!/usr/bin/env bash
# Development helper for the RAG project. Run ./dev.sh help for the list of commands.
set -euo pipefail
cd "$(dirname "$0")"

PORT=8000
URL="http://127.0.0.1:${PORT}"
PROJECT="$(basename "$PWD" | tr '[:upper:]' '[:lower:]')"   # how Docker Compose names this project

say()  { printf '\n==> %s\n' "$*"; }
fail() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

need_docker() {
  command -v docker >/dev/null 2>&1 || fail "Docker is not installed."
  docker info >/dev/null 2>&1 || fail "Docker isn't running. Open Docker Desktop and wait until it says it is running."
}

need_env() {
  [ -f .env ] || fail ".env not found in $(pwd). Create it first."
}

api_running() {
  [ -n "$(docker ps -q \
    --filter "label=com.docker.compose.project=${PROJECT}" \
    --filter "label=com.docker.compose.service=api")" ]
}

health() {
  curl -fs --max-time 3 "${URL}/health" 2>/dev/null
}

check_port() {
  if api_running; then
    return 0
  fi
  if lsof -nP -iTCP:"${PORT}" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "Port ${PORT} is already in use by:"
    lsof -nP -iTCP:"${PORT}" -sTCP:LISTEN
    fail "Stop that program first (for example a local uvicorn), then try again."
  fi
}

wait_for_api() {
  say "Waiting for the API (it loads the models, which takes up to 3 minutes)"
  local body chunks i
  for i in $(seq 1 36); do
    if body="$(health)"; then
      echo
      echo "API is up: ${body}"
      chunks="$(printf '%s' "$body" | grep -o '"chunks_indexed":[0-9]*' | cut -d: -f2 || true)"
      if [ "${chunks:-0}" = "0" ]; then
        echo "WARNING: the database is empty. Load your documents with: ./dev.sh load"
      fi
      return 0
    fi
    printf '.'
    sleep 5
  done
  echo
  fail "The API did not become healthy in time. See what went wrong with: ./dev.sh logs"
}

refresh_api() {
  # The keyword index is read at startup, so restart the API after the data changes.
  if api_running; then
    say "Restarting the API so it reloads the data"
    docker compose restart api
    wait_for_api
  fi
}

cmd_start() {
  need_docker; need_env; check_port
  say "Starting Qdrant and the API"
  docker compose up -d
  wait_for_api
  echo
  echo "Test page:  ${URL}/docs"
  echo "Qdrant UI:  http://localhost:6333/dashboard"
  echo "Stop with:  ./dev.sh stop"
}

cmd_stop() {
  need_docker
  say "Stopping the containers (the database is kept)"
  docker compose stop
}

cmd_down() {
  need_docker
  say "Stopping and removing the containers (the database is kept)"
  docker compose down
}

cmd_restart() {
  need_docker; need_env
  say "Restarting"
  docker compose restart
  wait_for_api
}

cmd_status() {
  need_docker
  docker compose ps
  echo
  if body="$(health)"; then
    echo "API health: ${body}"
  else
    echo "API: not responding at ${URL}"
  fi
}

cmd_logs() {
  need_docker
  docker compose logs -f --tail=100 "${@:-api}"
}

cmd_rebuild() {
  need_docker; need_env; check_port
  say "Rebuilding the image and restarting"
  docker compose up -d --build
  wait_for_api
}

cmd_load() {
  need_docker; need_env
  say "Rebuilding the whole database from data/pdfs"
  docker compose run --rm api python -m scripts.chunk_pdfs
  docker compose run --rm api python -m scripts.ingest
  refresh_api
}

cmd_sync() {
  need_docker; need_env
  docker compose run --rm api python -m scripts.sync "$@"
  case " $* " in
    *" --dry-run "*) ;;
    *) refresh_api ;;
  esac
}

cmd_eval() {
  need_docker; need_env
  docker compose run --rm api python -m scripts.evaluate "$@"
}

cmd_test() {
  python -c "import pytest" 2>/dev/null || fail "pytest isn't available here. Run: conda activate rag"
  python -m pytest tests/ -v "$@"
}

cmd_ask() {
  [ $# -gt 0 ] || fail 'Usage: ./dev.sh ask "your question"'
  health >/dev/null || fail "The API isn't running. Start it with: ./dev.sh start"

  local key payload response
  key="$(grep -E '^API_KEY=' .env 2>/dev/null | head -1 | cut -d= -f2- || true)"
  local headers=(-H "Content-Type: application/json")
  if [ -n "$key" ]; then
    headers+=(-H "X-API-Key: ${key}")
  fi

  payload="$(python3 -c 'import json, sys; print(json.dumps({"question": " ".join(sys.argv[1:])}))' "$@")"
  response="$(curl -s -X POST "${URL}/query" "${headers[@]}" -d "$payload")"

  RESPONSE="$response" python3 - <<'PY'
import json, os, sys

try:
    d = json.loads(os.environ["RESPONSE"])
except ValueError:
    print(os.environ["RESPONSE"])
    sys.exit(1)

if "answer" not in d:
    print(d.get("detail", d))
    sys.exit(1)

print(d["answer"])
print()
print(f"status: {d['status']}  ({d['latency_ms']} ms, prompt {d['prompt_version']})")
for s in d["sources"]:
    mark = "cited" if s["cited"] else "     "
    print(f"  [{s['index']}] {mark}  {s['source']} p.{s['page_start']}-{s['page_end']}")
PY
}

cmd_reset() {
  need_docker
  echo "This stops the containers and DELETES the Qdrant database (the vectors)."
  echo "Your PDFs, chunks, logs and code are not touched."
  read -r -p "Type 'yes' to continue: " answer
  if [ "$answer" != "yes" ]; then
    echo "Cancelled."
    exit 0
  fi
  docker compose down -v
  rm -f data/manifest.json
  echo "Done. Rebuild with: ./dev.sh start && ./dev.sh load"
}

cmd_help() {
  cat <<'EOF'
Usage: ./dev.sh <command>

Daily use
  start       start Qdrant and the API, and wait until the API is ready
  stop        stop the containers (the database is kept)
  restart     restart both containers
  status      show the container state and the API health
  logs        follow the API logs (./dev.sh logs qdrant for the database)
  ask "..."   send a question to the running API

After changing things
  rebuild     rebuild the image after code, prompt or requirements changes, then restart
  sync        add, change or remove PDFs incrementally (use --dry-run to preview)
  load        full rebuild of the database from data/pdfs
  eval        run the evaluation inside Docker (extra options are passed on)
  test        run the unit tests on your computer (needs: conda activate rag)

Cleaning up
  down        stop and remove the containers (the database is kept)
  reset       DELETE the database and start over (asks first)
EOF
}

command="${1:-help}"
if [ $# -gt 0 ]; then
  shift
fi

case "$command" in
  start)    cmd_start ;;
  stop)     cmd_stop ;;
  down)     cmd_down ;;
  restart)  cmd_restart ;;
  status)   cmd_status ;;
  logs)     cmd_logs "$@" ;;
  rebuild)  cmd_rebuild ;;
  load)     cmd_load ;;
  sync)     cmd_sync "$@" ;;
  eval)     cmd_eval "$@" ;;
  test)     cmd_test "$@" ;;
  ask)      cmd_ask "$@" ;;
  reset)    cmd_reset ;;
  help|-h|--help) cmd_help ;;
  *)        echo "Unknown command: $command" >&2; cmd_help; exit 1 ;;
esac