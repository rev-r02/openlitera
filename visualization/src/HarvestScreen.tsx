import { useState } from "react";
import {
  AlertTriangle,
  Check,
  Clock,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  X,
} from "lucide-react";
import { Notice, Shell } from "./components";
import { ApiError, api } from "./api";
import type { HarvestJob, HarvestStatus } from "./api";
import { useHarvestJobs } from "./hooks";

/** Наборы OAI-PMH, которые отдаёт NDL Search. */
const SETS = [
  { value: "iss-ndl-opac", label: "iss-ndl-opac — каталог NDL" },
  { value: "ndl-dl", label: "ndl-dl — цифровая коллекция" },
  { value: "ndl-dl-online", label: "ndl-dl-online — электронные книги" },
  { value: "aozora", label: "aozora — Aozora Bunko" },
  { value: "ARinternet", label: "ARinternet — интернет-публикации" },
];

const FORMATS = [
  { value: "oai_dc", label: "oai_dc — Dublin Core" },
  { value: "dcndl", label: "dcndl — DC-NDL" },
];

const STATUS_LABEL: Record<HarvestStatus, string> = {
  pending: "Ожидает",
  running: "Выполняется",
  completed: "Завершено",
  cancelled: "Отменено",
  failed: "Ошибка",
};

/** Статусы, при которых задание ещё меняется на бэкенде. */
const ACTIVE: HarvestStatus[] = ["pending", "running"];

/** OAI-PMH NDL принимает период не длиннее года (ТЗ §6.2). */
const MAX_DAYS = 366;

function daysBetween(from: string, until: string): number | null {
  const a = Date.parse(from);
  const b = Date.parse(until);
  if (Number.isNaN(a) || Number.isNaN(b)) return null;
  return Math.round((b - a) / 86_400_000);
}

function pillClass(status: HarvestStatus): string {
  if (status === "completed") return "done";
  if (status === "failed" || status === "cancelled") return "warn";
  return "running";
}

/** Текст ошибки действия: 401 подсказывает, где задать токен администратора. */
function harvestError(err: unknown, fallback: string): string {
  if (err instanceof ApiError && err.status === 401) {
    return "Нужен токен администратора: Настройки → Данные и кэш → Токен администратора.";
  }
  return err instanceof Error ? err.message : fallback;
}

export default function HarvestScreen() {
  const [set_, setSet] = useState("iss-ndl-opac");
  const [format, setFormat] = useState("oai_dc");
  const [from, setFrom] = useState("2026-01-01");
  const [until, setUntil] = useState("2026-06-30");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ tone: "ok" | "warn"; text: string } | null>(null);

  const { data: jobs, loading, error, reload } = useHarvestJobs();

  const days = daysBetween(from, until);
  const rangeValid = days !== null && days >= 0 && days <= MAX_DAYS;

  const create = async () => {
    if (!rangeValid) return;
    setBusy(true);
    setNotice(null);
    try {
      const result = await api.createHarvestJob({
        from_: from,
        until,
        set_,
        metadata_prefix: format,
        start: true,
      });
      setNotice({ tone: "ok", text: `Задание ${result.job_id} запущено.` });
      reload();
    } catch (err) {
      setNotice({
        tone: "warn",
        text: harvestError(err, "Не удалось создать задание"),
      });
    } finally {
      setBusy(false);
    }
  };

  const cancel = async (jobId: string) => {
    try {
      await api.cancelHarvestJob(jobId);
      reload();
    } catch (err) {
      setNotice({
        tone: "warn",
        text: harvestError(err, "Задание нельзя отменить"),
      });
    }
  };

  const retry = async (jobId: string) => {
    try {
      await api.retryHarvestJob(jobId);
      reload();
    } catch (err) {
      setNotice({
        tone: "warn",
        text: harvestError(err, "Повтор недоступен"),
      });
    }
  };

  return (
    <Shell active="harvest" crumbs={["NDL Research", "Синхронизация"]}>
      <div className="page" style={{ maxWidth: 1100 }}>
        <div className="page-head">
          <div>
            <h1 className="page-title">Синхронизация метаданных</h1>
            <p className="page-sub">
              Выгрузка через OAI-PMH: set, формат, период. Период — не более одного
              года; 200 записей на страницу; resumptionToken обрабатывается
              автоматически.
            </p>
          </div>
        </div>

        <div className="panel" style={{ marginBottom: 18 }}>
          <div className="form-grid three">
            <div className="field">
              <label htmlFor="harvest-set">Набор (setSpec)</label>
              <select
                id="harvest-set"
                className="select"
                value={set_}
                onChange={(event) => setSet(event.target.value)}
              >
                {SETS.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="harvest-format">Формат метаданных</label>
              <select
                id="harvest-format"
                className="select"
                value={format}
                onChange={(event) => setFormat(event.target.value)}
              >
                {FORMATS.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label>Период</label>
              <div className="range-row">
                <input
                  className="input"
                  type="date"
                  aria-label="Начало периода"
                  value={from}
                  onChange={(event) => setFrom(event.target.value)}
                />
                <span>—</span>
                <input
                  className="input"
                  type="date"
                  aria-label="Конец периода"
                  value={until}
                  onChange={(event) => setUntil(event.target.value)}
                />
              </div>
            </div>
          </div>
          <div className="form-actions">
            <span className="helper">
              {days === null ? (
                "Укажите корректные даты"
              ) : rangeValid ? (
                <>
                  <Check size={13} style={{ verticalAlign: -2, marginRight: 4 }} />
                  Период {days} дн. · допустимо
                </>
              ) : (
                <>
                  <AlertTriangle size={13} style={{ verticalAlign: -2, marginRight: 4 }} />
                  NDL принимает период не длиннее {MAX_DAYS} дней
                </>
              )}
            </span>
            <span className="spacer" />
            <button
              type="button"
              className="btn primary"
              onClick={create}
              disabled={busy || !rangeValid}
              data-testid="harvest-start"
            >
              {busy ? <RefreshCw className="spin" /> : <Play />} Запустить
            </button>
          </div>
        </div>

        {notice ? <Notice tone={notice.tone}>{notice.text}</Notice> : null}
        {error ? <Notice tone="warn">{error}</Notice> : null}

        <div className="results-bar">
          <span className="results-count">
            <b>{jobs?.length ?? 0}</b> заданий
          </span>
          <span className="results-spacer" />
          <button type="button" className="btn small" onClick={reload}>
            <RefreshCw /> Обновить
          </button>
        </div>

        {loading && !jobs ? (
          <p className="muted">Загружаем задания…</p>
        ) : !jobs?.length ? (
          <p className="muted">
            Заданий нет. Создайте первое — выгрузка пойдёт в фоне, прогресс
            обновляется сам.
          </p>
        ) : (
          <div className="stack-12">
            {jobs.map((job) => (
              <JobCard
                key={job.job_id}
                job={job}
                onCancel={() => cancel(job.job_id)}
                onRetry={() => retry(job.job_id)}
              />
            ))}
          </div>
        )}

        <div className="note warn" style={{ marginTop: 18 }}>
          <AlertTriangle />
          <div>
            Задания живут в памяти процесса API: перезапуск контейнера очищает
            список. Для production-развёртывания стор нужно вынести в Redis.
          </div>
        </div>
      </div>
    </Shell>
  );
}

function JobCard({
  job,
  onCancel,
  onRetry,
}: {
  job: HarvestJob;
  onCancel: () => void;
  onRetry: () => void;
}) {
  const active = ACTIVE.includes(job.status);
  const percent =
    job.total && job.total > 0
      ? Math.min(100, Math.round((job.processed / job.total) * 100))
      : job.status === "completed"
        ? 100
        : 0;
  const range = [job.from, job.until ?? "—"].join(" — ");

  return (
    <article className="job" data-testid={`job-${job.job_id}`}>
      <div className="job-head">
        <span className="job-id">#{job.job_id}</span>
        <span className="job-title">
          {job.set ?? "all"} <span>· {job.provider_id}</span>
        </span>
        <span className={`status-pill ${pillClass(job.status)}`}>
          {STATUS_LABEL[job.status] ?? job.status}
        </span>
        <span style={{ flex: 1 }} />
        <span className="small muted">{range}</span>
      </div>

      <div className="progress">
        <div style={{ width: `${percent}%` }} />
      </div>

      <div className="job-meta">
        <span>{percent}%</span>
        <span>
          {job.processed.toLocaleString("ru-RU")}
          {job.total ? ` / ${job.total.toLocaleString("ru-RU")}` : ""} записей
        </span>
        {job.deleted_count ? <span>удалено: {job.deleted_count}</span> : null}
        {job.error ? (
          <span title={job.error}>
            <AlertTriangle size={12} style={{ verticalAlign: -2, marginRight: 3 }} />
            {job.error.slice(0, 60)}
          </span>
        ) : null}
        {active ? (
          <span>
            <Clock size={12} style={{ verticalAlign: -2, marginRight: 3 }} />
            выполняется
          </span>
        ) : null}
      </div>

      <div className="job-actions">
        {active ? (
          <button type="button" className="btn small" onClick={onCancel}>
            <X /> Отменить
          </button>
        ) : (
          <button type="button" className="btn small" onClick={onRetry}>
            <RotateCcw /> Повторить
          </button>
        )}
        <span className="btn small" style={{ opacity: 0.6 }}>
          <Plus size={12} /> записей в задании: {job.records_count}
        </span>
      </div>
    </article>
  );
}
