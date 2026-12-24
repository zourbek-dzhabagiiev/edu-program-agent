# API

Проект проходит шаги по очереди, долгие шаги идут в фоне. Интерфейс получает изменения потоком событий, а если поток недоступен, опрашивает `GET /projects/{id}`, пока `running=true`.

## Проекты

| Метод и путь | Назначение |
| --- | --- |
| `POST /projects` | Создать проект из запроса, разбор запускается в фоне. JSON или `multipart/form-data` (`text`, `files`) |
| `GET /projects`, `GET /projects/{id}` | Список и состояние проекта |
| `GET /projects/{id}/events` | Поток событий `text/event-stream`, параметр `maxSeconds` (1–600) |
| `DELETE /projects/{id}` | Удалить программу (409, пока над ней идёт работа) |
| `POST /projects/{id}/answers` | Ответы на уточнения `{params, answers, skip}`, запускает каркас |
| `PATCH /projects/{id}/skeleton` | Правка каркаса, в ответе свежие проверки |
| `POST /projects/{id}/skeleton/reset` | Вернуть вариант агента |
| `GET /projects/{id}/checks` | Проверки часов и покрытия |
| `POST /projects/{id}/approve` | Утвердить каркас `{acceptIssues}`, запускает комплект |
| `POST /projects/{id}/retry` | Повторить упавший шаг |
| `POST /projects/{id}/finish-check` | Перейти к выгрузке |
| `PUT /projects/{id}/sources/{source_id}/decision` | Решение методиста по источнику |

## Комплект

| Метод и путь | Назначение |
| --- | --- |
| `GET /projects/{id}/kit` | Материалы целиком |
| `POST /projects/{id}/lectures` | Планы лекций и слайды модуля `{moduleId}` |
| `GET /projects/{id}/lectures` | Лекции по модулям |
| `POST /projects/{id}/regenerate` | Переделать часть `{target: {kind, id}, comment}`: `module_tests`, `task` или `lectures` |
| `PATCH /projects/{id}/kit/item` | Ручная правка вопроса или задания без модели |
| `POST /projects/{id}/revert` | Вернуть прежнюю версию `{target, version}` |

## Отчёты и выгрузки

| Метод и путь | Назначение |
| --- | --- |
| `GET /projects/{id}/report` | Отчёт самопроверки |
| `GET /projects/{id}/metrics` | Время и стоимость по шагам, качество черновика, оценка экономии времени |
| `GET /projects/{id}/competency-map` | Карта компетенций |
| `GET /projects/{id}/export/{fmt}` | `docx`, `gift`, `moodle-xml`, `csv`, `json` |
| `GET /projects/{id}/export/pptx?module=m1` | Слайды модуля |
| `GET /projects/{id}/export/zip` | Всё одним архивом |

## Без интерфейса

`POST /run` выполняет разбор запроса и каркас одним вызовом.

```json
{"text": "Запрос методиста", "answers": {"volume": "72"}, "assessment": false, "lectures": false}
```

`answers` необязательно, ключи: `template`, `volume`, `entryLevel`, `attestation`, `form`, `audience`. Чего нет ни в запросе, ни в ответах, заполняется по умолчанию и перечисляется в `assumptions`. `assessment: true` добавляет тесты и задания, `lectures: true` вместе с ним добавляет лекции первого модуля. `references` принимает материалы: `[{"name", "text"}]` или `[{"name", "contentBase64"}]`.

Для проекта, созданного через `/run`, тесты и задания можно собрать отдельно: `POST /projects/{id}/assessment`.

## Служебные

| Метод и путь | Назначение |
| --- | --- |
| `GET /health` | Состояние службы, при проблеме HTTP 503 |
| `GET /auth/status`, `POST /auth/login`, `POST /auth/logout` | Вход по ключу в закрытом режиме |

## Доступ

- **Открытый режим (по умолчанию).** Вход не нужен. Владелец проекта определяется подписанной cookie `owner`, чужие проекты отвечают 404.
- **Закрытый режим (задан `API_TOKEN`).** Пути `/projects` и `/run` требуют заголовок `Authorization: Bearer <ключ>` или cookie, которую выдаёт вход в интерфейсе.

Лимит запусков в час задаётся `RATE_LIMIT_PER_HOUR`, по умолчанию выключен. Заголовки `X-Forwarded-*` учитываются только при `TRUST_PROXY=1`.

## Пределы входных данных

Запрос до 20 000 знаков, ответ на уточнение до 500 знаков, до 5 файлов по 10 МБ, PDF до 200 страниц, объём программы от 1 до 2000 часов. Пределы, кроме объёма, меняются в настройках. Управляющие символы и пути в именах файлов очищаются (`backend/app/textsafe.py`).

## Ошибки

Все ошибки имеют вид `{"error": "<код>", "message": "<текст по-русски>"}`.

| Код | HTTP | Когда |
| --- | --- | --- |
| `not_found` | 404 | Проект, модуль или формат не найден |
| `conflict` | 409 | Действие сейчас недоступно |
| `bad_request` | 422, 413, 415 | Неверный запрос или файл |
| `budget_exceeded` | 429 | Исчерпан дневной лимит модели |
| `rate_limited` | 429 | Превышен лимит запусков |
| `unauthorized` | 401 | Нет ключа доступа или он неверный |
| `forbidden_provider` | 500 | Модель или адрес вне белого списка |
| `gateway_error` | 502 | Модель недоступна или ответила ошибкой |
| `step_timeout` | 504 | Шаг `/run` не уложился во время, готовое в поле `partial` |
| `corrupt_file` | 500 | Повреждён файл проекта |
| `internal` | 500 | Непредвиденный сбой, подробности в журнале по `requestId` |

Предельное время шагов задаётся `STEP_TIMEOUT_*`. По истечении готовое сохраняется, шаг можно повторить.
