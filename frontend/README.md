# Daten-Cockpit – Dashboard (Frontend)

React-Dashboard (Vite + TypeScript + Apache ECharts) für das E-Commerce-Controlling
von Amazon, Otto und bol.com. Es zeigt nur an: Alle Kennzahlen kommen fertig aus den
T-SQL-Views (`rpt.*`, `qa.*`), JavaScript filtert, sortiert, summiert (nur additive
Spalten) und formatiert – es rechnet keine Kennzahl neu (siehe `docs/KENNZAHLEN.md`).

## Dashboard lokal starten

Voraussetzung: Node.js (LTS) und npm.

```bash
cd frontend
npm ci             # installiert exakt die Versionen aus package-lock.json
npm run dev         # Dashboard unter http://localhost:5173
```

Weitere Befehle:

```bash
npm run build        # Produktionsbuild nach dist/ (inkl. tsc --noEmit)
npm run typecheck    # nur Typprüfung
npm test             # Vitest-Tests (Formatierung, Datenschicht)
```

## Woher kommen die Daten?

- **Snapshot (Standard):** Beim Start lädt das Dashboard `meta.json` und die
  View-Dateien aus `public/data/` (Erzeugung siehe `loader/export_snapshot.py`,
  Aufgabe D1). Fehlt der Snapshot, zeigt das Dashboard eine Anleitung.
- **Live laden:** Der Button lädt dieselben Views von der API
  (`GET /api/views/<name>`, Aufgabe D2), höchstens 4 gleichzeitig
  (`src/data/liveLoad.ts`). Schlägt das ganz fehl (lokal läuft die API nicht),
  bleibt der Snapshot sichtbar und es erscheint eine Meldung. Scheitern nur
  einzelne Views, zeigen diese weiter ihre Snapshot-Zeilen. Das Kennzeichen
  heißt dann „Gemischt: Live … + Snapshot“, und ein Hinweis nennt die Views.

Konfiguration über Umgebungsvariablen (z. B. in `.env.local`, gitignored):

| Variable          | Default | Bedeutung                                    |
| ----------------- | ------- | -------------------------------------------- |
| `VITE_DATA_BASE`  | `/data` | Basispfad der Snapshot-Dateien               |
| `VITE_API_BASE`   | `/api`  | Basispfad der API für „Live laden“          |

## Daten für die Entwicklung

Der Snapshot-Export (D1) erzeugt `public/data/` – das Dashboard läuft damit ohne
weitere Konfiguration. Soll der Snapshot woanders liegen (z. B. ein frischer Export
aus der lokalen Datenbank, ohne den Ordner `public/data` zu überschreiben), Ordner
anlegen, per `VITE_DATA_BASE` darauf zeigen und in einer gitignored `.env.local`
setzen; `.env.local` löschen, und der Default greift wieder.

## Aufbau

- `src/data/` – Datenschicht: Typen (Datenvertrag), Client (Snapshot + Live),
  zentraler Provider mit Monatsauswahl und Live-/Snapshot-Kennzeichen.
- `src/lib/` – Formatierung (deutsche Zahlen/Daten), Helfer für die sechs
  Seiten, Hash-Router.
- `src/components/` – Banner, Navigation, Seitenkopf, KPI-Kacheln, ECharts-Wrapper.
- `src/pages/` – die sechs Seiten: Überblick, Deckungsbeitrag, Lager, Werbung,
  Retouren (alle mit Filter/Diagramm/Tabelle laut Mockup) und Datenqualität
  (Prüfungstabelle mit Klick auf die Detail-Views aus qa.*).

Die Gestaltung folgt dem Mockup (Figtree per npm-Paket, Akzentfarbe `#2F5D62`).
Auf jeder Seite stehen oben der Synthetik-Hinweis, der Datenstand und das
Snapshot-/Live-Kennzeichen sichtbar.
