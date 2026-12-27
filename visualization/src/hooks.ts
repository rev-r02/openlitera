/**
 * Хуки загрузки данных с бэкенда.
 *
 * Все запросы отменяются при смене параметров или размонтировании, чтобы
 * медленный ответ по старому запросу не перезаписал свежие данные.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api } from "./api";
import type {
  ApiRecord,
  CitationResult,
  HarvestJob,
  ProviderCapabilities,
  SearchOptions,
  SearchResponse,
} from "./api";

interface AsyncState<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
}

/** Общее состояние загрузки + функция перезапуска. */
function useRequest<T>(
  loader: (signal: AbortSignal) => Promise<T>,
  deps: unknown[],
  enabled = true,
): AsyncState<T> & { reload: () => void } {
  const [state, setState] = useState<AsyncState<T>>({
    data: null,
    loading: enabled,
    error: null,
  });
  const [nonce, setNonce] = useState(0);
  const loaderRef = useRef(loader);
  loaderRef.current = loader;

  useEffect(() => {
    if (!enabled) {
      setState({ data: null, loading: false, error: null });
      return;
    }
    const controller = new AbortController();
    let alive = true;
    setState((prev) => ({ data: prev.data, loading: true, error: null }));

    loaderRef
      .current(controller.signal)
      .then((data) => {
        if (alive) setState({ data, loading: false, error: null });
      })
      .catch((err: unknown) => {
        if (!alive || controller.signal.aborted) return;
        const message =
          err instanceof ApiError
            ? describeApiError(err)
            : err instanceof Error && err.name === "TimeoutError"
              ? "Бэкенд не ответил за отведённое время."
              : "Сервис недоступен. Проверьте, что API запущен.";
        setState({ data: null, loading: false, error: message });
      });

    return () => {
      alive = false;
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, nonce, enabled]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  return { ...state, reload };
}

export function describeApiError(err: ApiError): string {
  if (err.status === 0 || err.name === "TypeError") {
    return "Не удалось связаться с API. Проверьте, что бэкенд запущен.";
  }
  if (err.status === 401) {
    return "Нужен токен администратора: Настройки → Данные и кэш → Токен администратора.";
  }
  if (err.status === 404) return "Запись не найдена.";
  if (err.status === 429) return "Источник ограничил частоту запросов. Повторите позже.";
  if (err.status >= 500) return `Ошибка бэкенда (HTTP ${err.status}): ${err.message}`;
  return err.message || `Ошибка запроса (HTTP ${err.status})`;
}

/**
 * Кросс-поиск.
 *
 * `enabled = false` — запрос не отправляется (например, пустая строка без
 * фильтров): иначе источники вернули бы пустой ответ, а интерфейс показал бы
 * «0 результатов» вместо приглашения ввести запрос.
 */
export function useSearch(options: SearchOptions, enabled = true) {
  const key = JSON.stringify(options);
  return useRequest<SearchResponse>(
    () => api.search(JSON.parse(key) as SearchOptions),
    [key],
    enabled,
  );
}

/** Карточка записи. Пустой идентификатор — запрос не выполняется. */
export function useRecord(providerId: string | null, recordId: string | null) {
  return useRequest<ApiRecord>(
    () => api.getRecord(providerId ?? "", recordId ?? ""),
    [providerId, recordId],
    Boolean(providerId && recordId),
  );
}

/** Список источников и их возможностей. */
export function useProviders() {
  return useRequest<ProviderCapabilities[]>(() => api.getProviders(), []);
}

/** Цитата в выбранном стиле. Пустой идентификатор — запрос не выполняется. */
export function useCitation(providerId: string, recordId: string, style: string) {
  return useRequest<CitationResult>(
    () => api.cite(providerId, recordId, style),
    [providerId, recordId, style],
    Boolean(providerId && recordId),
  );
}

/**
 * Задания харвестинга с опросом, пока есть активные.
 *
 * Стор заданий in-memory и живёт в одном процессе, поэтому прогресс меняется
 * только на бэкенде — единственный способ его увидеть это периодический опрос.
 */
export function useHarvestJobs(pollMs = 2000) {
  const [tick, setTick] = useState(0);
  const state = useRequest<HarvestJob[]>(() => api.listHarvestJobs(), [tick]);

  const hasActive = (state.data ?? []).some((job) =>
    ["pending", "running", "queued"].includes(String(job.status)),
  );

  useEffect(() => {
    if (!hasActive) return;
    const timer = setInterval(() => setTick((n) => n + 1), pollMs);
    return () => clearInterval(timer);
  }, [hasActive, pollMs]);

  return state;
}
