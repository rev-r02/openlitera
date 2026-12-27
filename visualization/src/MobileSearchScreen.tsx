import { useEffect, useMemo, useState } from "react";
import { ChevronRight, Loader2, Search } from "lucide-react";
import { api } from "./api";
import type { ApiRecord } from "./api";
import { PROVIDER_LABEL, toResultItem } from "./api-data";
import { Badge, Cover } from "./components";
import { useSearch } from "./hooks";
import MobileRecordScreen from "./MobileRecordScreen";

type SourceTab = "all" | "books" | "digital" | "parliament" | "reference";

const TABS: { key: SourceTab; label: string; filters?: Record<string, string[]> }[] = [
  { key: "all", label: "Все" },
  { key: "books", label: "Книги", filters: { type: ["bibliographic"] } },
  { key: "digital", label: "Цифровые", filters: { type: ["digital"] } },
  {
    key: "parliament",
    label: "Парламент",
    filters: {
      type: ["parliament_speech", "imperial_speech", "parliament_meeting", "imperial_meeting"],
    },
  },
  { key: "reference", label: "Справка", filters: { type: ["reference_case", "research_guide"] } },
];

const PAGE_SIZE = 20;

export default function MobileSearchScreen() {
  const [input, setInput] = useState("");
  const [submitted, setSubmitted] = useState("");
  const [tab, setTab] = useState<SourceTab>("all");
  const [extra, setExtra] = useState<ApiRecord[]>([]);
  const [selected, setSelected] = useState<ApiRecord | null>(null);

  useEffect(() => {
    if (!input.trim()) return;
    const timer = setTimeout(() => setSubmitted(input.trim()), 400);
    return () => clearTimeout(timer);
  }, [input]);

  const filters = useMemo(() => {
    const values = TABS.find((item) => item.key === tab)?.filters;
    return values ? JSON.stringify(values) : undefined;
  }, [tab]);

  const { data, loading, error } = useSearch({
    q: submitted,
    page: 1,
    page_size: PAGE_SIZE,
    filters,
  });

  const records = useMemo(() => {
    const first = data?.records ?? [];
    const seen = new Set(first.map((record) => `${record.provider}:${record.id}`));
    return [...first, ...extra.filter((record) => !seen.has(`${record.provider}:${record.id}`))];
  }, [data, extra]);

  const items = records.map((record) => toResultItem(record, api.thumbnailProxy));
  const total = data?.total ?? 0;
  const canLoadMore = records.length < Math.min(total, 500);

  const loadMore = () => {
    if (!data) return;
    // Следующая страница: сервер отдаёт по 20; добираем к уже показанным.
    const page = Math.floor(records.length / PAGE_SIZE) + 1;
    void api
      .search({ q: submitted, page, page_size: PAGE_SIZE, filters })
      .then((next) => setExtra((prev) => [...prev, ...next.records]))
      .catch(() => undefined);
  };

  if (selected) {
    return (
      <MobileRecordScreen
        provider={selected.provider}
        record={selected.id}
        onBack={() => setSelected(null)}
      />
    );
  }

  return (
    <div className="mobile-frame">
      <div className="mobile-status">
        <span>9:41</span>
        <span>NDL Research</span>
        <span>100%</span>
      </div>

      <header className="mobile-top">
        <h1>NDL Research</h1>
      </header>

      <div className="mobile-body">
        <div className="mobile-search">
          <Search />
          <input
            value={input}
            onChange={(event) => setInput(event.target.value)}
            placeholder="桜, ISBN, автор…"
            aria-label="Мобильный поиск"
            style={{ border: "none", background: "transparent", outline: "none", flex: 1 }}
          />
        </div>

        <div className="mobile-tabs" role="tablist" aria-label="Источники">
          {TABS.map((item) => (
            <button
              key={item.key}
              type="button"
              className={`mobile-tab${tab === item.key ? " active" : ""}`}
              aria-selected={tab === item.key}
              onClick={() => {
                setTab(item.key);
                setExtra([]);
              }}
            >
              {item.label}
            </button>
          ))}
        </div>

        <div className="mobile-meta">
          <span>
            {loading && !data ? (
              <b>Ищем…</b>
            ) : (
              <>
                <b>{total.toLocaleString("ru-RU")}</b> результатов
              </>
            )}
          </span>
        </div>

        {data?.providers?.length ? (
          <div className="source-status" style={{ marginBottom: 10 }}>
            {data.providers.map((provider) => (
              <span key={provider.provider}>
                <i className={`dot ${provider.ok ? "ok" : "err"}`} />{" "}
                {PROVIDER_LABEL[provider.provider] ?? provider.provider}
              </span>
            ))}
          </div>
        ) : null}

        {error && <div className="note warn">{error}</div>}

        {!submitted && !loading && (
          <div className="note info">Введите запрос — поиск идёт по пяти источникам.</div>
        )}

        {submitted && !loading && !error && items.length === 0 && (
          <div className="note info">Ничего не найдено.</div>
        )}

        {items.map((item) => {
          const record = records.find((r) => r.id === item.id);
          return (
            <article
              className="mobile-card"
              key={`${item.provider}:${item.id}`}
              onClick={() => record && setSelected(record)}
              role="button"
              tabIndex={0}
              onKeyDown={(event) => {
                if ((event.key === "Enter" || event.key === " ") && record) setSelected(record);
              }}
            >
              <Cover cover={item.cover} size="sm" />
              <div style={{ minWidth: 0, flex: 1 }}>
                <h3>{item.title}</h3>
                <p>
                  {item.subtitle}
                  {item.meta ? ` · ${item.meta}` : ""}
                </p>
                <div className="result-badges">
                  {item.badges.slice(0, 2).map((badge) => (
                    <Badge key={badge.label} tone={badge.tone}>
                      {badge.label}
                    </Badge>
                  ))}
                </div>
              </div>
              <ChevronRight size={16} color="var(--muted-2)" />
            </article>
          );
        })}

        {loading && data ? (
          <p className="helper">
            <Loader2 size={14} className="spin" /> Загрузка…
          </p>
        ) : null}

        {canLoadMore && records.length > 0 && (
          <button
            type="button"
            className="btn"
            style={{ width: "100%", justifyContent: "center", marginTop: 10 }}
            onClick={loadMore}
          >
            Показать ещё
          </button>
        )}

        {records.length > 0 && (
          <div className="limit-note" style={{ marginTop: 12 }}>
            Доступны первые 500 результатов. Уточните запрос, чтобы увидеть больше.
          </div>
        )}
      </div>
    </div>
  );
}
