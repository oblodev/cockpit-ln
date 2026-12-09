# Kennzahlen

Alle Kennzahlen werden in T-SQL in den Views des Schemas `rpt` berechnet (siehe `sql/05_views_rpt.sql`). Python und JavaScript rechnen nichts nach. Alle Beträge in Euro und netto (siehe Annahmen unten). Beispiele stammen aus den Demo-Daten (Stand 30.11.2026).

## Annahmen

- **Gebühren sind Annahmen** des Daten-Generators, keine echten Tarife: Provision 15 % (Amazon, bol.com) bzw. 14 % (Otto), Fulfillment 3,20 €/5,60 € je Einheit (Amazon, normal/sperrig), 2,40 €/4,50 € (bol.com). Bei Otto versendet der Händler selbst: Paketpauschale 4,50 €/7,90 € je Sendung (`dim.shipping_rate`).
- **Umsatz netto**: Brutto ÷ (1 + USt des Lieferlands). Werbeumsatz netto mit der USt des Heimatlands des Marktplatzes (`dim.marketplace.ad_vat_country`: Amazon/Otto DE 19 %, bol.com NL 21 %), weil Werbereporte kein Lieferland kennen.
- **Monatszuordnung**: Erstattungen, Einkaufspreis, Gebühren und Versand werden dem Monat der Bestellung zugerechnet (sie gehören zum Verkauf); Werbekosten dem Monat des Werbereports. Das gilt in allen Views einheitlich, auch für retournierte Stück und Erstattungen in `rpt.v_kpi_month`.
- **Abweichung zur Buchhaltung**: Die Buchhaltung bucht Erstattungen im Monat der Rückgabe, das Dashboard im Monat der Bestellung. Deshalb weicht der Dashboard-Umsatz einzelner Monate um bis zu knapp 2 % (ohne den eingebauten Abgleichsfehler Otto 08/2026) vom gebuchten Umsatz ab, über das Jahr gleicht es sich aus. Der Umsatzabgleich in Meilenstein 3 läuft deshalb auf `core` mit der Regel der Buchhaltung (Erstattung im Rückgabemonat), nicht auf diesen Views.
- **Werbekosten-Verteilung**: Werbung liegt je Kampagne/SKU/Marktplatz/Tag vor. Je SKU × Marktplatz × Monat direkt, auf die Lieferländer anteilig am Nettoumsatz dieses SKU × Marktplatz × Monats. Die Anteile werden auf Cent gerundet, den Rundungsrest (wenige Cent) bekommt das Land mit dem größten Umsatz; so ergibt die Summe genau die Werbekosten aus `core.ad_daily`. Hat ein SKU in dem Monat keinen Umsatz, kann der Betrag keinem Land zugeordnet werden (kommt in den Demo-Daten nicht vor).
- **Datenstand Werbung**: Liefert ein Marktplatz seine Werbedaten nicht bis Monatsende, wird nichts aufgefüllt oder hochgerechnet. Stattdessen zeigen `rpt.v_contribution_margin`, `rpt.v_plan_actual`, `rpt.v_ad_efficiency`, `rpt.v_ad_tacos` und `rpt.v_kpi_month` die Spalten `ad_data_until` (letzter Tag mit Werbedaten des Marktplatzes; in der Monatsübersicht der früheste aller Marktplätze) und `ad_data_complete` (1 = Werbedaten reichen bis Monatsende). In den Demo-Daten enden die bol.com-Werbedaten am 27.11.2026: Für November sind Werbekosten und TACoS von bol.com zu niedrig und der DB (auch im Soll-Ist-Vergleich) entsprechend zu hoch (`ad_data_complete = 0`).
- **Otto-Versand**: eine Bestellung = ein Paket. Die Pauschale richtet sich nach der Paketklasse der Position; bei mehrzeiligen Bestellungen wird sie anteilig je Position zugerechnet (kommt in den Demo-Daten nicht vor).
- **Retouren**: wiederverkäufliche Retouren gehen ins Lager zurück, kein Einkaufspreis-Verlust. Beschädigte Ware wird zum Einkaufspreis abgeschrieben.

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

**Quelle:** `rpt.v_contribution_margin` (je Monat × Marktplatz × Land × SKU)

**Beispiel:** Brotkasten Bambus auf bol.com, Gesamtjahr: 15.797,90 − 7.743,60 − 3.100,80 − 3.024,00 − 1.771,81 − 3.681,70 = **−3.524,01 €**. Auf Amazon und Otto ist dasselbe Produkt positiv.

## DB-Quote

**Formel:** DB ÷ Umsatz netto (nach Erstattungen)

**Quelle:** `rpt.v_contribution_margin` (Spalte `contribution_margin_ratio` je Zeile; gesamt als Summen-Quotient)

**Beispiel:** Gesamt über alle Produkte: 20,4 %.

## Lagerreichweite und Ausverkauf

**Formel:** Reichweite (Tage) = Bestand am Stichtag ÷ Ø Absatz/Tag der letzten 30 Tage. Voraussichtliches Ausverkaufsdatum = Stichtag + Reichweite. Der Stichtag ist der letzte Snapshot-Tag in den Daten (30.11.2026), nicht fest codiert. Das 30-Tage-Fenster schließt den Stichtag ein (01.–30.11.2026).

**Status:** `kritisch`, wenn Reichweite < Lieferzeit; `warnung`, wenn < 30 Tage; `überbestand`, wenn > 180 Tage; sonst `ok`. Ohne Absatz in den letzten 30 Tagen: `überbestand`, wenn noch Bestand da ist, sonst `unbekannt`.

**Quelle:** `rpt.v_stock_coverage` (je SKU)

**Beispiel:** Trinkflasche Edelstahl 750 ml: Bestand 394, Ø 32,80 Stück/Tag, Reichweite 12,0 Tage bei 21 Tagen Lieferzeit → `kritisch`, Ausverkauf ca. 12.12.2026.

## ACoS

**Formel:** ACoS = Werbekosten ÷ Werbeumsatz netto, je Monat × Marktplatz × Kampagne. Ziel-ACoS 25 % (`target_acos`), Flag `above_target`, wenn darüber.

**Quelle:** `rpt.v_ad_efficiency`

**Beispiel:** Kampagne „Thermobecher Herbst“ (Amazon), Okt. 2026: 3.303,63 € ÷ 6.911,71 € = 47,8 %, über Ziel.

## TACoS

**Formel:** TACoS = Werbekosten ÷ Gesamtumsatz netto (nach Erstattungen), je Monat × Marktplatz

**Quelle:** `rpt.v_ad_tacos`

**Beispiel:** November 2026 gesamt: 8,3 % (Amazon 9,4 %, Otto 7,2 %, bol.com 6,5 % – bol.com unvollständig, Werbedaten nur bis 27.11., `ad_data_complete = 0`). Gesamtjahr: 7,2 %.

## Retourenquote und Gründe

**Formel:** Retourenquote = retournierte Stück ÷ verkaufte Stück, je SKU × Marktplatz. Häufigster Grund = Grund mit den meisten retournierten Stücken (bei Gleichstand alphabetisch). Anteile je Grund: retournierte Stück des Grundes ÷ alle retournierten Stück des SKU × Marktplatzes.

**Quelle:** `rpt.v_return_rate`, `rpt.v_return_reasons`

**Beispiel:** Brotkasten Bambus auf bol.com: 194 von 672 Stücken = 28,9 %, häufigster Grund „Beschädigt angekommen“.

## Soll-Ist-Vergleich

**Formel:** Abweichung = (Ist − Soll) ÷ Soll, je Monat × Marktplatz, für Umsatz und Deckungsbeitrag. Ist-Werte kommen aus `rpt.v_contribution_margin`, Soll aus `core.sales_plan`.

**Quelle:** `rpt.v_plan_actual`

**Beispiel:** November 2026, Amazon: Umsatz 108.866,75 € statt 110.100,00 € (−1,1 %); DB 17.740,33 € statt 23.300,00 € (−23,9 %) – gewollt, wegen Black Friday und der Thermobecher-Kampagne.

## Monatsübersicht

**Quelle:** `rpt.v_kpi_month` (je Monat: Umsatz, DB, Werbekosten, retournierte Stück, Erstattungen, Retourenkosten, Datenstand Werbung). Retournierte Stück und Erstattungen gehören wie der Umsatz zum Bestellmonat.

**Beispiel:** November 2026: Umsatz 192.285,68 €, DB 35.137,31 €, Werbekosten 15.932,32 €, 293 retournierte Stück aus November-Bestellungen mit 6.624,18 € Erstattung; Werbedaten unvollständig (`ad_data_until` 27.11.2026, `ad_data_complete = 0`).
