import { useContext, useMemo, useState } from "react";
import {
  AlertCircle,
  ArrowLeft,
  BookOpen,
  Check,
  Clipboard,
  Search,
  SlidersHorizontal,
  Trash2,
} from "lucide-react";
import { NavContext, Shell } from "./components";

interface Form {
  q: string;
  title: string;
  creator: string;
  subject: string;
  ndc: string;
  isbn: string;
  issn: string;
  materialType: string;
  dpid: string;
}

const EMPTY: Form = {
  q: "",
  title: "",
  creator: "",
  subject: "",
  ndc: "",
  isbn: "",
  issn: "",
  materialType: "",
  dpid: "",
};

const STORAGE_KEY = "koda:advanced-template";

/** Поля формы -> фильтры API (имена совпадают с CQL NDL Search). */
const FILTER_FIELDS: { key: keyof Form; filter: string }[] = [
  { key: "title", filter: "title" },
  { key: "creator", filter: "creator" },
  { key: "subject", filter: "subject" },
  { key: "ndc", filter: "ndc" },
  { key: "isbn", filter: "isbn" },
  { key: "issn", filter: "issn" },
  { key: "materialType", filter: "material_type" },
  { key: "dpid", filter: "dpid" },
];

function escapeCql(value: string): string {
  return value.replace(/\\/g, "\\\\").replace(/"/g, '\\"');
}

function buildFilterJson(form: Form): string | undefined {
  const out: Record<string, string[]> = {};
  for (const { key, filter } of FILTER_FIELDS) {
    const value = form[key].trim();
    if (value) out[filter] = [value];
  }
  return Object.keys(out).length ? JSON.stringify(out) : undefined;
}

function buildCqlPreview(form: Form): string {
  const clauses: string[] = [];
  if (form.q.trim()) clauses.push(`anywhere="${escapeCql(form.q.trim())}"`);
  for (const { key, filter } of FILTER_FIELDS) {
    const value = form[key].trim();
    if (value) {
      const field = filter === "material_type" ? "mediatype" : filter;
      clauses.push(`${field}="${escapeCql(value)}"`);
    }
  }
  return clauses.join(" and ");
}

function loadTemplate(): Form | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") return null;
    return { ...EMPTY, ...(parsed as Partial<Form>) };
  } catch {
    return null;
  }
}

export default function AdvancedScreen() {
  const nav = useContext(NavContext);
  const [form, setForm] = useState<Form>(() => loadTemplate() ?? EMPTY);
  const [saved, setSaved] = useState(false);
  const [copied, setCopied] = useState(false);

  const cql = useMemo(() => buildCqlPreview(form), [form]);
  const hasConditions = cql.length > 0;

  const update = (key: keyof Form, value: string) => {
    setSaved(false);
    setForm((prev) => ({ ...prev, [key]: value }));
  };

  const submit = (event?: React.FormEvent) => {
    event?.preventDefault();
    if (!hasConditions) return;
    nav?.({
      kind: "search",
      q: form.q.trim(),
      filters: buildFilterJson(form),
    });
  };

  const reset = () => {
    setForm(EMPTY);
    setSaved(false);
    localStorage.removeItem(STORAGE_KEY);
  };

  const saveTemplate = () => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(form));
    setSaved(true);
  };

  const copyCql = async () => {
    if (!navigator.clipboard || !cql) return;
    await navigator.clipboard.writeText(cql);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 2000);
  };

  const conditionCount = cql ? cql.split(" and ").length : 0;

  return (
    <Shell
      active="catalog"
      crumbs={["NDL Research", "Каталог", "Расширенный поиск"]}
      actions={
        <button type="button" className="btn small" onClick={saveTemplate}>
          <SlidersHorizontal /> {saved ? "Шаблон сохранён" : "Сохранить шаблон"}
        </button>
      }
    >
      <div className="page" style={{ maxWidth: 1040 }}>
        <button
          type="button"
          className="btn ghost small"
          style={{ marginBottom: 14 }}
          onClick={() => nav?.({ kind: "screen", key: "catalog" })}
        >
          <ArrowLeft /> Назад к поиску
        </button>

        <div className="page-head">
          <div>
            <h1 className="page-title">Расширенный поиск</h1>
            <p className="page-sub">
              Точные поля NDL Search. Запрос транслируется в CQL на стороне бэкенда; остальные
              источники получают общий текст запроса.
            </p>
          </div>
        </div>

        <form className="panel" onSubmit={submit}>
          <div className="form-grid">
            <div className="field full">
              <label>Общий запрос (anywhere)</label>
              <input
                className="input"
                value={form.q}
                onChange={(event) => update("q", event.target.value)}
                placeholder="например, 桜"
              />
            </div>
            <div className="field">
              <label>Заглавие</label>
              <input
                className="input"
                value={form.title}
                onChange={(event) => update("title", event.target.value)}
                placeholder="например, 吾輩は猫である"
              />
            </div>
            <div className="field">
              <label>Автор / создатель</label>
              <input
                className="input"
                value={form.creator}
                onChange={(event) => update("creator", event.target.value)}
                placeholder="например, 夏目漱石"
              />
            </div>
            <div className="field">
              <label>Предмет</label>
              <input
                className="input"
                value={form.subject}
                onChange={(event) => update("subject", event.target.value)}
                placeholder="например, 日本文学"
              />
            </div>
            <div className="field">
              <label>NDC</label>
              <input
                className="input"
                value={form.ndc}
                onChange={(event) => update("ndc", event.target.value)}
                placeholder="например, 913"
              />
            </div>
            <div className="field">
              <label>ISBN</label>
              <input
                className="input"
                value={form.isbn}
                onChange={(event) => update("isbn", event.target.value)}
                placeholder="10 или 13 цифр"
              />
            </div>
            <div className="field">
              <label>ISSN</label>
              <input
                className="input"
                value={form.issn}
                onChange={(event) => update("issn", event.target.value)}
                placeholder="например, 1342-5641"
              />
            </div>
            <div className="field">
              <label>Тип материала</label>
              <select
                className="select"
                value={form.materialType}
                onChange={(event) => update("materialType", event.target.value)}
              >
                <option value="">Любой</option>
                <option value="books">Книги (books)</option>
              </select>
            </div>
            <div className="field">
              <label>Коллекция (dpid)</label>
              <input
                className="input"
                value={form.dpid}
                onChange={(event) => update("dpid", event.target.value)}
                placeholder="например, R100000002"
              />
            </div>
          </div>

          <div className="divider" />

          <div className="row" style={{ justifyContent: "space-between" }}>
            <span className="helper">Дополнительные условия выполняются как AND.</span>
            <button type="button" className="btn small" onClick={reset}>
              <Trash2 /> Очистить поля
            </button>
          </div>

          <div className="cql-preview">
            <code>{cql || "Заполните хотя бы одно поле — здесь появится CQL."}</code>
            <button type="button" onClick={copyCql} disabled={!cql}>
              <Clipboard size={12} style={{ marginRight: 4, verticalAlign: -1 }} />
              {copied ? "Скопировано" : "Копировать"}
            </button>
          </div>

          <div className="form-actions">
            <span className="helper">
              {hasConditions ? (
                <>
                  <Check size={13} style={{ verticalAlign: -2, marginRight: 4 }} />
                  {conditionCount} условий
                </>
              ) : (
                <>
                  <AlertCircle size={13} style={{ verticalAlign: -2, marginRight: 4 }} />
                  Пустой запрос не отправляется
                </>
              )}
            </span>
            <span className="spacer" />
            <button type="button" className="btn" onClick={reset}>
              Сбросить
            </button>
            <button type="submit" className="btn primary" disabled={!hasConditions}>
              <Search /> Найти
            </button>
          </div>
        </form>

        <div className="panel" style={{ marginTop: 16 }}>
          <div className="row" style={{ gap: 10 }}>
            <div className="library-icon">
              <BookOpen />
            </div>
            <div>
              <b style={{ fontSize: 13 }}>Подсказка по полям</b>
              <p className="helper" style={{ marginTop: 2 }}>
                Точные поля работают только для NDL Search; Kokkai, CRD и Research Navi получают
                общий запрос. Для ISBN и ISSN используется точное совпадение, для заглавия и
                автора — частичное, для NDC — префиксное.
              </p>
            </div>
          </div>
        </div>
      </div>
    </Shell>
  );
}
