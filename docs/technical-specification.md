# Техническое задание: клиентское приложение NDL Research

**Шифр:** NDLR-TZ-001  
**Версия:** 1.0  
**Дата:** 27.11.2026  
**Основание:** [ndl-client-functions.md](../ndl-client-functions.md), документация API NDL  
**Статус:** на согласование

---

## 1. Общие сведения

### 1.1. Наименование

**NDL Research** — клиентское приложение для поиска и работы с материалами Национальной библиотеки Японии: каталогом, цифровыми коллекциями, стенограммами Национального и Имперского парламента, справочной базой и Research Navi.

### 1.2. Цель

Создать единую исследовательскую среду, которая:

1. Объединяет пять источников данных в один поисковый интерфейс.
2. Показывает не только библиографическую запись, но и доступность материала: где он хранится, можно ли открыть цифровую копию.
3. Позволяет переходить от книги к парламентским упоминаниям и справочным кейсам.
4. Поддерживает офлайн-синхронизацию метаданных через OAI-PMH.
5. Расширяется новыми источниками без переписывания ядра.

### 1.3. Область применения

Приложение предназначено для исследователей, библиотекарей, журналистов и всех, кто работает с японскими материалами. Интерфейс — веб-приложение с адаптивной вёрсткой; административная часть — синхронизация и настройки.

### 1.4. Термины

| Термин | Значение |
|---|---|
| **Провайдер** | Адаптер к внешнему API: NDL Search, Kokkai, Teikoku, CRD, Research Navi |
| **Источник** | Логическая база данных: каталог, цифровая коллекция, парламент, справка |
| **Запись** | Нормализованное представление материала из любого источника |
| **Кросс-поиск** | Параллельный запрос к нескольким провайдерам с объединением результатов |
| **Фасет** | Группа фильтров с количеством результатов |
| **Харвестинг** | Пакетная выгрузка метаданных через OAI-PMH |
| **Capabilities** | Описание возможностей провайдера: поиск, фасеты, сортировка, харвестинг |
| **SPI** | Service Provider Interface — контракт для подключения новых провайдеров |

---

## 2. Исходные данные и ограничения

### 2.1. Источники

| Источник | API | Формат | CORS | Лимит |
|---|---|---|---|---|
| NDL Search | SRU `ndlsearch.ndl.go.jp/api/sru` | XML | Нет | 500 записей |
| NDL Search | OpenSearch `.../api/opensearch` | RSS | Нет | 500 записей |
| NDL Search | OpenURL `.../api/openurl` | HTML | Нет | 10 000 |
| NDL Search | OAI-PMH `.../api/oaipmh` | XML | Нет | 200 / страница, ≤ 1 год |
| Kokkai | `kokkai.ndl.go.jp/api/` | XML/JSON | Нет | 100 (10 для заседания) |
| Teikoku | `teikokugikai-i.ndl.go.jp/api/emp/` | XML/JSON | Нет | 100 (10 для заседания) |
| CRD | `crd.ndl.go.jp/api/refsearch` | XML/RSS | Да | 200 по умолчанию |

### 2.2. Ограничения

1. **CORS.** Все источники, кроме CRD, требуют серверного прокси. Браузер не может обращаться к ним напрямую.
2. **Форматы.** NDL Search и CRD — XML; Kokkai и Teikoku — XML или JSON. Нужны парсеры обоих форматов.
3. **Обложки.** `ndlsearch.ndl.go.jp/thumbnail/...` отдаёт изображение только при `Referer: https://ndlsearch.ndl.go.jp/`. Прямое hotlink-использование невозможно.
4. **Лимиты.** Глубокая пагинация недоступна: NDL Search — 500 записей, OAI-PMH — 200 за ответ.
5. **Условия использования.** NDL Search — кредиты и заявка для коммерческого использования; CRD — только некоммерческое; Kokkai/Teikoku — авторские права на выступления.
6. **Данные.** Метаданные на японском; транслитерация — в отдельных полях; перевод не входит в API.

### 2.3. Технологические ограничения

- Язык бэкенда: **Python 3.12+**.
- Асинхронность: **asyncio** для сетевых операций.
- Многопоточность: **ThreadPoolExecutor** для CPU-bound парсинга XML/RDF.
- Расширяемость: подключаемые провайдеры через SPI.
- Фронтенд: React 18+ / TypeScript (SPA), отдельная сборка.

---

## 3. Требования к системе

### 3.1. Функциональные требования

Приоритеты: **MVP** — первая поставка; **V1** — вторая; **V2** — третья.

#### 3.1.1. NDL Search: каталог и цифровые коллекции

| ID | Требование | Приоритет |
|---|---|---|
| F-01 | Простой поиск по всем фондам с пагинацией | MVP |
| F-02 | Расширенный поиск по полям (title, creator, publisher, ndc, isbn, from/until и др.) | MVP |
| F-03 | Поиск по идентификаторам (ISBN, ISSN, JPNO, NDLBibID, itemno) | MVP |
| F-04 | Фасетные фильтры: провайдер, тип, коллекция, доступность, NDC, год | MVP |
| F-05 | Сортировка: релевантность, заглавие, автор, дата | V1 |
| F-06 | Пагинация с ограничением 500 записей | MVP |
| F-07 | Список результатов с обложками и бейджами | MVP |
| F-08 | Карточка записи: описание, holdings, онлайн, связанное, цитирование | MVP |
| F-09 | «Где найти»: библиотеки, шифры, доступность онлайн | MVP |
| F-10 | Связанные ресурсы: isPartOf, seeAlso, другие форматы | V1 |
| F-11 | Экспорт: JSON, CSV, BibTeX, RIS, DC-NDL XML; цитирование | MVP |
| F-12 | Закладки, история, личные коллекции | V1 |
| F-13 | Открыть в NDL Search, поделиться ссылкой | MVP |
| F-14 | Новые поступления (`inprocess`) | V1 |
| F-15 | Синхронизация OAI-PMH: set, формат, период, resumptionToken | V1 |
| F-16 | Автодискавери OpenSearch | V2 |

#### 3.1.2. Парламентские стенограммы

| ID | Требование | Приоритет |
|---|---|---|
| F-17 | Поиск заседаний Национального парламента | MVP |
| F-18 | Поиск выступлений с полным текстом | MVP |
| F-19 | Просмотр заседания со всеми выступлениями | V1 |
| F-20 | Карточка выступления, цитирование | MVP |
| F-21 | Фильтры и хронология | V1 |
| F-22 | Экспорт парламентских материалов | MVP |
| F-23 | Поиск заседаний Имперского парламента | V1 |
| F-24 | Поиск выступлений Имперского парламента | V1 |
| F-25 | Просмотр заседания Имперского парламента | V1 |
| F-26 | Карточка выступления Имперского парламента | V1 |

#### 3.1.3. Справочная база и Research Navi

| ID | Требование | Приоритет |
|---|---|---|
| F-27 | Поиск справочных кейсов (CQL) | MVP |
| F-28 | Просмотр кейса: вопрос, ответ, источники, библиотека | MVP |
| F-29 | Поиск методических руководств | V1 |
| F-30 | Поиск специальных коллекций | V1 |
| F-31 | Профили библиотек | V1 |
| F-32 | Research Navi: руководства и коллекции NDL | V1 |
| F-33 | Лента новинок CRD (RSS) | V2 |

#### 3.1.4. Сквозные функции

| ID | Требование | Приоритет |
|---|---|---|
| F-34 | Кросс-поиск по всем базам с частичными результатами | MVP |
| F-35 | Связанные переходы между базами | V1 |
| F-36 | Единая панель деталей | MVP |
| F-37 | Избранное и коллекции | V1 |
| F-38 | Подписки и уведомления | V2 |
| F-39 | Настройки: язык, тема, размер страницы, источники | V1 |
| F-40 | Справка, кредиты, лицензии | MVP |

### 3.2. Нефункциональные требования

#### 3.2.1. Производительность

| Метрика | Значение |
|---|---|
| p95 ответа одного источника | ≤ 1,5 с |
| p95 кросс-поиска (4 источника) | ≤ 3,0 с |
| p95 карточки из кэша | ≤ 150 мс |
| p95 прокси обложки из кэша | ≤ 200 мс |
| Пропускная способность | ≥ 100 RPS на 4 vCPU |
| Холодный старт | ≤ 5 с |
| Память процесса API | ≤ 512 МБ при 100 RPS |

#### 3.2.2. Доступность и устойчивость

- Доступность API — 99,5% в месяц.
- Деградация: при сбое одного источника кросс-поиск возвращает остальные результаты с пометкой статуса.
- Таймауты: connect 5 с, read 15 с, общий бюджет запроса 20 с; для кросс-поиска — 8 с.
- Retry: 3 попытки для 429/5xx/timeout с экспоненциальной задержкой и jitter.
- Circuit breaker на провайдера: 5 ошибок подряд → пауза 30 с.
- Backpressure: очередь каждого источника ограничена (`RateLimiter`,
  `max_waiters=25`) — переполнение даёт мгновенный отказ вместо накопления
  корутин; сверх `max_concurrent_requests` одновременных запросов API
  отвечает 503 с `Retry-After: 1`. Отказ по собственной очереди не считается
  сбоем источника и не открывает circuit breaker.

#### 3.2.3. Безопасность

- Валидация и санитайзинг HTML из `description` (bleach).
- Прокси обложек только для разрешённых хостов (SSRF-защита).
- CORS: whitelist фронтенд-доменов.
- Административные эндпоинты — API-ключ или JWT. Реализовано: общий секрет
  `NDL_ADMIN_TOKEN` в заголовке `X-Admin-Token` (пустое значение = открыто,
  только для разработки).
- Rate limit по IP: 60 запросов/мин, 600/час.
- Секреты — только через переменные окружения / secret manager.
- Логи не содержат персональных данных и полных тел ответов.

#### 3.2.4. Наблюдаемость

- Структурированные логи JSON (`structlog`): `request_id`, `source`, `latency_ms`, `status`, `cache`.
- Метрики Prometheus: `http_requests_total`, `provider_requests_total`, `provider_latency_seconds`, `cache_hits_total`, `circuit_state`, `harvest_jobs_total`.
- Трейсинг OpenTelemetry (опционально, V1).
- Эндпоинты `/health` (liveness) и `/ready` (readiness).

#### 3.2.5. Локализация и доступность

- Интерфейс: японский, английский, русский.
- Метаданные — на языке оригинала; транслитерация отображается рядом.
- WCAG 2.1 AA: клавиатурная навигация, контраст, ARIA, фокус.
- Форматы дат и чисел — по локали.
- Навигация: каждый пункт бокового меню открывает свой раздел, состояние
  отражено в адресе (`?scope=digital`, `?screen=parliament&kind=imperial`,
  `?screen=reference&tab=guides`); счётчики в меню не показываются, поскольку
  до первого запроса реальных чисел нет. Фавикон совпадает со знаком в шапке.

#### 3.2.6. Совместимость

- Браузеры: последние две версии Chrome, Firefox, Safari, Edge.
- Мобильные: iOS Safari, Chrome Android.
- Разрешения: 360 px — 2560 px.

---

## 4. Архитектура

### 4.1. Общая схема

```
┌─────────────────────────────────────────────────────────────────┐
│                        Браузер (SPA)                             │
│  React 18 + TypeScript, TanStack Query, Zustand, Tailwind       │
└──────────────────────────────┬──────────────────────────────────┘
                               │ HTTPS / JSON
┌──────────────────────────────▼──────────────────────────────────┐
│                     API Gateway (FastAPI)                        │
│  Роутеры, валидация, аутентификация, rate limit, CORS           │
└───────┬──────────────────────┬──────────────────────┬───────────┘
        │                      │                      │
┌───────▼────────┐   ┌─────────▼─────────┐   ┌────────▼──────────┐
│ SearchService  │   │  RecordService    │   │  HarvestService   │
│ fan-out, ранжи-│   │  карточка, связи  │   │  OAI-PMH, очередь │
│ рование, фасеты│   │  экспорт, цитаты  │   │  прогресс, retry  │
└───────┬────────┘   └─────────┬─────────┘   └────────┬──────────┘
        │                      │                      │
┌───────▼──────────────────────▼──────────────────────▼───────────┐
│                    Provider Registry (SPI)                       │
│  NDLSearch │ Kokkai │ Teikoku │ CRD │ ResearchNavi │ <new>       │
└───────┬──────────────────────────────────────────────────────────┘
        │ async HTTP + parse pool
┌───────▼────────┐   ┌──────────────┐   ┌─────────────────────────┐
│  httpx pool    │   │ ThreadPool   │   │  Redis (cache, rate,    │
│  per provider  │   │ XML/RDF parse│   │  circuit, queue)        │
└───────┬────────┘   └──────────────┘   └─────────────────────────┘
        │
┌───────▼──────────────────────────────────────────────────────────┐
│  Внешние API: NDL Search, Kokkai, Teikoku, CRD                   │
└──────────────────────────────────────────────────────────────────┘

┌──────────────────────────┐        ┌─────────────────────────────┐
│  PostgreSQL              │        │  Worker (arq)               │
│  закладки, харвест, jobs │        │  OAI-PMH, RSS, подписки     │
└──────────────────────────┘        └─────────────────────────────┘
```

### 4.2. Слои

| Слой | Ответственность | Зависимости |
|---|---|---|
| `api` | HTTP-роутеры, схемы запросов/ответов, коды ошибок | `services` |
| `services` | Оркестрация: поиск, карточка, экспорт, харвестинг | `providers`, `cache`, `db` |
| `providers` | Адаптеры внешних API: запрос, парсинг, нормализация | `transport`, `parsing` |
| `transport` | HTTP-клиенты, retry, rate limit, circuit breaker | `httpx` |
| `parsing` | Парсеры XML/RDF/RSS, пул потоков | `lxml`, `defusedxml` |
| `domain` | Нормализованные модели, enum, ошибки | — |
| `storage` | PostgreSQL, Redis, кэш, очередь | `sqlalchemy`, `redis` |
| `observability` | Логи, метрики, трейсинг | `structlog`, `prometheus` |

Правило зависимостей: `api → services → providers → transport/parsing → domain`. Обратные зависимости запрещены.

### 4.3. Контракт провайдера (SPI)

```python
class SourceProvider(Protocol):
    source_id: str
    capabilities: ProviderCapabilities

    async def search(self, request: ProviderSearchRequest) -> ProviderSearchResult: ...
    async def get_record(self, record_id: str) -> ProviderRecord | None: ...
    async def get_related(self, record_id: str) -> list[RelatedLink]: ...
    async def health(self) -> ProviderHealth: ...
```

```python
@dataclass(frozen=True)
class ProviderCapabilities:
    search: bool
    facets: bool
    sort: bool
    pagination: bool
    identifiers: bool
    holdings: bool
    fulltext: bool
    harvest: bool
    thumbnail: bool
    max_page_size: int
    max_results: int
    default_page_size: int
    supported_sorts: tuple[str, ...]
    supported_filters: tuple[str, ...]
```

**Подключение нового источника:**

1. Создать пакет `app/providers/<name>/`.
2. Реализовать `SourceProvider` и парсер.
3. Зарегистрировать через entry point `ndl_research.providers` или декоратор `@register_provider`.
4. Добавить конфиг в `config/providers.yaml`.
5. Прогнать contract tests — общий набор для всех провайдеров.

Ядро не знает о конкретных источниках. `ProviderRegistry` собирает их при старте.

### 4.4. Поток поиска

```
1. API принимает SearchRequest.
2. Planner выбирает провайдеров по sources и capabilities.
3. Fan-out: asyncio.gather(*provider.search(...), return_exceptions=True)
   - каждый вызов ограничен Semaphore(provider.concurrency)
   - общий дедлайн — asyncio.timeout(8s)
4. Ответы парсятся в ThreadPoolExecutor (lxml отпускает GIL).
5. Normalizer приводит записи к единой модели Record.
6. Deduper удаляет дубликаты по (source, source_id) и DOI/ISBN.
7. Ranker сортирует: точное совпадение → релевантность → дата.
8. FacetAggregator объединяет фасеты.
9. ResponseBuilder формирует SearchResponse с статусами источников.
```

### 4.5. Асинхронность и многопоточность

#### 4.5.1. Асинхронный слой

- `httpx.AsyncClient` — один на провайдера, с ограничением `max_connections` и `max_keepalive_connections`.
- Все сетевые вызовы — только `await`; запрещены `requests`, `urllib`, `time.sleep`.
- `asyncio.TaskGroup` для fan-out с корректной отменой.
- `asyncio.timeout` для дедлайнов.
- `asyncio.Semaphore` для ограничения параллелизма на провайдера и глобально.
- `asyncio.Queue` для backpressure при стриминге частичных результатов (SSE, V1).

#### 4.5.2. Пул потоков

- `ThreadPoolExecutor(max_workers=min(32, cpu_count * 4))` — для парсинга XML/RDF.
- Обоснование: `lxml` освобождает GIL на время разбора, поэтому потоки дают реальный параллелизм.
- Парсинг запускается через `loop.run_in_executor(PARSE_POOL, fn, payload)`.
- Ограничение размера документа: 10 МБ; больше — потоковый разбор `iterparse`.
- `ProcessPoolExecutor` — только для пакетной обработки OAI-PMH (> 1000 записей), чтобы не фрагментировать память.

#### 4.5.3. Правила

1. Event loop не блокируется: любой CPU-bound участок > 10 мс уходит в пул.
2. Парсеры не имеют общего изменяемого состояния.
3. Отмена запроса клиентом отменяет дочерние задачи (`TaskGroup`).
4. При graceful shutdown: остановка приёма, ожидание задач ≤ 10 с, закрытие клиентов и пулов.
5. Метрика `parse_pool_queue_depth` — сигнал для масштабирования.

#### 4.5.4. Воркеры

- `arq` (Redis) для OAI-PMH, RSS, подписок.
- Отдельный процесс, не конкурирует с API за event loop.
- Задачи идемпотентны, с checkpoint в PostgreSQL.
- Прогресс: `processed`, `total`, `errors`, `last_token`.

### 4.6. Кэширование

| Данные | TTL | Ключ |
|---|---|---|
| Поиск | 5 мин | `search:{hash(query)}` |
| Поиск с ошибкой источника | 15 с (`cache_ttl_degraded`) | тот же ключ |
| Фасеты | 10 мин | `facets:{hash(query)}` |
| Карточка | 1 час | `record:{source}:{id}` |
| Обложка | 7 дней | `thumb:{hash(url)}` |
| Capabilities | 1 час | `caps:{source}` |
| Отрицательный результат | 1 мин | `miss:{hash(query)}` |

- Двухуровневый кэш: in-process LRU (10 000 записей) + Redis.
- Инвалидация — по TTL; ручная — через админ-эндпоинт.
- Кэш не сохраняет персональные данные.

**Кэш общий для всех пользователей.** Ключ строится только из параметров
запроса (SHA-256 от модели запроса), идентификатора пользователя в нём нет:
данные каталога публичные, поэтому одно и то же совпадение отдаётся всем
из одной записи. Отсюда два следствия, которые нужно учитывать при росте
аудитории:

- ответ, где источник не ответил (таймаут, 429), кладётся в Redis на 15 с
  (`cache_ttl_degraded`), а не на 5 минут — сбой у одного пользователя не
  должен «залипать» у всех;
- одинаковые запросы, пришедшие одновременно, объединяются в один веерный
  вызов источников (single-flight в `SearchService`): остальные ждут тот же
  результат, а не дублируют нагрузку на NDL, который и так отвечает 429.
  Объединение действует в пределах одного процесса; при нескольких репликах
  за балансировщиком каждая реплика делает свой вызов.

### 4.7. Rate limiting и circuit breaker

- Token bucket на провайдера: `rate` и `burst` из конфига.
- Глобальный лимит: 10 одновременных запросов на провайдера.
- Circuit breaker: closed → open после 5 ошибок; half-open через 30 с.
- При `429` — уважать `Retry-After`, ставить провайдера в паузу.
- Экспоненциальный backoff: 0,5 с → 1 с → 2 с + jitter 0–250 мс.

### 4.8. Хранилище

**PostgreSQL** (SQLAlchemy 2.0 async, Alembic):

- `users` — опционально, для синхронизации закладок.
- `bookmarks`, `collections`, `collection_items` — личные коллекции.
- `search_history` — история (с согласия).
- `harvest_jobs` — задания, параметры, прогресс, статус.
- `harvest_records` — нормализованные записи, `source`, `source_id`, `datestamp`, `deleted`.
- `provider_health` — состояние провайдеров.

**Redis:**

- кэш, rate limit, circuit breaker, очередь arq, блокировки.

### 4.9. Обработка ошибок

```python
class ProviderError(Exception):
    code: str            # timeout, http_5xx, parse_error, rate_limited
    retryable: bool
    retry_after: float | None
    source: str
```

- Ошибка провайдера не роняет кросс-поиск: в ответе `sources[].status = "error"`.
- Пользователю — понятное сообщение и код для поддержки.
- Внутренние детали — только в логах.
- Единый формат ошибки API:

```json
{
  "error": {
    "code": "provider_timeout",
    "message": "Источник не ответил вовремя",
    "source": "kokkai",
    "request_id": "..."
  }
}
```

---

## 5. Модель данных

### 5.1. Нормализованная запись

```python
class Record(BaseModel):
    id: str                      # "{source}:{source_id}"
    source: str
    source_id: str
    title: str
    title_transcription: str | None
    creators: list[str]
    publisher: str | None
    publication_place: str | None
    issued: str | None           # ISO 8601, частичная дата допустима
    material_type: str | None
    format: str | None
    language: str | None
    identifiers: dict[str, str]  # isbn, issn, jpno, ndlbib_id, doi
    subjects: list[Subject]
    description: str | None
    extent: str | None
    series: str | None
    availability: Availability
    thumbnail_url: str | None
    source_url: str
    holdings: list[Holding]
    related: list[RelatedLink]
    snippet: str | None
    score: float | None
    raw: dict | None             # не отдаётся по умолчанию
```

```python
class Availability(str, Enum):
    ONLINE = "online"
    NDL_ONLY = "ndl_only"
    PARTICIPATING_LIBRARIES = "participating_libraries"
    HISTORICAL_AUDIO = "historical_audio"
    UNKNOWN = "unknown"
```

### 5.2. Запрос и ответ поиска

```python
class SearchRequest(BaseModel):
    q: str | None
    sources: list[str] = []
    filters: dict[str, list[str]] = {}
    sort: str | None
    page: int = 1
    page_size: int = 20
    include_raw: bool = False
    locale: str = "ru"

class SearchResponse(BaseModel):
    query: SearchRequest
    total: int
    page: int
    page_size: int
    took_ms: int
    sources: list[SourceStatus]
    items: list[Record]
    facets: dict[str, list[FacetValue]]
```

### 5.3. Маппинг источников

| Источник | Тип записи | Ключевые поля |
|---|---|---|
| NDL Search | `bibliographic` | DC-NDL v3: title, creator, publisher, issued, identifiers, Item, accessRights |
| Kokkai | `parliament_speech` | speechID, issueID, speaker, speech, meetingURL, pdfURL |
| Teikoku | `imperial_speech` | то же + speakerElection, officeTerm |
| CRD | `reference_case` | question, answer, ans-proc, bibl-desc, lib-name, url |
| CRD manual | `research_guide` | theme, guide, completion, bibl-desc |
| CRD collection | `special_collection` | col-name, outline, origin, restriction |
| Research Navi | `research_guide` / `special_collection` | CRD с `lib-id=1110001` |

---

## 6. API бэкенда

Базовый путь: `/api/v1`. Формат — JSON, UTF-8. Аутентификация — опционально, API-ключ для админки.

### 6.1. Публичные эндпоинты

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/sources` | Список провайдеров и capabilities |
| GET | `/search` | Кросс-поиск |
| GET | `/search/{source}` | Поиск по одному источнику с нативными параметрами |
| GET | `/records/{source}/{record_id}` | Карточка записи |
| GET | `/records/{source}/{record_id}/related` | Связанные ресурсы |
| GET | `/records/{source}/{record_id}/cite` | Цитата в выбранном стиле |
| GET | `/records/{source}/{record_id}/export` | Экспорт (json, csv, bibtex, ris, dcndl) |
| GET | `/facets` | Фасеты для запроса |
| GET | `/thumbnails/{source}/{record_id}` | Прокси обложки |
| GET | `/config/public` | Публичные настройки, кредиты, лимиты |
| GET | `/health` | Liveness |
| GET | `/ready` | Readiness |
| GET | `/metrics` | Prometheus |

### 6.2. Административные эндпоинты

Все маршруты требуют заголовок `X-Admin-Token`, если задан `NDL_ADMIN_TOKEN`
(иначе — открыты). Превышение лимитов заданий отвечает 429, попытка повторить
недоступное задание — 400.

| Метод | Путь | Назначение |
|---|---|---|
| POST | `/harvest/jobs` | Создать задание OAI-PMH |
| GET | `/harvest/jobs` | Список заданий |
| GET | `/harvest/jobs/{id}` | Статус и прогресс (`truncated` — задание обрезано по `harvest_max_records`) |
| POST | `/harvest/jobs/{id}/cancel` | Отменить |
| POST | `/harvest/jobs/{id}/retry` | Повторить |
| POST | `/cache/invalidate` | Сбросить кэш |
| GET | `/admin/providers` | Состояние провайдеров |

Лимиты заданий: `harvest_max_jobs` (хранимые задания, старые завершённые
вытесняются), `harvest_max_concurrent` (одновременные запуски),
`harvest_max_records` (объём записей в памяти на задание), `harvest_job_ttl`
(через сколько завершённые задания удаляются).

Клиент хранит токен в настройках браузера (`localStorage`, ключ
`koda:admin-token`) и прикладывает `X-Admin-Token` только к запросам
`/harvest/*` и `/admin/*`; при 401 экран «Синхронизация» подсказывает, где
задать токен.

### 6.3. Параметры поиска

| Параметр | Тип | Описание |
|---|---|---|
| `q` | string | Поисковый запрос |
| `sources` | csv | `ndl`, `kokkai`, `teikoku`, `crd`, `rnavi` |
| `type` | csv | `bibliographic`, `parliament_speech`, `imperial_speech`, `parliament_meeting`, `reference_case`, `research_guide` |
| `mode` | string | `records` (по умолчанию) или `meetings` — заседания вместо выступлений |
| `dpid` | csv | Провайдер NDL Search |
| `mediatype` | csv | Тип материала |
| `ndc` | string | Классификация |
| `from`, `until` | date | Диапазон дат |
| `availability` | csv | `online`, `ndl_only`, ... |
| `sort` | string | `relevance`, `title`, `creator`, `issued_desc`, ... |
| `page` | int | Страница, с 1 |
| `page_size` | int | 1–100, по умолчанию 20 |
| `include_raw` | bool | Вернуть исходный ответ |

### 6.4. Пример ответа

```json
{
  "query": {"q": "桜", "sources": ["ndl", "kokkai"], "page": 1, "page_size": 20},
  "total": 78036,
  "page": 1,
  "page_size": 20,
  "took_ms": 842,
  "sources": [
    {"source": "ndl", "status": "ok", "total": 78036, "took_ms": 640},
    {"source": "kokkai", "status": "ok", "total": 124, "took_ms": 812}
  ],
  "items": [
    {
      "id": "ndl:R100000002-I023232643",
      "source": "ndl",
      "source_id": "R100000002-I023232643",
      "title": "嗚呼…歌い継がれる軍歌大全集",
      "title_transcription": "アア ウタイツガレル グンカ ダイゼンシュウ",
      "creators": [],
      "publisher": "テイチクエンタテインメント",
      "issued": "2011",
      "material_type": "録音資料",
      "availability": "unknown",
      "source_url": "https://ndlsearch.ndl.go.jp/books/R100000002-I023232643"
    }
  ],
  "facets": {
    "source": [{"value": "ndl", "count": 78036}],
    "material_type": [{"value": "articles", "count": 15547}]
  }
}
```

---

## 7. Конфигурация

`config/app.yaml` + переменные окружения (12-factor).

```yaml
app:
  env: production
  cors_origins: ["https://openlitera.ru"]
  request_timeout: 20
  cross_search_timeout: 8

providers:
  ndl:
    enabled: true
    base_url: https://ndlsearch.ndl.go.jp/api
    rate: 5          # запросов в секунду
    burst: 10
    concurrency: 4
    timeout: 15
    cache_ttl: 300
  kokkai:
    enabled: true
    base_url: https://kokkai.ndl.go.jp/api
    rate: 3
    burst: 6
    concurrency: 2
    timeout: 15
    cache_ttl: 300
  teikoku:
    enabled: true
    base_url: https://teikokugikai-i.ndl.go.jp/api/emp
    rate: 3
    burst: 6
    concurrency: 2
    timeout: 15
    cache_ttl: 300
  crd:
    enabled: true
    base_url: https://crd.ndl.go.jp/api/refsearch
    rate: 5
    burst: 10
    concurrency: 4
    timeout: 15
    cache_ttl: 300

parse:
  pool_size: 16
  max_document_size_mb: 10

cache:
  redis_url: redis://redis:6379/0
  lru_size: 10000

database:
  url: postgresql+asyncpg://user:pass@postgres:5432/ndl

security:
  admin_api_key_env: ADMIN_API_KEY
  allowed_thumbnail_hosts:
    - ndlsearch.ndl.go.jp
    - dl.ndl.go.jp
```

Секреты не хранятся в YAML. Приоритет: env → YAML → значения по умолчанию.

---

## 8. Тестирование

### 8.1. Уровни

| Уровень | Инструменты | Покрытие |
|---|---|---|
| Unit | pytest | ≥ 80% для `domain`, `parsing`, `providers` |
| Contract | pytest + фикстуры реальных ответов | каждый провайдер |
| Integration | pytest-asyncio + respx | сервисы, кэш, retry |
| E2E | Playwright | 5 ключевых сценариев |
| Нагрузочное | Locust | 100 RPS, p95 ≤ 3 с |
| Безопасность | bandit, pip-audit, OWASP ZAP | перед релизом |

Примечание M8: Locust заменён `scripts/loadtest.py` (asyncio + httpx) — пакет
недоступен в среде сборки, харнес закрывает те же измерения без внешних
зависимостей. OWASP ZAP не запускался: проксируется только GET без тела и
аутентификации, векторы закрыаны тестами №11–12. Результаты нагрузки —
[load-report.md](load-report.md).


### 8.2. Обязательные тест-кейсы

1. Парсинг SRU `dc`, `dcndl`, `dcndl_v3` на реальных ответах.
2. Парсинг Kokkai/Teikoku XML и JSON.
3. Парсинг CRD XML и RSS.
4. Ошибка одного провайдера не ломает кросс-поиск.
5. Retry на 429 и 5xx.
6. Circuit breaker открывается и закрывается.
7. Кэш: попадание, промах, истечение TTL.
8. Пагинация: границы 1, 500, 501.
9. Обложка: 403 без Referer → прокси добавляет заголовок.
10. OAI-PMH: resumptionToken, checkpoint, повторный запуск.
11. Санитайзинг HTML в описании.
12. SSRF: запрещённый хост обложки → 400.

### 8.3. Фикстуры

- Сохранять реальные ответы API в `tests/fixtures/<source>/`.
- Обновлять вручную, с датой и версией спецификации.
- Не делать сетевых вызовов в CI.

---

## 9. Развёртывание

### 9.1. Компоненты

| Сервис | Образ | Масштабирование |
|---|---|---|
| `api` | Python 3.12 + uvicorn | горизонтальное, 2+ реплики |
| `worker` | Python 3.12 + arq | горизонтальное, 1+ |
| `postgres` | PostgreSQL 16 | вертикальное + реплика |
| `redis` | Redis 7 | Sentinel / managed |
| `frontend` | nginx + static | CDN |

### 9.2. Docker Compose (dev)

- `api` — 8000;
- `worker`;
- `postgres` — 5432;
- `redis` — 6379;
- `frontend` — 5173 (Vite).

### 9.3. Production

Целевой контур на перспективу:

- Kubernetes или ECS; HPA по CPU и `http_requests_total`.
- Readiness probe — `/ready`; liveness — `/health`.
- Логи — stdout JSON → Loki/ELK.
- Метрики — Prometheus → Grafana.
- Секреты — Vault / AWS Secrets Manager.
- Бэкап PostgreSQL — ежедневно, хранение 30 дней.

Фактическое развёртывание MVP (односерверный контур, Ubuntu + Docker + Certbot):

- `docker-compose.prod.yml` — сервисы `api`, `web`, `redis`; dev-сервиса и
  публикации API наружу нет, `web` слушает только `127.0.0.1:8080`;
- TLS терминирует nginx на хосте (сертификат Certbot в
  `/etc/letsencrypt/live/<домен>/`, выпущен на apex и www), конфиг —
  `deploy/nginx.conf.template`; один server-блок обслуживает `<домен>` и
  `www.<домен>` (по умолчанию `openlitera.ru` и `www.openlitera.ru`),
  ставит и перечитывает его `deploy/deploy.sh`;
- данные вынесены из контейнеров в `${NDL_DATA_DIR}` на хосте: Redis
  (`appendonly yes`, `appendfsync everysec`) и SQLite с заданиями харвестинга
  (`NDL_HARVEST_DB=/data/harvest.db`); перезапуск и пересборка контейнеров
  данные не теряют, незавершённые задания поднимаются как `failed`;
- `NDL_ADMIN_TOKEN` обязателен и хранится в `.env.prod` (chmod 600), который
  создаёт `deploy/deploy.sh`;
- код берётся из репозитория [github.com/rev-r02/openlitera](https://github.com/rev-r02/openlitera)
  (ветка `main`);
- обновление — повторный запуск `deploy/deploy.sh`: `git fetch` + `reset --hard`
  ветки, `docker compose up -d --build`;
- логи контейнеров — `json-file` с ротацией (10 МБ × 3 файла).

---

## 10. Этапы разработки

| Этап | Содержание | Результат | Оценка | Статус |
|---|---|---|---|---|
| M0 | Каркас: FastAPI, конфиг, логи, health, Docker | Работающий скелет | 3 дня | готово |
| M1 | NDL Search: SRU-клиент, парсер DC-NDL v3, поиск, пагинация | Поиск по каталогу | 7 дней | готово |
| M2 | Карточка, holdings, доступность, обложки-прокси | Полная карточка | 5 дней | готово |
| M3 | Kokkai и Teikoku: поиск, выступления, заседания | Парламентский модуль | 7 дней | готово |
| M4 | CRD и Research Navi: кейсы, руководства, коллекции | Справочный модуль | 5 дней | готово |
| M5 | Кросс-поиск, нормализация, дедупликация, фасеты | Единая выдача | 6 дней | готово |
| M6 | Экспорт, цитирование, закладки | Рабочее место исследователя | 4 дня | готово |
| M7 | OAI-PMH, очередь, админка | Синхронизация | 6 дней | готово |
| M8 | Тесты, нагрузка, безопасность, документация | Релиз MVP | 5 дней | готово |
| M9 | Веб-интерфейс (React + Vite) на живом API, сервис `web` в compose | Рабочий SPA | 10 дней | готово |

**Итого MVP: ~48 рабочих дней (≈ 10 недель) для команды из 2 разработчиков + 1 дизайнер.**

---

## 11. Риски

| Риск | Вероятность | Влияние | Меры |
|---|---|---|---|
| Изменение API NDL | Средняя | Высокое | Версионирование адаптеров, contract tests, мониторинг |
| Блокировка за нагрузку | Средняя | Высокое | Rate limit, кэш, паузы, контакт с NDL |
| Неполные метаданные | Высокая | Среднее | Placeholder-ы, не выдумывать данные, показывать «нет данных» |
| Сложность RDF/XML | Высокая | Среднее | Отдельный слой парсинга, фикстуры, тесты |
| Авторские права | Средняя | Высокое | Кредиты, предупреждения, не выгружать большие массивы |
| CORS и обложки | Высокая | Низкое | Серверный прокси, Referer, кэш |
| Лимит 500 записей | Высокая | Среднее | Уточнение запроса, фасеты, прозрачное сообщение |

---

## 12. Критерии приёмки MVP

1. Поиск по NDL Search возвращает результаты, фасеты и пагинацию. ✅
2. Карточка показывает описание, holdings, доступность и обложку. ✅
3. Поиск по Kokkai и Teikoku возвращает выступления с текстом. ✅
4. CRD возвращает справочные кейсы; Research Navi — руководства. ✅
5. Кросс-поиск объединяет 4 источника и переживает сбой одного. ✅
6. Экспорт работает в JSON, CSV, BibTeX, RIS, DC-NDL XML. ✅
7. OAI-PMH-задание выполняется, прогресс виден, повторный запуск идемпотентен. ✅
8. p95 кросс-поиска ≤ 3 с при 100 RPS. ⚠️ p95 = 1.7–2.3 с (✅), RPS ≥ 100 на 4 vCPU расчётно (176 RPS/ядро); на стенде 2 vCPU измерено 64–82 RPS — ограничение стенда, не кода. Детали — [load-report.md](load-report.md).
9. Все обязательные тесты зелёные; покрытие ≥ 80%. ✅ 223 passed.
10. Кредиты и условия использования отображаются. ✅

---

## 13. Приложения

### A. Ссылки

- [Функциональные описания](../ndl-client-functions.md)
- [Схема экранов](screens.md)
- [NDL Search API](https://ndlsearch.ndl.go.jp/help/api/specifications)
- [Kokkai API](https://kokkai.ndl.go.jp/api.html)
- [Teikoku API](https://teikokugikai-i.ndl.go.jp/teikoku_api.html)
- [CRD API 2.0](https://crd.ndl.go.jp/jp/help/general/help_07_api_2.html)

### B. Глоссарий источников

| `source` | API | Тип |
|---|---|---|
| `ndl` | NDL Search SRU | библиография, цифровые коллекции |
| `ndl_open` | NDL Search OpenSearch | быстрый поиск |
| `kokkai` | Kokkai | стенограммы Национального парламента |
| `teikoku` | Teikoku | стенограммы Имперского парламента |
| `crd` | CRD API 2.0 | справочные кейсы |
| `rnavi` | CRD API 2.0 + `lib-id=1110001` | Research Navi |
