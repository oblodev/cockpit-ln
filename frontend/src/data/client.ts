// Datenschicht: lädt meta.json und View-JSONs aus dem Snapshot (/data) und
// beim "Live laden" dieselben View-Namen von der API (/api/views/<name>).
// Nur Anzeigen: hier wird nichts gerechnet, nur gelesen und durchgereicht.

import type { SnapshotMeta, ViewResponse } from './types';

const DATA_BASE: string = import.meta.env.VITE_DATA_BASE ?? '/data';
const API_BASE: string = import.meta.env.VITE_API_BASE ?? '/api';

/** Fehler mit einer Meldung, die man im Dashboard zeigen kann. */
export class DataError extends Error {
  /** HTTP-Status der gescheiterten Antwort; null bei Netzwerk-/Vertragsfehlern. */
  readonly status: number | null;
  /** Fehlercode aus dem Antwortkörper, z. B. "database_unavailable" bei 503. */
  readonly errorCode: string | null;

  constructor(message: string, status: number | null = null, errorCode: string | null = null) {
    super(message);
    this.name = 'DataError';
    this.status = status;
    this.errorCode = errorCode;
  }
}

/** Fehlercode aus dem Antwortkörper lesen, wenn die API JSON liefert (best effort). */
async function readErrorCode(response: Response): Promise<string | null> {
  try {
    const payload: unknown = await response.json();
    if (typeof payload === 'object' && payload !== null) {
      const error = (payload as { error?: unknown }).error;
      if (typeof error === 'string') return error;
    }
  } catch {
    // kein JSON im Fehlerkörper – dann gibt es auch keinen Code
  }
  return null;
}

async function getJson(url: string): Promise<unknown> {
  let response: Response;
  try {
    response = await fetch(url);
  } catch {
    throw new DataError(`Keine Verbindung zu ${url}`);
  }
  if (!response.ok) {
    const errorCode = await readErrorCode(response);
    throw new DataError(`${url} antwortet mit HTTP ${response.status}`, response.status, errorCode);
  }
  // Der Vite-Dev-Server beantwortet unbekannte Pfade mit der SPA-Seite
  // (HTML, HTTP 200). HTML statt JSON heißt: die API läuft dort nicht.
  const contentType = response.headers.get('content-type') ?? '';
  if (!contentType.includes('json')) {
    throw new DataError(
      `${url} liefert '${contentType || 'unbekannten Inhaltstyp'}' statt JSON – ` +
        'die API ist dort nicht erreichbar',
    );
  }
  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    throw new DataError(`${url} liefert kein gültiges JSON`);
  }
  return payload;
}

function asViewResponse<T>(payload: unknown, view: string): ViewResponse<T> {
  if (
    typeof payload !== 'object' ||
    payload === null ||
    (payload as ViewResponse<T>).view !== view ||
    !Array.isArray((payload as ViewResponse<T>).rows)
  ) {
    throw new DataError(`${view}: Antwort entspricht nicht dem Datenvertrag`);
  }
  return payload as ViewResponse<T>;
}

/** meta.json aus dem Snapshot lesen. */
export async function loadSnapshotMeta(): Promise<SnapshotMeta> {
  const payload = await getJson(`${DATA_BASE}/meta.json`);
  if (
    typeof payload !== 'object' ||
    payload === null ||
    typeof (payload as SnapshotMeta).data_as_of !== 'string'
  ) {
    throw new DataError('meta.json entspricht nicht dem Datenvertrag');
  }
  return payload as SnapshotMeta;
}

/** Eine View aus dem Snapshot lesen: /data/<schema>.<view>.json. */
export async function loadSnapshotView<T>(view: string): Promise<ViewResponse<T>> {
  return asViewResponse<T>(await getJson(`${DATA_BASE}/${view}.json`), view);
}

/** Dieselbe View live von der API lesen: /api/views/<name>. */
export async function loadLiveView<T>(view: string): Promise<ViewResponse<T>> {
  return asViewResponse<T>(
    await getJson(`${API_BASE}/views/${encodeURIComponent(view)}`),
    view,
  );
}
