export type BadgeTone = "ndl" | "kokkai" | "teikoku" | "crd" | "online" | "limited" | "neutral";

export type ResultKind = "book" | "digital" | "speech" | "case";

export interface CoverSpec {
  a: string;
  b: string;
  glyph: string;
  /** Реальный URL обложки; подставляется через прокси бэкенда. */
  url?: string;
}

export interface ResultItem {
  id: string;
  kind: ResultKind;
  title: string;
  transcription?: string;
  subtitle: string;
  meta: string;
  badges: { label: string; tone: BadgeTone }[];
  snippet?: string;
  cover?: CoverSpec;
  availability?: "online" | "ndl" | "libraries" | "unknown";
  /** Провайдер записи — нужен, чтобы открыть карточку через API. */
  provider?: string;
  /** Сырая запись бэкенда для панелей деталей. */
  raw?: import("./api").ApiRecord;
}
