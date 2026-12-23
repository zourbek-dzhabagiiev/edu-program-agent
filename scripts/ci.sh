#!/usr/bin/env bash
# Единый набор проверок для CI и локального запуска: scripts/ci.sh [backend|frontend|docker|all]
set -euo pipefail
cd "$(git rev-parse --show-toplevel 2>/dev/null || dirname "$(dirname "$0")")"

backend() {
  local py=${PYTHON:-.venv/bin/python}
  [ -x "$py" ] || py=python3
  "$py" -m pytest -q
  "$py" scripts/check_data.py
}

frontend() {
  (cd frontend && npm ci && npm test && npm run build)
}

docker_check() {
  docker build -t agent .
  docker rm -f agent >/dev/null 2>&1 || true
  docker run -d --name agent -p 8000:8000 \
    -e LLM_BASE_URL=https://llm-gateway.example.com/api/v1/llm/v1 \
    -e LLM_API_KEY=ci-placeholder agent
  for _ in $(seq 1 30); do
    if curl -sf localhost:8000/health && curl -sf localhost:8000/ | grep -q 'id="root"'; then
      docker rm -f agent >/dev/null
      return 0
    fi
    sleep 1
  done
  docker logs agent || true
  docker rm -f agent >/dev/null || true
  return 1
}

case "${1:-all}" in
  backend) backend ;;
  frontend) frontend ;;
  docker) docker_check ;;
  all)
    backend
    frontend
    if command -v docker >/dev/null 2>&1; then
      docker_check
    else
      echo "docker не установлен: сборка образа пропущена"
    fi
    ;;
  *) echo "Использование: scripts/ci.sh [backend|frontend|docker|all]" >&2; exit 2 ;;
esac
