# REST API

Префикс — `/api/v1`. Полная интерактивная документация:

- **ReDoc** — `/api/v1/redoc` (основная);
- **Swagger UI** — `/api/v1/docs` (пробовать запросы);
- схема OpenAPI — `/api/v1/openapi.json`.

## Общие правила

- **Аутентификация:** `POST /auth/login` → `access_token`. Дальше — заголовок `Authorization: Bearer <token>`. Исключения: `/health`, `/auth/register`, `/auth/login` и триггер из CI (у него свой токен).
- **Формат ошибок** — всегда один:
  ```json
  {"error": {"code": "cooldown_active", "message": "Too soon after the previous test of this site", "details": {"retry_after": 120}}}
  ```
  `code` — стабильный машинный код: фронтенд переводит по нему, текст `message` — только для разработчиков. При `rate_limited` и `cooldown_active` есть ещё заголовок `Retry-After` — целое число секунд (не меньше 1) до следующей разрешённой попытки; у `POST /sites/{id}/verify` лимит `VERIFY_RATE_LIMIT_PER_MINUTE` (по умолчанию 6 попыток в минуту на пользователя).
- **Пагинация списков:** `?limit=20&offset=0` (limit ≤ 100), ответ `{"items": […], "total": N, "limit": 20, "offset": 0}`.
- **Время** — ISO 8601 в UTC. В фильтрах периода (`from`, `to`) часовой пояс обязателен: `2026-01-01T00:00:00Z`.
- **Чужие объекты** неотличимы от несуществующих: 404 `not_found`.

## Коды ошибок

| HTTP | `code` | Когда |
| --- | --- | --- |
| 401 | `not_authenticated` | Нет токена или он недействителен |
| 401 | `invalid_credentials` | Неверный e-mail или пароль |
| 401 | `invalid_trigger_token` | Неверный токен триггера CI |
| 403 | `registration_closed`, `invalid_invite_code` | Режим регистрации |
| 404 | `not_found` | Объекта нет или он чужой |
| 409 | `email_taken`, `site_exists`, `scenario_exists` | Дубликат |
| 409 | `site_not_verified` | Сайт не подтверждён |
| 409 | `run_in_progress` | У сайта уже есть тест в очереди или в работе |
| 409 | `missing_secrets` | Сценарий использует незаданные секреты |
| 409 | `run_not_cancellable`, `run_has_no_metrics` | Состояние запуска |
| 422 | `validation_error` | Неверные данные (`details[].loc`, `details[].msg`; введённые значения не возвращаются) |
| 422 | `invalid_site_url`, `target_forbidden`, `target_unresolvable` | Адрес сайта |
| 422 | `verification_failed` | `details.reason`: `token_not_found` / `target_forbidden` / `error` |
| 422 | `invalid_schedule`, `invalid_period`, `invalid_channel`, `scenario_required`, `export_too_large` | Параметры |
| 429 | `rate_limited`, `cooldown_active` | Лимиты частоты, пауза между тестами |
| 503 | `secrets_unavailable` | На сервере не задан `SECRETS_ENCRYPTION_KEY` |
| 500 | `internal_error` | Внутренняя ошибка (подробности только в логе сервера) |

## Эндпоинты

### Сервис и пользователь

| Метод | Путь | Описание |
| --- | --- | --- |
| GET | `/health` | `{"status":"ok","database":"ok"}`; 503, если база недоступна |
| POST | `/auth/register` | `{email, password, invite_code?, locale?}` → токен и пользователь |
| POST | `/auth/login` | `{email, password}` → токен и пользователь |
| GET | `/auth/me` | Текущий пользователь |
| PUT | `/users/me/preferences` | `{locale?, timezone?, digest_enabled?, digest_weekday?, digest_hour?}` |

### Сайты и владение

| Метод | Путь | Описание |
| --- | --- | --- |
| POST | `/sites` | `{url, name?}` — origin вида `https://example.com` |
| GET | `/sites` | Список (пагинация) |
| GET | `/sites/{id}` | Сайт |
| DELETE | `/sites/{id}` | Удалить вместе со сценариями и историей |
| GET | `/sites/{id}/verification` | Токен и инструкция для TXT-записи DNS |
| POST | `/sites/{id}/verify` | `{method?: "dns"}` (единственный способ — TXT-запись) |

### Сценарии

| Метод | Путь | Описание |
| --- | --- | --- |
| POST | `/sites/{id}/scenarios` | Создать (формат — [SCENARIOS.md](SCENARIOS.md)) |
| GET | `/sites/{id}/scenarios` | Список |
| GET / PUT / DELETE | `/scenarios/{id}` | Прочитать, заменить, удалить |
| PUT | `/scenarios/{id}/secrets` | `{"secrets": {"NAME": "value" \| null}}` — только запись |
| POST | `/scenarios/{id}/dry-run` | Один проход потока синхронно; результат по шагам |
| POST | `/scenarios/effective-profile` | `{load_profile}` → `{effective_load_profile, clamped: [{field, requested, effective}]}`: профиль после лимитов сервера, ничего не сохраняется; до 60 запросов в минуту на пользователя |
| GET | `/scenario-templates` | Готовые сценарии для любого сайта (см. ниже) |

`GET /scenario-templates` отдаёт список `{id, needs_editing, scenario}`. `id` — стабильный машинный ключ (`quick_check`, `normal_day`, `gradual_growth`, `find_ceiling`, `login_flow`, `api_health`); названия и описания переводит клиент. `scenario` — готовое тело для `POST /sites/{id}/scenarios`, уже обрезанное лимитами сервера (`MAX_RPS`, `MAX_DURATION_SEC`). `needs_editing: true` — пути или тело запроса нужно поправить под свой сайт. Ничего не сохраняется, пока клиент сам не создаст сценарий.

### Запуски и расписание

| Метод | Путь | Описание |
| --- | --- | --- |
| POST | `/sites/{id}/runs` | `{scenario_id, label?}` → запуск в очереди (`queued`) |
| GET | `/sites/{id}/runs` | История: `?status=&scenario_id=&source=&limit=&offset=` |
| GET | `/runs/{id}` | Запуск со сводкой, рядом, параметрами и регрессией |
| POST | `/runs/{id}/cancel` | Из очереди — сразу, идущий — остановится за секунды |
| GET / PUT | `/sites/{id}/schedule` | `{scenario_id, cron, timezone, enabled}`; GET без расписания → `null` |

### Дашборд, метки, алерты

| Метод | Путь | Описание |
| --- | --- | --- |
| GET | `/sites/{id}/metrics` | `?from=&to=&scenario_id=` — точки по завершённым запускам |
| GET | `/sites/{id}/summary` | `?days=30` — последний запуск, базовая линия, регрессия, потолок, % в SLO |
| GET / POST | `/sites/{id}/annotations` | Метки (деплои и комментарии) |
| DELETE | `/sites/{id}/annotations/{annotation_id}` | Удалить метку |
| GET | `/sites/{id}/alerts` | `?status=open\|resolved` |

### Экспорт

| Метод | Путь | Описание |
| --- | --- | --- |
| GET | `/runs/{id}/export.csv` | Метрики запуска по шагам |
| GET | `/sites/{id}/export.csv` | Запуски сайта за `?from=&to=` (по умолчанию 30 дней) |
| GET | `/runs/{id}/report.pdf` | `?lang=ru\|en` (по умолчанию — язык пользователя) |

### Уведомления

| Метод | Путь | Описание |
| --- | --- | --- |
| GET / POST | `/users/me/channels` | Каналы: `telegram`, `email`, `slack`, `discord`, `webhook` |
| PUT / DELETE | `/users/me/channels/{id}` | Изменить, удалить |
| POST | `/users/me/channels/{id}/test` | Тестовое уведомление → `{ok, error}` |
| GET | `/channels/telegram/bot` | Бот сервера → `{configured, username, name, link}` (`link` — `https://t.me/<username>`, `null`, если логин неизвестен); имя берётся из `getMe` и кэшируется на 10 минут (если `getMe` не отвечает — `configured: true, username: null`) |
| POST | `/channels/telegram/links` | Код подключения чата (201) → `{code, deep_link, group_command, expires_at}`. Код живёт 10 минут, у пользователя не больше 5 действующих кодов (старые гасятся), 10 запросов в минуту. Без токена — 409 `telegram_not_configured`; токен есть, но Telegram не отвечает — 503 `telegram_unavailable` |
| POST | `/channels/telegram/links/status` | Тело `{code}` (код не в адресе, чтобы не попадать в журналы доступа) → `{status: pending\|linked\|expired, chat_id, chat_title, chat_type}`. Ожидающий код сначала забирает обновления бота. Код видит только создатель (иначе 404), 30 запросов в минуту |

`POST /telegram/webhook` — служебный адрес только для Telegram (без входа, не входит в OpenAPI): принимает обновления бота при включённом режиме вебхука, проверяет заголовок `X-Telegram-Bot-Api-Secret-Token` (неверный или бот не настроен — одинаковый 403 `invalid_webhook_secret`), тело не больше 64 КБ (иначе 413 `payload_too_large`) и всегда отвечает 200. В режиме вебхука статус кода только читает базу, обновления приходят сами.

Подключение Telegram: клиент создаёт код, открывает `deep_link` (в группе — отправляет `group_command`), опрашивает статус, а получив `linked`, создаёт канал обычным `POST /users/me/channels` с `{"type": "telegram", "config": {"chat_id": …}}`.

### Триггер из CI

| Метод | Путь | Описание |
| --- | --- | --- |
| POST | `/sites/{id}/trigger-token` | Выпустить или перевыпустить токен (показывается один раз) |
| POST | `/hooks/sites/{id}/run` | `Authorization: Bearer <токен>`, тело `{label?, scenario_id?}` |

## Примеры

Вход и список сайтов:

```sh
B=https://loadwatch.example/api/v1
TOKEN=$(curl -s -X POST $B/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"me@example.com","password":"…"}' | jq -r .access_token)
curl -s $B/sites -H "Authorization: Bearer $TOKEN"
```

Запуск теста после деплоя (GitHub Actions):

```yaml
- name: Load test after deploy
  run: |
    curl -fsS -X POST "https://loadwatch.example/api/v1/hooks/sites/${{ vars.LOADWATCH_SITE_ID }}/run" \
      -H "Authorization: Bearer ${{ secrets.LOADWATCH_TOKEN }}" \
      -H "Content-Type: application/json" \
      -d "{\"label\": \"${GITHUB_REF_NAME}\"}"
```

Проверка подписи generic webhook (Python):

```python
import hashlib, hmac


def valid(body: bytes, signature: str, secret: str) -> bool:
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
```
