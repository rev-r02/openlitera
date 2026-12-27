/**
 * Токен администратора для /harvest/* и /admin/*.
 *
 * На бэкенде админские эндпоинты закрыты заголовком X-Admin-Token, если задан
 * NDL_ADMIN_TOKEN. Токен хранится только в этом браузере (localStorage) и
 * прикладывается лишь к админским путям — обычный поиск и карточки его не
 * видят. Пустая строка означает «токен не задан», заголовок не отправляется.
 */

import { useSyncExternalStore } from "react";

const STORAGE_KEY = "koda:admin-token";
const listeners = new Set<() => void>();

let cache: string | null = null;

function readStored(): string {
  try {
    return localStorage.getItem(STORAGE_KEY) ?? "";
  } catch {
    return "";
  }
}

function read(): string {
  if (cache === null) cache = readStored();
  return cache;
}

function notify(): void {
  for (const listener of listeners) listener();
}

function commit(value: string): void {
  cache = value.trim();
  try {
    if (cache) localStorage.setItem(STORAGE_KEY, cache);
    else localStorage.removeItem(STORAGE_KEY);
  } catch {
    // Приватный режим: токен живёт до перезагрузки вкладки.
  }
  notify();
}

/** Синхронное чтение для api.ts: заголовок нужен в момент запроса. */
export function getAdminToken(): string {
  return read();
}

/** Следит за сменой токена в соседней вкладке — вызывается из main.tsx. */
export function initAdminToken(): void {
  read();
  window.addEventListener("storage", (event) => {
    if (event.key !== STORAGE_KEY && event.key !== null) return;
    cache = readStored();
    notify();
  });
}

export function useAdminToken(): {
  token: string;
  setToken: (value: string) => void;
} {
  const token = useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    read,
    read,
  );
  return { token, setToken: commit };
}
