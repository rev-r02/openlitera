# Backend

FastAPI-приложение, агрегирующее NDL Search, Kokkai и Teikoku.

## Запуск

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[redis,dev]"
uvicorn app.main:app --reload --port 8000
```

Без установки пакета зависимости можно положить в `.deps` и запускать с
`PYTHONPATH=.deps:.`.

## Тесты

```bash
PYTHONPATH=.deps:. python3 -m pytest -q
```

Фикстуры реальных ответов лежат в `tests/fixtures/` (`sru_xml.xml`,
`kokkai_speech.json`, `kokkai_meeting.json`, `teikoku_speech.json`,
`crd_reference.xml`, `crd_manual.xml`, …).

## Конфигурация

Все параметры переопределяются переменными окружения с префиксом `NDL_`.

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `NDL_REDIS_URL` | — | включает Redis-кэш вместо in-memory |
| `NDL_CORS_ORIGINS` | `["http://localhost:5173", …]` | разрешённые Origin |
| `NDL_DEBUG` | `false` | подробные логи |
| `NDL_HTTP_TIMEOUT` | `10` | таймаут одного HTTP-запроса, с |
| `NDL_PROVIDER_TIMEOUT` | `25` | таймаут одного источника, с |
| `NDL_CROSS_SEARCH_TIMEOUT` | `8` | таймаут источника в кросс-поиске, с |
| `NDL_NDL_RATE_LIMIT` | `5` | запросов/с к NDL Search |
| `NDL_PARLIAMENT_RATE_LIMIT` | `3` | запросов/с к Kokkai и Teikoku |
| `NDL_CRD_RATE_LIMIT` | `5` | запросов/с к CRD и Research Navi |
| `NDL_CROSS_SEARCH_TIMEOUT` | `8` | таймаут источника в кросс-поиске, с |
| `NDL_CACHE_TTL_SEARCH` | `300` | TTL поисковой выдачи, с |
| `NDL_CACHE_TTL_RECORD` | `3600` | TTL карточки записи, с |
| `NDL_THUMBNAIL_ALLOWED_HOSTS` | `["ndlsearch.ndl.go.jp", "dl.ndl.go.jp"]` | хосты прокси обложек |

## Структура

- `app/api/v1/` — роуты и зависимости.
- `app/core/` — `Settings`, логирование, ошибки, кэш (`InMemoryCache`/`RedisCache`).
- `app/domain/models.py` — контрактные модели Pydantic.
- `app/providers/` — SPI и адаптеры источников.
- `app/services/search.py` — фан-аут, слияние, дедуп, ранжирование, фасеты, кэш.
- `app/services/normalize.py` — нормализация текста, дат, ISBN/ISSN/DOI.
- `app/services/dedup.py` — дедупликация (id, идентификаторы, нечёткая).
- `app/services/rank.py` — ранжирование по релевантности и дате.
- `app/services/citation.py` — цитаты: APA, MLA, Chicago, SIST 02.
- `app/services/export.py` — экспорт: JSON, CSV, BibTeX, RIS, DC-NDL XML.
- `app/services/harvest.py` — OAI-PMH харвестинг: задания, прогресс, cancel/retry.
- `app/providers/ndl_search/oai.py` — OAI-PMH парсер и клиент (resumptionToken).
- `app/services/thumbnails.py` — прокси обложек с allow-list.
- `app/transport/` — `HttpClient` (retry, jitter, rate limit), circuit breaker,
  пул потоков для `lxml`.

## Как добавить источник

1. Создать `app/providers/<name>/__init__.py` с подклассом `SourceProvider`:
   объявить `capabilities`, реализовать `search()` и `get_record()`.
2. Зарегистрировать провайдер в `lifespan` (`app/main.py`).
3. Добавить фикстуру реального ответа и контрактные тесты.
4. Ничего вне пакета провайдера не должно знать о формате источника.

Парламентские источники используют общий адаптер
`app/providers/parliament/base.py`; отличия задаются атрибутами класса
(`base_url`, `speech_record_type`, доступные фильтры).
