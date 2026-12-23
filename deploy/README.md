# Развёртывание

## Требования

- Ubuntu 22.04 или близкий Linux, Python 3.10 и выше, `git`.
- 2 ядра и 4 ГБ памяти достаточно: модели локально не запускаются, все вызовы идут на шлюз Cloud.ru.
- Исходящий доступ к `foundation-models.api.cloud.ru` (шлюз), `pypi.org` и `registry.npmjs.org` (установка зависимостей).
- Node.js и npm для сборки фронтенда (в `Dockerfile` используется Node 24). Собранный `frontend/dist` в git не хранится.

## Установка на чистую машину

```
git clone <адрес репозитория> ~/project && cd ~/project
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
(cd frontend && npm ci && npm run build)
cp .env.example .env && chmod 600 .env     # впишите LLM_API_KEY, адрес шлюза уже указан
```

Ключ можно держать и вне папки проекта, например в `/etc/agent/ai.env`; строки из `.env` перекрывают этот файл, поэтому пустую `LLM_API_KEY=` тогда удалите.

Установка службы одной командой из корня репозитория (скрипт подставляет в `deploy/agent.service.in` вашего пользователя и папку проекта, ставит юнит и ждёт ответа `/health`; необязательный аргумент — файл с ключом, по умолчанию `/etc/agent/ai.env`):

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
(cd frontend && npm ci && npm run build)      # только если менялся фронтенд
sudo systemctl restart agent && sleep 3 && curl -s localhost:8000/health
```

Если менялся шаблон юнита (`deploy/agent.service.in`), снова выполните `scripts/install_service.sh`.

## Откат

```
git log --oneline -5
git checkout <коммит>
sudo systemctl restart agent
```

Если менялись зависимости: `.venv/bin/pip install -r backend/requirements.txt`. Фронтенд пересоберите: `cd frontend && npm ci && npm run build`. Вернуться на актуальную версию: `git checkout main`, затем перезапуск.

## Журнал

```
sudo journalctl -u agent -n 50 --no-pager
sudo journalctl -u agent -f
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
- Служба ведёт только дневной счётчик расхода и вызовы по сумме не останавливает.

## Контейнер

Образ собирается из `Dockerfile` (пользователь без root, данные в томе `/app/data`):

```
cp .env.example .env     # впишите ключ
mkdir -p data && sudo chown 10001 data   # UID пользователя в контейнере
docker compose up -d --build
curl -s localhost:8000/health
```

При томе `./data` у папки должны быть права на запись для пользователя контейнера, иначе проекты не сохранятся (`/health` этого не покажет). Файлы в `data/` принадлежат UID 10001 с правами 0600, резервную копию на хосте делайте через `sudo tar`.

Перед выкладкой проверяются: `pytest -q` (Python 3.10), `npm ci && npm test && npm run build` в `frontend/`, `docker build -t agent .` и запуск образа с запросом `/health`.

Фронтенд для образа собирается внутри `docker build`, на хосте Node для этого не нужен.
