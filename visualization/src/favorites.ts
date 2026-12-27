/**
 * Избранное на клиенте.
 *
 * Закладки — клиентская функция: бэкенд их не хранит, аккаунтов нет.
 * Источник истины — localStorage, подписка через useSyncExternalStore, чтобы
 * счётчик в шапке и звёздочки на карточках обновлялись синхронно.
 */

import { useSyncExternalStore } from "react";

export interface FavoriteRecord {
  provider: string;
  id: string;
  title: string;
  subtitle: string;
  /** Время добавления — для сортировки «сначала новые». */
  addedAt: number;
}

const STORAGE_KEY = "koda:favorites";
const listeners = new Set<() => void>();

let cache: FavoriteRecord[] | null = null;

function read(): FavoriteRecord[] {
  if (cache) return cache;
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) {
      cache = [];
      return cache;
    }
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) {
      cache = [];
      return cache;
    }
    cache = parsed.filter(
      (item): item is FavoriteRecord =>
        Boolean(item) &&
        typeof item === "object" &&
        typeof (item as FavoriteRecord).provider === "string" &&
        typeof (item as FavoriteRecord).id === "string",
    );
    return cache;
  } catch {
    // Повреждённый JSON или недоступное хранилище не должны ломать UI.
    cache = [];
    return cache;
  }
}

function commit(next: FavoriteRecord[]): void {
  cache = next;
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
  } catch {
    // Приватный режим/квота: избранное живёт только в памяти вкладки.
  }
  for (const listener of listeners) listener();
}

export function keyOf(provider: string, id: string): string {
  return `${provider}:${id}`;
}

export const favorites = {
  list(): FavoriteRecord[] {
    return read();
  },

  has(provider: string, id: string): boolean {
    return read().some((item) => item.provider === provider && item.id === id);
  },

  /** Добавляет запись или убирает её, если уже в избранном. */
  toggle(record: Omit<FavoriteRecord, "addedAt">): void {
    const current = read();
    const exists = current.some(
      (item) => item.provider === record.provider && item.id === record.id,
    );
    if (exists) {
      commit(
        current.filter(
          (item) => !(item.provider === record.provider && item.id === record.id),
        ),
      );
      return;
    }
    commit([{ ...record, addedAt: Date.now() }, ...current]);
  },

  remove(provider: string, id: string): void {
    commit(read().filter((item) => !(item.provider === provider && item.id === id)));
  },

  clear(): void {
    commit([]);
  },

  subscribe(listener: () => void): () => void {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  },
};

/** Список избранного с обновлением при изменениях. */
export function useFavorites(): FavoriteRecord[] {
  return useSyncExternalStore(favorites.subscribe, favorites.list, favorites.list);
}

/** Состояние одной записи — для звёздочки на карточке. */
export function useIsFavorite(provider: string, id: string): boolean {
  const items = useFavorites();
  return items.some((item) => item.provider === provider && item.id === id);
}
