import { useCallback, useEffect, useRef, useState } from "react";
import { NavContext, type NavAction, type NavKey } from "./components";
import SearchScreen, { type SearchScope, type SearchSeed } from "./SearchScreen";
import AdvancedScreen from "./AdvancedScreen";
import RecordScreen from "./RecordScreen";
import ParliamentScreen, { type ParliamentKind } from "./ParliamentScreen";
import ReferenceScreen, { type ReferenceTab } from "./ReferenceScreen";
import HarvestScreen from "./HarvestScreen";
import SettingsScreen from "./SettingsScreen";
import MobileSearchScreen from "./MobileSearchScreen";
import MobileRecordScreen from "./MobileRecordScreen";

type Screen =
  | "search"
  | "advanced"
  | "record"
  | "parliament"
  | "reference"
  | "harvest"
  | "settings"
  | "mobile-search"
  | "mobile-record";

/** Экраны, доступные из бокового меню. */
const NAV_SCREEN: Partial<Record<NavKey, Screen>> = {
  catalog: "search",
  digital: "search",
  parliament: "parliament",
  imperial: "parliament",
  reference: "reference",
  rnavi: "reference",
  harvest: "harvest",
  settings: "settings",
};

/**
 * Фильтр раздела «Цифровые коллекции»: NDL Search и материалы онлайн.
 *
 * Цифровые коллекции — это часть NDL Search (отдельного источника нет), поэтому
 * раздел отличается от «Каталога NDL» предзаполненным фильтром доступности и
 * ограничением источника; сам фильтр можно снять прямо в результатах.
 */
const DIGITAL_FILTERS = JSON.stringify({ availability: ["online"] });

/**
 * Схема экранов прототипа. В рабочем режиме dock скрыт: переходы идут через
 * боковое меню и параметры адреса (?screen=record&provider=…&record=…).
 */
const SCREENS: { key: Screen; label: string; hint: string }[] = [
  { key: "search", label: "S-01", hint: "Поиск" },
  { key: "advanced", label: "S-02", hint: "Расширенный" },
  { key: "record", label: "S-03", hint: "Карточка" },
  { key: "parliament", label: "S-04", hint: "Парламент" },
  { key: "reference", label: "S-05", hint: "Справка" },
  { key: "harvest", label: "S-06", hint: "Синхронизация" },
  { key: "settings", label: "S-07", hint: "Настройки" },
  { key: "mobile-search", label: "S-08", hint: "Моб. поиск" },
  { key: "mobile-record", label: "S-09", hint: "Моб. карточка" },
];

const PROTOTYPE = import.meta.env.VITE_PROTOTYPE === "1";
const VALID: Screen[] = SCREENS.map((item) => item.key);

interface LocationState {
  screen: Screen;
  provider: string;
  record: string;
  q: string;
  filters: string;
  scope: SearchScope;
  kind: ParliamentKind;
  tab: ReferenceTab;
}

function readLocation(): LocationState {
  const params = new URLSearchParams(window.location.search);
  const raw = params.get("screen") as Screen | null;
  return {
    screen: raw && VALID.includes(raw) ? raw : "search",
    provider: params.get("provider") ?? "",
    record: params.get("record") ?? "",
    q: params.get("q") ?? "",
    filters: params.get("filters") ?? "",
    scope: params.get("scope") === "digital" ? "digital" : "all",
    kind: params.get("kind") === "imperial" ? "imperial" : "national",
    tab: params.get("tab") === "guides" ? "guides" : "cases",
  };
}

function writeLocation(
  screen: Screen,
  extra: Record<string, string> = {},
): void {
  const params = new URLSearchParams();
  if (screen !== "search") params.set("screen", screen);
  for (const [key, value] of Object.entries(extra)) {
    if (value) params.set(key, value);
  }
  const query = params.toString();
  window.history.replaceState(null, "", query ? `?${query}` : window.location.pathname);
}

export default function App() {
  const initial = readLocation();
  const [screen, setScreen] = useState<Screen>(initial.screen);
  // Параметры стартового поиска: сбрасываются после того, как их прочитает SearchScreen.
  const [searchSeed, setSearchSeed] = useState<SearchSeed>({
    q: initial.screen === "search" ? initial.q : "",
    filters: initial.screen === "search" ? initial.filters : "",
    scope: initial.screen === "search" ? initial.scope : "all",
    nonce: 0,
  });
  const seedRef = useRef(searchSeed);
  seedRef.current = searchSeed;
  // Начальная вкладка экрана парламента и справочной базы: пункт меню задаёт,
  // с какого раздела открывается экран.
  const [parliamentKind, setParliamentKind] = useState<ParliamentKind>(initial.kind);
  const [referenceTab, setReferenceTab] = useState<ReferenceTab>(initial.tab);
  // Клик по пункту меню всегда открывает раздел заново: без этого повторный
  // клик не вернул бы экран к начальной вкладке (внутренний state важнее пропа).
  const [navNonce, setNavNonce] = useState(0);

  const go = useCallback(
    (action: NavAction) => {
      if (action.kind === "record") {
        setScreen("record");
        writeLocation("record", { provider: action.provider, record: action.record });
        return;
      }
      if (action.kind === "advanced") {
        setScreen("advanced");
        writeLocation("advanced");
        return;
      }
      if (action.kind === "search") {
        setScreen("search");
        writeLocation("search", { q: action.q, filters: action.filters ?? "" });
        setSearchSeed((prev) => ({
          q: action.q,
          filters: action.filters ?? "",
          scope: "all",
          nonce: prev.nonce + 1,
        }));
        return;
      }

      const key = action.key;
      if (key === "catalog" || key === "digital") {
        const scope: SearchScope = key === "digital" ? "digital" : "all";
        // Клик по уже открытому каталогу ничего не сбрасывает.
        if (key === "catalog" && screen === "search" && seedRef.current.scope === "all") return;
        setScreen("search");
        setSearchSeed((prev) => ({
          q: "",
          filters: scope === "digital" ? DIGITAL_FILTERS : "",
          scope,
          nonce: prev.nonce + 1,
        }));
        writeLocation("search", { scope: scope === "digital" ? "digital" : "" });
        return;
      }
      if (key === "parliament" || key === "imperial") {
        setParliamentKind(key === "imperial" ? "imperial" : "national");
        setScreen("parliament");
        writeLocation("parliament", { kind: key === "imperial" ? "imperial" : "" });
        setNavNonce((n) => n + 1);
        return;
      }
      if (key === "reference" || key === "rnavi") {
        setReferenceTab(key === "rnavi" ? "guides" : "cases");
        setScreen("reference");
        writeLocation("reference", { tab: key === "rnavi" ? "guides" : "" });
        setNavNonce((n) => n + 1);
        return;
      }

      const next = NAV_SCREEN[key] ?? "search";
      setScreen(next);
      writeLocation(next);
    },
    [screen],
  );

  // Кнопки «назад»/«вперёд» браузера должны менять экран.
  useEffect(() => {
    const onPopState = () => {
      const location = readLocation();
      setScreen(location.screen);
      if (location.screen === "search") {
        setSearchSeed((prev) => ({
          q: location.q,
          filters: location.filters,
          scope: location.scope,
          nonce:
            location.q || location.filters || prev.scope !== location.scope
              ? prev.nonce + 1
              : prev.nonce,
        }));
      }
      setParliamentKind(location.kind);
      setReferenceTab(location.tab);
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  useEffect(() => {
    document.title = "NDL Research — единый поиск по источникам NDL";
  }, []);

  const current = SCREENS.find((item) => item.key === screen);

  return (
    <NavContext.Provider value={go}>
      {screen === "search" ? (
        <SearchScreen key={`${searchSeed.scope}:${searchSeed.nonce}`} seed={searchSeed} />
      ) : null}
      {screen === "advanced" ? <AdvancedScreen /> : null}
      {screen === "record" ? <RecordScreen /> : null}
      {screen === "parliament" ? (
        <ParliamentScreen
          key={`parliament:${parliamentKind}:${navNonce}`}
          initialKind={parliamentKind}
        />
      ) : null}
      {screen === "reference" ? (
        <ReferenceScreen key={`reference:${referenceTab}:${navNonce}`} initialTab={referenceTab} />
      ) : null}
      {screen === "harvest" ? <HarvestScreen /> : null}
      {screen === "settings" ? <SettingsScreen /> : null}

      {screen === "mobile-search" || screen === "mobile-record" ? (
        <div className="proto-mobile-stage">
          <div className="proto-mobile-caption">
            <b>
              {current?.label} · {current?.hint}
            </b>
            <span>Мобильный макет 390 × 844</span>
          </div>
          <div className="proto-mobile-frame">
            {screen === "mobile-search" ? <MobileSearchScreen /> : <MobileRecordScreen />}
          </div>
        </div>
      ) : null}

      {PROTOTYPE ? (
        <div className="proto-dock" role="navigation" aria-label="Экраны прототипа">
          <span className="proto-dock-title">Схема экранов</span>
          <div className="proto-dock-items">
            {SCREENS.map((item) => (
              <button
                key={item.key}
                type="button"
                className={`proto-dock-btn${screen === item.key ? " active" : ""}`}
                onClick={() => setScreen(item.key)}
                aria-current={screen === item.key ? "page" : undefined}
                data-testid={`screen-${item.key}`}
              >
                <b>{item.label}</b>
                {item.hint}
              </button>
            ))}
          </div>
        </div>
      ) : null}
    </NavContext.Provider>
  );
}
