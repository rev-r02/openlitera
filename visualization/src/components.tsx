import { createContext, useContext } from "react";
import { useState, type ReactNode } from "react";
import {
  AlertTriangle,
  BookOpen,
  Check,
  ChevronDown,
  Compass,
  ExternalLink,
  HelpCircle,
  Landmark,
  Layers,
  Library,
  Moon,
  RefreshCw,
  ScrollText,
  Search,
  Settings,
  Share2,
  Star,
  Sun,
  X,
} from "lucide-react";
import type { BadgeTone, CoverSpec, ResultItem } from "./data";
import { FavoritesDrawer } from "./FavoritesDrawer";
import { useFavorites } from "./favorites";
import { useTheme } from "./theme";

export type NavKey =
  | "catalog"
  | "digital"
  | "parliament"
  | "imperial"
  | "reference"
  | "rnavi"
  | "harvest"
  | "settings";

const NAV: { key: NavKey; label: string; icon: typeof Search }[] = [
  { key: "catalog", label: "Каталог NDL", icon: BookOpen },
  { key: "digital", label: "Цифровые коллекции", icon: Layers },
  { key: "parliament", label: "Парламент", icon: Landmark },
  { key: "imperial", label: "Имперский парламент", icon: ScrollText },
  { key: "reference", label: "Справочная база", icon: HelpCircle },
  { key: "rnavi", label: "Research Navi", icon: Compass },
];

const NAV_TOOLS: { key: NavKey; label: string; icon: typeof Search }[] = [
  { key: "harvest", label: "Синхронизация", icon: RefreshCw },
  { key: "settings", label: "Настройки", icon: Settings },
];

export type NavAction =
  | { kind: "screen"; key: NavKey }
  | { kind: "record"; provider: string; record: string }
  | { kind: "advanced" }
  | { kind: "search"; q: string; filters?: string };
export const NavContext = createContext<((action: NavAction) => void) | undefined>(undefined);

export function Sidebar({
  active,
  onNavigate,
}: {
  active: NavKey;
  onNavigate?: (action: NavAction) => void;
}) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-mark">塾</div>
        <div>
          <div className="brand-name">NDL Research</div>
          <div className="brand-sub">client · v0.1</div>
        </div>
      </div>

      <nav className="nav" aria-label="Разделы приложения">
        <div className="nav-label">Источники</div>
        {NAV.map((item) => (
          <button
            key={item.key}
            type="button"
            className={`nav-item${active === item.key ? " active" : ""}`}
            aria-current={active === item.key ? "page" : undefined}
            aria-label={item.label}
            title={item.label}
            onClick={() => onNavigate?.({ kind: "screen", key: item.key })}
          >
            <item.icon />
            <span>{item.label}</span>
          </button>
        ))}

        <div className="nav-label">Рабочая область</div>
        {NAV_TOOLS.map((item) => (
          <button
            key={item.key}
            type="button"
            className={`nav-item${active === item.key ? " active" : ""}`}
            aria-current={active === item.key ? "page" : undefined}
            aria-label={item.label}
            title={item.label}
            onClick={() => onNavigate?.({ kind: "screen", key: item.key })}
          >
            <item.icon />
            <span>{item.label}</span>
          </button>
        ))}
      </nav>

      <div className="sidebar-foot">
        <strong>5 источников</strong>
        <br />
        NDL Search · Kokkai · Teikoku
        <br />
        CRD · Research Navi
      </div>
    </aside>
  );
}

export function TopBar({
  crumbs,
  actions,
  favoritesCount,
  onOpenFavorites,
}: {
  crumbs: string[];
  actions?: ReactNode;
  favoritesCount?: number;
  onOpenFavorites?: () => void;
}) {
  const { theme, toggle } = useTheme();
  return (
    <header className="topbar">
      <div className="crumbs">
        {crumbs.map((crumb, index) => (
          <span key={crumb} style={{ display: "contents" }}>
            {index > 0 ? <span className="crumb-sep">/</span> : null}
            {index === crumbs.length - 1 ? <b>{crumb}</b> : <span>{crumb}</span>}
          </span>
        ))}
      </div>
      <div className="topbar-spacer" />
      <div className="topbar-actions">
        {actions}
        {/* Интерфейс всегда русский: метаданные отдаются на языке источника,
            поэтому язык показан как индикатор, а не как переключатель. */}
        <span className="lang-pill" title="Метаданные приводятся на языке источника">
          <GlobeIcon />
          RU
        </span>
        <button
          type="button"
          className="icon-btn"
          aria-label={theme === "dark" ? "Включить светлую тему" : "Включить тёмную тему"}
          title={theme === "dark" ? "Светлая тема" : "Тёмная тема"}
          onClick={toggle}
        >
          {theme === "dark" ? <Sun /> : <Moon />}
        </button>
        <button
          type="button"
          className={`icon-btn fav-btn${favoritesCount ? " on" : ""}`}
          aria-label={`Избранное${favoritesCount ? ` (${favoritesCount})` : ""}`}
          title="Избранное"
          onClick={onOpenFavorites}
        >
          <Star />
          {favoritesCount ? <span className="fav-count">{favoritesCount}</span> : null}
        </button>
      </div>
    </header>
  );
}

function GlobeIcon() {
  return (
    <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" strokeWidth="2">
      <circle cx="12" cy="12" r="9" />
      <path d="M3 12h18M12 3c2.5 2.7 2.5 15.3 0 18M12 3c-2.5 2.7-2.5 15.3 0 18" />
    </svg>
  );
}

export function Shell({
  active,
  crumbs,
  actions,
  onNavigate,
  children,
}: {
  active: NavKey;
  crumbs: string[];
  actions?: ReactNode;
  onNavigate?: (action: NavAction) => void;
  children: ReactNode;
}) {
  const contextNavigate = useContext(NavContext);
  const [favoritesOpen, setFavoritesOpen] = useState(false);
  const saved = useFavorites();
  return (
    <div className="app">
      <Sidebar active={active} onNavigate={onNavigate ?? contextNavigate} />
      <div className="main">
        <TopBar
          crumbs={crumbs}
          actions={actions}
          favoritesCount={saved.length}
          onOpenFavorites={() => setFavoritesOpen(true)}
        />
        <div className="content">{children}</div>
      </div>
      <FavoritesDrawer open={favoritesOpen} onClose={() => setFavoritesOpen(false)} />
    </div>
  );
}

export function Badge({ tone, children }: { tone: BadgeTone; children: ReactNode }) {
  return <span className={`badge ${tone}`}>{children}</span>;
}

/**
 * Копирует адрес текущего экрана.
 *
 * Состояние интерфейса (экран, запрос, фильтры, открытая запись) живёт в
 * адресной строке, поэтому ссылка воспроизводит то же представление. Если
 * буфер обмена запрещён (нет HTTPS или разрешения), адрес показывается
 * текстом — копировать можно вручную.
 */
export function ShareButton() {
  const [state, setState] = useState<"idle" | "copied" | "manual">("idle");
  const [url, setUrl] = useState("");

  const share = async () => {
    const href = window.location.href;
    try {
      await navigator.clipboard.writeText(href);
      setState("copied");
      window.setTimeout(() => setState("idle"), 2000);
    } catch {
      setUrl(href);
      setState("manual");
    }
  };

  return (
    <>
      <button
        type="button"
        className="icon-btn"
        aria-label="Скопировать ссылку на экран"
        title={state === "copied" ? "Ссылка скопирована" : "Скопировать ссылку"}
        onClick={() => void share()}
      >
        {state === "copied" ? <Check /> : <Share2 />}
      </button>
      {state === "manual" ? (
        <div className="share-fallback" role="status">
          <span>Скопируйте адрес:</span>
          <code>{url}</code>
          <button
            type="button"
            className="icon-btn"
            aria-label="Закрыть"
            onClick={() => setState("idle")}
          >
            <X />
          </button>
        </div>
      ) : null}
    </>
  );
}

export function Cover({
  cover,
  size = "md",
}: {
  cover?: CoverSpec;
  size?: "sm" | "md" | "lg";
}) {
  const cls = size === "sm" ? "cover small" : size === "lg" ? "cover large" : "cover";
  if (!cover) {
    return <div className="cover-placeholder">нет обложки</div>;
  }
  // Реальный файл отдаёт бэкенд-прокси; если он не отдал картинку, остаётся
  // градиентная заглушка с иероглифом.
  if (cover.url) {
    return (
      <div
        className={cls}
        style={{ ["--a" as string]: cover.a, ["--b" as string]: cover.b }}
      >
        <img
          className="cover-image"
          src={cover.url}
          alt=""
          loading="lazy"
          onError={(event) => {
            event.currentTarget.style.display = "none";
          }}
        />
        <span className="cover-glyph">{cover.glyph}</span>
      </div>
    );
  }
  return (
    <div className={cls} style={{ ["--a" as string]: cover.a, ["--b" as string]: cover.b }}>
      <span className="cover-glyph">{cover.glyph}</span>
    </div>
  );
}

export function ResultRow({
  item,
  selected,
  onSelect,
}: {
  item: ResultItem;
  selected?: boolean;
  onSelect?: () => void;
}) {
  return (
    <button
      type="button"
      className={`result${selected ? " selected" : ""}`}
      onClick={onSelect}
      data-testid={`result-${item.id}`}
    >
      {item.kind === "speech" || item.kind === "case" ? (
        <div className="cover-placeholder" style={{ width: 48, height: 66 }}>
          {item.kind === "speech" ? "発言" : "事例"}
        </div>
      ) : (
        <Cover cover={item.cover} />
      )}
      <div style={{ minWidth: 0 }}>
        <div className="result-title">{item.title}</div>
        {item.transcription ? <div className="result-transcription">{item.transcription}</div> : null}
        <div className="result-sub">
          {item.subtitle} · {item.meta}
        </div>
        {item.snippet ? <div className="result-snippet">{item.snippet}</div> : null}
        <div className="result-badges">
          {item.badges.map((badge) => (
            <Badge key={badge.label} tone={badge.tone}>
              {badge.label}
            </Badge>
          ))}
        </div>
      </div>
    </button>
  );
}

export function FacetGroup({
  title,
  options,
  selected,
  onToggle,
}: {
  title: string;
  options: { value: string; label: string; count: string }[];
  selected: string[];
  onToggle: (value: string) => void;
}) {
  return (
    <div className="facet-group">
      <div className="facet-title">
        {title}
        <ChevronDown />
      </div>
      {options.map((option) => {
        const on = selected.includes(option.value);
        return (
          <button
            key={option.value}
            type="button"
            className="facet-option"
            onClick={() => onToggle(option.value)}
            data-testid={`facet-${option.value}`}
            aria-pressed={on}
          >
            <span className={`checkbox${on ? " on" : ""}`}>{on ? <Check /> : null}</span>
            {option.label}
            <span className="facet-count">{option.count}</span>
          </button>
        );
      })}
    </div>
  );
}

export function EmptyState({ title, hint }: { title: string; hint: string }) {
  return (
    <div className="empty">
      <Search />
      <h3>{title}</h3>
      <p>{hint}</p>
    </div>
  );
}

export function Notice({
  tone,
  children,
}: {
  tone: "info" | "warn" | "ok";
  children: ReactNode;
}) {
  return (
    <div className={`note ${tone}`}>
      <AlertTriangle />
      <div>{children}</div>
    </div>
  );
}

export function ExternalRow({ label, host }: { label: string; host: string }) {
  return (
    <div className="related-link">
      <ExternalLink />
      {label}
      <span>{host}</span>
    </div>
  );
}

export function LibraryIconRow() {
  return (
    <span className="holding-icon">
      <Library />
    </span>
  );
}
