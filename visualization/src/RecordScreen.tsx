import { useContext, useState } from "react";
import {
  AlertCircle,
  ArrowLeft,
  BookOpen,
  Building2,
  Check,
  Download,
  ExternalLink,
  FileText,
  Loader2,
  MapPin,
  Quote,
  Star,
} from "lucide-react";
import { api, type ApiRecord } from "./api";
import { Shell, Badge, Cover, Notice, ExternalRow, NavContext, ShareButton } from "./components";
import { useCitation, useRecord } from "./hooks";
import { PROVIDER_LABEL } from "./api-data";
import { favorites, useIsFavorite } from "./favorites";
import { useUiSettings } from "./settings";

type Tab = "Описание" | "Где найти" | "Онлайн" | "Связанное" | "Цитирование";
const TABS: Tab[] = ["Описание", "Где найти", "Онлайн", "Связанное", "Цитирование"];

function readParams(): { provider: string; record: string } {
  const params = new URLSearchParams(window.location.search);
  return {
    provider: params.get("provider") ?? "ndl_search",
    record: params.get("record") ?? "",
  };
}

export default function RecordScreen(props: { provider?: string; record?: string }) {
  const [tab, setTab] = useState<Tab>("Описание");
  const [copied, setCopied] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const nav = useContext(NavContext);
  const { settings } = useUiSettings();

  const fallback = readParams();
  const provider = props.provider ?? fallback.provider;
  const record = props.record ?? fallback.record;
  const detail = useRecord(provider, record);
  const data = detail.data;
  // Хук вызывается до раннего возврата, поэтому пустые значения допустимы.
  const saved = useIsFavorite(data?.provider ?? "", data?.id ?? "");

  const cite = useCitation(provider, record, "sist02");
  const citeAPA = useCitation(provider, record, "apa");
  const citeMLA = useCitation(provider, record, "mla");

  // Ссылка ведёт на эту же карточку: состояние экрана живёт в адресе.

  const download = async (format: string) => {
    setExporting(true);
    setExportError(null);
    try {
      const payload = await api.export(provider, record, format);
      const blob = new Blob([payload], { type: "text/plain;charset=utf-8" });
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = `${record}.${format}`;
      link.click();
      URL.revokeObjectURL(link.href);
    } catch (err) {
      setExportError(err instanceof Error ? err.message : "Экспорт недоступен.");
    } finally {
      setExporting(false);
    }
  };

  const copyCitation = async () => {
    const text = cite.data?.citation ?? "";
    if (navigator.clipboard) {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  if (detail.loading) {
    return (
      <Shell
        active="catalog"
        crumbs={["NDL Research", "Каталог", "Загрузка…"]}
      >
        <div className="page" style={{ maxWidth: 1120, display: "flex", alignItems: "center", justifyContent: "center", minHeight: 400 }}>
          <Loader2 size={28} className="spin" />
          <span className="helper" style={{ marginLeft: 12 }}>Загрузка записи…</span>
        </div>
      </Shell>
    );
  }

  if (detail.error || !data) {
    return (
      <Shell
        active="catalog"
        crumbs={["NDL Research", "Каталог", "Ошибка"]}
      >
        <div className="page" style={{ maxWidth: 1120 }}>
          <button
            type="button"
            className="btn ghost small"
            style={{ marginBottom: 14 }}
            onClick={() => nav?.({ kind: "screen", key: "catalog" })}
          >
            <ArrowLeft /> Назад к результатам
          </button>
          <div className="note warn">
            <AlertCircle size={16} />
            <div>
              {record
                ? (detail.error ?? "Запись не найдена.")
                : "Не указан идентификатор записи. Откройте карточку из результатов поиска."}
            </div>
          </div>
        </div>
      </Shell>
    );
  }

  const coverProps = {
    a: "#D9C7A3",
    b: "#B08D57",
    glyph: (data.title ?? "書").trim().charAt(0) || "書",
    url: data.thumbnail_url ? api.thumbnailProxy(data.thumbnail_url) : undefined,
  };

  return (
    <Shell
      active="catalog"
      crumbs={["NDL Research", "Каталог", (data.title ?? "Без заголовка").slice(0, 40)]}
      actions={
        <>
          <ShareButton />
          <button
            type="button"
            className={`icon-btn${saved ? " on" : ""}`}
            aria-label={saved ? "Убрать из избранного" : "В избранное"}
            aria-pressed={saved}
            title={saved ? "Убрать из избранного" : "В избранное"}
            onClick={() =>
              favorites.toggle({
                provider: data.provider,
                id: data.id,
                title: data.title ?? "Без заголовка",
                subtitle: [data.publisher, data.issued].filter(Boolean).join(" · "),
              })
            }
          >
            <Star style={saved ? { fill: "currentColor" } : undefined} />
          </button>
        </>
      }
    >
      <div className="page" style={{ maxWidth: 1120 }}>
        <button
          type="button"
          className="btn ghost small"
          style={{ marginBottom: 14 }}
          onClick={() => nav?.({ kind: "screen", key: "catalog" })}
        >
          <ArrowLeft /> Назад к результатам
        </button>

        <div className="panel">
          <div style={{ display: "grid", gridTemplateColumns: "190px minmax(0, 1fr)", gap: 26 }}>
            <div>
              <Cover cover={coverProps ?? { a: "#D9C7A3", b: "#B08D57", glyph: (data.title ?? "書").trim().charAt(0) || "書" }} size="lg" />
              {data.source_url && (
                <a className="btn" style={{ width: "100%", justifyContent: "center", marginTop: 12 }} href={data.source_url} target="_blank" rel="noreferrer">
                  <ExternalLink /> Открыть копию
                </a>
              )}
              <p className="small muted" style={{ marginTop: 8, textAlign: "center" }}>
                {PROVIDER_LABEL[data.provider] ?? data.provider}
              </p>
            </div>

            <div>
              <h1 className="page-title" style={{ fontSize: 32 }}>
                {data.title}
              </h1>
              {settings.transliteration && data.title_transcription && (
                <div className="detail-transcription" style={{ fontSize: 12.5 }}>
                  {data.title_transcription}
                </div>
              )}
              <p className="page-sub" style={{ marginTop: 8 }}>
                {[
                  data.creators?.join(", "),
                  data.publisher ?? "",
                  data.issued ?? "",
                  data.metadata?.extent ?? "",
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
              <div className="detail-badges" style={{ marginTop: 10 }}>
                <Badge tone="ndl">{PROVIDER_LABEL[data.provider] ?? data.provider}</Badge>
                {data.material_type && <Badge tone="neutral">{data.material_type}</Badge>}
                {data.availability === "online" && <Badge tone="online">Онлайн</Badge>}
                {data.availability === "ndl" && <Badge tone="limited">В NDL</Badge>}
              </div>

              <div className="row" style={{ gap: 8, marginTop: 16, flexWrap: "wrap" }}>
                {data.source_url && (
                  <a className="btn primary" href={data.source_url} target="_blank" rel="noreferrer">
                    <ExternalLink /> Открыть в {PROVIDER_LABEL[data.provider] ?? data.provider}
                  </a>
                )}
                <button type="button" className="btn" onClick={() => download("ris")} disabled={exporting}>
                  <Download /> RIS
                </button>
                <button type="button" className="btn" onClick={() => download("bibtex")} disabled={exporting}>
                  <Download /> BibTeX
                </button>
                <button type="button" className="btn" onClick={copyCitation}>
                  <Quote /> {copied ? "Скопировано" : "Цитата"}
                </button>
              </div>

              {exportError && (
                <div className="note warn" style={{ marginTop: 12 }}>
                  <AlertCircle size={16} />
                  <div>{exportError}</div>
                </div>
              )}

              {data.availability === "online" && (
                <div className="note ok" style={{ marginTop: 16 }}>
                  <Check />
                  <div>Цифровая копия доступна в интернете. Оригинал хранится в источнике.</div>
                </div>
              )}
            </div>
          </div>

          <div className="detail-tabs" style={{ margin: "22px -20px 0", padding: "0 14px" }} role="tablist">
            {TABS.map((label) => (
              <button
                key={label}
                type="button"
                role="tab"
                aria-selected={tab === label}
                className={`detail-tab${tab === label ? " active" : ""}`}
                onClick={() => setTab(label)}
              >
                {label}
              </button>
            ))}
          </div>

          <div style={{ paddingTop: 18 }}>
            {tab === "Описание" && <DescriptionTab record={data} />}
            {tab === "Где найти" && <HoldingsTab record={data} />}
            {tab === "Онлайн" && <OnlineTab record={data} />}
            {tab === "Связанное" && <RelatedTab record={data} />}
            {tab === "Цитирование" && <CitationTab cite={cite} citeAPA={citeAPA} citeMLA={citeMLA} onDownload={download} />}
          </div>
        </div>
      </div>
    </Shell>
  );
}

function DescriptionTab({ record }: { record: ApiRecord }) {
  return (
    <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1.6fr) minmax(260px, 1fr)", gap: 28 }}>
      <div>
        {record.description && (
          <p style={{ fontSize: 13.5, lineHeight: 1.75, color: "var(--ink)", whiteSpace: "pre-wrap" }}>
            {record.description}
          </p>
        )}
        {record.subjects.length > 0 && (
          <>
            <div className="section-title">Предмет</div>
            <div className="row" style={{ gap: 5, flexWrap: "wrap" }}>
              {record.subjects.map((s, i) => (
                <Badge key={i} tone="neutral">{s}</Badge>
              ))}
            </div>
          </>
        )}
      </div>
      <div>
        <dl className="meta-grid" style={{ gridTemplateColumns: "110px minmax(0, 1fr)", marginTop: 0 }}>
          {record.publisher && (<><dt>Издатель</dt><dd>{record.publisher}</dd></>)}
          {record.language && (<><dt>Язык</dt><dd>{record.language}</dd></>)}
          {record.issued && (<><dt>Год</dt><dd>{record.issued}</dd></>)}
          {record.metadata?.extent && (<><dt>Объём</dt><dd>{record.metadata.extent}</dd></>)}
          {record.metadata?.issn && (<><dt>ISSN</dt><dd>{record.metadata.issn}</dd></>)}
          {record.identifiers.isbn && (<><dt>ISBN</dt><dd>{record.identifiers.isbn}</dd></>)}
          {record.identifiers.JPNO && (<><dt>JPNO</dt><dd>{record.identifiers.JPNO}</dd></>)}
          {record.identifiers.ndlBibId && (<><dt>NDLBibID</dt><dd>{record.identifiers.ndlBibId}</dd></>)}
          {record.metadata?.series && (<><dt>Серия</dt><dd>{record.metadata.series}</dd></>)}
        </dl>
      </div>
    </div>
  );
}

function HoldingsTab({ record }: { record: ApiRecord }) {
  if (record.holdings.length === 0) {
    return <Notice tone="info">Нет данных о библиотеках.</Notice>;
  }
  return (
    <div>
      <div className="section-title">Библиотеки и шифры</div>
      <div className="stack-12">
        {record.holdings.map((h, i) => (
          <div className="holding" key={i}>
            <span className="holding-icon"><Building2 /></span>
            <div style={{ flex: 1 }}>
              <b>{h.library}</b>
              {h.library_code && <span> · код {h.library_code}</span>}
              {h.call_number && (
                <>
                  <br />
                  <span className="call-number">{h.call_number}</span>
                </>
              )}
            </div>
            {/* Адреса в holdings нет — открываем поиск по названию библиотеки. */}
            <a
              className="btn small"
              href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(h.library)}`}
              target="_blank"
              rel="noreferrer"
            >
              <MapPin /> На карте
            </a>
          </div>
        ))}
      </div>
      <Notice tone="info">
        API не передаёт данные о занятости экземпляра. Уточните наличие на сайте библиотеки.
      </Notice>
    </div>
  );
}

function OnlineTab({ record }: { record: ApiRecord }) {
  if (record.availability !== "online" && !record.thumbnail_url) {
    return <Notice tone="info">Онлайн-доступ не указан.</Notice>;
  }
  return (
    <div>
      {record.availability === "online" && (
        <Notice tone="ok">Цифровая копия доступна в интернете.</Notice>
      )}
      <div className="section-title">Ссылки</div>
      <div className="stack-10">
        {record.source_url && (
          <ExternalRow label={PROVIDER_LABEL[record.provider] ?? record.provider} host={record.source_url} />
        )}
        {record.metadata?.doi && (
          <ExternalRow label="DOI" host="doi.org" />
        )}
      </div>
    </div>
  );
}

function RelatedTab({ record }: { record: ApiRecord }) {
  const isPartOf = record.metadata?.isPartOf;
  const series = record.metadata?.series;
  const issn = record.metadata?.issn;
  return (
    <div>
      {isPartOf && (
        <>
          <div className="section-title">Входит в</div>
          <div className="related-link">
            <BookOpen /> {isPartOf} <span>isPartOf</span>
          </div>
        </>
      )}
      {series && series !== isPartOf && (
        <div className="related-link">
          <BookOpen /> {series} <span>series</span>
        </div>
      )}
      {issn && (
        <div className="related-link">
          <FileText /> ISSN {issn} <span>issn</span>
        </div>
      )}
      <Notice tone="info">Связанные записи определяются по метаданным (isPartOf, series, ISSN).</Notice>
    </div>
  );
}

function CitationTab({
  cite,
  citeAPA,
  citeMLA,
  onDownload,
}: {
  cite: ReturnType<typeof useCitation>;
  citeAPA: ReturnType<typeof useCitation>;
  citeMLA: ReturnType<typeof useCitation>;
  onDownload: (format: string) => void;
}) {
  return (
    <div>
      {cite.loading ? (
        <p className="helper"><Loader2 size={14} /> Загрузка цитат…</p>
      ) : cite.data ? (
        <>
          <div className="section-title">SIST 02</div>
          <div className="citation">{cite.data.citation}</div>
        </>
      ) : cite.error ? (
        <p className="helper muted">{cite.error}</p>
      ) : null}

      {citeAPA.data && (
        <>
          <div className="section-title">APA 7</div>
          <div className="citation">{citeAPA.data.citation}</div>
        </>
      )}

      {citeMLA.data && (
        <>
          <div className="section-title">MLA 9</div>
          <div className="citation">{citeMLA.data.citation}</div>
        </>
      )}

      <div className="row mt-12" style={{ gap: 6 }}>
        <button type="button" className="btn small" onClick={() => onDownload("ris")} disabled={cite.loading}>
          Скачать .ris
        </button>
        <button type="button" className="btn small" onClick={() => onDownload("bibtex")} disabled={cite.loading}>
          Скачать .bib
        </button>
      </div>
      <Notice tone="info">
        Проверьте цитату: для японских имён порядок «фамилия — имя» зависит от стиля.
      </Notice>
    </div>
  );
}
