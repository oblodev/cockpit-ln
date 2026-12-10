# Kennzahlen

Alle Kennzahlen werden in T-SQL in den Views des Schemas `rpt` berechnet (siehe `sql/05_views_rpt.sql`). Python und JavaScript rechnen nichts nach. Alle Beträge in Euro und netto (siehe Annahmen unten). Beispiele stammen aus den Demo-Daten (Stand 30.11.2026).

## Annahmen

- **Gebühren sind Annahmen** des Daten-Generators, keine echten Tarife: Provision 15 % (Amazon, bol.com) bzw. 14 % (Otto), Fulfillment 3,20 €/5,60 € je Einheit (Amazon, normal/sperrig), 2,40 €/4,50 € (bol.com). Bei Otto versendet der Händler selbst: Paketpauschale 4,50 €/7,90 € je Sendung (`dim.shipping_rate`).
- **Umsatz netto**: Brutto ÷ (1 + USt des Lieferlands). Werbeumsatz netto mit der USt des Heimatlands des Marktplatzes (`dim.marketplace.ad_vat_country`: Amazon/Otto DE 19 %, bol.com NL 21 %), weil Werbereporte kein Lieferland kennen.
- **Monatszuordnung**: Erstattungen, Einkaufspreis, Gebühren und Versand werden dem Monat der Bestellung zugerechnet (sie gehören zum Verkauf); Werbekosten dem Monat des Werbereports. Das gilt in allen Views einheitlich, auch für retournierte Stück und Erstattungen in `rpt.v_kpi_month`.
- **Abweichung zur Buchhaltung**: Die Buchhaltung bucht Erstattungen im Monat der Rückgabe, das Dashboard im Monat der Bestellung. Deshalb weicht der Dashboard-Umsatz einzelner Monate um bis zu knapp 2 % (ohne den eingebauten Abgleichsfehler Otto 08/2026) vom gebuchten Umsatz ab, über das Jahr gleicht es sich aus. Der Umsatzabgleich in Meilenstein 3 läuft deshalb auf `core` mit der Regel der Buchhaltung (Erstattung im Rückgabemonat), nicht auf diesen Views.
- **Werbekosten-Verteilung**: Werbung liegt je Kampagne/SKU/Marktplatz/Tag vor. Je SKU × Marktplatz × Monat direkt, auf die Lieferländer anteilig am Nettoumsatz dieses SKU × Marktplatz × Monats. Die Anteile werden auf Cent gerundet, den Rundungsrest (wenige Cent) bekommt das Land mit dem größten Umsatz; so ergibt die Summe genau die Werbekosten aus `core.ad_daily`. Hat ein SKU in dem Monat keinen Umsatz, kann der Betrag keinem Land zugeordnet werden (kommt in den Demo-Daten nicht vor).
- **Datenstand Werbung**: Liefert ein Marktplatz seine Werbedaten nicht bis Monatsende, wird nichts aufgefüllt oder hochgerechnet. Stattdessen zeigen `rpt.v_contribution_margin`, `rpt.v_plan_actual`, `rpt.v_ad_efficiency`, `rpt.v_ad_tacos` und `rpt.v_kpi_month` die Spalten `ad_data_until` (letzter Tag mit Werbedaten des Marktplatzes; in der Monatsübersicht der früheste aller Marktplätze) und `ad_data_complete` (1 = Werbedaten reichen bis Monatsende). In den Demo-Daten enden die bol.com-Werbedaten am 27.11.2026: Für November sind Werbekosten und TACoS von bol.com (und damit die Summen über alle Marktplätze) zu niedrig und der DB (auch im Soll-Ist-Vergleich) entsprechend zu hoch (`ad_data_complete = 0`). Amazon und Otto liefern bis 30.11.2026 und sind vollständig. Der ACoS ist dagegen nicht systematisch verzerrt: Für die fehlenden Tage fehlen Werbekosten und Werbeumsatz gleichermaßen, er beruht für bol.com nur auf weniger Tagen (bis 27.11.). Das Dashboard nennt in seinen Hinweisen genau die Marktplätze, deren Zeilen `ad_data_complete = 0` tragen, mit ihrem `ad_data_until`.
- **Otto-Versand**: eine Bestellung = ein Paket. Die Pauschale richtet sich nach der Paketklasse der Position; bei mehrzeiligen Bestellungen wird sie anteilig je Position zugerechnet (kommt in den Demo-Daten nicht vor).
- **Retouren**: wiederverkäufliche Retouren gehen ins Lager zurück, kein Einkaufspreis-Verlust. Beschädigte Ware wird zum Einkaufspreis abgeschrieben.
- **Rückgabefrist 30 Tage (Reife der Retourenquote)**: Retouren treffen erst nach der Bestellung ein. Wir nehmen eine Rückgabefrist von 30 Tagen an. Die Retourenquote eines Bestellmonats gilt erst als vollständig („reif“), wenn nach dem Monatsende 30 Tage bis zum Stichtag (letzter Lagertag) vergangen sind. `rpt.v_kpi_month` und `rpt.v_contribution_margin` zeigen das in `return_data_mature` (1 = reif, 0 = es fehlen noch Retouren, die Quote ist zu niedrig und nicht mit anderen Monaten vergleichbar). Bei Stichtag 30.11.2026 ist der Oktober gerade reif (31.10. + 30 Tage = 30.11.), der November nicht: Seine Quote von 3,1 % (sonst 3,9–4,6 %) und die Änderung von −1,3 Pp. zum Vormonat sind keine echte Verbesserung. Die Gesamtzeitraum-Views (`…_total`, `rpt.v_return_rate_marketplace`) enthalten den unreifen letzten Monat mit; bei 12 Monaten ist der Effekt dort klein (Gesamtquote 4,2 %).

## Umsatz netto

**Formel:** Bruttoumsatz ÷ (1 + USt des Lieferlands) − erstatteter Nettobetrag der Retouren

**Quelle:** `rpt.v_contribution_margin` (Spalten `revenue_net_after_refunds`, nach Monat/Marktplatz/Land/SKU), `rpt.v_kpi_month` (je Monat gesamt), `rpt.v_plan_actual` (Ist je Monat × Marktplatz)

**Beispiel:** November 2026 gesamt: 192.285,68 €.

## Deckungsbeitrag

**Formel:** DB = Umsatz − Einkaufspreis − Marktplatzgebühren − Versand/Fulfillment − Werbekosten − Retourenkosten

Die Bausteine einzeln (das Dashboard zeichnet daraus den Wasserfall):

| Baustein | Bedeutung | Quelle |
|---|---|---|
| `revenue_net_after_refunds` | Umsatz netto nach Erstattungen | Bestellungen − Retouren |
| `purchase_cost` | Einkaufspreis der behaltenen Stück (verkaufte − retournierte) | `dim.product.purchase_price_net` |
| `marketplace_fee` | Provision/Verkaufsgebühr aus dem Settlement (Erstattungen reduzieren sie) | `core.settlement_line`, Typ `Commission` |
| `fulfillment_shipping_cost` | Fulfillment-Gebühr (Amazon, bol.com) bzw. Paketpauschale (Otto) | Settlement bzw. `dim.shipping_rate` |
| `ad_cost` | Werbekosten, auf das Land verteilt (siehe Annahmen) | `core.ad_daily` |
| `return_cost` | Rücksendekosten + Abschreibung beschädigter Ware | `core.return_line` |

**Quelle:** `rpt.v_contribution_margin` (je Monat × Marktplatz × Land × SKU, mit `contribution_margin_ratio`, `return_rate` und `return_data_mature`). Für den Filter „Gesamtzeitraum“: `rpt.v_contribution_margin_total` (je Marktplatz × Land × SKU über alle Monate, Zeitraum in `period_start`/`period_end`). Die Bausteine sind dort Summen der Monatszeilen, DB-Quote und Retourenquote werden aus den Summen neu gebildet (nicht gemittelt). Die Spaltennamen sind dieselben wie in der Monats-View. `ad_data_complete = 0`, wenn die Werbedaten des Marktplatzes in irgendeinem Monat unvollständig sind (bol.com wegen November).

**Beispiel:** Brotkasten Bambus auf bol.com, Gesamtjahr: 15.797,90 − 7.743,60 − 3.100,80 − 3.024,00 − 1.771,81 − 3.681,70 = **−3.524,01 €**. Auf Amazon und Otto ist dasselbe Produkt positiv.

## DB-Quote

**Formel:** DB ÷ Umsatz netto (nach Erstattungen)

**Quelle:** `rpt.v_contribution_margin` und `rpt.v_contribution_margin_total` (Spalte `contribution_margin_ratio` je Zeile, als Summen-Quotient); je Monat gesamt `cm_margin` in `rpt.v_kpi_month`

**Beispiel:** Gesamt über alle Produkte: 20,4 %.

## Lagerreichweite und Ausverkauf

**Formel:** Reichweite (Tage) = Bestand am Stichtag ÷ Ø Absatz/Tag der letzten 30 Tage. Voraussichtliches Ausverkaufsdatum = Stichtag + Reichweite. Der Stichtag ist der letzte Snapshot-Tag in den Daten (30.11.2026), nicht fest codiert. Das 30-Tage-Fenster schließt den Stichtag ein (01.–30.11.2026).

**Status:** `kritisch`, wenn Reichweite < Lieferzeit – dann ist der Engpass mit einer normalen Bestellung nicht mehr zu verhindern: Selbst bei Bestellung am Stichtag kommt die Ware frühestens am Stichtag + Lieferzeit, also rund Lieferzeit − Reichweite Tage nach dem Ausverkauf; `warnung`, wenn < 30 Tage; `überbestand`, wenn > 180 Tage; sonst `ok`. Ohne Absatz in den letzten 30 Tagen: `überbestand`, wenn noch Bestand da ist, sonst `unbekannt`.

**Lagerwert zu Einkaufspreisen:** `stock_value_purchase` = Bestand am Stichtag × Einkaufspreis netto (`dim.product.purchase_price_net`), je SKU. Summe in den Demo-Daten: 215.509,15 €.

**Quelle:** `rpt.v_stock_coverage` (je SKU)

**Beispiel:** Trinkflasche Edelstahl 750 ml: Bestand 394, Ø 32,80 Stück/Tag, Reichweite 12,0 Tage bei 21 Tagen Lieferzeit → `kritisch`, Ausverkauf ca. 12.12.2026. Eine Bestellung am Stichtag käme frühestens am 21.12.2026, rund 9 Tage zu spät.

## ACoS

**Formel:** ACoS = Werbekosten ÷ Werbeumsatz netto, je Monat × Marktplatz × Kampagne. Ziel-ACoS 25 % (`target_acos`), Flag `above_target`, wenn darüber. Unvollständige Werbedaten (bol.com im November) verzerren den ACoS nicht systematisch, weil Zähler und Nenner für dieselben Tage fehlen; siehe Annahmen.

**Quelle:** `rpt.v_ad_efficiency`

**Beispiel:** Kampagne „Thermobecher Herbst“ (Amazon), Okt. 2026: 3.303,63 € ÷ 6.911,71 € = 47,8 %, über Ziel.

## TACoS

**Formel:** TACoS = Werbekosten ÷ Gesamtumsatz netto (nach Erstattungen), je Monat × Marktplatz. In derselben View steht der ACoS des Marktplatzes: Werbekosten ÷ Werbeumsatz netto (`ad_sales_net`) aller Kampagnen.

**Quelle:** `rpt.v_ad_tacos` (`spend`, `ad_sales_net`, `net_revenue`, `acos`, `tacos`). Beispiel ACoS November 2026: Amazon 26,6 %, bol.com 19,8 %, Otto 19,6 %.

**Beispiel:** November 2026 gesamt: 8,3 % (Amazon 9,4 %, Otto 7,2 %, bol.com 6,5 % – bol.com unvollständig, Werbedaten nur bis 27.11., `ad_data_complete = 0`). Gesamtjahr: 7,2 %.

## Retourenquote und Gründe

**Formel:** Retourenquote = retournierte Stück ÷ verkaufte Stück, je SKU × Marktplatz. Häufigster Grund = Grund mit den meisten retournierten Stücken (bei Gleichstand alphabetisch). Anteile je Grund: retournierte Stück des Grundes ÷ alle retournierten Stück des SKU × Marktplatzes.

**Quelle:** `rpt.v_return_rate`, `rpt.v_return_reasons` (je SKU × Marktplatz, Gesamtzeitraum). Je Marktplatz und gesamt: `rpt.v_return_rate_marketplace` (Gesamtzeile mit `marketplace_code` leer und `is_total = 1`), Gründe je Marktplatz und gesamt mit Anteil: `rpt.v_return_reasons_total` (gleiche Kennzeichnung der Gesamtzeilen). Je Monat: `return_rate` in `rpt.v_contribution_margin` und `rpt.v_kpi_month` (Bestellmonat, mit `return_data_mature`, siehe Annahmen).

**Beispiel je Marktplatz:** bol.com 4,9 %, Otto 4,1 %, Amazon 4,0 %, gesamt 4,2 %. Häufigster Grund gesamt: „Gefällt nicht“ (29,6 %).

**Beispiel:** Brotkasten Bambus auf bol.com: 194 von 672 Stücken = 28,9 %, häufigster Grund „Beschädigt angekommen“.

## Soll-Ist-Vergleich

**Formel:** Abweichung = (Ist − Soll) ÷ Soll, je Monat × Marktplatz, für Umsatz und Deckungsbeitrag. Ist-Werte kommen aus `rpt.v_contribution_margin`, Soll aus `core.sales_plan`.

**Quelle:** `rpt.v_plan_actual`

**Beispiel:** November 2026, Amazon: Umsatz 108.866,75 € statt 110.100,00 € (−1,1 %); DB 17.740,33 € statt 23.300,00 € (−23,9 %) – gewollt, wegen Black Friday und der Thermobecher-Kampagne.

## Monatsübersicht

**Quelle:** `rpt.v_kpi_month` (je Monat: Umsatz, DB, Werbekosten, retournierte Stück, Erstattungen, Retourenkosten, Datenstand Werbung). Retournierte Stück und Erstattungen gehören wie der Umsatz zum Bestellmonat.

**Beispiel:** November 2026: Umsatz 192.285,68 €, DB 35.137,31 €, Werbekosten 15.932,32 €, 293 retournierte Stück aus November-Bestellungen mit 6.624,18 € Erstattung; Werbedaten von bol.com unvollständig (`ad_data_until` 27.11.2026 als frühester Stand aller Marktplätze, `ad_data_complete = 0`; Amazon und Otto vollständig bis 30.11.).

**Gesamtwerte für die Kacheln der Überblicksseite** (je Monat über alle Marktplätze, in T-SQL berechnet; alle Quoten und Abweichungen als Anteil, 0,042 = 4,2 %):

| Spalte | Formel |
|---|---|
| `planned_revenue`, `planned_cm` | Soll-Umsatz und Soll-DB aller Marktplätze (`core.sales_plan`) |
| `revenue_vs_plan_pct`, `cm_vs_plan_pct` | (Ist − Soll) ÷ Soll, für Umsatz bzw. DB |
| `tacos` | Werbekosten ÷ Umsatz netto (nach Erstattungen) |
| `units_sold` | verkaufte Stück |
| `return_rate` | retournierte ÷ verkaufte Stück, beide nach Bestellmonat |
| `return_rate_prev_month` | Retourenquote des Vormonats (leer im ersten Monat) |
| `return_rate_change_pp` | Retourenquote − Vormonat, in Prozentpunkten als Anteil (0,019 = +1,9 Pp.) |
| `return_data_mature` | 1, wenn die Rückgabefrist (30 Tage) nach Monatsende am Stichtag vorbei ist; 0 = Quote noch unvollständig (siehe Annahmen) |
| `cm_margin` | DB ÷ Umsatz netto (DB-Quote gesamt) |

**Beispiel:** November 2026: Soll-Umsatz 194.600 € (Ist −1,2 %), Soll-DB 40.400 € (Ist −13,0 %), TACoS 8,3 %, 9.396 verkaufte Stück, Retourenquote 3,1 % nach 4,5 % im Oktober (−1,3 Pp.), DB-Quote 18,3 %. Die Retourenquote des Stichtagsmonats liegt niedriger, weil Retouren erst Tage nach der Bestellung eintreffen: Für späte November-Bestellungen ist bis zum Stichtag noch nicht jede Retoure da (`return_data_mature = 0`). Die −1,3 Pp. sind deshalb keine Verbesserung.

## Empfehlungen

**Quelle:** `rpt.v_recommendations` – genau drei Zeilen für den Monat des Stichtags (letzter Lagertag), je eine zu Deckungsbeitrag, Lager und Werbung. Spalten: `rank`, `area`, `month_start`, `title`, `text`, `metric_value` mit `metric_unit` (`EUR`, `Tage`, `Quote`), `sku` bzw. `campaign_name`, `marketplace_code`. Die Regeln wählen die Zeilen aus den anderen `rpt`-Views; kein Produkt, keine Kampagne und kein Monat ist fest eingetragen. Titel und Text werden in T-SQL gebaut, Zahlen deutsch formatiert (`FORMAT(..., 'de-DE')`).

| Rang | Bereich | Regel | Kennzahl |
|---|---|---|---|
| 1 | Deckungsbeitrag | SKU × Marktplatz mit dem niedrigsten Deckungsbeitrag der letzten 3 Monate (Stichtagsmonat und die zwei davor, alle Lieferländer), dazu die Retourenquote derselben Bestellungen | DB in € |
| 2 | Lager | kritischste SKU: zuerst Reichweite kleiner als Lieferzeit, dann die kleinste Reichweite; mit Ausverkaufsdatum. Kritisch: frühester Wareneingang bei Bestellung am Stichtag (Stichtag + Lieferzeit) und die Lücke in Tagen (Wareneingang − Ausverkauf), Aufforderung „sofort bestellen, Expresslieferung prüfen“. Sonst: letzter Bestelltag (Ausverkauf − Lieferzeit) | Reichweite in Tagen |
| 3 | Werbung | Kampagne mit dem höchsten ACoS über dem Ziel (25 %) im Stichtagsmonat; endet die Werbedatei des Marktplatzes vor Monatsende, sagt der Text das | ACoS |

Bricht in einem Bereich keine Zeile die Regel (kein negativer DB, keine SKU unter Lieferzeit, keine Kampagne über Ziel), steht dort die schwächste Zeile mit vorsichtigerem Titel („schwächster Deckungsbeitrag“, „kleinste Reichweite“, „im Blick behalten“). So gibt es immer drei Empfehlungen.

**Beispiel (Stichtag 30.11.2026):**
1. Brotkasten Bambus auf bol.com prüfen – Negativer Deckungsbeitrag (−844 €) in den letzten 3 Monaten bei 29 % Retourenquote.
2. Trinkflasche Edelstahl 750 ml sofort bestellen, Expresslieferung prüfen – Reichweite nur noch 12 Tage, Lieferzeit 21 Tage: ausverkauft ab 12.12.2026; eine normale Bestellung am Stichtag käme frühestens am 21.12.2026, rund 9 Tage ohne Ware.
3. Kampagne „Thermobecher Herbst“ auf Amazon drosseln – ACoS 51 % bei Ziel 25 %.
