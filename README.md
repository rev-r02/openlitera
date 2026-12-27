# NDL Research API

Агрегирующий backend над японскими библиографическими и парламентскими
источниками. Единая JSON-модель, параллельный опрос провайдеров, кэш и
деградация без падения всего запроса.

## Источники

| ID | Источник | Что отдаёт |
|---|---|---|
| `ndl_search` | NDL Search SRU | каталог, цифровые коллекции, статьи (DC-NDL) |
| `kokkai` | 国会会議録 API | стенограммы Национального парламента (1947 — н.в.) |
| `teikoku` | 帝国議会会議録 API | стенограммы Имперского парламента (1890–1947) |
| `crd` | レファレンス協同データベース | справочные кейсы, руководства, коллекции, профили библиотек |
| `rnavi` | Research Navi (NDL) | исследовательские руководства и коллекции NDL |

## Быстрый старт

```bash
docker compose up --build
# API: http://localhost:8000/api/v1
```

Два параметра в `docker-compose.yml` не случайны:

- `build.network: host` — хост резолвит `pypi.org` только в AAAA, а IPv6 на
  машине нет, поэтому сборка в bridge-сети падает с `Network is unreachable`.
- `WEB_CONCURRENCY=1` — задания OAI-PMH харвестинга лежат в `InMemoryJobStore`
  внутри процесса, и второй воркер перестаёт видеть чужие задания (список,
  прогресс и cancel/retry начинают врать). Проверка:
  `python3 scripts/check_workers_harvest.py`. Пропускную способность растят
  репликами сервиса за балансировщиком, а не воркерами в контейнере.
- `NDL_ADMIN_TOKEN` — общий секрет для заголовка `X-Admin-Token` на
  `/api/v1/harvest/*` и `/api/v1/admin/*`. Пока переменная пуста, эндпоинты
  открыты (удобно для разработки); в проде задайте длинную случайную строку.
  В интерфейсе токен вводится в «Настройки → Данные и кэш → Токен
  администратора»: хранится в `localStorage` (`koda:admin-token`) и уходит
  только с запросами `/harvest/*` и `/admin/*`. При пустом или неверном токене
  экран «Синхронизация» покажет подсказку, где его задать.

Без Docker:

```bash
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[redis,dev]"
uvicorn app.main:app --reload
```

## API

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/health` | liveness |
| GET | `/ready` | готовность провайдеров |
| GET | `/api/v1/providers` | возможности источников |
| GET | `/api/v1/search` | поиск по одному или нескольким источникам |
| GET | `/api/v1/providers/{id}/records/{record_id}` | карточка записи |
| GET | `/api/v1/providers/{id}/records/{record_id}/cite` | цитата (APA, MLA, Chicago, SIST 02) |
| GET | `/api/v1/providers/{id}/records/{record_id}/export` | экспорт (json, csv, bibtex, ris, dcndl) |
| GET | `/api/v1/thumbnails?url=...` | прокси обложек |
| POST | `/api/v1/harvest/jobs` | создать и запустить OAI-PMH задание |
| GET | `/api/v1/harvest/jobs` | список заданий харвестинга |
| GET | `/api/v1/harvest/jobs/{id}` | статус и прогресс задания |
| POST | `/api/v1/harvest/jobs/{id}/cancel` | отменить задание |
| POST | `/api/v1/harvest/jobs/{id}/retry` | повторить задание |

### Параметры поиска

- `q` — запрос; для парламентских источников ищет по тексту выступлений.
- `providers` — CSV ID (`kokkai,teikoku`); по умолчанию все.
- `mode` — `records` (по умолчанию) или `meetings` (заседания).
- `filters` — JSON. Общие: `house`, `meeting`, `speaker`, `speaker_group`,
  `from`, `until`, `session_from`, `session_to`. Kokkai: `speaker_role`,
  `closing`. Teikoku: `speaker_election`. NDL Search: `title`, `creator`,
  `subject`, `ndc`, `isbn`, `issn`, `material_type`. CRD: `crd_type`
  (`reference`/`manual`/`collection`/`profile`), `ndc`, `lib_group`, `from`,
  `until`.
- `page`, `page_size` (≤ 100), `sort`, `record_schema`.

Примеры:

```bash
# Выступления Национального парламента
curl 'http://localhost:8000/api/v1/search?q=桜&providers=kokkai&page_size=5'

# Заседания
curl 'http://localhost:8000/api/v1/search?q=予算&providers=kokkai&mode=meetings'

# Только по докладчику
curl -G 'http://localhost:8000/api/v1/search' \
  --data-urlencode 'providers=kokkai' \
  --data-urlencode 'filters={"speaker":["日野紗里亜"]}'

# Карточка выступления с полным текстом
curl 'http://localhost:8000/api/v1/providers/kokkai/records/122205367X00320261106_090'

# Стенограмма заседания
curl 'http://localhost:8000/api/v1/providers/kokkai/records/122215254X00120261005'

# Справочный кейс CRD
curl 'http://localhost:8000/api/v1/search?q=桜&providers=crd'

# Методические руководства CRD
curl -G 'http://localhost:8000/api/v1/search' \
  --data-urlencode 'q=桜' --data-urlencode 'providers=crd' \
  --data-urlencode 'filters={"crd_type":["manual"]}'

# Research Navi
curl 'http://localhost:8000/api/v1/search?q=桜&providers=rnavi'
```

## Модель записи

`Record` — общая для всех источников: `id`, `provider`, `record_type`,
`title`, `creators`, `issued`, `description`, `text`, `identifiers`,
`metadata`, `source_url`, `availability`.

- `record_type`: `bibliographic`, `parliament_speech`, `imperial_speech`,
  `parliament_meeting`, `imperial_meeting`, `reference_case`, `research_guide`,
  `special_collection`, `library_profile`.
- В результатах поиска `text` пустой, `description` — сниппет (≈280 символов).
  Полный текст отдаётся карточкой записи.
- `metadata` — поля источника в snake_case (`house`, `meeting`, `date`,
  `speaker_group`, `pdf_url`, `library`, …).

## Устройство

```
backend/app/
├── api/v1/            # HTTP-слой
├── core/              # конфиг, логи, ошибки, кэш
├── domain/models.py   # Record, SearchQuery, SearchResponse, …
├── providers/
│   ├── base.py        # SPI SourceProvider
│   ├── registry.py    # ProviderRegistry
│   ├── ndl_search/    # SRU + DC-NDL парсер
│   ├── parliament/    # общий адаптер Kokkai/Teikoku
│   ├── kokkai/
│   ├── teikoku/
│   └── crd/           # CRD + Research Navi
├── services/          # поиск, дедуп, ранжирование, обложки, цитаты, экспорт
└── transport/         # HTTP-клиент, circuit breaker, пул парсинга
```

Новый источник = пакет `app/providers/<name>/` с подклассом `SourceProvider`
и регистрация в `lifespan`. Остальной код о формате источника не знает.

## Ограничения источников

| Источник | Максимум за запрос | Особенности |
|---|---|---|
| NDL Search | 500 записей | глубокие страницы недоступны, выдаётся предупреждение |
| Kokkai / Teikoku `speech`, `meeting_list` | 100 | условия запроса ≤ 2000 байт |
| Kokkai / Teikoku `meeting` (стенограмма) | 10 | большой объём ответа |
| Teikoku | — | только 1890–1947; нет `speakerRole` и `closing` |
| CRD | 500 записей | ошибки приходят с HTTP 200 (`results_cd=1`); только некоммерческое использование |
| Research Navi | 500 записей | всегда `lib-id=1110001` |

## Веб-интерфейс

`visualization/` — React 18 + Vite + TypeScript (strict). Все экраны работают
поверх REST API, демо-данных в коде нет.

```bash
docker compose up --build
# UI: http://localhost:5173  (nginx раздаёт dist и проксирует /api на api:8000)
```

Режим разработки с hot reload (Node не нужен на хосте — всё в контейнере):

```bash
docker compose up dev
# UI: http://localhost:5174, исходники смонтированы, правки применяются сразу
```

`node_modules` в dev-сервисе закрывается анонимным томом: хостовые бинарники
esbuild/swc с другой платформы ломают Vite внутри контейнера. Цель прокси
задаётся `VITE_API_TARGET` (в compose — `http://api:8000`).

Без Docker, локальным Node:

```bash
cd visualization && npm ci && npm run dev   # http://localhost:5173
```

Vite проксирует `/api` на `http://localhost:8000` (в контейнере — на сервис
`api`; переопределяется `VITE_API_TARGET`), поэтому запросы same-origin и CORS
не мешает. Адрес API для собранного бандла задаётся `VITE_API_BASE`; по
умолчанию — относительный `/api/v1`.

| Экран | Источник данных |
|---|---|
| Поиск | `GET /search` с debounce 400 мс, фасеты из ответа, пагинация |
| Цифровые коллекции | тот же `GET /search`, но только `providers=ndl_search` и фильтр `availability=online` (`?scope=digital`) |
| Расширенный поиск | формы в `filters` (`title`, `creator`, `ndc`, `isbn`, `issn`, `dpid`) |
| Карточка записи | `GET /providers/{id}/records/{id}` + цитирование и экспорт |
| Парламент | `GET /search?providers=kokkai|teikoku&mode=records|meetings`; вкладка — в адресе (`?kind=imperial`) |
| Справочная база | `providers=crd` и `providers=rnavi`; вкладка — в адресе (`?tab=guides`) |
| Синхронизация | `GET/POST /harvest/jobs`, cancel/retry, автоопрос активных заданий |
| Настройки | `GET /providers` (возможности и лицензии) |
| Мобильные экраны | тот же API, вёрстка 390 × 844 |

Каждый пункт бокового меню открывает свой раздел и отражается в адресе —
`?scope=digital`, `?screen=parliament&kind=imperial`, `?screen=reference&tab=guides`.
Счётчиков записей в меню нет: до первого запроса реальных чисел не существует.
Фавикон (`public/favicon.ico`, `favicon-32.png`, `apple-touch-icon.png`) — тот же
знак `塾`, что в шапке приложения.

Клиентское состояние живёт в `localStorage`: избранное (`koda:favorites` —
звезда в карточке и панель в шапке, переживает перезагрузку), настройки
интерфейса (`koda:ui-settings` — транслитерация, плотные карточки, размер
страницы), тема (`koda:theme` — `light`/`dark`; без записи берётся из
`prefers-color-scheme`, переключатель есть в шапке и в настройках) и шаблон
расширенного поиска (`koda:advanced-template`). Бэкенд об этом не знает:
аккаунтов и синхронизации закладок в этой версии нет.

Проверка типов и сборка: `npx tsc --noEmit`, `npm run build`. Кнопки без
`onClick` (признак недоделанного прототипа) ищет
`python3 scripts/find_dead_buttons.py`.

## Тесты

```bash
cd backend && pytest -q        # 245 тест
```

Юнит и интеграционные тесты идут на фикстурах из `tests/fixtures/`, сетевых
вызовов не делают. Покрыты парсинг всех источников, кэш (попадание/промах/TTL,
короткий TTL для ответа с ошибкой источника, single-flight одновременных
запросов), retry на 429/5xx, circuit breaker, backpressure (переполнение очереди
источника, отказ при перегрузке API), границы пагинации, дедупликация и
ранжирование, экспорт и цитирование, OAI-PMH (resumptionToken, cancel/retry,
лимиты заданий и их очистка), админ-эндпоинты под токеном, санитайзинг HTML и
SSRF.

### Нагрузка и профиль

```bash
python3 scripts/loadtest.py --requests 1000 --concurrency 50 --skip-cold \
    --json docs/load-report-final.json
python3 scripts/measure_cpu.py 1000 10          # CPU сервера против клиента
python3 scripts/check_workers_harvest.py        # целостность /harvest при >1 воркере
```

Результаты и разбор — [docs/load-report.md](docs/load-report.md).

## Развёртывание на проде

Односерверный контур: Docker Compose + nginx на хосте с сертификатом Certbot.
Домен по умолчанию — `openlitera.ru` (другой задаётся `--domain`).
Репозиторий: [github.com/rev-r02/openlitera](https://github.com/rev-r02/openlitera),
публичный, рабочая ветка — `main`.

Всё делает `deploy/deploy.sh` (запускать от root):

```bash
# из клона репозитория (домен openlitera.ru подставляется сам)
git clone https://github.com/rev-r02/openlitera.git
cd openlitera
sudo deploy/deploy.sh

# либо скрипт скачивается из репозитория и сам его клонирует
curl -fsSL https://raw.githubusercontent.com/rev-r02/openlitera/main/deploy/deploy.sh \
  | sudo bash -s -- --repo-url https://github.com/rev-r02/openlitera.git
```

Обновление на том же сервере — повторный запуск: код обновляется
`git fetch` + `git reset --hard origin/main`, а данные в `<каталог>/data`
и админ-токен в `.env.prod` сохраняются:

```bash
cd /opt/ndl-research && sudo deploy/deploy.sh
```

Сертификат Certbot ожидается в `/etc/letsencrypt/live/openlitera.ru/`
(`fullchain.pem` и `privkey.pem`) и должен быть выпущен на оба имени —
`openlitera.ru` и `www.openlitera.ru`: оба обслуживает один server-блок nginx,
приложение доступно по `https://openlitera.ru` и `https://www.openlitera.ru`.

Что происходит:

1. код берётся из git: каталог клонируется (`--repo-url`, `--branch`) или
   обновляется `git fetch` + `git reset --hard origin/<ветка>` (локальные
   правки в клоне теряются — они и не должны жить на проде);
2. создаётся `.env.prod` (chmod 600) с `NDL_DOMAIN`, `NDL_WEB_PORT`,
   `NDL_DATA_DIR` и сгенерированным `NDL_ADMIN_TOKEN`; при повторном запуске
   токен сохраняется;
3. создаются каталоги данных и поднимаются сервисы из
   `docker-compose.prod.yml`: `api`, `web`, `redis`;
4. ставится конфиг nginx (`/etc/nginx/sites-available/ndl-research.conf` из
   `deploy/nginx.conf.template`): `server_name <домен> www.<домен>`, TLS
   сертификатом Certbot, HSTS, прокси на
   `http://127.0.0.1:8080`; nginx проверяется `nginx -t`, прежний конфиг
   сохраняется рядом;
5. создаётся хук Certbot (`/etc/letsencrypt/renewal-hooks/deploy/`), чтобы
   продление сертификата перечитывало nginx.

Опции: `--domain`, `--dir`, `--data-dir`, `--web-port`, `--skip-nginx`, `--help`.

Данные переживают перезапуск контейнеров:

| Данные | Где | Настройка |
|---|---|---|
| Кэш ответов API | `${NDL_DATA_DIR}/redis` (Redis AOF: `appendonly yes`, `appendfsync everysec`) | `NDL_REDIS_URL` |
| Задания харвестинга | `${NDL_DATA_DIR}/harvest/harvest.db` (SQLite) | `NDL_HARVEST_DB` |

Каталог данных по умолчанию — `<каталог проекта>/data`; в `docker-compose.yml`
(разработка) он тот же. Задания, не завершившиеся на момент остановки сервиса,
поднимаются со статусом `failed` и пометкой «Задание прервано перезапуском
сервиса»: resumptionToken не сохраняется, поэтому выгрузку нужно запустить
заново (`retry` на экране «Синхронизация»).

Бэкап — это копия каталога данных: `tar czf ndl-data.tgz <каталог>/data`.

## Безопасность

- **Санитайзинг HTML.** `description` из NDL Search приходит с разметкой
  (`<p>`, `<br>`); поле проходит bleach (`app/services/normalize.py`) до отдачи
  клиенту и до записи в кэш. Разрешены только теги форматирования, атрибуты
  срезаются целиком — основной вектор XSS (`onerror`, `href="javascript:"`).
  Проверка стоит ~1 мс на запись и только на промахе кэша.
- **SSRF.** Прокси обложек пускает только `https` и только хосты из
  `thumbnail_allowed_hosts`; проверка схемы и хоста выполняется до обращения в
  сеть, запрещённый хост даёт HTTP 400. `follow_redirects=False` — allowlist
  нельзя обойти 302-ответом источника.
- **Лимиты.** `page_size ≤ 100`, бюджет кросс-поиска 8 с, размер ответа обложки
  ограничен. Задания харвестинга нормируются `harvest_max_jobs` (вытеснение
  старых завершённых), `harvest_max_concurrent`, `harvest_max_records` (обрезка
  задания с `truncated: true`) и `harvest_job_ttl`. Одновременных запросов API
  не больше `max_concurrent_requests` — сверх этого отдаётся 503 с `Retry-After`,
  а не бесконечная очередь; очередь каждого источника тоже ограничена
  (`RateLimiter(max_waiters=25)`, переполнение даёт честную ошибку источника
  вместо таймаута).
- **Админ-эндпоинты.** `/api/v1/harvest/*` и `/api/v1/admin/*` закрыты
  заголовком `X-Admin-Token` (значение — `NDL_ADMIN_TOKEN`); при пустом токене
  доступны всем, поэтому в проде переменную задавать обязательно. Фронт шлёт
  этот заголовок только на админские пути и хранит токен лишь в `localStorage`
  браузера (`koda:admin-token`).
- **Зависимости.** bandit: 0 High/Medium. pip-audit по 27 пакетам образа:
  уязвимостей нет.

## Статус

- M0–M2 — каркас, NDL Search, карточка, holdings, прокси обложек — готово.
- M3 — Kokkai и Teikoku: поиск выступлений, заседания, карточки — готово.
- M4 — CRD и Research Navi: кейсы, руководства, коллекции, профили — готово.
- M5 — кросс-поиск: нормализация, дедупликация (id/ISBN/ISSN/DOI/JPNO,
  нечёткая по title+creator+year), ранжирование, синтетические фасеты,
  локальные фильтры (`provider`, `type`, `availability`, `year`) — готово.
- M6 — экспорт (JSON, CSV, BibTeX, RIS, DC-NDL XML) и цитирование
  (APA, MLA, Chicago, SIST 02) — готово.
- M7 — OAI-PMH: клиент NDL Search (Identify, ListRecords, GetRecord, ListSets),
  сервис харвестинга с заданиями, прогрессом, cancel/retry — готово.
- M8 — нагрузочные тесты, безопасность, документация — готово.
  p95 кросс-поиска 1.7–2.3 с (норма ≤3 с), p95 карточки из кэша 12.8 мс
  (норма ≤150 мс), p95 обложки 60.7 мс (норма ≤200 мс), 0 ошибок под нагрузкой.
  Ограничение ≥100 RPS не подтверждено на стенде из-за нехватки vCPU (2 вместо
  4): расчётно 176 RPS на ядро.
- UI — все девять экранов переведены с демо-данных на живой API; добавлен
  сервис `web` (nginx) в `docker-compose.yml`; каждый пункт меню открывает свой
  раздел (отражается в адресе), добавлен фавикон.
- Прод — `deploy/deploy.sh` (git + compose + nginx с сертификатом Certbot),
  данные на хосте: Redis с AOF и SQLite с заданиями харвестинга.

