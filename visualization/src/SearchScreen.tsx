import { useCallback, useContext, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  Clock,
  Download,
  ExternalLink,
  FileText,
  Globe,
  RefreshCw,
  SlidersHorizontal,
  X,
} from "lucide-react";
import {
  Badge,
  Cover,
  EmptyState,
  FacetGroup,
  NavContext,
  Notice,
  ResultRow,
  Shell,
} from "./components";
import type { ResultItem } from "./data";
import { api } from "./api";
import type { ApiRecord, SearchResponse } from "./api";
import { AVAILABILITY_LABEL, PROVIDER_LABEL, buildFilters, facetOptions, toResultItem } from "./api-data";
import { useCitation, useSearch } from "./hooks";
import { useUiSettings } from "./settings";

/** Источник по ключу фасета `provider`. */
const PROVIDER_ORDER = ["ndl_search", "kokkai", "teikoku", "crd", "rnavi"];

type FacetKey = "provider" | "type" | "availability" | "year";

const FACET_TITLES: Record<FacetKey, string> = {
  provider: "Источник",
  type: "Тип материала",
  availability: "Доступность",
  year: "Год публикации",
};

/** Подпись значения фасета по-русски. */
function facetLabel(facet: FacetKey, value: string): string {
  if (facet === "provider") return PROVIDER_LABEL[value] ?? value;
  if (facet === "availability") return AVAILABILITY_LABEL[value as keyof typeof AVAILABILITY_LABEL] ?? value;
  return value;
}

/** Фильтры из адреса (переход из расширенного поиска). */
function parseSeedFilters(raw: string): Record<string, string[]> {
  if (!raw) return {};
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") return {};
    const out: Record<string, string[]> = {};
    for (const [key, value] of Object.entries(parsed as Record<string, unknown>)) {
      if (Array.isArray(value)) out[key] = value.map(String);
      else if (value !== null && value !== undefined) out[key] = [String(value)];
    }
    return out;
  } catch {
    return {};
  }
}

/** Подписи полей расширенного поиска и предзаполненных фильтров в чипах. */
const EXTRA_LABELS: Record<string, string> = {
  title: "Заглавие",
  creator: "Автор",
  subject: "Предмет",
  ndc: "NDC",
  isbn: "ISBN",
  issn: "ISSN",
  material_type: "Тип",
  dpid: "Коллекция",
  availability: "Доступность",
  provider: "Источник",
  year: "Год",
};

/** Подпись значения чипа: для доступности — по-русски, остальное как есть. */
function extraValueLabel(group: string, value: string): string {
  if (group === "availability") {
    return AVAILABILITY_LABEL[value as keyof typeof AVAILABILITY_LABEL] ?? value;
  }
  if (group === "provider") return PROVIDER_LABEL[value] ?? value;
  return value;
}

/** Область поиска: общий поиск или раздел «Цифровые коллекции». */
export type SearchScope = "all" | "digital";

export interface SearchSeed {
  q: string;
  filters: string;
  scope: SearchScope;
  nonce: number;
}

export default function SearchScreen({
  seed,
}: {
  seed?: SearchSeed;
}) {
  const scope = seed?.scope ?? "all";
  const digital = scope === "digital";
  const { settings } = useUiSettings();
  const [input, setInput] = useState(seed?.q ?? "");

  // Смена размера страницы меняет сетку пагинации — возвращаемся на первую.
  useEffect(() => {
    setPage(1);
  }, [settings.pageSize]);
  const [submitted, setSubmitted] = useState(seed?.q ?? "");
  const [page, setPage] = useState(1);
  const [facets, setFacets] = useState<Record<string, string[]>>({});
  const [extraFilters, setExtraFilters] = useState<Record<string, string[]>>(() =>
    parseSeedFilters(seed?.filters ?? ""),
  );
  const [selected, setSelected] = useState<ResultItem | null>(null);

  // Отложенная отправка: запрос уходит через 400 мс после последнего символа,
  // но не раньше, чем в строке что-то есть.
  useEffect(() => {
    if (!input.trim()) return;
    const timer = setTimeout(() => setSubmitted(input.trim()), 400);
    return () => clearTimeout(timer);
  }, [input]);

  const filters = useMemo(() => {
    const merged: Record<string, string[]> = { ...extraFilters };
    for (const [key, values] of Object.entries(facets)) {
      if (!values.length) continue;
      merged[key] = [...(merged[key] ?? []), ...values];
    }
    return buildFilters(merged);
  }, [facets, extraFilters]);

  const nav = useContext(NavContext);

  // Пустая строка без фильтров — не запрос: ждём ввода, а не «0 результатов».
  // В «Цифровых коллекциях» предзаполненный фильтр не заменяет запрос: NDL
  // Search не умеет искать по одному фильтру доступности.
  const hasQuery = digital
    ? Boolean(submitted.trim())
    : Boolean(submitted.trim()) || Boolean(filters);

  const { data, loading, error, reload } = useSearch(
    {
      q: submitted,
      page,
      page_size: settings.pageSize,
      providers: digital ? "ndl_search" : undefined,
      filters,
    },
    hasQuery,
  );

  const items = useMemo(
    () => (data?.records ?? []).map((rec) => toResultItem(rec, api.thumbnailProxy)),
    [data],
  );

  const toggleFacet = (group: string, value: string) => {
    setPage(1);
    setFacets((prev) => {
      const current = prev[group] ?? [];
      const next = current.includes(value)
        ? current.filter((item) => item !== value)
        : [...current, value];
      const copy = { ...prev, [group]: next };
      if (!next.length) delete copy[group];
      return copy;
    });
  };

  const submit = (value: string) => {
    const trimmed = value.trim();
    setInput(trimmed);
    setSubmitted(trimmed);
    setPage(1);
  };

  const removeExtraFilter = (group: string, value: string) => {
    setPage(1);
    setExtraFilters((prev) => {
      const next = (prev[group] ?? []).filter((item) => item !== value);
      const copy = { ...prev };
      if (next.length) copy[group] = next;
      else delete copy[group];
      return copy;
    });
  };

  const totalPages = data
    ? Math.max(1, Math.ceil(Math.min(data.total, 500) / settings.pageSize))
    : 1;

  return (
    <Shell
      active={digital ? "digital" : "catalog"}
      crumbs={["NDL Research", digital ? "Цифровые коллекции" : "Поиск"]}
    >
      <div className="page">
        <div className="search-hero">
          <h1>{digital ? "Цифровые коллекции NDL" : "Пять источников — один поиск"}</h1>
          <p>
            {digital
              ? "Оцифрованные материалы NDL, доступные онлайн. Поиск идёт по NDL Search; фильтр «Онлайн» можно снять."
              : "Каталог и цифровые коллекции NDL, стенограммы парламента, справочная база и Research Navi."}
          </p>
          <div className="searchbox">
            <SearchIcon />
            <input
              value={input}
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") submit(input);
              }}
              placeholder="Заглавие, автор, ISBN, тема…"
              aria-label="Поисковый запрос"
              data-testid="search-input"
            />
            {input ? (
              <button
                type="button"
                className="icon-btn"
                onClick={() => {
                  setInput("");
                  setSubmitted("");
                  setPage(1);
                }}
                aria-label="Очистить"
              >
                <X />
              </button>
            ) : null}
            <button type="button" className="btn primary" onClick={() => submit(input)}>
              Найти
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => nav?.({ kind: "advanced" })}
              title="Расширенный поиск"
              aria-label="Расширенный поиск"
            >
              <SlidersHorizontal />
            </button>
          </div>
          {data ? (
            <div className="search-meta">
              <span>
                <Clock /> {data.took_ms} мс
              </span>
              <span>
                <Globe /> {data.providers.filter((p) => p.ok).length} из{" "}
                {data.providers.length} источников
              </span>
              {data.cached ? (
                <span>
                  <FileText /> из кэша
                </span>
              ) : null}
            </div>
          ) : null}
        </div>

        <div className={`search-layout${selected ? " with-panel" : ""}`}>
          <aside className="facets" aria-label="Фильтры">
            <div className="facet-head">
              <h3>Фильтры</h3>
              <button
                type="button"
                onClick={() => {
                  setFacets({});
                  setExtraFilters({});
                  setPage(1);
                }}
                data-testid="reset-facets"
              >
                Сбросить
              </button>
            </div>

            {!data ? (
              <p className="muted small">Фильтры появятся после первого поиска.</p>
            ) : null}

            {(Object.keys(FACET_TITLES) as FacetKey[]).map((key) => {
              const values = data?.facets?.[key];
              if (!values?.length) return null;
              return (
                <FacetGroup
                  key={key}
                  title={FACET_TITLES[key]}
                  selected={facets[key] ?? []}
                  onToggle={(value) => toggleFacet(key, value)}
                  options={facetOptions(values, (value) => facetLabel(key, value))}
                />
              );
            })}
          </aside>

          <section className="results" aria-live="polite">
            <div className="results-bar">
              <span className="results-count" data-testid="results-count">
                {!hasQuery ? (
                  <span className="muted">
                    {digital ? "Поиск по цифровым коллекциям" : "Поиск по пяти источникам"}
                  </span>
                ) : loading && !data ? (
                  <b>Ищем…</b>
                ) : (
                  <>
                    <b>{(data?.total ?? 0).toLocaleString("ru-RU")}</b> результатов
                  </>
                )}
              </span>
              {data && hasQuery ? <span className="results-time">{data.took_ms} мс</span> : null}
              <span className="results-spacer" />
              {hasQuery ? (
                <button type="button" className="btn small" onClick={reload}>
                  <RefreshCw /> Обновить
                </button>
              ) : null}
            </div>

            {data?.providers?.length ? <SourceStatus response={data} /> : null}

            {Object.entries(facets).some(([, v]) => v.length) ||
            Object.entries(extraFilters).some(([, v]) => v.length) ? (
              <div className="active-chips">
                {Object.entries(extraFilters).flatMap(([group, values]) =>
                  values.map((value) => (
                    <span className="chip" key={`extra:${group}:${value}`}>
                      {EXTRA_LABELS[group] ?? group}: {extraValueLabel(group, value)}
                      <button
                        type="button"
                        onClick={() => removeExtraFilter(group, value)}
                        aria-label={`Убрать условие ${extraValueLabel(group, value)}`}
                      >
                        <X />
                      </button>
                    </span>
                  )),
                )}
                {Object.entries(facets).flatMap(([group, values]) =>
                  values.map((value) => (
                    <span className="chip" key={`${group}:${value}`}>
                      {facetLabel(group as FacetKey, value)}
                      <button
                        type="button"
                        onClick={() => toggleFacet(group, value)}
                        aria-label={`Убрать фильтр ${value}`}
                      >
                        <X />
                      </button>
                    </span>
                  )),
                )}
              </div>
            ) : null}

            {error ? (
              <Notice tone="warn">
                {error}{" "}
                <button type="button" className="btn small" onClick={reload}>
                  Повторить
                </button>
              </Notice>
            ) : null}

            {!hasQuery ? (
              <EmptyState
                title="Введите запрос"
                hint={
                  digital
                    ? "Поиск идёт по NDL Search: введите тему или заглавие — в выдаче останутся материалы, доступные онлайн."
                    : "Поиск работает по пяти источникам сразу: каталог NDL, цифровые коллекции, стенограммы парламента, база CRD и Research Navi."
                }
              />
            ) : loading && !data ? (
              <ResultSkeleton digital={digital} />
            ) : items.length ? (
              <div
                className={`result-list${settings.compact ? " compact" : ""}${
                  settings.transliteration ? "" : " no-translit"
                }`}
              >
                {items.map((item) => (
                  <ResultRow
                    key={`${item.provider}:${item.id}`}
                    item={item}
                    selected={selected?.id === item.id && selected?.provider === item.provider}
                    onSelect={() => setSelected(item)}
                  />
                ))}
              </div>
            ) : (
              <EmptyState
                title="Ничего не найдено"
                hint="Попробуйте убрать фильтры или изменить запрос."
              />
            )}

            {data && data.total > 500 ? (
              <div className="limit-note">
                <AlertTriangle />
                <div>
                  Доступны первые 500 результатов. Уточните запрос или используйте
                  фильтры, чтобы сузить выдачу.
                </div>
              </div>
            ) : null}

            {data && data.warnings.length ? (
              <div className="limit-note">
                <AlertTriangle />
                <div>{data.warnings.join(" ")}</div>
              </div>
            ) : null}

            {totalPages > 1 ? (
              <nav className="pagination" aria-label="Страницы результатов">
                <button
                  type="button"
                  className="page-btn"
                  aria-label="Назад"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  <ChevronLeft />
                </button>
                {pageNumbers(page, totalPages).map((value) =>
                  value === "…" ? (
                    <span className="muted small" key="gap">
                      …
                    </span>
                  ) : (
                    <button
                      key={value}
                      type="button"
                      className={`page-btn${value === page ? " active" : ""}`}
                      onClick={() => setPage(value)}
                    >
                      {value}
                    </button>
                  ),
                )}
                <button
                  type="button"
                  className="page-btn"
                  aria-label="Вперёд"
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                >
                  <ChevronRight />
                </button>
              </nav>
            ) : null}
          </section>

          {selected?.raw ? (
            <DetailPanel record={selected.raw} onClose={() => setSelected(null)} />
          ) : null}
        </div>
      </div>
    </Shell>
  );
}

/** Статус каждого источника: скорость, таймаут, ошибка. */
function SourceStatus({ response }: { response: SearchResponse }) {
  return (
    <div className="source-status">
      {response.providers.map((provider) => (
        <span key={provider.provider} title={provider.error ?? undefined}>
          <i className={`dot ${provider.ok ? "ok" : "warn"}`} />{" "}
          {PROVIDER_LABEL[provider.provider] ?? provider.provider} ·{" "}
          {provider.ok
            ? `${provider.elapsed_ms} мс`
            : provider.error === "timeout"
              ? "таймаут"
              : "недоступен"}
        </span>
      ))}
    </div>
  );
}

function ResultSkeleton({ digital }: { digital: boolean }) {
  return (
    <div className="result-list" aria-busy="true">
      {[0, 1, 2, 3].map((index) => (
        <div className="result" key={index} style={{ opacity: 0.5 }}>
          <div className="cover-placeholder">…</div>
          <div style={{ flex: 1 }}>
            <div className="result-title">Загрузка…</div>
            <div className="result-sub">
              {digital ? "Опрашиваем NDL Search" : "Опрашиваем пять источников"}
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

/** Номера страниц с свёрткой для длинной пагинации. */
function pageNumbers(current: number, total: number): (number | "…")[] {
  if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);
  const pages = new Set<number>([1, total, current, current - 1, current + 1]);
  const sorted = [...pages].filter((n) => n >= 1 && n <= total).sort((a, b) => a - b);
  const out: (number | "…")[] = [];
  let previous = 0;
  for (const value of sorted) {
    if (value - previous > 1) out.push("…");
    out.push(value);
    previous = value;
  }
  return out;
}

const DETAIL_TABS = ["Описание", "Где найти", "Онлайн", "Цитирование"] as const;
type DetailTab = (typeof DETAIL_TABS)[number];

const DETAIL_TESTID: Record<DetailTab, string> = {
  "Описание": "description",
  "Где найти": "holdings",
  "Онлайн": "online",
  "Цитирование": "citation",
};

/** Панель карточки: реальные данные, цитата и экспорт. */
function DetailPanel({ record, onClose }: { record: ApiRecord; onClose: () => void }) {
  const [tab, setTab] = useState<DetailTab>("Описание");
  const [style, setStyle] = useState("sist02");
  const citation = useCitation(record.provider, record.id, style);
  const [exportError, setExportError] = useState("");
  const nav = useContext(NavContext);
  const { settings } = useUiSettings();

  const download = useCallback(
    async (format: string) => {
      setExportError("");
      try {
        const body = await api.export(record.provider, record.id, format);
        const blob = new Blob([body], { type: "text/plain;charset=utf-8" });
        const link = document.createElement("a");
        link.href = URL.createObjectURL(blob);
        link.download = `${record.id}.${format}`;
        link.click();
        URL.revokeObjectURL(link.href);
      } catch (err) {
        setExportError(err instanceof Error ? err.message : "Экспорт не удался");
      }
    },
    [record.provider, record.id],
  );

  const item = toResultItem(record, api.thumbnailProxy);

  return (
    <aside className="detail" aria-label="Карточка записи">
      <div className="detail-head">
        <span>{PROVIDER_LABEL[record.provider] ?? record.provider}</span>
        <div className="row" style={{ gap: 6 }}>
          <button
            type="button"
            className="btn small"
            onClick={() =>
              nav?.({ kind: "record", provider: record.provider, record: record.id })
            }
          >
            <ExternalLink /> Карточка
          </button>
          <button
            type="button"
            className="icon-btn"
            aria-label="Закрыть"
            onClick={onClose}
            data-testid="close-detail"
          >
            <X />
          </button>
        </div>
      </div>
      <div className="detail-body">
        <div className="detail-top">
          <Cover cover={item.cover} />
          <div style={{ minWidth: 0 }}>
            <h2 className="detail-title">{record.title}</h2>
            {settings.transliteration && record.title_transcription ? (
              <div className="detail-transcription">{record.title_transcription}</div>
            ) : null}
            <div className="detail-meta">{item.meta}</div>
            <div className="detail-badges">
              {item.badges.map((badge) => (
                <Badge key={badge.label} tone={badge.tone}>
                  {badge.label}
                </Badge>
              ))}
            </div>
          </div>
        </div>

        <div className="detail-tabs" role="tablist" aria-label="Разделы карточки">
          {DETAIL_TABS.map((label) => (
            <button
              key={label}
              type="button"
              role="tab"
              aria-selected={tab === label}
              className={`detail-tab${tab === label ? " active" : ""}`}
              onClick={() => setTab(label)}
              data-testid={`detail-tab-${DETAIL_TESTID[label]}`}
            >
              {label}
            </button>
          ))}
        </div>

        {tab === "Описание" ? <DescriptionTab record={record} item={item} /> : null}

        {tab === "Где найти" ? (
          <HoldingsTab record={record} />
        ) : null}

        {tab === "Онлайн" ? <OnlineTab record={record} /> : null}

        {tab === "Цитирование" ? (
          <div>
            <div className="section-title">Стиль</div>
            <div className="row" style={{ gap: 5, flexWrap: "wrap" }}>
              {(["sist02", "apa", "mla", "chicago"] as const).map((option) => (
                <button
                  key={option}
                  type="button"
                  className={`btn small${style === option ? " primary" : ""}`}
                  onClick={() => setStyle(option)}
                >
                  {option.toUpperCase()}
                </button>
              ))}
            </div>
            <div className="section-title">Цитата</div>
            {citation.loading ? (
              <div className="citation">Формируем…</div>
            ) : citation.error ? (
              <Notice tone="warn">{citation.error}</Notice>
            ) : (
              <div className="citation">{citation.data?.citation}</div>
            )}
            <div className="row mt-12" style={{ gap: 6, flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn small"
                onClick={() =>
                  citation.data && navigator.clipboard?.writeText(citation.data.citation)
                }
              >
                Копировать
              </button>
              <button type="button" className="btn small" onClick={() => download("ris")}>
                <Download /> .ris
              </button>
              <button type="button" className="btn small" onClick={() => download("bibtex")}>
                <Download /> .bib
              </button>
            </div>
            {exportError ? <Notice tone="warn">{exportError}</Notice> : null}
          </div>
        ) : null}

        <div className="divider" />
        {record.source_url ? (
          <a
            className="btn small primary"
            href={record.source_url}
            target="_blank"
            rel="noreferrer noopener"
          >
            <ExternalLink /> Открыть в источнике
          </a>
        ) : null}
      </div>
    </aside>
  );
}

function DescriptionTab({ record, item }: { record: ApiRecord; item: ResultItem }) {
  const entries = Object.entries(record.metadata ?? {}).filter(
    ([, value]) => value && typeof value === "string",
  );
  const identifiers = Object.entries(record.identifiers ?? {});

  return (
    <>
      {record.description ? (
        <p
          className="muted"
          style={{ fontSize: 12.5, lineHeight: 1.65 }}
          // Бэкенд пропускает description через bleach: остаются только
          // безопасные теги форматирования.
          dangerouslySetInnerHTML={{ __html: record.description }}
        />
      ) : null}

      <dl className="meta-grid">
        {record.publisher ? (
          <>
            <dt>Издатель</dt>
            <dd>{record.publisher}</dd>
          </>
        ) : null}
        {record.issued ? (
          <>
            <dt>Дата</dt>
            <dd>{record.issued}</dd>
          </>
        ) : null}
        {record.language ? (
          <>
            <dt>Язык</dt>
            <dd>{record.language}</dd>
          </>
        ) : null}
        {record.creators?.length ? (
          <>
            <dt>Автор</dt>
            <dd>{record.creators.join(", ")}</dd>
          </>
        ) : null}
        {entries
          .filter(([key]) => !["speaker", "speaker_yomi"].includes(key))
          .slice(0, 8)
          .map(([key, value]) => (
            <div key={key} style={{ display: "contents" }}>
              <dt>{key}</dt>
              <dd>{String(value)}</dd>
            </div>
          ))}
      </dl>

      {identifiers.length ? (
        <>
          <div className="section-title">Идентификаторы</div>
          <dl className="meta-grid">
            {identifiers.map(([key, value]) => (
              <div key={key} style={{ display: "contents" }}>
                <dt>{key}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        </>
      ) : null}

      {record.subjects?.length ? (
        <>
          <div className="section-title">Предмет</div>
          <div className="row" style={{ gap: 5, flexWrap: "wrap" }}>
            {record.subjects.map((subject) => (
              <Badge key={subject} tone="neutral">
                {subject}
              </Badge>
            ))}
          </div>
        </>
      ) : null}

      {record.text ? (
        <>
          <div className="section-title">Текст</div>
          <p className="muted" style={{ fontSize: 12.5, lineHeight: 1.7 }}>
            {record.text.slice(0, 1500)}
            {record.text.length > 1500 ? "…" : ""}
          </p>
        </>
      ) : null}

      {item.availability === "unknown" && !record.description ? (
        <Notice tone="info">Источник не передал описание.</Notice>
      ) : null}
    </>
  );
}

function HoldingsTab({ record }: { record: ApiRecord }) {
  if (!record.holdings?.length) {
    return (
      <Notice tone="info">
        {record.provider === "ndl_search"
          ? "Сведения о наличии в этой записи не переданы."
          : "Для этого источника данные о хранениях не предоставляются."}
      </Notice>
    );
  }
  return (
    <>
      <div className="section-title">Библиотеки</div>
      {record.holdings.map((holding, index) => (
        <div className="holding" key={`${holding.library}-${index}`}>
          <div>
            <b>{holding.library}</b>
            {holding.library_code ? (
              <>
                <br />
                <span className="muted">{holding.library_code}</span>
              </>
            ) : null}
            {holding.call_number ? (
              <>
                <br />
                <span className="call-number">{holding.call_number}</span>
              </>
            ) : null}
          </div>
        </div>
      ))}
      <Notice tone="info">
        Занятость экземпляра источником не передаётся; уточняйте наличие в библиотеке.
      </Notice>
    </>
  );
}

function OnlineTab({ record }: { record: ApiRecord }) {
  const links = [
    record.source_url ? { label: "Запись в источнике", url: record.source_url } : null,
    record.metadata?.meeting_url
      ? { label: "Стенограмма заседания", url: record.metadata.meeting_url }
      : null,
    record.metadata?.speech_url
      ? { label: "Текст выступления", url: record.metadata.speech_url }
      : null,
  ].filter(Boolean) as { label: string; url: string }[];

  if (record.availability === "online") {
    return (
      <>
        <Notice tone="ok">Материал доступен онлайн.</Notice>
        <div className="stack-10 mt-12">
          {links.map((link) => (
            <a
              key={link.url}
              className="related-link"
              href={link.url}
              target="_blank"
              rel="noreferrer noopener"
            >
              <ExternalLink /> {link.label}
              <span>{new URL(link.url).host}</span>
            </a>
          ))}
        </div>
      </>
    );
  }

  return (
    <Notice tone="warn">
      {record.availability === "ndl"
        ? "Копия доступна в читальных залах NDL."
        : "Онлайн-копия в метаданных не указана."}
    </Notice>
  );
}

function SearchIcon() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2">
      <circle cx="11" cy="11" r="7" />
      <path d="m20 20-3.5-3.5" />
    </svg>
  );
}
