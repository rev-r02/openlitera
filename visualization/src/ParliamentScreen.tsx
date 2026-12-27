import { useMemo, useState } from "react";
import {
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  Download,
  ExternalLink,
  FileText,
  Loader2,
  Quote,
  Share2,
  X,
} from "lucide-react";
import { api, type ApiRecord } from "./api";
import { Shell, ShareButton } from "./components";
import { useRecord, useSearch } from "./hooks";

export type ParliamentKind = "national" | "imperial";
type Kind = ParliamentKind;
type Mode = "records" | "meetings";

const KINDS: { key: Kind; label: string; provider: string }[] = [
  { key: "national", label: "Национальный", provider: "kokkai" },
  { key: "imperial", label: "Имперский", provider: "teikoku" },
];

const MODES: { key: Mode; label: string }[] = [
  { key: "records", label: "Выступления" },
  { key: "meetings", label: "Заседания" },
];

const HOUSES = ["衆議院", "参議院", "貴族院"];
const ROLES = ["議員", "証人", "参考人"];

const PAGE_SIZE = 20;
/** Дальше 1000 записей пагинация источника не нужна — уточняйте запрос. */
const MAX_PAGE = Math.ceil(500 / PAGE_SIZE);

interface Filters {
  q: string;
  house: string;
  session: string;
  from: string;
  until: string;
  speaker: string;
  group: string;
  role: string;
}

const EMPTY_FILTERS: Filters = {
  q: "",
  house: "",
  session: "",
  from: "",
  until: "",
  speaker: "",
  group: "",
  role: "",
};

function toFilterJson(filters: Filters): string | undefined {
  const out: Record<string, string[]> = {};
  if (filters.house) out.house = [filters.house];
  if (filters.session) {
    out.session_from = [filters.session];
    out.session_to = [filters.session];
  }
  if (filters.from) out.from = [filters.from];
  if (filters.until) out.until = [filters.until];
  if (filters.speaker.trim()) out.speaker = [filters.speaker.trim()];
  if (filters.group.trim()) out.speaker_group = [filters.group.trim()];
  if (filters.role) out.speaker_role = [filters.role];
  return Object.keys(out).length ? JSON.stringify(out) : undefined;
}

interface Speech {
  record: ApiRecord;
  speaker: string;
  party: string;
  position: string;
  session: string;
  house: string;
  meeting: string;
  issue: string;
  date: string;
  snippet: string;
  speechCount: string;
  pdfUrl: string | null;
}

function toSpeech(record: ApiRecord): Speech {
  const meta = record.metadata ?? {};
  const snippetSource = record.description ?? record.text ?? "";
  const flat = snippetSource.replace(/\s+/g, " ").trim();
  return {
    record,
    speaker: meta.speaker || record.creators?.[0] || record.title,
    party: meta.speaker_group ?? "",
    position: meta.speaker_position ?? "",
    session: meta.session ? `第${meta.session}回国会` : "",
    house: meta.house ?? "",
    meeting: meta.meeting ?? "",
    issue: meta.issue ?? "",
    date: meta.date ?? record.issued ?? "",
    snippet: flat.length > 320 ? `${flat.slice(0, 320)}…` : flat,
    speechCount: meta.speech_count ?? "",
    pdfUrl: meta.pdf_url ?? null,
  };
}

function MeetingCard({
  item,
  onOpen,
}: {
  item: Speech;
  onOpen: () => void;
}) {
  const { record } = item;
  const isMeeting = record.record_type.endsWith("_meeting");
  return (
    <div className="speech">
      <div className="speech-head">
        <div>
          <div className="speech-meeting">
            {[item.session, item.house, item.meeting, item.issue, item.date]
              .filter(Boolean)
              .map((part, index) => (
                <span key={`${part}-${index}`}>
                  {index > 0 && <span style={{ color: "var(--muted-2)" }}> · </span>}
                  {part}
                </span>
              ))}
          </div>
          <div className="speech-speaker">
            {isMeeting ? record.title : item.speaker}
            {!isMeeting && item.party && <span> · {item.party}</span>}
            {!isMeeting && item.position && (
              <span style={{ color: "var(--muted-2)" }}> · {item.position}</span>
            )}
            {isMeeting && item.speechCount && (
              <span style={{ color: "var(--muted-2)" }}>
                {" "}
                · {item.speechCount} выступлений
              </span>
            )}
          </div>
        </div>
        <div className="row" style={{ gap: 6 }}>
          <button type="button" className="btn small" onClick={onOpen}>
            {isMeeting ? <FileText /> : <Quote />}
            {isMeeting ? "Открыть" : "Текст"}
          </button>
          {record.source_url && (
            <a
              className="btn small"
              href={record.source_url}
              target="_blank"
              rel="noreferrer"
            >
              <ExternalLink /> Источник
            </a>
          )}
        </div>
      </div>
      {item.snippet && <div className="speech-text">{item.snippet}</div>}
      <div className="speech-actions">
        <button type="button" className="btn small primary" onClick={onOpen}>
          <FileText /> Открыть заседание
        </button>
        <button
          type="button"
          className="btn small"
          onClick={() => {
            if (navigator.clipboard) {
              void navigator.clipboard.writeText(record.source_url ?? record.title);
            }
          }}
        >
          <Share2 /> Ссылка
        </button>
      </div>
    </div>
  );
}

function SpeechDrawer({
  record,
  onClose,
}: {
  record: ApiRecord;
  onClose: () => void;
}) {
  const detail = useRecord(record.provider, record.id);
  const full = detail.data ?? record;
  const meta = full.metadata ?? {};
  const [citation, setCitation] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  const body = full.text || full.description || "";

  const copyCitation = async () => {
    try {
      const text = citation ?? (await api.cite(full.provider, full.id, "sist02")).citation;
      setCitation(text);
      if (navigator.clipboard) {
        await navigator.clipboard.writeText(text);
        setCopied(true);
        window.setTimeout(() => setCopied(false), 2000);
      }
    } catch {
      setCopied(false);
    }
  };

  const download = async (format: string) => {
    setExporting(true);
    setExportError(null);
    try {
      const payload = await api.export(full.provider, full.id, format);
      const blob = new Blob([payload], { type: "text/plain;charset=utf-8" });
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = `${full.id}.${format}`;
      link.click();
      URL.revokeObjectURL(link.href);
    } catch (err) {
      setExportError(err instanceof Error ? err.message : "Экспорт недоступен.");
    } finally {
      setExporting(false);
    }
  };

  const meetingUrl = meta.meeting_url ?? full.source_url;

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <div className="drawer" onClick={(event) => event.stopPropagation()}>
        <div className="drawer-head">
          <div>
            <h2>{full.title}</h2>
            <p>
              {[meta.speaker, meta.speaker_group, meta.speaker_position]
                .filter(Boolean)
                .join(" · ") || "会議録情報"}
            </p>
            <p>
              {[
                meta.session ? `第${meta.session}回国会` : "",
                meta.house,
                meta.meeting,
                meta.issue,
                meta.date,
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
          </div>
          <button
            type="button"
            className="icon-btn"
            aria-label="Закрыть"
            onClick={onClose}
          >
            <X />
          </button>
        </div>

        <div className="drawer-body">
          {detail.loading && (
            <p className="helper">
              <Loader2 size={14} /> Загружаю полный текст…
            </p>
          )}
          {detail.error && (
            <div className="note warn">
              <AlertCircle size={16} />
              <div>{detail.error} Показаны данные из результатов поиска.</div>
            </div>
          )}

          <div className="speech-block">
            <div className="who">
              <b>{meta.speaker || full.title}</b>
              {meta.speaker_group && <span> · {meta.speaker_group}</span>}
              <span style={{ marginLeft: "auto", color: "var(--muted-2)", fontSize: 11 }}>
                {meta.date ?? full.issued ?? ""}
              </span>
            </div>
            {body ? (
              <p style={{ whiteSpace: "pre-wrap" }}>{body}</p>
            ) : (
              <p className="helper">Полный текст через API не передаётся — откройте источник.</p>
            )}
          </div>

          <div className="form-actions" style={{ flexWrap: "wrap", gap: 8 }}>
            <button type="button" className="btn small primary" onClick={copyCitation}>
              <Quote /> {copied ? "Цитата скопирована" : "Скопировать цитату"}
            </button>
            <button type="button" className="btn small" onClick={() => download("ris")} disabled={exporting}>
              <Download /> RIS
            </button>
            <button type="button" className="btn small" onClick={() => download("bibtex")} disabled={exporting}>
              <Download /> BibTeX
            </button>
            {meetingUrl && (
              <a className="btn small" href={meetingUrl} target="_blank" rel="noreferrer">
                <ExternalLink /> Заседание на сайте NDL
              </a>
            )}
            {meta.pdf_url && (
              <a className="btn small" href={meta.pdf_url} target="_blank" rel="noreferrer">
                <Download /> PDF
              </a>
            )}
          </div>

          {citation && (
            <div className="note info" style={{ marginTop: 12 }}>
              <Quote size={16} />
              <div>{citation}</div>
            </div>
          )}
          {exportError && (
            <div className="note warn" style={{ marginTop: 12 }}>
              <AlertCircle size={16} />
              <div>{exportError}</div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export default function ParliamentScreen({
  initialKind = "national",
}: {
  /** С какого парламента открыть экран: пункт меню «Парламент» или «Имперский парламент». */
  initialKind?: Kind;
}) {
  const [kind, setKind] = useState<Kind>(initialKind);
  const [mode, setMode] = useState<Mode>("records");
  const [draft, setDraft] = useState<Filters>(EMPTY_FILTERS);
  const [applied, setApplied] = useState<Filters>(EMPTY_FILTERS);
  const [page, setPage] = useState(1);
  const [openRecord, setOpenRecord] = useState<ApiRecord | null>(null);

  const provider = KINDS.find((item) => item.key === kind)?.provider ?? "kokkai";
  const filters = useMemo(() => toFilterJson(applied), [applied]);
  // Kokkai не отдаёт список без условий: пустой запрос — это не «ноль», а
  // отсутствие вопроса к источнику. Поэтому такой запрос не отправляем.
  const hasConditions = Boolean(applied.q.trim() || filters);
  const search = useSearch(
    {
      q: applied.q,
      providers: provider,
      mode,
      filters,
      page,
      page_size: PAGE_SIZE,
    },
    hasConditions,
  );

  const items = (search.data?.records ?? []).map(toSpeech);
  const total = search.data?.total ?? 0;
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

  const switchKind = (next: Kind) => {
    setKind(next);
    setPage(1);
    // Вкладка парламента живёт в адресе: «Скопировать ссылку» отдаёт тот же экран.
    const params = new URLSearchParams(window.location.search);
    if (next === "imperial") params.set("kind", "imperial");
    else params.delete("kind");
    const query = params.toString();
    window.history.replaceState(null, "", query ? `?${query}` : window.location.pathname);
  };

  const switchMode = (next: Mode) => {
    setMode(next);
    setPage(1);
  };

  const from = total === 0 ? 0 : (page - 1) * PAGE_SIZE + 1;
  const to = Math.min(page * PAGE_SIZE, total);

  return (
    <Shell
      active={kind === "national" ? "parliament" : "imperial"}
      crumbs={["NDL Research", kind === "national" ? "Парламент" : "Имперский парламент"]}
      actions={<ShareButton />}
    >
      <div className="page">
        <div className="page-head">
          <div>
            <h1 className="page-title">
              {kind === "national" ? "Национальный парламент" : "Имперский парламент"}
            </h1>
            <p className="page-sub">
              {kind === "national"
                ? "Стенограммы заседаний, выступления, полный текст с 1947 года."
                : "Стенограммы Имперского парламента (1890–1947)."}
            </p>
          </div>
        </div>

        <div className="segmented" role="tablist" aria-label="Парламенты">
          {KINDS.map((item) => (
            <button
              key={item.key}
              type="button"
              role="tab"
              aria-selected={kind === item.key}
              className={kind === item.key ? "active" : ""}
              onClick={() => switchKind(item.key)}
            >
              {item.label}
            </button>
          ))}
        </div>

        <div className="segmented" role="tablist" aria-label="Режим">
          {MODES.map((item) => (
            <button
              key={item.key}
              type="button"
              role="tab"
              aria-selected={mode === item.key}
              className={mode === item.key ? "active" : ""}
              onClick={() => switchMode(item.key)}
            >
              {item.label}
            </button>
          ))}
        </div>

        <form className="panel" style={{ marginBottom: 18 }} onSubmit={submit}>
          <div className="field full" style={{ marginBottom: 12 }}>
            <label>Поисковый запрос</label>
            <div
              className="searchbox"
              style={{ marginTop: 0, boxShadow: "none", border: "1px solid var(--line-strong)" }}
            >
              <FileText />
              <input
                value={draft.q}
                onChange={(event) => setDraft({ ...draft, q: event.target.value })}
                placeholder="Тема, вопрос, фраза из стенограммы…"
                aria-label="Поиск по стенограммам"
              />
              <button type="submit" className="btn primary small">
                Найти
              </button>
            </div>
          </div>

          <div className="form-grid three">
            <div className="field">
              <label>Палата</label>
              <select
                className="select"
                value={draft.house}
                onChange={(event) => setDraft({ ...draft, house: event.target.value })}
              >
                <option value="">Любая</option>
                {HOUSES.map((house) => (
                  <option key={house} value={house}>
                    {house}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label>Созыв</label>
              <input
                className="input"
                inputMode="numeric"
                placeholder="например, 213"
                value={draft.session}
                onChange={(event) =>
                  setDraft({ ...draft, session: event.target.value.replace(/\D/g, "") })
                }
              />
            </div>
            <div className="field">
              <label>Даты</label>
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
            <div className="field">
              <label>Докладчик</label>
              <input
                className="input"
                placeholder="Фамилия или часть имени…"
                value={draft.speaker}
                onChange={(event) => setDraft({ ...draft, speaker: event.target.value })}
              />
            </div>
            <div className="field">
              <label>Партия</label>
              <input
                className="input"
                placeholder="например, 自由民主党"
                value={draft.group}
                onChange={(event) => setDraft({ ...draft, group: event.target.value })}
              />
            </div>
            <div className="field">
              <label>Роль</label>
              <select
                className="select"
                value={draft.role}
                onChange={(event) => setDraft({ ...draft, role: event.target.value })}
              >
                <option value="">Любая</option>
                {ROLES.map((role) => (
                  <option key={role} value={role}>
                    {role}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div className="form-actions">
            <span className="helper">
              Фильтры выполняются на стороне источника, не в браузере.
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
            {!hasConditions ? (
              "Введите запрос или задайте фильтры"
            ) : search.loading ? (
              <>
                <Loader2 size={14} className="spin" /> Поиск…
              </>
            ) : (
              <>
                <b>{total.toLocaleString("ru-RU")}</b>{" "}
                {mode === "meetings" ? "заседаний" : "выступлений"}
                {total > 0 && ` · ${from}–${to}`}
                {search.data && ` · ${search.data.took_ms} мс`}
              </>
            )}
          </span>
          <span className="results-spacer" />
          <span className="helper">{mode === "meetings" ? "Сначала заседания" : "По релевантности"}</span>
        </div>

        {status && (
          <div className="source-status">
            <span>
              <i className={`dot ${status.ok ? "ok" : "err"}`} />{" "}
              {kind === "national" ? "Kokkai" : "Teikoku"} · {status.elapsed_ms} мс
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

        {!hasConditions && (
          <div className="note info">
            <FileText size={16} />
            <div>
              Введите тему или фразу, либо задайте фильтры (палата, созыв, даты, докладчик).
              Источник не отдаёт стенограммы без условий запроса.
            </div>
          </div>
        )}

        {hasConditions && !search.loading && !search.error && items.length === 0 && (
          <div className="note info">
            <FileText size={16} />
            <div>Ничего не найдено. Уточните запрос или уберите часть фильтров.</div>
          </div>
        )}

        <div className="speech-list">
          {items.map((item) => (
            <MeetingCard
              key={item.record.id}
              item={item}
              onOpen={() => {
                if (item.record.record_type.endsWith("_meeting") && item.record.source_url) {
                  window.open(item.record.source_url, "_blank", "noreferrer");
                } else {
                  setOpenRecord(item.record);
                }
              }}
            />
          ))}
        </div>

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

      {openRecord && <SpeechDrawer record={openRecord} onClose={() => setOpenRecord(null)} />}
    </Shell>
  );
}
