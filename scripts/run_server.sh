#!/usr/bin/env bash
# Запуск сервиса на порту 8000. Настройки берутся из окружения или из .env в корне (его читает app.serve как данные, см. .env.example).
# Запуск:  scripts/run_server.sh        (держит процесс в этом окне)
#         scripts/run_server.sh bg     (в фоне, лог в logs/server.log)
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python
[ -x "$PY" ] || PY=venv/bin/python
export PYTHONPATH=backend
CMD=("$PY" -m app.serve)
if [ "${1:-}" = "bg" ]; then
  mkdir -p logs
  nohup "${CMD[@]}" >> logs/server.log 2>&1 &
  echo "Запущен, pid $!. Лог: logs/server.log"
else
  exec "${CMD[@]}"
fi
