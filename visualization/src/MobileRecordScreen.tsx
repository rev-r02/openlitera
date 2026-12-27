import { useState } from "react";
import {
  ArrowLeft,
  Download,
  ExternalLink,
  Loader2,
  Quote,
  Star,
} from "lucide-react";
import { api } from "./api";
import type { ApiRecord } from "./api";
import { PROVIDER_LABEL } from "./api-data";
import { Badge, Cover, Notice } from "./components";
import { favorites, useIsFavorite } from "./favorites";
import { useUiSettings } from "./settings";
import { useRecord } from "./hooks";

type Tab = "Описание" | "Где найти" | "Онлайн" | "Цитирование";
const TABS: Tab[] = ["Описание", "Где найти", "Онлайн", "Цитирование"];

export default function MobileRecordScreen({
  provider = "ndl_search",
  record = "",
  onBack,
}: {
  provider?: string;
  record?: string;
  onBack?: () => void;
}) {
  const [tab, setTab] = useState<Tab>("Описание");
  const [copied, setCopied] = useState(false);
  const detail = useRecord(provider, record);
  const data: ApiRecord | null = detail.data;
  const saved = useIsFavorite(data?.provider ?? "", data?.id ?? "");
  const { settings } = useUiSettings();

  const copyCitation = async () => {
    if (!data) return;
    try {
      const { citation } = await api.cite(data.provider, data.id, "sist02");
      if (navigator.clipboard) {
        await navigator.clipboard.writeText(citation);
        setCopied(true);
        window.setTimeout(() => setCopied(false), 2000);
      }
    } catch {
      setCopied(false);
    }
  };

  const download = async () => {
    if (!data) return;
    try {
      const body = await api.export(data.provider, data.id, "ris");
      const blob = new Blob([body], { type: "text/plain;charset=utf-8" });
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = `${data.id}.ris`;
      link.click();
      URL.revokeObjectURL(link.href);
    } catch {
      /* экспорт недоступен для этого источника */
    }
  };

  const cover = data
    ? {
        a: "#D9C7A3",
        b: "#B08D57",
        glyph: (data.title ?? "書").trim().charAt(0) || "書",
        url: data.thumbnail_url ? api.thumbnailProxy(data.thumbnail_url) : undefined,
      }
    : { a: "#D9C7A3", b: "#B08D57", glyph: "書" };

  return (
    <div className="mobile-frame">
      <div className="mobile-status">
        <span>9:41</span>
        <span>Запись</span>
        <span>100%</span>
      </div>

      <header className="mobile-top">
        <button type="button" className="icon-btn" aria-label="Назад" onClick={onBack}>
          <ArrowLeft />
        </button>
        <h1 style={{ fontSize: 15 }}>Запись</h1>
        <button
          type="button"
          className={`icon-btn${saved ? " on" : ""}`}
          aria-label={saved ? "Убрать из избранного" : "В избранное"}
          aria-pressed={saved}
          disabled={!data}
          onClick={() => {
            if (!data) return;
            favorites.toggle({
              provider: data.provider,
              id: data.id,
              title: data.title ?? "Без заголовка",
              subtitle: [data.publisher, data.issued].filter(Boolean).join(" · "),
            });
          }}
        >
          <Star style={saved ? { fill: "currentColor" } : undefined} />
        </button>
      </header>

      <div className="mobile-body">
        {detail.loading && (
          <p className="helper">
            <Loader2 size={14} className="spin" /> Загрузка записи…
          </p>
        )}

        {detail.error && <Notice tone="warn">{detail.error}</Notice>}

        {!record && !detail.loading && (
          <Notice tone="info">Запись не выбрана — откройте её из мобильного поиска.</Notice>
        )}

        {data && (
          <>
            <div className="mobile-record-head">
              <Cover cover={cover} />
              <div>
                <h2>{data.title}</h2>
                {settings.transliteration && data.title_transcription && <p>{data.title_transcription}</p>}
                <p style={{ color: "var(--ink)", fontSize: 12 }}>
                  {[data.creators?.join(", "), data.publisher, data.issued]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
                <div className="result-badges">
                  <Badge tone="ndl">{PROVIDER_LABEL[data.provider] ?? data.provider}</Badge>
                  {data.material_type && <Badge tone="neutral">{data.material_type}</Badge>}
                  {data.availability === "online" && <Badge tone="online">Онлайн</Badge>}
                </div>
              </div>
            </div>

            <div className="mobile-record-tabs" role="tablist">
              {TABS.map((label) => (
                <button
                  key={label}
                  type="button"
                  className={tab === label ? "active" : ""}
                  onClick={() => setTab(label)}
                >
                  {label}
                </button>
              ))}
            </div>

            {tab === "Описание" && (
              <>
                {data.description && (
                  <p className="muted" style={{ fontSize: 12.5, lineHeight: 1.65, marginTop: 12 }}>
                    {data.description}
                  </p>
                )}
                {data.subjects.length > 0 && (
                  <>
                    <div className="section-title">Предмет</div>
                    <div className="result-badges">
                      {data.subjects.slice(0, 6).map((subject) => (
                        <Badge key={subject} tone="neutral">
                          {subject}
                        </Badge>
                      ))}
                    </div>
                  </>
                )}
                <div className="section-title">Идентификаторы</div>
                <dl
                  className="meta-grid"
                  style={{ gridTemplateColumns: "96px minmax(0, 1fr)", marginTop: 0 }}
                >
                  {Object.entries(data.identifiers ?? {}).map(([key, value]) => (
                    <div key={key} style={{ display: "contents" }}>
                      <dt>{key}</dt>
                      <dd>{value}</dd>
                    </div>
                  ))}
                  {Object.keys(data.identifiers ?? {}).length === 0 && (
                    <>
                      <dt>ID</dt>
                      <dd>{data.id}</dd>
                    </>
                  )}
                </dl>
              </>
            )}

            {tab === "Где найти" && (
              <>
                <div className="section-title">Библиотеки и шифры</div>
                {data.holdings.length === 0 && (
                  <p className="muted" style={{ fontSize: 12.5 }}>
                    Нет данных о библиотеках.
                  </p>
                )}
                {data.holdings.map((holding, index) => (
                  <div className="holding" key={index}>
                    <div className="holding-icon">
                      <ExternalLink size={14} />
                    </div>
                    <div>
                      <b>{holding.library}</b>
                      {holding.call_number && <span>шифр {holding.call_number}</span>}
                    </div>
                  </div>
                ))}
              </>
            )}

            {tab === "Онлайн" && (
              <>
                <Notice tone={data.availability === "online" ? "ok" : "info"}>
                  {data.availability === "online"
                    ? "Цифровая копия доступна в интернете."
                    : "Онлайн-доступ не указан."}
                </Notice>
                {data.source_url && (
                  <a
                    className="btn"
                    style={{ width: "100%", justifyContent: "center", marginTop: 8 }}
                    href={data.source_url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    <ExternalLink /> Открыть источник
                  </a>
                )}
              </>
            )}

            {tab === "Цитирование" && (
              <>
                <Notice tone="info">
                  Цитата в стиле SIST 02 формируется бэкендом по метаданным записи.
                </Notice>
                <button
                  type="button"
                  className="btn"
                  style={{ width: "100%", justifyContent: "center", marginTop: 8 }}
                  onClick={copyCitation}
                >
                  <Quote /> {copied ? "Скопировано" : "Копировать цитату"}
                </button>
              </>
            )}

            <div className="mobile-cta">
              {data.source_url && (
                <a
                  className="btn primary"
                  style={{ width: "100%", justifyContent: "center" }}
                  href={data.source_url}
                  target="_blank"
                  rel="noreferrer"
                >
                  <ExternalLink /> Открыть в {PROVIDER_LABEL[data.provider] ?? data.provider}
                </a>
              )}
              <button
                type="button"
                className="btn"
                style={{ width: "100%", justifyContent: "center", marginTop: 8 }}
                onClick={download}
              >
                <Download /> Экспорт RIS
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
