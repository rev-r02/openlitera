import { useMemo, useState } from "react";
import {
  AlertCircle,
  BookOpen,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  FileQuestion,
  Loader2,
} from "lucide-react";
import { type ApiRecord } from "./api";
import { Shell, ShareButton } from "./components";
import { useSearch } from "./hooks";

export type ReferenceTab = "cases" | "guides";
type Tab = ReferenceTab;

const TABS: { key: Tab; label: string; provider: string }[] = [
  { key: "cases", label: "Кейсы", provider: "crd" },
  { key: "guides", label: "Руководства", provider: "rnavi" },
];

const PAGE_SIZE = 20;
const MAX_PAGE = 25;

interface Filters {
  q: string;
  ndc: string;
  from: string;
  until: string;
}

const EMPTY_FILTERS: Filters = { q: "", ndc: "", from: "", until: "" };

function toFilterJson(filters: Filters): string | undefined {
  const out: Record<string, string[]> = {};
  if (filters.ndc.trim()) out.ndc = [filters.ndc.trim()];
  if (filters.from) out.from = [filters.from];
  if (filters.until) out.until = [filters.until];
  return Object.keys(out).length ? JSON.stringify(out) : undefined;
}

function libraryOf(record: ApiRecord): string {
  return record.metadata?.library ?? "";
}

/** Держит выбранную вкладку в адресе: ссылкой «Скопировать» делимся тем же экраном. */
function syncTabParam(tab: Tab): void {
  const params = new URLSearchParams(window.location.search);
  if (tab === "guides") params.set("tab", "guides");
  else params.delete("tab");
  const query = params.toString();
  window.history.replaceState(null, "", query ? `?${query}` : window.location.pathname);
}

export default function ReferenceScreen({
  initialTab = "cases",
}: {
  /** С какого раздела открыть экран: пункт меню «Справочная база» или «Research Navi». */
  initialTab?: Tab;
}) {
  const [tab, setTab] = useState<Tab>(initialTab);
  const [draft, setDraft] = useState<Filters>(EMPTY_FILTERS);
  const [applied, setApplied] = useState<Filters>(EMPTY_FILTERS);
  const [page, setPage] = useState(1);

  const provider = TABS.find((item) => item.key === tab)?.provider ?? "crd";
  const filters = useMemo(() => toFilterJson(applied), [applied]);
  const hasQuery = applied.q.trim().length > 0 || Boolean(applied.ndc.trim());
  // CRD не отдаёт записи без условия — пустой запрос не отправляем.
  const search = useSearch(
    {
      q: applied.q,
      providers: provider,
      filters,
      page,
      page_size: PAGE_SIZE,
    },
    hasQuery,
  );

  const items = hasQuery ? (search.data?.records ?? []) : [];
  const total = hasQuery ? (search.data?.total ?? 0) : 0;
  const status = search.data?.providers?.[0];

  const submit = (event?: React.FormEvent) => {
    event?.preventDefault();
    setApplied(draft);
    setPage(1);
  };

  const reset = () => {
    setDraft(EMPTY_FILTERS);
    setApplied(EMPTY_FILTERS);
    setPage(1);
  };

  const switchTab = (next: Tab) => {
    setTab(next);
    setPage(1);
    syncTabParam(next);
  };

  return (
    <Shell
      active={tab === "cases" ? "reference" : "rnavi"}
      crumbs={["NDL Research", tab === "cases" ? "Справочная база" : "Research Navi"]}
      actions={<ShareButton />}
    >
      <div className="page">
        <div className="page-head">
          <div>
            <h1 className="page-title">
              {tab === "cases" ? "Справочная база" : "Research Navi"}
            </h1>
            <p className="page-sub">
              {tab === "cases"
                ? "Вопросы и ответы библиотек Японии — справочная база CRD."
                : "Исследовательские руководства Национальной парламентской библиотеки."}
            </p>
          </div>
        </div>

        <div className="tabs" role="tablist" aria-label="Разделы справочной базы">
          {TABS.map((item) => (
            <button
              key={item.key}
              type="button"
              role="tab"
              aria-selected={tab === item.key}
              className={`tab${tab === item.key ? " active" : ""}`}
              onClick={() => switchTab(item.key)}
            >
              {item.label}
            </button>
          ))}
        </div>

        <form className="panel" style={{ marginBottom: 18 }} onSubmit={submit}>
          <div className="form-grid three">
            <div className="field full">
              <label>Поисковый запрос</label>
              <div
                className="searchbox"
                style={{ marginTop: 0, boxShadow: "none", border: "1px solid var(--line-strong)" }}
              >
                <FileQuestion />
                <input
                  value={draft.q}
                  onChange={(event) => setDraft({ ...draft, q: event.target.value })}
                  placeholder="Вопрос, тема, ключевое слово…"
                  aria-label="Поиск по справочной базе"
                />
                <button type="submit" className="btn primary small">
                  Найти
                </button>
              </div>
            </div>
            <div className="field">
              <label>NDC</label>
              <input
                className="input"
                placeholder="например, 911"
                value={draft.ndc}
                onChange={(event) => setDraft({ ...draft, ndc: event.target.value })}
              />
            </div>
            <div className="field">
              <label>Дата ответа</label>
              <div className="range-row">
                <input
                  className="input"
                  type="date"
                  value={draft.from}
                  onChange={(event) => setDraft({ ...draft, from: event.target.value })}
                />
                <span>—</span>
                <input
                  className="input"
                  type="date"
                  value={draft.until}
                  onChange={(event) => setDraft({ ...draft, until: event.target.value })}
                />
              </div>
            </div>
          </div>
          <div className="form-actions">
            <span className="helper">
              {tab === "cases"
                ? "CRD: обязательна атрибуция библиотеки-источника."
                : "Research Navi: руководства NDL по темам и регионам."}
            </span>
            <span className="spacer" />
            <button type="button" className="btn" onClick={reset}>
              Сбросить
            </button>
            <button type="submit" className="btn primary">
              Найти
            </button>
          </div>
        </form>

        <div className="results-bar">
          <span className="results-count">
            {!hasQuery ? (
              "Введите запрос или NDC"
            ) : search.loading ? (
              <>
                <Loader2 size={14} /> Поиск…
              </>
            ) : (
              <>
                <b>{total.toLocaleString("ru-RU")}</b>{" "}
                {tab === "cases" ? "кейсов" : "руководств"}
                {search.data && ` · ${search.data.took_ms} мс`}
              </>
            )}
          </span>
          <span className="results-spacer" />
        </div>

        {status && (
          <div className="source-status">
            <span>
              <i className={`dot ${status.ok ? "ok" : "err"}`} />{" "}
              {tab === "cases" ? "CRD" : "Research Navi"} · {status.elapsed_ms} мс
              {status.error ? ` · ${status.error}` : ""}
            </span>
          </div>
        )}

        {search.error && (
          <div className="note warn" style={{ marginBottom: 12 }}>
            <AlertCircle size={16} />
            <div>{search.error}</div>
          </div>
        )}

        {search.data?.warnings?.map((warning) => (
          <div className="note info" key={warning} style={{ marginBottom: 12 }}>
            <AlertCircle size={16} />
            <div>{warning}</div>
          </div>
        ))}

        {hasQuery && !search.loading && !search.error && items.length === 0 && (
          <div className="note info">
            <FileQuestion size={16} />
            <div>Ничего не найдено. Попробуйте другие ключевые слова или уберите фильтры.</div>
          </div>
        )}

        {!hasQuery && (
          <div className="note info">
            <BookOpen size={16} />
            <div>
              {tab === "cases"
                ? "Введите вопрос или тему — поиск идёт напрямую в справочную базу CRD. Пустой запрос источник не принимает."
                : "Введите тему или регион — поиск идёт напрямую в Research Navi. Пустой запрос источник не принимает."}
            </div>
          </div>
        )}

        {tab === "cases" && items.length > 0 && (
          <div className="stack-12">
            {items.map((record) => (
              <article className="case" key={record.id}>
                <div className="case-q">{record.title}</div>
                {record.description && <p className="case-a">{record.description}</p>}
                <div className="case-meta">
                  <span className="badge crd">CRD</span>
                  {record.metadata?.ptn_type && (
                    <span className="badge neutral">{record.metadata.ptn_type}</span>
                  )}
                  {libraryOf(record) && <span>{libraryOf(record)}</span>}
                  {record.issued && record.issued !== "0000-00-00" && (
                    <>
                      <span>·</span>
                      <span>{record.issued}</span>
                    </>
                  )}
                  {record.metadata?.keywords && (
                    <>
                      <span>·</span>
                      <span>{record.metadata.keywords}</span>
                    </>
                  )}
                </div>
                <div className="case-actions">
                  {record.source_url && (
                    <a
                      className="btn small primary"
                      href={record.source_url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      <ExternalLink /> Открыть кейс
                    </a>
                  )}
                </div>
              </article>
            ))}
          </div>
        )}

        {tab === "guides" && items.length > 0 && (
          <div className="guide-grid">
            {items.map((record) => (
              <article className="guide" key={record.id}>
                <h3>{record.title}</h3>
                {record.description && <p>{record.description}</p>}
                <div className="guide-foot">
                  <span className="badge ndl">Research Navi</span>
                  {libraryOf(record) && <span>{libraryOf(record)}</span>}
                  {record.source_url && (
                    <a
                      className="btn small"
                      style={{ marginLeft: "auto" }}
                      href={record.source_url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      <ExternalLink /> Открыть
                    </a>
                  )}
                </div>
              </article>
            ))}
          </div>
        )}

        {total > PAGE_SIZE && (
          <nav className="pagination" aria-label="Страницы">
            <button
              type="button"
              className="page-btn"
              disabled={page <= 1}
              onClick={() => setPage((value) => Math.max(1, value - 1))}
            >
              <ChevronLeft />
            </button>
            <span className="page-btn active">{page}</span>
            <span className="helper" style={{ padding: "0 8px" }}>
              из {Math.min(Math.ceil(total / PAGE_SIZE), MAX_PAGE)}
            </span>
            <button
              type="button"
              className="page-btn"
              disabled={page >= Math.min(Math.ceil(total / PAGE_SIZE), MAX_PAGE)}
              onClick={() => setPage((value) => value + 1)}
            >
              <ChevronRight />
            </button>
          </nav>
        )}
      </div>
    </Shell>
  );
}
