# Datenmodell

Alle Daten sind synthetisch (Demo Living GmbH, fiktiv). Die Datenbank `DatenCockpit` ist in Schichten aufgebaut; jede Schicht ist ein eigenes Schema.

```mermaid
flowchart LR
    CSV["Generator-CSV<br/>(wie vom Marktplatz geliefert)"] -->|Loader| STG["stg<br/>Rohdaten, alles Text"]
    STG -->|"etl.usp_load_*<br/>bereinigen, typisieren,<br/>Duplikate entfernen, brutto → netto"| DIM["dim<br/>Stammdaten"]
    STG -->|etl.usp_load_*| CORE["core<br/>bereinigte Fakten"]
    DIM --> RPT["rpt<br/>Kennzahlen-Views"]
    CORE --> RPT
    STG -->|"Einzelprüfungen<br/>(Duplikate, Lücken, Ausreißer, Aktualität)"| QA["qa<br/>Prüf-Views"]
    CORE -->|"Abgleiche<br/>(Umsatz, Auszahlung, Lager)"| QA
    RPT --> OUT["API / Snapshot-JSON → Dashboard"]
    QA --> OUT
```

| Schema | Aufgabe |
|---|---|
| `stg` | Rohdaten genau so, wie die Quellen sie liefern: alle Fachspalten als Text, Duplikate und Fehler inklusive. |
| `etl` | Stored Procedures, die aus `stg` die Tabellen in `dim` und `core` füllen, und das Lauf-Protokoll `etl.load_log`. |
| `dim` | Stammdaten: Länder, Marktplätze, erlaubte Kanäle, Produkte, Versandpauschalen, Kalender. |
| `core` | Bereinigte Fakten mit sauberen Typen, Schlüsseln und Fremdschlüsseln auf `dim`. Grundlage aller Kennzahlen. |
| `rpt` | Kennzahlen-Views für API und Dashboard. Formeln und Annahmen: `docs/KENNZAHLEN.md`. |
| `qa` | Plausibilitätsprüfungen mit Ampel. Fragen, Vergleiche und Toleranzen: `docs/PRUEFUNGEN.md`. |

## stg – Rohdaten

Jede Tabelle hat zusätzlich `stg_id` (technischer Schlüssel), `loaded_at` (Ladezeitpunkt, UTC) und `source_file` (Quelldatei). Es gibt bewusst keinen Primärschlüssel auf Geschäftsschlüsseln, damit doppelte Lieferungen ankommen und von `qa` gefunden werden können.

| Tabelle | Zweck | Eine Zeile = |
|---|---|---|
| `stg.products` | Produktstammdaten aus dem Warenwirtschaftsexport | ein Produkt (SKU) |
| `stg.shipping_rates` | Paketpauschalen für den Händlerversand | eine Pauschale je Marktplatz und Paketklasse |
| `stg.marketplace_orders` | Bestellreport der Marktplätze, Datumsformat je Marktplatz verschieden | eine Bestellposition, wie geliefert (auch Duplikate) |
| `stg.marketplace_settlements` | Abrechnungen der Marktplätze | ein Betrag einer Transaktion (z. B. Provision einer Bestellung) |
| `stg.inventory_snapshots` | Lagerbestand | Bestand einer SKU an einem Tag |
| `stg.ad_spend` | Werbedaten | eine Kampagne, eine SKU, ein Tag |
| `stg.returns` | Retouren | eine Retoure |
| `stg.accounting_revenue` | Nettoumsatz laut Buchhaltung | ein Monat und Marktplatz |
| `stg.sales_plan` | Plan für Umsatz und Deckungsbeitrag | ein Monat und Marktplatz |

## dim – Stammdaten

| Tabelle | Zweck | Eine Zeile = |
|---|---|---|
| `dim.country` | Lieferländer mit USt-Satz (DE 19 %, AT 20 %, NL 21 %); fest in `03_model.sql` | ein Land |
| `dim.marketplace` | Marktplätze mit Versandmodell (`marketplace` = Fulfillment-Gebühr im Settlement, `seller` = Paketpauschale) und USt-Land für Werbeumsätze; fest in `03_model.sql` | ein Marktplatz |
| `dim.sales_channel` | Erlaubte Kombinationen aus Marktplatz und Lieferland (Amazon DE/AT/NL, Otto DE, bol.com NL); fest in `03_model.sql` | ein Marktplatz in einem Land |
| `dim.product` | Produkte mit Einkaufspreis, Listenpreis, Lieferzeit, Paketklasse; geladen aus `stg.products` | ein Produkt (SKU) |
| `dim.shipping_rate` | Paketpauschale je Sendung beim Händlerversand; geladen aus `stg.shipping_rates` | ein Marktplatz und eine Paketklasse |
| `dim.date` | Kalender 01.12.2025–31.12.2026 mit Monat, Wochentag, Wochenende | ein Kalendertag |

## core – bereinigte Fakten

| Tabelle | Zweck | Eine Zeile = | Schlüssel |
|---|---|---|---|
| `core.order_line` | Bestellungen ohne Duplikate, Preis geprüft, brutto und netto mit USt des Lieferlands | eine SKU in einer Bestellung | `order_id`, `sku` |
| `core.settlement_line` | Abrechnungsbeträge mit Typ (Provision, Fulfillment, Artikelpreis) | ein Betrag einer Bestellung oder Erstattung | `settlement_id`, `order_id`, `transaction_type`, `amount_type` |
| `core.inventory_snapshot` | Lagerbestand; fehlende Tage fortgeschrieben (`is_imputed = 1`) | Bestand einer SKU am Tagesende | `snapshot_date`, `sku` |
| `core.ad_daily` | Werbung mit Werbeumsatz brutto und netto | eine Kampagne, eine SKU, ein Tag | `report_date`, `marketplace_code`, `campaign_name`, `sku` |
| `core.return_line` | Retouren mit Zustand, Rücksendekosten und Erstattungsbetrag (aus der Bestellung) | eine Retoure | `return_id` |
| `core.accounting_revenue` | Nettoumsatz laut Buchhaltung | ein Monat und Marktplatz | `month_start`, `marketplace_code` |
| `core.sales_plan` | Plan für Nettoumsatz und Deckungsbeitrag | ein Monat und Marktplatz | `month_start`, `marketplace_code` |

Fremdschlüssel sichern, dass in `core` nur bekannte Produkte, Tage im Kalender und erlaubte Kombinationen aus Marktplatz und Lieferland stehen. Zwischen den Fakten-Tabellen (z. B. Retoure → Bestellung) gibt es bewusst keine Fremdschlüssel: Fehlende Gegenstücke sollen in `qa` sichtbar werden, statt das Laden abzubrechen.

## rpt – Kennzahlen-Views

Views auf `dim`/`core`, angelegt in `sql/05_views_rpt.sql` (mit `db-init.sh`). Formeln und Annahmen stehen in `docs/KENNZAHLEN.md`.

| View | Zweck | Eine Zeile = |
|---|---|---|
| `rpt.v_contribution_margin` | DB-Bausteine (Umsatz, Einkaufspreis, Gebühren, Versand, Werbung, Retouren) für den Wasserfall, DB-Quote, Retourenquote mit Reife-Kennzeichen | ein Monat, Marktplatz, Lieferland, SKU |
| `rpt.v_contribution_margin_total` | dieselben DB-Bausteine über den Gesamtzeitraum, mit DB-Quote und Retourenquote | ein Marktplatz, Lieferland, SKU |
| `rpt.v_stock_coverage` | Bestand, Lagerwert zu Einkaufspreisen, Reichweite, Ausverkaufsdatum, Status am Stichtag | eine SKU |
| `rpt.v_ad_efficiency` | Werbekennzahlen je Kampagne (Spend, Werbeumsatz, CTR, ACoS, Flag über Ziel, Datenstand Werbung) | ein Monat, Marktplatz, Kampagne |
| `rpt.v_ad_tacos` | ACoS und TACoS des Marktplatzes (Spend, Werbeumsatz, Gesamtumsatz) mit Datenstand Werbung | ein Monat, Marktplatz |
| `rpt.v_return_rate` | Verkaufte/retournierte Stück, Retourenquote, häufigster Grund | eine SKU, Marktplatz |
| `rpt.v_return_reasons` | Stück und Anteil je Retourengrund | eine SKU, Marktplatz, Grund |
| `rpt.v_return_rate_marketplace` | Retourenquote je Marktplatz und gesamt (Gesamtzeitraum) | ein Marktplatz bzw. Gesamt |
| `rpt.v_return_reasons_total` | Retourengründe mit Anteil je Marktplatz und gesamt | ein Marktplatz bzw. Gesamt, Grund |
| `rpt.v_plan_actual` | Soll-Ist für Umsatz und DB mit Abweichung in % | ein Monat, Marktplatz |
| `rpt.v_kpi_month` | Monatsübersicht (Umsatz, DB, Werbung, Retouren, Datenstand Werbung) mit Gesamtwerten für die Kacheln (Soll und Abweichung, TACoS, Retourenquote mit Vormonat, DB-Quote) | ein Monat |
| `rpt.v_recommendations` | drei Management-Empfehlungen (Deckungsbeitrag, Lager, Werbung) für den Stichtagsmonat | eine Empfehlung |

## qa – Plausibilitätsprüfungen

Views auf `dim`/`core`/`stg`, angelegt in `sql/06_views_qa.sql` (mit `db-init.sh`). Jede Detail-View liefert nur die auffälligen Zeilen mit Status je Zeile (`rot` = prüfen, `gelb` = auffällig, aber im etl bereinigt); `qa.v_check_summary` rollt sie zu einer Zeile je Prüfung mit Ampel (`gruen`/`gelb`/`rot`), Reihenfolge (`sort_order`) und dem Befund in einem Satz (`finding`) auf. Abgleiche über Quellen hinweg laufen auf `core`, Prüfungen der Lieferung selbst auf `stg`. Details: `docs/PRUEFUNGEN.md`.

| View | Prüfung |
|---|---|
| `qa.v_revenue_reconciliation` | Marktplatz-Umsatz vs. Buchhaltung je Monat × Marktplatz |
| `qa.v_payout_reconciliation` | erwartete Settlement-Zeilen und -Beträge je Bestellung und Retoure |
| `qa.v_stock_movement` | Bestandsrückgang größer als Verkauf minus wiederverkäufliche Retouren |
| `qa.v_duplicate_orders` | doppelt gelieferte Bestellpositionen |
| `qa.v_snapshot_gaps` | Kalendertage ohne Lager-Snapshot |
| `qa.v_price_outliers` | Stückpreise mit mehr als 50 % Abweichung vom Listenpreis |
| `qa.v_data_freshness` | Datenstand je Quelle (Werbung je Marktplatz) gegen den Stichtag |

## Datenvertrag (Snapshot und API)

Das Dashboard bekommt die Daten der `rpt`- und `qa`-Views in genau einem Format, egal ob aus dem Snapshot (`frontend/public/data/`, erzeugt von `uv run python -m loader.export_snapshot`) oder später live aus der API (`GET /api/views/<schema>.<view>`). Beide nutzen dieselbe Funktion `cockpit_db.views.read_view`.

- Je View eine Datei `<schema>.<view>.json`, z. B. `rpt.v_kpi_month.json`:
  `{"view": "rpt.v_kpi_month", "generated_at": "2026-12-09T13:00:10Z", "rows": [{"month_start": "2026-11-01", ...}, ...]}`
- Spaltennamen exakt wie in der View, Zeilen sortiert nach allen Spalten (gleiche Daten ergeben dieselbe Datei).
- Typen: decimal/int → JSON-Zahl, date → `"YYYY-MM-DD"`, datetime → ISO-String (ohne Zeitzone; `loaded_at` ist UTC), bit → `true`/`false`, leer → `null`. Ja/Nein-Spalten (`is_*`, `*_complete`, `*_mature`, `above_target`) sind in den Views immer `bit` (`CAST(... AS bit)`), damit sie als `true`/`false` ankommen und nicht als 1/0; ein Test prüft das für alle Views.
- Quoten und Abweichungen stehen als Anteil (0,042 = 4,2 %), in allen Views einheitlich.
- `meta.json`: `{"generated_at": ..., "data_as_of": "2026-11-30", "views": [...], "synthetic": true, "shop": "Demo Living GmbH (fiktiv)"}`. `data_as_of` ist der Stichtag (letzter Lagertag, wie in `rpt.v_stock_coverage`).
- Welche Views es gibt, kommt aus `INFORMATION_SCHEMA.VIEWS` (Schemas `rpt` und `qa`). Diese Liste ist zugleich die Whitelist: Andere Namen werden abgelehnt, bevor eine Abfrage läuft. Eine neue View erscheint beim nächsten Export automatisch; Dateien entfernter Views löscht der Export.
- Python rechnet nichts: Es wandelt nur Typen um.

## etl – Bereinigungsregeln

`etl.usp_run_all` ruft die Ladeprozeduren in dieser Reihenfolge auf: Produkte, Versandpauschalen, Bestellungen, Abrechnungen, Lager, Werbung, Retouren (brauchen die bereinigten Bestellungen), Buchhaltung, Plan. Jede Prozedur lädt ihr Ziel vollständig neu, in einer Transaktion (`core`: leeren und neu befüllen; `dim`: abgleichen per `MERGE`, damit die Fremdschlüssel aus `core` gültig bleiben).

| Regel | Umsetzung |
|---|---|
| Leere Werte | `NULLIF(TRIM(x), '')` vor jeder Umwandlung, sonst würde `TRY_CONVERT` aus `''` still `0` oder `1900-01-01` machen. |
| Datum je Marktplatz | Format zuerst per Muster geprüft, dann umgewandelt: Amazon `2025-12-01T05:01:15Z` (UTC, umgerechnet in deutsche Zeit inkl. Sommerzeit), Otto `01.12.2025 06:27` (Style 104), bol.com `01-12-2025` (Style 105). |
| Ungültige Zeilen | Nicht konvertierbar oder nicht in den Stammdaten (unbekannte SKU, kein erlaubter Kanal, Datum außerhalb des Kalenders) → abgelehnt, nicht still verworfen: Anzahl und Gründe stehen in `etl.load_log`. |
| Duplikate | Gleicher Geschäftsschlüssel mehrfach geliefert → `ROW_NUMBER`, die zuerst gelieferte Zeile bleibt. |
| Preis-Ausreißer | Liegt Stückpreis / 100 innerhalb ±50 % des Listenpreises, fehlt das Komma (1999,00 statt 19,99): Preis durch 100, `price_corrected = 1`. Andere Abweichungen ändert `etl` nicht; die meldet `qa`. |
| Brutto → netto | Bestellungen und Retouren mit dem USt-Satz des Lieferlands, Werbeumsatz mit dem USt-Satz des Heimatlands des Marktplatzes (`dim.marketplace.ad_vat_country`). Gerundet auf Cent. |
| Retouren | Lieferland und Erstattungsbetrag (Menge × Stückpreis) kommen aus der bereinigten Bestellung. |
| Lager-Lücken | Fehlt ein Tag zwischen erstem und letztem Bestand einer SKU, wird der Vortagesbestand übernommen, `is_imputed = 1` („Bestand fortgeschrieben“). |

`etl.load_log`: eine Zeile je Schritt und Lauf (`run_id`) mit Start, Ende, Status und den Zeilen gelesen / geschrieben / abgelehnt / Duplikate / korrigiert / fortgeschrieben sowie `data_until` (jüngstes Fachdatum im Ziel, Grundlage für die Aktualitätsprüfung).

