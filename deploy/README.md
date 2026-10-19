# Развёртывание

## Требования

- Ubuntu 22.04 или близкий Linux, Python 3.10 и выше, `git`.
- 2 ядра и 4 ГБ памяти достаточно: модели локально не запускаются, все вызовы идут на шлюз Cloud.ru.
- Исходящий доступ к `llm-gateway.example.com` (шлюз) и к `pypi.org` (установка зависимостей).
- Node не нужен: собранный фронтенд лежит в `frontend/dist`.

## Установка на чистую машину

```
git clone <адрес репозитория> ~/project && cd ~/project
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cp .env.example .env && chmod 600 .env     # впишите LLM_BASE_URL и LLM_API_KEY
```

На ВМ хакатона ключ уже лежит в `/etc/agent/ai.env`, `.env` не нужен.

Установка службы (путь и пользователь в `deploy/hackathon.service` заменить на свои):

```
sudo cp deploy/hackathon.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now hackathon
```

Проверка:

```
curl -s localhost:8000/health
```

Ответ `ok` значит, что служба поднялась. Дальше откройте адрес в браузере и дойдите до каркаса по любому примеру запроса (около рубля).

## Обновление

```
cd ~/project && git pull origin main
.venv/bin/pip install -r backend/requirements.txt   # только если менялись зависимости
sudo systemctl restart hackathon && sleep 3 && curl -s localhost:8000/health
```

## Откат

```
git log --oneline -5
git checkout <коммит>
sudo systemctl restart hackathon
```

Вернуться на актуальную версию: `git checkout main`, затем перезапуск.

## Журнал

```
sudo journalctl -u hackathon -n 50 --no-pager
sudo journalctl -u hackathon -f
```

## Резервная копия

Состояние лежит в файлах: проекты в `data/projects`, дневной расход в `data/llm_budget.json`.

```
mkdir -p ~/backup
tar czf ~/backup/data-$(date +%F).tgz data/projects data/llm_budget.json
```

Восстановление: остановить службу, распаковать архив в корень проекта (`tar xzf ~/backup/data-<дата>.tgz`), запустить службу.

## Ограничения

- Один процесс uvicorn: проекты и блокировки живут в нём, несколько процессов не поддерживаются.
- Состояние в файлах на диске, базы данных нет.
- Дневной бюджет шлюза 100 ₽, служба останавливает вызовы модели на пороге 95 ₽ (`.env.example`).

## Контейнер

Образ собирается из `Dockerfile` (пользователь без root, данные в томе `/app/data`):

```
cp .env.example .env     # впишите ключ
mkdir -p data && chmod 777 data   # или chown на пользователя контейнера
docker compose up -d --build
curl -s localhost:8000/health
```

При томе `./data` у папки должны быть права на запись для пользователя контейнера, иначе проекты не сохранятся (`/health` этого не покажет).

Сборку образа проверяет CI (`.github/workflows/ci.yml`: тесты бэкенда, тесты и сборка фронтенда, сборка и запуск образа с проверкой `/health`). На ВМ хакатона Docker не ставим, там работает systemd.

Сборка фронтенда в CI только проверяется на успешность. С `frontend/dist` в репозитории её не сравнивают: на CI имена файлов получаются с другими хешами. Актуальную сборку коммитит разработчик после `npm run build`.
