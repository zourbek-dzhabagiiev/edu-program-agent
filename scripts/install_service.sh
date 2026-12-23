#!/usr/bin/env bash
# Ставит службу systemd из deploy/agent.service.in: scripts/install_service.sh [ENV_FILE]
# Запускать из корня репозитория. ENV_FILE по умолчанию /etc/agent/ai.env (файл с ключом шлюза, может отсутствовать).
set -euo pipefail

if [ ! -f deploy/agent.service.in ]; then
  echo "Запустите скрипт из корня репозитория (нет deploy/agent.service.in)." >&2
  exit 1
fi

env_file=${1:-/etc/agent/ai.env}
project_dir=$(pwd -P)
user=$(id -un)

if [ ! -f frontend/dist/index.html ]; then
  echo "Нет frontend/dist, служба поднимется без интерфейса: (cd frontend && npm ci && npm run build), затем перезапуск." >&2
fi

sed -e "s|@USER@|$user|g" -e "s|@PROJECT_DIR@|$project_dir|g" -e "s|@ENV_FILE@|$env_file|g" \
  deploy/agent.service.in | sudo tee /etc/systemd/system/agent.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable --now agent
sudo systemctl restart agent

port=$(grep -E '^PORT=' .env 2>/dev/null | tail -n1 | cut -d= -f2 || true)
port=${port:-${PORT:-8000}}
for _ in $(seq 1 15); do
  if curl -sf "localhost:$port/health"; then
    echo
    exit 0
  fi
  sleep 1
done
echo "Служба не ответила за 15 с: sudo journalctl -u agent -n 30 --no-pager" >&2
exit 1
