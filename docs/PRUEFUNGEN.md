# Plausibilitätsprüfungen (qa)

Sieben Prüfungen überwachen die Datenqualität. Sie liegen als Views im Schema `qa` (siehe `sql/06_views_qa.sql`), jede Prüfung in einer Detail-View und alles zusammen in `qa.v_check_summary`. Die Dashboard-Seite „Datenqualität“ zeigt später je Prüfung eine Ampel und die betroffenen Zeilen.

**Ampel-Logik:** Jede Detail-View liefert nur die auffälligen Zeilen, mit Status je Zeile. Die Summary-View fasst zusammen: eine Zeile je Prüfung mit dem schlechtesten Status (`gruen`, wenn es nichts zu melden gibt), der Anzahl betroffener Zeilen und dem Befund in einem Satz.

- **Rot – Abweichung, prüfen:** Der Fehler steckt in den Daten, die Kennzahlen können falsch sein (Umsatzabgleich, Auszahlungsabgleich, Lagerbewegung, Aktualität).
- **Gelb – auffällig, bereinigt:** Die Lieferung war fehlerhaft, das etl hat es behoben: Duplikat entfernt, verrutschtes Komma korrigiert, fehlender Lagertag fortgeschrieben. Ob das etl eine Zeile wirklich bereinigt hat, liest die Prüfung aus `core` ab (Zeile genau einmal da, `price_corrected = 1`, `is_imputed = 1`), sie nimmt es nicht einfach an. Was das etl nicht bereinigen konnte, bleibt rot – z. B. ein Ausreißer, bei dem Preis ÷ 100 nicht in ±50 % des Listenpreises liegt.
- **Grün – ohne Befund.**
- Gelb bedeutet nur „bereinigt“. Abgleiche und Aktualität haben keine gelbe Zwischenstufe: innerhalb der Toleranz grün, darüber rot.

**Warum core oder stg:** Abgleiche über zwei Quellen hinweg (Umsatz, Auszahlung, Lagerbewegung) laufen auf den bereinigten Daten in `core` – Rohdatenfehler wie Duplikate und Preis-Ausreißer sollen dort nicht doppelt auftauchen. Prüfungen der Lieferung selbst (Duplikate, Lücken, Ausreißer) laufen auf den Rohdaten in `stg` – genau so, wie sie geliefert wurden.

## Umsatzabgleich (`qa.v_revenue_reconciliation`)

- **Frage:** Stimmt der Marktplatz-Umsatz mit dem Nettoumsatz der Buchhaltung überein?
- **Vergleich:** Je Monat und Marktplatz: Umsatz netto der Bestellungen minus Erstattungen der Retouren, beide nach derselben Regel wie die Buchhaltung (Verkauf nach Bestellmonat, Erstattung nach Rückgabemonat) gegen `core.accounting_revenue`.
- **Toleranz:** bis 1 % Abweichung grün, darüber rot (wie im Mockup). Die übrigen Monate weichen um höchstens ±0,3 % ab (Buchhaltungs-Rundung).
- **Datenbasis:** core.
- **Findet in den Demo-Daten:** genau 1 Zeile: Otto, August 2026, +4,2 % (die Buchhaltung liegt 4 % zu niedrig) → rot.

## Auszahlungsabgleich (`qa.v_payout_reconciliation`)

- **Frage:** Enthält das Settlement alles, was zu den Bestellungen und Retouren gehört?
- **Vergleich:** Je Bestellung (das Settlement hat keine SKU, es kennt nur die Bestellnummer): die erwarteten Settlement-Zeilen (Artikelpreis und Provision je Bestellung, Fulfillment-Gebühr bei Marktplatz-Versand, Artikelpreis und Provision je Retoure) und deren Beträge (Artikelpreis = Bruttoumsatz der Bestellung, Erstattung = Erstattungsbetrag der Retoure). **Annahme:** jede Bestellung hat genau eine Position – in den Demo-Daten trifft das zu (0 mehrzeilige Bestellungen). Hätte eine Bestellung mehrere Positionen, müssten die Beträge je Bestellung summiert verglichen werden.
- **Toleranz:** jede fehlende Zeile und jede Betragsabweichung über 1 Cent.
- **Datenbasis:** core.
- **Findet in den Demo-Daten:** genau 1 Zeile: eine Amazon-Bestellung ohne Provision im Settlement → rot.

## Lagerbewegung (`qa.v_stock_movement`)

- **Frage:** Ist Bestand verschwunden, ohne dass verkauft wurde?
- **Vergleich:** Je SKU: Bestandsrückgang zwischen zwei direkt aufeinanderfolgenden echten Bestandstagen gegen die an dem Tag verkaufte Menge minus der wiederverkäuflichen Retouren (beschädigte Ware geht nicht zurück ins Lager). Tage mit fortgeschriebenem Bestand (`is_imputed = 1`) werden ausgelassen – sonst meldet die Prüfung Scheinrückgänge (Befund aus dem B4-Review: 41 statt 1 Treffer).
- **Toleranz:** jeder Rückgang, der größer ist als der erklärbare.
- **Datenbasis:** core.
- **Findet in den Demo-Daten:** genau 1 Zeile: Pfeffermühle Keramik am 17.09.2026, 40 Stück ungeklärter Verlust → rot.

## Doppelte Bestellpositionen (`qa.v_duplicate_orders`)

- **Frage:** Wurden Bestellpositionen doppelt geliefert?
- **Vergleich:** Je Bestellnummer + SKU: Anzahl der Lieferungen im Bestellreport.
- **Toleranz:** jede mehrfach gelieferte Position.
- **Datenbasis:** stg – die Rohdaten sollen die Duplikate zeigen; `core` ist bereits bereinigt (das etl behält die zuerst gelieferte Zeile).
- **Findet in den Demo-Daten:** genau 3 Positionen, je 2-mal geliefert; das etl hat je eine behalten → gelb. Eine doppelte Position, die nicht in `core` angekommen ist, wäre rot.

## Snapshot-Lücken (`qa.v_snapshot_gaps`)

- **Frage:** Fehlen ganze Tage im Lagerbestand?
- **Vergleich:** Alle Kalendertage zwischen dem ersten und dem letzten Bestandstag, an denen kein einziger Snapshot geliefert wurde. (Fehlt nur der letzte Tag, schrumpft nur der Zeitraum – das ist ein Aktualitätsproblem, keine Lücke.)
- **Toleranz:** jeder fehlende Kalendertag.
- **Datenbasis:** stg – die Lücken sind in den Rohdaten sichtbar; `core` füllt sie mit fortgeschriebenem Bestand.
- **Findet in den Demo-Daten:** genau 2 Tage: 14.03.2026 und 22.07.2026; das etl hat den Bestand beider Tage fortgeschrieben → gelb. Ein fehlender Tag ohne fortgeschriebenen Bestand in `core` wäre rot.

## Preis-Ausreißer (`qa.v_price_outliers`)

- **Frage:** Weicht ein gelieferter Stückpreis unrealistisch vom Listenpreis ab?
- **Vergleich:** Je Bestellposition: gelieferter Stückpreis gegen den Listenpreis des Produkts. Aktionspreise (ca. −15 %) und der bol.com-Rabatt von 1 € bleiben weit unter der Schwelle.
- **Toleranz:** Abweichung größer als 50 % (bewusst keine IQR-Regel, Festlegung der Leitung).
- **Datenbasis:** stg – der Ausreißer ist ein Lieferfehler, den die Rohdaten zeigen müssen; das etl korrigiert ihn in `core` (`price_corrected = 1`).
- **Findet in den Demo-Daten:** genau 1 Zeile: Stückpreis 1999,00 € statt 19,99 € (verlorenes Komma); das etl hat ihn korrigiert → gelb. Ein Ausreißer, den das etl nicht korrigieren kann, bleibt rot.

## Aktualität (`qa.v_data_freshness`)

- **Frage:** Sind die Daten aller Quellen aktuell?
- **Vergleich:** Je Quelle (Werbung je Marktplatz): letztes Fachdatum gegen den Stichtag der Daten. Der Stichtag ist der letzte Tag der Tagesquellen (30.11.2026), nicht die aktuelle Uhrzeit – sonst wäre die Demo nach einem Tag komplett rot. Zusätzlich steht der letzte Ladezeitpunkt (`loaded_at`) als Information dabei.
- **Toleranz:** Tagesquellen: bis 1 Tag hinter dem Stichtag grün (eine Quelle darf einen Tag später liefern), älter rot. Monatsquellen (Buchhaltung, Plan): rot nur, wenn der Monat des Stichtags fehlt. Eine Quelle ganz ohne Daten ist immer rot; bei der Werbung kommen die Marktplätze aus den Stammdaten (`dim.marketplace`), ein Marktplatz ganz ohne Werbedaten ist also ebenfalls rot statt unsichtbar. Prüfung direkt auf den Fachtabellen, nicht über `etl.load_log.data_until` – das wäre zu grob (Befund aus dem B4-Review: bei Werbung zeigt es 30.11., obwohl bol.com am 27.11. endet).
- **Datenbasis:** core/stg.
- **Findet in den Demo-Daten:** genau 1 Zeile: Werbung bol.com, Stand 27.11.2026 (3 Tage hinter dem Stichtag) → rot.

## Übersicht (`qa.v_check_summary`)

Genau 7 Zeilen, je Prüfung: `sort_order` (1–7, Reihenfolge wie in diesem Dokument, für die Anzeige im Dashboard), `check_code`, `check_name`, `description`, `data_layer`, `status` (schlechtester Zeilenstatus), `affected_rows`, `finding` und die Toleranz als Text.

`finding` nennt den Befund in einem Satz, gebaut aus den Zeilen der Detail-View (nichts fest eingetragen). Bei einer Zeile steht sie selbst da, bei mehreren die Anzahl und die schwerste Zeile, ohne Befund „Ohne Befund“.

In den Demo-Daten:

| Prüfung | Status | Befund |
|---|---|---|
| Umsatzabgleich | rot | Otto 08/2026 weicht +4,2 % von der Buchhaltung ab |
| Auszahlungsabgleich | rot | Amazon-Bestellung …: Provision fehlt im Settlement |
| Lagerbewegung | rot | Pfeffermühle Keramik am 17.09.2026: 40 Stück ohne Verkauf verschwunden |
| Doppelte Bestellpositionen | gelb | 3 doppelt gelieferte Bestellpositionen, im ETL entfernt |
| Snapshot-Lücken | gelb | 2 Tage ohne Lager-Snapshot (14.03.2026, 22.07.2026), Bestand fortgeschrieben |
| Preis-Ausreißer | gelb | Stückpreis 1.999,00 € bei Listenpreis 19,99 €, im ETL korrigiert |
| Aktualität | rot | Werbung bol.com: Stand 27.11.2026, 3 Tage hinter dem Stichtag |

Die Abweichung im Umsatzabgleich hat dasselbe Vorzeichen wie die Spalte `deviation`: Marktplatz-Umsatz gegen Buchhaltung. +4,2 % heißt, die Buchhaltung liegt rund 4 % zu niedrig.
