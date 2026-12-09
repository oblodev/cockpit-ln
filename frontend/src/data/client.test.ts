import { afterEach, describe, expect, it, vi } from 'vitest';
import { loadLiveView, loadSnapshotMeta, loadSnapshotView } from './client';
import type { ViewResponse } from './types';

const kpiResponse: ViewResponse<{ month_start: string }> = {
  view: 'rpt.v_kpi_month',
  generated_at: '2026-12-09T12:00:00Z',
  rows: [{ month_start: '2026-11-01' }],
};

function fetchOk(payload: unknown, contentType = 'application/json') {
  return vi.fn().mockResolvedValue({
    ok: true,
    status: 200,
    headers: { get: (name: string) => (name.toLowerCase() === 'content-type' ? contentType : null) },
    json: () => Promise.resolve(payload),
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('loadSnapshotView', () => {
  it('lädt eine View aus /data/<name>.json', async () => {
    const fetchMock = fetchOk(kpiResponse);
    vi.stubGlobal('fetch', fetchMock);

    const response = await loadSnapshotView<{ month_start: string }>('rpt.v_kpi_month');

    expect(fetchMock).toHaveBeenCalledWith('/data/rpt.v_kpi_month.json');
    expect(response.rows).toEqual([{ month_start: '2026-11-01' }]);
    expect(response.generated_at).toBe('2026-12-09T12:00:00Z');
  });

  it('wirft DataError bei HTTP-Fehlern', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({ ok: false, status: 404, json: () => Promise.resolve({}) }),
    );

    await expect(loadSnapshotView('rpt.v_kpi_month')).rejects.toThrow(
      /\/data\/rpt\.v_kpi_month\.json antwortet mit HTTP 404/,
    );
  });

  it('wirft DataError, wenn die Antwort dem Datenvertrag widerspricht', async () => {
    vi.stubGlobal('fetch', fetchOk({ view: 'rpt.andere_view', generated_at: 'x', rows: [] }));

    await expect(loadSnapshotView('rpt.v_kpi_month')).rejects.toThrow(/Datenvertrag/);
  });

  it('wirft DataError, wenn rows fehlt', async () => {
    vi.stubGlobal('fetch', fetchOk({ view: 'rpt.v_kpi_month', generated_at: 'x' }));

    await expect(loadSnapshotView('rpt.v_kpi_month')).rejects.toThrow(/Datenvertrag/);
  });
});

describe('loadLiveView', () => {
  it('lädt dieselbe View von der API', async () => {
    const fetchMock = fetchOk(kpiResponse);
    vi.stubGlobal('fetch', fetchMock);

    const response = await loadLiveView('rpt.v_kpi_month');

    expect(fetchMock).toHaveBeenCalledWith('/api/views/rpt.v_kpi_month');
    expect(response.view).toBe('rpt.v_kpi_month');
  });

  it('wirft DataError bei Netzwerkfehlern (API läuft lokal nicht)', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('fetch failed')));

    await expect(loadLiveView('rpt.v_kpi_month')).rejects.toThrow(/Keine Verbindung/);
  });

  it('meldet klar, wenn die URL HTML statt JSON liefert (API nicht erreichbar)', async () => {
    vi.stubGlobal('fetch', fetchOk('<!doctype html>', 'text/html'));

    await expect(loadLiveView('rpt.v_kpi_month')).rejects.toThrow(
      /API ist dort nicht erreichbar/,
    );
  });

  it('kodiert den View-Namen im URL (Whitelist-Namen bleiben lesbar)', async () => {
    const fetchMock = fetchOk({ ...kpiResponse, view: 'qa v' });
    vi.stubGlobal('fetch', fetchMock);

    await loadLiveView('qa v').catch(() => undefined);

    expect(fetchMock).toHaveBeenCalledWith('/api/views/qa%20v');
  });
});

describe('loadSnapshotMeta', () => {
  it('lädt meta.json', async () => {
    const meta = {
      generated_at: '2026-12-09T12:00:00Z',
      data_as_of: '2026-11-30',
      views: ['rpt.v_kpi_month'],
      synthetic: true,
      shop: 'Demo Living GmbH (fiktiv)',
    };
    const fetchMock = fetchOk(meta);
    vi.stubGlobal('fetch', fetchMock);

    const result = await loadSnapshotMeta();

    expect(fetchMock).toHaveBeenCalledWith('/data/meta.json');
    expect(result.data_as_of).toBe('2026-11-30');
    expect(result.synthetic).toBe(true);
  });

  it('wirft DataError für ein meta.json ohne data_as_of', async () => {
    vi.stubGlobal('fetch', fetchOk({ generated_at: 'x' }));

    await expect(loadSnapshotMeta()).rejects.toThrow(/Datenvertrag/);
  });
});
