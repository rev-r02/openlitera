/**
 * Настройки интерфейса на клиенте.
 *
 * Хранятся в localStorage: аккаунтов нет, бэкенд их не знает. Подписка через
 * useSyncExternalStore синхронизирует экран настроек и экраны, которые эти
 * настройки применяют (поиск, карточка).
 */

import { useSyncExternalStore } from "react";

export interface UiSettings {
  /** Показывать ромадзи рядом с японскими заглавиями. */
  transliteration: boolean;
  /** Плотные строки результатов: без обложек и аннотаций. */
  compact: boolean;
  /** Сколько записей запрашивать за страницу (ограничение API — 100). */
  pageSize: number;
}

export const PAGE_SIZES = [20, 50, 100] as const;

const STORAGE_KEY = "koda:ui-settings";

const DEFAULTS: UiSettings = {
  transliteration: true,
  compact: false,
  pageSize: 20,
};

const listeners = new Set<() => void>();
let cache: UiSettings | null = null;

function sanitize(raw: unknown): UiSettings {
  if (!raw || typeof raw !== "object") return { ...DEFAULTS };
  const value = raw as Partial<UiSettings>;
  const pageSize =
    typeof value.pageSize === "number" && (PAGE_SIZES as readonly number[]).includes(value.pageSize)
      ? value.pageSize
      : DEFAULTS.pageSize;
  return {
    transliteration:
      typeof value.transliteration === "boolean" ? value.transliteration : DEFAULTS.transliteration,
    compact: typeof value.compact === "boolean" ? value.compact : DEFAULTS.compact,
    pageSize,
  };
}

function read(): UiSettings {
  if (cache) return cache;
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    cache = raw ? sanitize(JSON.parse(raw)) : { ...DEFAULTS };
  } catch {
    cache = { ...DEFAULTS };
  }
  return cache;
}

function commit(next: UiSettings): void {
  cache = next;
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
  } catch {
    // Приватный режим: настройки живут до перезагрузки вкладки.
  }
  for (const listener of listeners) listener();
}

export function useUiSettings(): {
  settings: UiSettings;
  update: (patch: Partial<UiSettings>) => void;
} {
  const settings = useSyncExternalStore(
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
    settings,
    update: (patch) => commit({ ...read(), ...patch }),
  };
}
