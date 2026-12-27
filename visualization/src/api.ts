/**
 * Типы и клиент NDL Research API.
 *
 * Имена моделей совпадают с backend/app/domain/models.py. Запись называется
 * ApiRecord, чтобы не затенять встроенный тип Record<K, V>.
 *
 * Контракт:
 *   GET  /api/v1/search?q=&page=&page_size=&providers=&filters=
 *   GET  /api/v1/providers
 *   GET  /api/v1/providers/{id}/records/{id}
 *   GET  /api/v1/providers/{id}/records/{id}/cite?style=
 *   GET  /api/v1/providers/{id}/records/{id}/export?format=
 *   GET  /api/v1/harvest/jobs
 *   POST /api/v1/harvest/jobs?from_=&until=&start=
 *
 * Если на бэкенде задан NDL_ADMIN_TOKEN, запросы к /harvest/* и /admin/*
 * несут заголовок X-Admin-Token (токен из настроек, см. adminToken.ts).
 */

import { getAdminToken } from "./adminToken";

export interface FacetValue {
  value: string;
  label: string | null;
  count: number;
}

export type Availability = "online" | "ndl" | "libraries" | "unknown";

export interface Holding {
  library: string;
  library_code: string | null;
  call_number: string | null;
}

export interface ApiRecord {
  id: string;
  provider: string;
  title: string;
  title_transcription: string | null;
  creators: string[];
  publisher: string | null;
  issued: string | null;
  language: string | null;
  subjects: string[];
  material_type: string | null;
  description: string | null;
  identifiers: Record<string, string>;
  holdings: Holding[];
  availability: Availability;
  source_url: string | null;
  thumbnail_url: string | null;
  record_type: string;
  text: string | null;
  metadata: Record<string, string>;
  score: number | null;
}

export interface ProviderStatus {
  provider: string;
  ok: boolean;
  total: number | null;
  elapsed_ms: number;
  error: string | null;
}

export interface SearchResponse {
  query: string;
  page: number;
  page_size: number;
  total: number;
  took_ms: number;
  records: ApiRecord[];
  facets: Record<string, FacetValue[]>;
  providers: ProviderStatus[];
  warnings: string[];
  cached: boolean;
}

export interface ProviderCapabilities {
  id: string;
  title: string;
  description: string;
  domains: string[];
  record_schemas: string[];
  max_page_size: number;
  default_page_size: number;
  supports_facets: boolean;
  supports_sort: boolean;
  supports_fulltext: boolean;
  supports_holdings: boolean;
  requires_auth: boolean;
  license_note: string;
}

export type HarvestStatus =
  | "pending"
  | "running"
  | "completed"
  | "cancelled"
  | "failed";

export interface HarvestJob {
  job_id: string;
  status: HarvestStatus;
  provider_id: string;
  from: string;
  until: string | null;
  set: string | null;
  processed: number;
  total: number | null;
  records_count: number;
  deleted_count: number;
  error: string | null;
}

export interface CitationResult {
  style: string;
  citation: string;
}

export interface SearchOptions {
  q: string;
  page?: number;
  page_size?: number;
  providers?: string;
  sort?: string;
  filters?: string;
  record_schema?: string;
  mode?: string;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/**
 * Базовый URL API.
 *
 * По умолчанию относительный: dev-сервер Vite и nginx в compose проксируют
 * `/api` на бэкенд, поэтому запросы идут с того же origin и CORS не нужен.
 * Абсолютный адрес можно задать через `VITE_API_BASE`.
 */
export const API_BASE: string =
  (import.meta.env?.VITE_API_BASE as string | undefined)?.replace(/\/$/, "") ||
  "/api/v1";

/** Админские пути: только к ним прикладываем X-Admin-Token. */
function isAdminPath(path: string): boolean {
  return path.startsWith("/harvest/") || path.startsWith("/admin/");
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {
    Accept: "application/json",
    ...(init?.headers as Record<string, string> | undefined),
  };
  if (isAdminPath(path)) {
    const token = getAdminToken();
    if (token) headers["X-Admin-Token"] = token;
  }
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    signal: init?.signal ?? AbortSignal.timeout(30000),
    headers,
  });

  const text = await res.text();
  if (!res.ok) {
    let detail = res.statusText || `HTTP ${res.status}`;
    try {
      const body = JSON.parse(text) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) detail = "Ошибка валидации запроса";
    } catch {
      /* тело не JSON */
    }
    throw new ApiError(res.status, detail);
  }
  if (!text) return undefined as T;
  return JSON.parse(text) as T;
}

export const api = {
  /** Кросс-поиск по всем включённым источникам. */
  search(options: SearchOptions): Promise<SearchResponse> {
    const params = new URLSearchParams({
      q: options.q,
      page: String(options.page ?? 1),
      page_size: String(options.page_size ?? 20),
    });
    if (options.providers) params.set("providers", options.providers);
    if (options.sort) params.set("sort", options.sort);
    if (options.filters) params.set("filters", options.filters);
    if (options.record_schema) params.set("record_schema", options.record_schema);
    if (options.mode) params.set("mode", options.mode);
    return request<SearchResponse>(`/search?${params}`);
  },

  getProviders(): Promise<ProviderCapabilities[]> {
    return request<ProviderCapabilities[]>("/providers");
  },

  getRecord(providerId: string, recordId: string): Promise<ApiRecord> {
    return request<ApiRecord>(
      `/providers/${encodeURIComponent(providerId)}/records/${encodeURIComponent(recordId)}`,
    );
  },

  cite(providerId: string, recordId: string, style: string): Promise<CitationResult> {
    return request<CitationResult>(
      `/providers/${encodeURIComponent(providerId)}/records/${encodeURIComponent(recordId)}/cite?style=${encodeURIComponent(style)}`,
    );
  },

  /** Экспорт возвращает файл (csv/bibtex/ris/xml) как текст. */
  async export(
    providerId: string,
    recordId: string,
    format: string,
  ): Promise<string> {
    const res = await fetch(
      `${API_BASE}/providers/${encodeURIComponent(providerId)}/records/${encodeURIComponent(recordId)}/export?format=${encodeURIComponent(format)}`,
      { signal: AbortSignal.timeout(30000) },
    );
    if (!res.ok) throw new ApiError(res.status, `Экспорт недоступен (HTTP ${res.status})`);
    return res.text();
  },

  /** Прокси обложки: готовый <img src=...>, браузер сам подставит Referer через бэкенд. */
  thumbnailProxy(url: string): string {
    return `${API_BASE}/thumbnails?url=${encodeURIComponent(url)}`;
  },

  listHarvestJobs(): Promise<HarvestJob[]> {
    return request<HarvestJob[]>("/harvest/jobs");
  },

  createHarvestJob(params: {
    from_: string;
    until?: string;
    set_?: string;
    metadata_prefix?: string;
    start?: boolean;
  }): Promise<{ job_id: string; status: string }> {
    const q = new URLSearchParams({ from_: params.from_ });
    if (params.until) q.set("until", params.until);
    if (params.set_) q.set("set_", params.set_);
    if (params.metadata_prefix) q.set("metadata_prefix", params.metadata_prefix);
    q.set("start", String(params.start ?? true));
    return request(`/harvest/jobs?${q}`, { method: "POST" });
  },

  getHarvestJob(jobId: string): Promise<HarvestJob> {
    return request<HarvestJob>(`/harvest/jobs/${encodeURIComponent(jobId)}`);
  },

  cancelHarvestJob(jobId: string): Promise<HarvestJob> {
    return request(`/harvest/jobs/${encodeURIComponent(jobId)}/cancel`, {
      method: "POST",
    });
  },

  retryHarvestJob(jobId: string): Promise<HarvestJob> {
    return request(`/harvest/jobs/${encodeURIComponent(jobId)}/retry`, {
      method: "POST",
    });
  },
};
