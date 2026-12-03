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
| `etl` | Stored Procedures, die aus `stg` die Tabellen in `dim` und `core` füllen (ab B4). |
| `dim` | Stammdaten: Länder, Marktplätze, erlaubte Kanäle, Produkte, Versandpauschalen, Kalender. |
| `core` | Bereinigte Fakten mit sauberen Typen, Schlüsseln und Fremdschlüsseln auf `dim`. Grundlage aller Kennzahlen. |
| `rpt` | Kennzahlen-Views für API und Dashboard (ab B5). |
| `qa` | Plausibilitätsprüfungen mit Ampel (Meilenstein 3). |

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
| `core.inventory_snapshot` | Lagerbestand | Bestand einer SKU am Tagesende | `snapshot_date`, `sku` |
| `core.ad_daily` | Werbung mit Werbeumsatz brutto und netto | eine Kampagne, eine SKU, ein Tag | `report_date`, `marketplace_code`, `campaign_name`, `sku` |
| `core.return_line` | Retouren mit Zustand, Rücksendekosten und Erstattungsbetrag (aus der Bestellung) | eine Retoure | `return_id` |
| `core.accounting_revenue` | Nettoumsatz laut Buchhaltung | ein Monat und Marktplatz | `month_start`, `marketplace_code` |
| `core.sales_plan` | Plan für Nettoumsatz und Deckungsbeitrag | ein Monat und Marktplatz | `month_start`, `marketplace_code` |

Fremdschlüssel sichern, dass in `core` nur bekannte Produkte, Tage im Kalender und erlaubte Kombinationen aus Marktplatz und Lieferland stehen. Zwischen den Fakten-Tabellen (z. B. Retoure → Bestellung) gibt es bewusst keine Fremdschlüssel: Fehlende Gegenstücke sollen in `qa` sichtbar werden, statt das Laden abzubrechen.
