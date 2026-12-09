// Datenschicht: lädt meta.json und View-JSONs aus dem Snapshot (/data) und
// beim "Live laden" dieselben View-Namen von der API (/api/views/<name>).
// Nur Anzeigen: hier wird nichts gerechnet, nur gelesen und durchgereicht.

import type { SnapshotMeta, ViewResponse } from './types';

const DATA_BASE: string = import.meta.env.VITE_DATA_BASE ?? '/data';
const API_BASE: string = import.meta.env.VITE_API_BASE ?? '/api';

/** Fehler mit einer Meldung, die man im Dashboard zeigen kann. */
export class DataError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'DataError';
  }
}

async function getJson(url: string): Promise<unknown> {
  let response: Response;
  try {
    response = await fetch(url);
  } catch {
    throw new DataError(`Keine Verbindung zu ${url}`);
  }
  if (!response.ok) {
    throw new DataError(`${url} antwortet mit HTTP ${response.status}`);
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
