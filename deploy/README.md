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

Установка службы одной командой из корня репозитория (скрипт подставляет в `deploy/hackathon.service.in` вашего пользователя и папку проекта, ставит юнит и ждёт ответа `/health`; необязательный аргумент — файл с ключом, по умолчанию `/etc/agent/ai.env`):

```
scripts/install_service.sh
```

Порт и адрес задаются `HOST` и `PORT` в `.env` (по умолчанию `0.0.0.0` и `8000`). Неверное значение любой настройки останавливает запуск, в журнале (`journalctl`) названа переменная.

Проверка:

```
curl -s localhost:8000/health
```

Ответ `{"status":"ok"}` значит, что служба поднялась. Дальше откройте адрес в браузере и дойдите до каркаса по любому примеру запроса (около рубля).

## Обновление

```
cd ~/project && git pull origin main
.venv/bin/pip install -r backend/requirements.txt   # только если менялись зависимости
sudo systemctl restart hackathon && sleep 3 && curl -s localhost:8000/health
```

Если менялся шаблон юнита (`deploy/hackathon.service.in`), снова выполните `scripts/install_service.sh`.

## Откат

```
git log --oneline -5
git checkout <коммит>
sudo systemctl restart hackathon
```

Если менялись зависимости: `.venv/bin/pip install -r backend/requirements.txt`. Вернуться на актуальную версию: `git checkout main`, затем перезапуск.

## Журнал

```
sudo journalctl -u hackathon -n 50 --no-pager
sudo journalctl -u hackathon -f
```

## Резервная копия

Состояние лежит в файлах: проекты в `data/projects`, дневной расход в `data/llm_budget.json`.

Копия содержит проекты и отпечатки материалов, текстов файлов методиста в ней нет (см. `SECURITY.md`).

```
mkdir -p ~/backup
tar czf ~/backup/data-$(date +%F).tgz data/projects data/llm_budget.json
```

Восстановление: остановить службу, распаковать архив в корень проекта (`tar xzf ~/backup/data-<дата>.tgz`), запустить службу.

## Ограничения

- Один процесс uvicorn: проекты и блокировки живут в нём, несколько процессов не поддерживаются.
- Состояние в файлах на диске, базы данных нет.
- Дневной лимит шлюза 100 ₽ считает сам шлюз; служба ведёт только счётчик расхода и вызовы по сумме не останавливает.

## Контейнер

Образ собирается из `Dockerfile` (пользователь без root, данные в томе `/app/data`):

```
cp .env.example .env     # впишите ключ
mkdir -p data && sudo chown 10001 data   # UID пользователя в контейнере
docker compose up -d --build
curl -s localhost:8000/health
```

При томе `./data` у папки должны быть права на запись для пользователя контейнера, иначе проекты не сохранятся (`/health` этого не покажет). Файлы в `data/` принадлежат UID 10001 с правами 0600, резервную копию на хосте делайте через `sudo tar`.

Перед выкладкой проверяются: `pytest -q` (Python 3.10), `npm ci && npm test && npm run build` в `frontend/`, `docker build -t agent .` и запуск образа с запросом `/health`. На ВМ хакатона Docker не ставим, там работает systemd.

Актуальную сборку `frontend/dist` коммитит разработчик после `npm run build`.
