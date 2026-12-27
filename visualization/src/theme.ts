/**
 * Тема оформления: светлая или тёмная.
 *
 * Источник истины — атрибут data-theme на <html>: по нему styles.css
 * переключает палитру. Явный выбор пользователя хранится в localStorage;
 * пока выбора нет, тема следует системной (prefers-color-scheme).
 * Подписка через useSyncExternalStore держит в согласии переключатели
 * в шапке и в настройках.
 */

import { useSyncExternalStore } from "react";

export type Theme = "light" | "dark";

/** Тот же ключ читает инлайн-скрипт в index.html до первой отрисовки. */
const STORAGE_KEY = "koda:theme";
const DARK_QUERY = "(prefers-color-scheme: dark)";
const listeners = new Set<() => void>();

let cache: Theme | null = null;

function systemTheme(): Theme {
  return typeof window.matchMedia === "function" && window.matchMedia(DARK_QUERY).matches
    ? "dark"
    : "light";
}

function readStored(): Theme | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw === "light" || raw === "dark" ? raw : null;
  } catch {
    return null;
  }
}

function apply(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
}

function read(): Theme {
  if (!cache) cache = readStored() ?? systemTheme();
  return cache;
}

function notify(): void {
  for (const listener of listeners) listener();
}

function commit(theme: Theme): void {
  cache = theme;
  try {
    localStorage.setItem(STORAGE_KEY, theme);
  } catch {
    // Приватный режим: выбор живёт до перезагрузки вкладки.
  }
  apply(theme);
  notify();
}

/**
 * Применяет тему до первой отрисовки — вызывается из main.tsx.
 * Следит за системной темой, пока пользователь не выбрал свою, и за
 * переключением в соседней вкладке.
 */
export function initTheme(): void {
  apply(read());
  if (typeof window.matchMedia === "function") {
    window.matchMedia(DARK_QUERY).addEventListener("change", () => {
      if (readStored() === null) {
        cache = systemTheme();
        apply(cache);
        notify();
      }
    });
  }
  window.addEventListener("storage", (event) => {
    if (event.key !== STORAGE_KEY) return;
    cache = readStored() ?? systemTheme();
    apply(cache);
    notify();
  });
}

export function useTheme(): {
  theme: Theme;
  setTheme: (theme: Theme) => void;
  toggle: () => void;
} {
  const theme = useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    read,
    read,
  );
  return {
    theme,
    setTheme: commit,
    toggle: () => commit(read() === "dark" ? "light" : "dark"),
  };
}
