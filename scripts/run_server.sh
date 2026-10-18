#!/usr/bin/env bash
# Запуск сервиса на порту 8000. Настройки берутся из окружения, из .env в корне или из /etc/agent/ai.env (см. .env.example).
# На ВМ:  scripts/run_server.sh        (держит процесс в этом окне)
#         scripts/run_server.sh bg     (в фоне, лог в logs/server.log)
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -z "${LLM_API_KEY:-}" ] && [ -z "${OPENAI_API_KEY:-}" ] && [ -f /etc/agent/ai.env ]; then
  set -a; . /etc/agent/ai.env; set +a
fi
if [ -f .env ]; then
  set -a; . ./.env; set +a
fi
PY=.venv/bin/python
[ -x "$PY" ] || PY=venv/bin/python
export PYTHONPATH=backend
CMD=("$PY" -m uvicorn app.api.app:app --host 0.0.0.0 --port 8000)
if [ "${1:-}" = "bg" ]; then
  mkdir -p logs
  nohup "${CMD[@]}" >> logs/server.log 2>&1 &
  echo "Запущен, pid $!. Лог: logs/server.log"
else
  exec "${CMD[@]}"
fi
