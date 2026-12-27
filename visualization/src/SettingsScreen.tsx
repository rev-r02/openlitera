import { useEffect, useState } from "react";
import {
  AlertCircle,
  Check,
  ExternalLink,
  Globe,
  Info,
  Loader2,
  Palette,
  Shield,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { Shell } from "./components";
import { useAdminToken } from "./adminToken";
import { useProviders } from "./hooks";
import { PAGE_SIZES, useUiSettings } from "./settings";
import { useTheme } from "./theme";

type Section = "interface" | "sources" | "data" | "credits" | "about";

const SECTIONS: { key: Section; label: string }[] = [
  { key: "interface", label: "Интерфейс" },
  { key: "sources", label: "Источники" },
  { key: "data", label: "Данные и кэш" },
  { key: "credits", label: "Кредиты и лицензии" },
  { key: "about", label: "О приложении" },
];

/** Куда ведёт ссылка на условия использования источника. */
const LICENSE_LINK: Record<string, string> = {
  ndl_search: "https://ndlsearch.ndl.go.jp/help/api",
  kokkai: "https://kokkai.ndl.go.jp/#/about",
  teikoku: "https://teikokugikai-i.ndl.go.jp/",
  crd: "https://crd.ndl.go.jp/jp/library/reference/",
  rnavi: "https://ndlsearch.ndl.go.jp/rnavi",
};

export default function SettingsScreen() {
  const [section, setSection] = useState<Section>("interface");
  const providers = useProviders();
  const { settings, update } = useUiSettings();
  const { theme, toggle } = useTheme();

  return (
    <Shell
      active="settings"
      crumbs={["NDL Research", "Настройки"]}
    >
      <div className="page" style={{ maxWidth: 1040 }}>
        <div className="page-head">
          <div>
            <h1 className="page-title">Настройки</h1>
            <p className="page-sub">
              Интерфейс, источники, кэш и обязательные кредиты. Источники и лицензии читаются
              с бэкенда.
            </p>
          </div>
        </div>

        <div className="settings-layout">
          <nav className="settings-nav" aria-label="Разделы настроек">
            {SECTIONS.map((item) => (
              <button
                key={item.key}
                type="button"
                className={section === item.key ? "active" : ""}
                aria-current={section === item.key ? "true" : undefined}
                onClick={() => setSection(item.key)}
              >
                {item.label}
              </button>
            ))}
          </nav>

          <div className="stack-12">
            {section === "interface" && (
              <section className="panel">
                <div className="row" style={{ gap: 8, marginBottom: 4 }}>
                  <Palette size={16} style={{ color: "var(--accent)" }} />
                  <b style={{ fontSize: 14 }}>Интерфейс</b>
                </div>

                <div className="setting-row">
                  <div>
                    <b>Язык интерфейса</b>
                    <p>
                      Интерфейс русскоязычный; метаданные записей показываются на языке
                      оригинала. Выбор языка — в следующих версиях.
                    </p>
                  </div>
                  <span className="badge neutral">Русский</span>
                </div>

                <div className="setting-row">
                  <div>
                    <b>Тёмная тема</b>
                    <p>
                      Без явного выбора тема берётся из системных настроек
                      (prefers-color-scheme). Кнопка в шапке переключает её на лету.
                    </p>
                  </div>
                  <button
                    type="button"
                    className={`toggle${theme === "dark" ? " on" : ""}`}
                    aria-label="Тёмная тема"
                    aria-pressed={theme === "dark"}
                    onClick={toggle}
                  />
                </div>

                <div className="setting-row">
                  <div>
                    <b>Показывать транслитерацию</b>
                    <p>Ромадзи для японских заглавий и авторов.</p>
                  </div>
                  <button
                    type="button"
                    className={`toggle${settings.transliteration ? " on" : ""}`}
                    aria-label="Показывать транслитерацию"
                    aria-pressed={settings.transliteration}
                    onClick={() => update({ transliteration: !settings.transliteration })}
                  />
                </div>

                <div className="setting-row">
                  <div>
                    <b>Размер страницы результатов</b>
                    <p>Влияет на количество записей в одном ответе API.</p>
                  </div>
                  <select
                    className="select"
                    style={{ width: 110 }}
                    value={settings.pageSize}
                    onChange={(event) => update({ pageSize: Number(event.target.value) })}
                  >
                    {PAGE_SIZES.map((size) => (
                      <option key={size} value={size}>
                        {size}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="setting-row">
                  <div>
                    <b>Компактные карточки</b>
                    <p>Меньше обложек и описаний — больше результатов на экране.</p>
                  </div>
                  <button
                    type="button"
                    className={`toggle${settings.compact ? " on" : ""}`}
                    aria-label="Компактные карточки"
                    aria-pressed={settings.compact}
                    onClick={() => update({ compact: !settings.compact })}
                  />
                </div>
              </section>
            )}

            {section === "sources" && (
              <section className="panel">
                <div className="row" style={{ gap: 8, marginBottom: 4 }}>
                  <SlidersHorizontal size={16} style={{ color: "var(--accent)" }} />
                  <b style={{ fontSize: 14 }}>Источники</b>
                  {providers.loading && <Loader2 size={14} className="spin" />}
                </div>

                {providers.error && (
                  <div className="note warn">
                    <AlertCircle size={16} />
                    <div>{providers.error}</div>
                  </div>
                )}

                {providers.data?.map((provider) => (
                  <div className="setting-row" key={provider.id}>
                    <div>
                      <b>
                        {provider.title} <span className="small muted">· {provider.id}</span>
                      </b>
                      <p>{provider.description}</p>
                      <p className="small muted">
                        {provider.domains.join(" · ")} · {provider.record_schemas.join(", ")} ·
                        страница до {provider.max_page_size}
                      </p>
                    </div>
                    <div className="row" style={{ gap: 6, flexWrap: "wrap", justifyContent: "flex-end" }}>
                      <span className="badge online">Включён</span>
                      {provider.supports_fulltext && <span className="badge neutral">Полный текст</span>}
                      {provider.supports_facets && <span className="badge neutral">Фасеты</span>}
                      {provider.supports_holdings && <span className="badge neutral">Фонды</span>}
                    </div>
                  </div>
                ))}

                <div className="note info" style={{ marginTop: 12 }}>
                  <Info size={16} />
                  <div>
                    Все источники опрашиваются параллельно в кросс-поиске. Отключение источника
                    в этой версии не поддерживается — используйте фильтр «Источник» на экране
                    поиска.
                  </div>
                </div>
              </section>
            )}

            {section === "data" && (
              <section className="panel">
                <div className="row" style={{ gap: 8, marginBottom: 4 }}>
                  <Shield size={16} style={{ color: "var(--accent)" }} />
                  <b style={{ fontSize: 14 }}>Данные и кэш</b>
                </div>
                <div className="setting-row">
                  <div>
                    <b>Кэш поиска</b>
                    <p>
                      Кэш живёт на бэкенде (Redis): 5 минут для поиска, 1 час для карточек,
                      7 дней для обложек.
                    </p>
                  </div>
                </div>
                <div className="setting-row">
                  <div>
                    <b>История поиска</b>
                    <p>Хранится только в текущей сессии браузера и никуда не отправляется.</p>
                  </div>
                </div>
                <AdminTokenField />
                <div className="note info">
                  <Info size={16} />
                  <div>
                    Очистка серверного кэша выполняется администратором через Redis; из
                    интерфейса недоступна.
                  </div>
                </div>
              </section>
            )}

            {section === "credits" && (
              <section className="panel">
                <div className="row" style={{ gap: 8, marginBottom: 8 }}>
                  <Info size={16} style={{ color: "var(--accent)" }} />
                  <b style={{ fontSize: 14 }}>Кредиты и лицензии</b>
                </div>

                {providers.loading && (
                  <p className="helper">
                    <Loader2 size={14} className="spin" /> Загружаю лицензии…
                  </p>
                )}

                <div className="credits">
                  {(providers.data ?? []).map((provider) => (
                    <div className="credit" key={provider.id}>
                      <Globe
                        size={16}
                        style={{ color: "var(--muted-2)", flex: "none", marginTop: 2 }}
                      />
                      <div>
                        <b>{provider.title}</b>
                        <p>{provider.license_note}</p>
                        {LICENSE_LINK[provider.id] && (
                          <a
                            href={LICENSE_LINK[provider.id]}
                            target="_blank"
                            rel="noreferrer"
                          >
                            Условия использования{" "}
                            <ExternalLink size={11} style={{ verticalAlign: -1 }} />
                          </a>
                        )}
                      </div>
                    </div>
                  ))}
                </div>

                <div className="note ok" style={{ marginTop: 14 }}>
                  <Check />
                  <div>
                    Кредиты обязательны и не могут быть скрыты. Список формируется из
                    метаданных провайдеров бэкенда.
                  </div>
                </div>
              </section>
            )}

            {section === "about" && (
              <section className="panel">
                <div className="row" style={{ gap: 8 }}>
                  <Info size={16} style={{ color: "var(--accent)" }} />
                  <b style={{ fontSize: 14 }}>О приложении</b>
                </div>
                <dl className="meta-grid" style={{ marginTop: 10 }}>
                  <dt>Версия</dt>
                  <dd>0.1.0</dd>
                  <dt>Бэкенд</dt>
                  <dd>FastAPI · Python 3.12</dd>
                  <dt>Источников</dt>
                  <dd>{providers.data ? providers.data.length : "…"}</dd>
                  <dt>API</dt>
                  <dd>
                    <code>{import.meta.env.VITE_API_BASE || "http://localhost:8000/api/v1"}</code>
                  </dd>
                </dl>
                <div className="note info" style={{ marginTop: 12 }}>
                  <Info size={16} />
                  <div>
                    Интерфейс работает поверх REST API NDL Research. Данные источников
                    доступны на условиях соответствующих сервисов NDL.
                  </div>
                </div>
              </section>
            )}
          </div>
        </div>
      </div>
    </Shell>
  );
}

/**
 * Токен администратора для экрана «Синхронизация».
 *
 * На бэкенде админские эндпоинты закрыты заголовком X-Admin-Token, если задан
 * NDL_ADMIN_TOKEN. Поле живёт в разделе «Данные и кэш»: токен хранится только
 * в этом браузере и уходит лишь с запросами /harvest/* и /admin/*.
 */
function AdminTokenField() {
  const { token, setToken } = useAdminToken();
  const [draft, setDraft] = useState(token);
  const [saved, setSaved] = useState(false);

  // Токен могли поменять в соседней вкладке — не показываем устаревший черновик.
  useEffect(() => {
    setDraft(token);
  }, [token]);

  const save = () => {
    setToken(draft);
    setSaved(true);
  };

  const clear = () => {
    setDraft("");
    setToken("");
    setSaved(false);
  };

  return (
    <div className="setting-row">
      <div>
        <b>Токен администратора</b>
        <p>
          Нужен для экрана «Синхронизация», если на бэкенде задан NDL_ADMIN_TOKEN.
          Хранится только в этом браузере и отправляется лишь с запросами
          /harvest/* и /admin/*; поиск и карточки его не видят.
        </p>
        {saved ? (
          <p className="helper" role="status">
            {token ? "Токен сохранён." : "Токен очищен."}
          </p>
        ) : null}
      </div>
      <div className="row" style={{ gap: 6, flexWrap: "wrap", justifyContent: "flex-end" }}>
        <input
          className="input"
          type="password"
          autoComplete="off"
          spellCheck={false}
          aria-label="Токен администратора"
          placeholder={token ? "Токен сохранён" : "Токен не задан"}
          value={draft}
          onChange={(event) => {
            setDraft(event.target.value);
            setSaved(false);
          }}
          onKeyDown={(event) => {
            if (event.key === "Enter") save();
          }}
          style={{ width: 180 }}
        />
        <button
          type="button"
          className="btn small"
          onClick={save}
          disabled={draft.trim() === token}
          data-testid="admin-token-save"
        >
          <Check size={13} /> Сохранить
        </button>
        {token ? (
          <button type="button" className="btn small" onClick={clear}>
            <X size={13} /> Очистить
          </button>
        ) : null}
      </div>
    </div>
  );
}
