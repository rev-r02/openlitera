/**
 * Маппинг моделей бэкенда в типы интерфейса.
 *
 * Бэкенд отдаёт плоскую `ApiRecord`; экраны работают с `ResultItem`. Здесь
 * сосредоточено всё знание о том, как поля API превращаются в подписи, бейджи
 * и обложки — чтобы компоненты оставались про внешний вид.
 */

import type { ApiRecord, Availability } from "./api";
import type { BadgeTone, ResultItem, ResultKind } from "./data";

/** Человекочитаемое имя источника. */
export const PROVIDER_LABEL: Record<string, string> = {
  ndl_search: "NDL Search",
  kokkai: "Kokkai",
  teikoku: "Teikoku",
  crd: "CRD",
  rnavi: "Research Navi",
};

const PROVIDER_TONE: Record<string, BadgeTone> = {
  ndl_search: "ndl",
  kokkai: "kokkai",
  teikoku: "teikoku",
  crd: "crd",
  rnavi: "ndl",
};

/** Подпись типа материала по `record_type` из бэкенда. */
const RECORD_TYPE_LABEL: Record<string, string> = {
  bibliographic: "Книга",
  digital: "Цифровая копия",
  parliament_speech: "Стенограмма",
  parliament_meeting: "Заседание",
  imperial_speech: "Стенограмма",
  imperial_meeting: "Заседание",
  reference_case: "Справка",
  research_guide: "Руководство",
  article: "Статья",
  audio: "Аудио",
};

/** Значение фасета доступности по-русски. */
export const AVAILABILITY_LABEL: Record<Availability, string> = {
  online: "Онлайн",
  ndl: "Только в NDL",
  libraries: "В библиотеках",
  unknown: "Неизвестно",
};

function toKind(record: ApiRecord): ResultKind {
  const type = record.record_type ?? "";
  if (type.includes("speech") || type.includes("meeting")) return "speech";
  if (type === "reference_case" || type === "research_guide") return "case";
  if (record.thumbnail_url || type === "digital") return "digital";
  return "book";
}

/** Парит строку вида "2024-03-15" или "令和6年" к году. */
function yearOf(issued: string | null): string {
  if (!issued) return "";
  const match = /(\d{4})/.exec(issued);
  return match ? match[1] : "";
}

/** Первая строка описания — в сниппет, разметку режет бэкенд. */
function snippetOf(record: ApiRecord): string {
  const source = record.description ?? record.text ?? "";
  const flat = source.replace(/\s+/g, " ").trim();
  if (!flat) return "";
  return flat.length > 240 ? `${flat.slice(0, 240)}…` : flat;
}

/** Стабильная пара цветов обложки по id — как в демо-данных. */
function coverColors(id: string): { a: string; b: string } {
  let hash = 0;
  for (const ch of id) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  const hue = hash % 360;
  return {
    a: `hsl(${hue} 42% 78%)`,
    b: `hsl(${hue} 38% 55%)`,
  };
}

/**
 * Обложка: реальный файл через прокси бэкенда (он добавляет Referer, без
 * которого NDL отвечает 403), либо цветная заглушка с иероглифом.
 */
function coverOf(
  record: ApiRecord,
  proxy: (url: string) => string,
): ResultItem["cover"] {
  const colors = coverColors(record.id);
  const first = (record.title ?? "").trim().charAt(0);
  // У стенограмм заголовок начинается с даты: цифра на обложке выглядит
  // случайной, поэтому для ASCII-символов берём нейтральный иероглиф.
  const glyph = first && !/[\x20-\x7E]/.test(first) ? first : "書";
  if (record.thumbnail_url) {
    return { ...colors, glyph, url: proxy(record.thumbnail_url) };
  }
  return { ...colors, glyph };
}

export function toResultItem(
  record: ApiRecord,
  thumbnailProxy: (url: string) => string,
): ResultItem {
  const provider = record.provider;
  const kind = toKind(record);
  const badges: ResultItem["badges"] = [
    { label: PROVIDER_LABEL[provider] ?? provider, tone: PROVIDER_TONE[provider] ?? "neutral" },
  ];

  const typeLabel = RECORD_TYPE_LABEL[record.record_type ?? ""] ?? record.material_type;
  if (typeLabel) badges.push({ label: typeLabel, tone: "neutral" });
  if (record.availability === "online") badges.push({ label: "Онлайн", tone: "online" });
  else if (record.availability === "ndl") badges.push({ label: "В NDL", tone: "limited" });

  const metaParts = [
    record.publisher ?? "",
    yearOf(record.issued),
    record.metadata?.extent ?? "",
  ].filter(Boolean);

  return {
    id: record.id,
    provider,
    kind,
    title: record.title || "Без заголовка",
    transcription: record.title_transcription ?? undefined,
    subtitle: record.creators?.join(", ") || PROVIDER_LABEL[provider] || provider,
    meta: metaParts.join(" · ") || (record.issued ?? ""),
    badges,
    snippet: snippetOf(record),
    cover: coverOf(record, thumbnailProxy),
    availability: record.availability,
    raw: record,
  };
}

/** Фасеты бэкенда -> опции компонента FacetGroup. */
export function facetOptions(
  values: { value: string; count: number }[],
  labelFor: (value: string) => string,
): { value: string; label: string; count: string }[] {
  return values.map((item) => ({
    value: item.value,
    label: labelFor(item.value),
    count: item.count.toLocaleString("ru-RU"),
  }));
}

/** Ключи фильтров для параметра `filters` бэкенда (локальные фасеты). */
export function buildFilters(active: Record<string, string[]>): string | undefined {
  const filled = Object.fromEntries(
    Object.entries(active).filter(([, values]) => values.length > 0),
  );
  return Object.keys(filled).length ? JSON.stringify(filled) : undefined;
}
