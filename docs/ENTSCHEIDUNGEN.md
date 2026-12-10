# Entscheidungsprotokoll

Kurze Begründung der technischen Festlegungen. Neue Entscheidungen werden unten angehängt.

---

## 1. Lokale Entwicklung mit SQL Server in Docker statt direkt in Azure

**Entscheidung:** Entwickelt und getestet wird gegen SQL Server 2022 Developer Edition in einem Docker-Container (`mcr.microsoft.com/mssql/server:2022-latest`). Azure SQL kommt erst am Ende für die Live-Demo dazu.

**Warum:** Die Developer Edition ist kostenlos und hat denselben T-SQL-Funktionsumfang. Die Azure-Gratis-Datenbank hat ein monatliches Kontingent und pausiert automatisch; lokales Arbeiten schont dieses Kontingent und ist schneller. Der Port wird nur an `127.0.0.1` gebunden, damit die Datenbank nicht im Netzwerk erreichbar ist.

## 2. Container als amd64 über Rosetta

**Entscheidung:** Im Docker-Setup wird `platform: linux/amd64` gesetzt.

**Warum:** Der Entwicklungsrechner ist ein Apple-Silicon-Mac (arm64), das SQL-Server-Image gibt es aber nur für amd64. Docker Desktop übersetzt es über Rosetta. Das ist etwas langsamer, reicht für dieses Datenvolumen aber völlig aus.

## 3. pyodbc mit Microsoft ODBC Driver 18 for SQL Server

**Entscheidung:** Python spricht die Datenbank über `pyodbc` mit dem *Microsoft ODBC Driver 18 for SQL Server* an (statt `pymssql`).

**Warum:** Das ist eine bewusste Projektentscheidung: `pyodbc` mit dem ODBC-Treiber ist der von Microsoft dokumentierte Standardweg, um aus Python auf SQL Server und Azure SQL zuzugreifen. In Azure Functions (Linux) ist der ODBC Driver 18 bereits vorinstalliert; derselbe Code läuft also lokal und in der Cloud. Der Preis: Lokal muss der Treiber einmal auf dem Rechner installiert werden (siehe Lokales Setup in der README). Treiber 18 verschlüsselt Verbindungen standardmäßig; gegen den lokalen Docker-Container wird deshalb dem selbstsignierten Zertifikat vertraut (`TrustServerCertificate=yes`), gegen Azure SQL nicht.

## 4. Python 3.12 über uv

**Entscheidung:** Das Projekt nutzt Python 3.12, verwaltet mit `uv` in einer projekteigenen virtuellen Umgebung (`.venv/`).

**Warum:** Das Systempython ist 3.14; dafür gibt es noch nicht für alle benötigten Pakete fertige Wheels. `uv` installiert die passende Python-Version projektbezogen, ohne das System zu verändern, und macht das Setup für andere mit wenigen Befehlen reproduzierbar.

## 5. Datenbank-Schemas als Verarbeitungsschichten

**Entscheidung:** Die Datenbank `DatenCockpit` ist in fünf Schemas gegliedert: `stg` (Rohdaten), `dim` (Stammdaten), `etl` (Aufbereitung per Stored Procedures), `rpt` (Kennzahlen-Views), `qa` (Plausibilitätsprüfungen).

**Warum:** Jede Schicht hat eine klare Aufgabe, und man sieht schon am Objektnamen, wo ein Wert herkommt. Die Geschäftslogik bleibt so vollständig in T-SQL; Python lädt nur und JavaScript zeigt nur an. Rechte und Prüfungen lassen sich pro Schema steuern.

## 6. Port nur an 127.0.0.1 binden

**Entscheidung:** In `docker-compose.yml` ist der Port als `127.0.0.1:1433:1433` eingetragen, nicht nur als `1433:1433`.

**Warum:** Ohne die Adresse ist SQL Server auf allen Netzwerkschnittstellen des Macs erreichbar, also z. B. auch im WLAN. Mit `127.0.0.1` kommt nur der eigene Rechner an die Datenbank. Das ist für die lokale Entwicklung genug und deutlich sicherer.

## 7. Benanntes Volume für die Datenbankdateien

**Entscheidung:** `/var/opt/mssql` liegt im benannten Docker-Volume `mssql-data`.

**Warum:** So bleiben die Datenbankdateien erhalten, wenn der Container gestoppt, gelöscht oder neu erstellt wird. Ein Bind-Mount in den Projektordner wäre auf dem Mac langsamer, bei SQL Server unter Emulation fehleranfällig und würde Datenbankdateien ins Arbeitsverzeichnis legen. Ein kompletter Neuanfang geht bewusst mit `docker compose down -v`.

## 8. Healthcheck mit sqlcmd

**Entscheidung:** Der Container prüft sich alle 10 Sekunden selbst mit `sqlcmd ... -C -Q 'SELECT 1'`, mit einer Startphase (`start_period`) von 90 Sekunden.

**Warum:** „Container läuft“ heißt noch nicht „Datenbank nimmt Anfragen an“. Der Healthcheck zeigt erst dann `healthy`, wenn SQL Server wirklich antwortet. Darauf können Skripte und Tests warten. Unter Rosetta startet SQL Server langsamer, deshalb die großzügige Startphase. Das Passwort wird erst im Container aus dessen Umgebung gelesen (`$$MSSQL_SA_PASSWORD`) und steht so nie in der YAML-Datei. An `sqlcmd` geht es über die Umgebungsvariable `SQLCMDPASSWORD` statt über den Parameter `-P`. Kommandozeilenparameter stehen für jeden Prozess sichtbar in der Prozessliste (`ps`); Umgebungsvariablen sind dort nicht sichtbar. Ein vollständiger Schutz ist das nicht: Wer Zugriff auf den Container hat, kann Umgebungsvariablen trotzdem lesen (z. B. mit `docker inspect`).

## 9. Kein automatischer Neustart

**Entscheidung:** `docker-compose.yml` setzt keine `restart`-Regel.

**Warum:** Mit `restart: unless-stopped` oder `always` würde die Datenbank nach jedem Neustart von Docker Desktop wieder hochfahren und Speicher sowie CPU belegen, auch wenn gerade niemand am Projekt arbeitet. Der Container soll nur laufen, wenn er mit `docker compose up -d` bewusst gestartet wurde.

## 10. RHEL-Image statt Ubuntu-Image

**Entscheidung:** Der Container nutzt `mcr.microsoft.com/mssql/rhel/server:2022-latest` statt `mcr.microsoft.com/mssql/server:2022-latest`.

**Warum:** Während der Einrichtung lief die Festplatte des Entwicklungsrechners voll, genau als Docker das Ubuntu-basierte Image entpackte. Dabei wurde im lokalen Docker-Speicher eine Ubuntu-Schicht beschädigt: Der Linux-Loader `/lib64/ld-linux-x86-64.so.2` war 0 Byte groß, deshalb startete kein Programm im Container. Docker hat die kaputte Schicht auch nach Löschen und Neuladen des Images wiederverwendet. Sie ließ sich nur mit Aufräumbefehlen ersetzen, die auch andere Projekte auf dem Rechner betroffen hätten. Die Red-Hat-Variante teilt keine Schichten mit den Ubuntu-Images und enthält dieselbe SQL-Server-Version (SQL Server 2022, Developer Edition). Für das Projekt ändert sich nichts: gleiche Engine, gleiches T-SQL, gleicher `sqlcmd`-Pfad `/opt/mssql-tools18/bin/sqlcmd`. Das Problem lag am lokalen Rechner und nicht am Ubuntu-Image selbst; auf einem anderen Rechner würde dieses genauso funktionieren.

## 11. Fester Compose-Projektname `daten-cockpit`

**Entscheidung:** `docker-compose.yml` setzt ganz oben `name: daten-cockpit`.

**Warum:** Ohne diese Zeile benennt Docker Compose Volume und Netzwerk nach dem Ordner, in dem das Repo liegt (z. B. `cockpit_mssql-data`). Wer das Repo in einen anderen Ordner klont, bekäme andere Namen und würde die vorhandene Datenbank nicht wiederfinden. Mit festem Projektnamen heißen sie immer `daten-cockpit_mssql-data` und `daten-cockpit_default`, egal wo das Repo liegt.

## 12. Sauberes Herunterfahren per `SHUTDOWN` statt `docker compose stop`

**Entscheidung:** Die Datenbank wird mit `scripts/db-stop.sh` gestoppt. Das Skript schickt SQL Server den T-SQL-Befehl `SHUTDOWN`, wartet, bis der Container beendet ist, und meldet den Zustand dann mit `docker compose stop` an Compose.

**Warum:** `docker compose stop` schickt das Signal SIGTERM an den ersten Prozess im Container. Das ist hier das Startskript `launch_sqlservr.sh`, und es reicht das Signal unter Rosetta nicht an SQL Server weiter. Docker beendet SQL Server deshalb nach der Wartezeit hart (SIGKILL, Exit-Code 137), und beim nächsten Start muss SQL Server die Datenbank erst wiederherstellen (im Log: „transactions rolled forward“). Eine längere Wartezeit ändert daran nichts. `SHUTDOWN` schreibt dagegen in jeder Datenbank einen Checkpoint und beendet SQL Server geordnet; beim nächsten Start ist keine Wiederherstellung nötig.

## 13. Recovery-Modell SIMPLE für die lokale Datenbank

**Entscheidung:** `sql/01_schema.sql` stellt die lokale Datenbank auf das Recovery-Modell `SIMPLE`.

**Warum:** Im Standardmodell `FULL` wird das Transaktionsprotokoll erst nach einem Log-Backup wieder freigegeben. Lokal gibt es keine Log-Backups, die Logdatei würde also mit jedem Datenladen weiter wachsen. Bei `SIMPLE` wird der Platz nach jedem Checkpoint wiederverwendet. Für eine Entwicklungsdatenbank, deren Daten jederzeit neu erzeugt werden können, ist eine Wiederherstellung auf einen bestimmten Zeitpunkt nicht nötig. In Azure SQL Database lässt sich das Recovery-Modell nicht ändern, dort verwaltet Azure Protokoll und Backups selbst; das Skript überspringt die Einstellung deshalb dort.

## 14. Python-Projekt mit `uv`, `pyproject.toml` und `uv.lock`

**Entscheidung:** Alle Python-Abhängigkeiten stehen in `pyproject.toml` (Python `==3.12.*`, `.python-version` = 3.12) und werden mit `uv` verwaltet. Die exakten Versionen sind in `uv.lock` festgehalten und werden mit committet.

**Warum:** `pyproject.toml` ist der heutige Standard für Python-Projekte; eine Datei beschreibt Projekt, Abhängigkeiten und Test-Einstellungen. `uv sync` legt mit einem Befehl eine projekteigene Umgebung (`.venv/`) an, ohne global etwas zu installieren. Durch `uv.lock` bekommt jeder, der das Repo klont, exakt dieselben Paketversionen; „bei mir läuft es“-Unterschiede fallen weg. Test-Werkzeuge wie `pytest` sind Entwicklungsabhängigkeiten und kommen nicht in die spätere Cloud-Umgebung.

## 15. Gemeinsames Verbindungsmodul `cockpit_db/` im Repo-Root

**Entscheidung:** Der Verbindungsaufbau liegt im Paket `cockpit_db/` (`cockpit_db/connection.py`) direkt im Repo-Root. Es wird über `pyproject.toml` als Paket des Projekts installiert, sodass Loader, API und Tests es einfach mit `from cockpit_db import get_connection` nutzen.

**Warum:** Loader, API und Tests brauchen dieselbe Verbindung. Läge der Code in `loader/` oder `api/`, müsste der jeweils andere Teil quer importieren oder den Code kopieren. Ein eigenes, kleines Paket hält das an einer Stelle; es enthält nur Verbindungsaufbau und keine Geschäftslogik (die liegt in T-SQL). Offener Punkt für das Deployment: Azure Functions lädt nur den Inhalt des Ordners `api/` hoch. Das Paket muss dort beim Build mitgenommen werden; das wird bei der API-Aufgabe gelöst.

## 16. `TrustServerCertificate` über eine Umgebungsvariable

**Entscheidung:** Die Verbindung ist immer verschlüsselt (`Encrypt=yes`). Ob dem Server-Zertifikat ungeprüft vertraut wird, steuert die Umgebungsvariable `DB_TRUST_SERVER_CERTIFICATE`: lokal `yes`, Standardwert `no`.

**Warum:** Der lokale Docker-Container hat nur ein selbstsigniertes Zertifikat, das der ODBC Driver 18 sonst ablehnt. Azure SQL hat dagegen ein echtes Zertifikat, und dort soll es auch geprüft werden, sonst wäre die Verbindung anfällig für einen untergeschobenen Server. Weil der Standard `no` ist, ist die sichere Einstellung automatisch aktiv, wenn die Variable vergessen wird; gelockert wird nur bewusst und nur lokal.

## 17. Neues Schema `core` für bereinigte Fakten

**Entscheidung:** Zu den Schemas `stg`, `dim`, `etl`, `rpt` und `qa` kommt `core` (Entscheidung von Dawid). Die Stored Procedures in `etl` schreiben die bereinigten Bewegungsdaten (Bestellungen, Retouren, Abrechnungen, Lager, Werbung) nach `core`, die Stammdaten nach `dim`.

**Warum:** In `stg` liegen die Daten so, wie die Marktplätze sie liefern: brutto, mit unterschiedlichen Datumsformaten, Duplikaten und Fehlern. Würden die Kennzahlen-Views direkt darauf rechnen, müsste jede View dieselbe Bereinigung wiederholen. `core` ist die eine bereinigte Grundlage (netto, einheitliches Datum, ohne Duplikate), auf der alle `rpt`-Views aufbauen. Die `qa`-Prüfungen schauen bewusst auf `stg`, um die Fehler in den Rohdaten zu finden, und für Abgleiche zwischen Quellen auf `core`.

## 18. Land = Lieferland

**Entscheidung:** Das Land einer Bestellung ist das Land, in das geliefert wird (`ship_country`), nicht der Marktplatz. Erlaubt sind: Amazon (amazon.de) nach DE und AT, Amazon (amazon.nl) nach NL, Otto nach DE, bol.com nach NL. Es gibt keine eigene Amazon-Site für Österreich.

**Warum:** Die Umsatzsteuer richtet sich beim Versand an Privatkunden in der EU nach dem Lieferland (DE 19 %, AT 20 %, NL 21 %). Nur so lässt sich aus den Bruttopreisen der Marktplätze der richtige Nettoumsatz berechnen. Außerdem entspricht das der Realität: Österreichische Kunden kaufen über amazon.de.

## 19. Gebühren- und Versandannahmen im Datengenerator

**Entscheidung:** Der Generator verwendet folgende vereinfachte Kosten (Annahmen für eine plausible Demo, ausdrücklich keine echten Tarife):

| Marktplatz | Provision (`Commission`, im Settlement) | Versand/Fulfillment |
|---|---|---|
| Amazon | 15 % vom Bruttopreis | Fulfillment-Gebühr im Settlement (`FulfillmentFee`): 3,20 € je Stück, 5,60 € bei sperrigen Artikeln |
| Otto | 14 % vom Bruttopreis | Händlerversand, nicht im Settlement: Paketpauschale je Sendung 4,50 €, 7,90 € bei sperrigen Artikeln (Stammdaten `shipping_rates.csv`, siehe Eintrag 23) |
| bol.com | 15 % vom Bruttopreis | Fulfillment-Gebühr im Settlement (`FulfillmentFee`): 2,40 € je Stück, 4,50 € bei sperrigen Artikeln |

Sperrig sind die Brotkästen (`parcel_class = bulky` in `products.csv`). Bei Retouren erstattet der Marktplatz 80 % der Provision (20 % behält er als Bearbeitungsgebühr). Die Rücksendekosten trägt der Händler: 4,50 € je Retoure, 7,90 € bei sperrigen Artikeln.

**Warum:** Die Größenordnungen liegen im Bereich üblicher Marktplatz-Konditionen, sind aber bewusst einfach gehalten, damit jede Zahl im Dashboard nachvollziehbar bleibt. Provision und Fulfillment haben im Settlement getrennte `amount_type`-Werte, weil sie in der DB-Formel getrennte Positionen sind (Eintrag 22). Alle Werte stehen zentral in `generator/config.py` und lassen sich dort ändern.

## 20. Fester Zufalls-Seed im Datengenerator

**Entscheidung:** Der Generator nutzt einen festen Seed (`SEED = 42` in `generator/config.py`). Jeder Lauf erzeugt Byte für Byte dieselben Dateien.

**Warum:** Die eingebauten Erkenntnisse und Datenfehler müssen bei jedem Lauf genau gleich herauskommen, sonst würden Tests und Dashboard-Texte („Retourenquote 30 %“) mal stimmen und mal nicht. Wer das Repo klont, bekommt dieselben Zahlen wie im Screenshot. Ein Test prüft das, indem er den Generator zweimal laufen lässt und die Dateien vergleicht.

## 21. Weitere Annahmen im Datengenerator

**Entscheidung:**
- Bestellungen haben genau eine Position (eine SKU je Bestellnummer) und gehen als eine Sendung raus. Uhrzeiten liegen zwischen 6 und 23 Uhr Ortszeit, damit das UTC-Datum der Amazon-Zeitstempel immer dem Bestelltag entspricht.
- Erstattete Retouren mindern den Umsatz im Monat der Retoure (Buchhaltung und Kennzahlen verwenden dieselbe Regel).
- Amazon-Kampagnen laufen auf amazon.de und erhalten nur deutsche Bestellungen zugerechnet; der Werbeumsatz wird daher mit der USt des Heimatlands des Marktplatzes umgerechnet (Amazon und Otto 19 %, bol.com 21 %).
- Abrechnungen und Buchhaltung enthalten die richtigen Werte; Duplikate und der Preisausreißer stehen nur im Bestellreport.

**Warum:** Jede dieser Vereinfachungen verhindert, dass ein eingebauter Fehler oder eine Datumsgrenze in einer anderen Prüfung zusätzlich auffällt. So findet jede `qa`-Prüfung in M3 genau den einen vorgesehenen Fehler.

## 22. Erweiterte Deckungsbeitrags-Formel mit eigener Position Versand/Fulfillment

**Entscheidung (Dawid, 03.12.2026):** DB = Umsatz − Einkaufspreis − Marktplatzgebühren − Versand/Fulfillment − Werbekosten − Retourenkosten. Marktplatzgebühren sind die Provision bzw. Verkaufsgebühr. Versand/Fulfillment sind bei Amazon und bol.com die Fulfillment-Gebühren aus dem Settlement, bei Otto die Paketpauschale je Sendung.

**Warum:** In der ursprünglichen Formel fehlten die Versandkosten bei Otto, wo der Händler selbst verschickt. Otto sah dadurch mit rund 45 % DB-Quote viel profitabler aus als Amazon (rund 25 %), obwohl dort nur Kosten fehlten. Mit der eigenen Position werden die Marktplätze fair vergleichbar: Bei Amazon und bol.com steckt der Versand in der Fulfillment-Gebühr, bei Otto in der Paketpauschale. Außerdem sieht man im Dashboard getrennt, was der Marktplatz für den Verkauf und was der Versand kostet.

## 23. Paketpauschale für den Otto-Händlerversand als Stammdaten

**Entscheidung:** Für Otto-Bestellungen gilt eine Paketpauschale je Sendung: 4,50 € für normale Pakete, 7,90 € für sperrige (Brotkästen). Der Generator liefert sie als kleine Stammdaten-Tabelle `shipping_rates.csv` (`marketplace`, `parcel_class`, `shipping_cost_per_parcel`), die Paketklasse je Artikel steht in `products.csv` (`parcel_class`). Eine Bestellung ist eine Sendung. Der Generator rechnet damit keinen DB aus; T-SQL verknüpft später Bestellungen, Artikel und Pauschale.

**Warum:** Beim Händlerversand gibt es keine Marktplatz-Abrechnung über den Versand, die Kosten kommen vom Paketdienst. Eine Pauschale je Paketklasse ist die übliche Vereinfachung im Controlling. Als Stammdaten statt als feste Zahl im SQL-Code lässt sie sich ändern, ohne Code anzufassen, und weitere Marktplätze mit Händlerversand bekommen einfach eine eigene Zeile. Die Werte sind Annahmen, keine echten Tarife.


## 24. Staging als Text, Tabellen nur anlegen, wenn sie fehlen

**Entscheidung:** In `stg` sind alle Fachspalten `NVARCHAR`, auch Datum, Mengen und Beträge, und es gibt nur einen technischen Schlüssel (`stg_id`). Alle Tabellen in `stg`, `dim` und `core` werden nur angelegt, wenn sie noch nicht existieren; statische Stammdaten (Länder, Marktplätze, Kanäle) gleicht ein `MERGE` ab.

**Warum:** Staging soll zeigen, was die Quelle wirklich geliefert hat. Ein Text wie „1999“ oder ein falsches Datumsformat lässt dann nicht den Ladevorgang scheitern, sondern wird in `etl` sichtbar umgewandelt (`TRY_CONVERT`) und in `qa` gemeldet. Weil Tabellen nur angelegt und nie automatisch gelöscht werden, kann `scripts/db-init.sh` jederzeit erneut laufen, ohne geladene Daten zu verlieren. Der Preis: Ändert sich die Struktur einer bestehenden Tabelle, muss sie bewusst gelöscht werden (lokal am einfachsten mit `docker compose down -v` und Neuaufbau).

## 25. Erlaubte Kanäle und USt-Land für Werbung als Stammdaten

**Entscheidung:** `dim.sales_channel` enthält die erlaubten Kombinationen aus Marktplatz und Lieferland; `core.order_line` und `core.return_line` haben einen Fremdschlüssel darauf. `dim.marketplace` enthält das Versandmodell (`marketplace` oder `seller`) und das USt-Land für Werbeumsätze (`ad_vat_country`: Amazon und Otto DE, bol.com NL).

**Warum:** So ist „Land = Lieferland“ mit den fünf erlaubten Kanälen in der Datenbank selbst abgesichert, nicht nur im Generator. Versandmodell und USt-Land für Werbung sind Annahmen aus dem Generator (Einträge 21 und 23); als Stammdaten stehen sie an einer Stelle, statt in mehreren Views fest codiert zu sein.

## 26. Loader: Truncate & Load, alles als Text

**Entscheidung:** Der Loader (`uv run python -m loader`) leert jede `stg`-Tabelle und lädt die passende CSV vollständig neu, je Tabelle in einer Transaktion. Er liest die Dateien mit dem Python-Modul `csv` und reicht jeden Wert als Text durch: nichts wird umgerechnet, gefiltert oder entdoppelt.

**Warum:** Die Quellen liefern hier jeweils den vollständigen Stand. Leeren und neu laden ist dann die einfachste Variante, bei der ein zweiter Lauf keine künstlichen Duplikate erzeugt; die eingebauten Duplikate bleiben dagegen erhalten, damit `qa` sie findet. Die Transaktion je Tabelle sorgt dafür, dass eine Tabelle nie halb geladen ist: Bei einem Fehler bleibt der alte Stand stehen. Weil der Loader nur Text durchreicht, bleibt die gesamte Fachlogik (Datumsformate, brutto → netto, Duplikate) in T-SQL, wo sie hingehört. Für die Geschwindigkeit sendet `pyodbc` die Zeilen gebündelt (`fast_executemany`, 20 000 Zeilen je Paket); rund 370 000 Zeilen laden so in etwa 10 Sekunden.

## 27. etl: Bereinigungsregeln und Lauf-Protokoll

**Entscheidung:** Je Quelle lädt eine Stored Procedure (`etl.usp_load_*`) das Ziel vollständig neu, in einer Transaktion mit `TRY/CATCH` und `THROW`; `etl.usp_run_all` ruft alle unter einer gemeinsamen `run_id` auf und schreibt jeden Schritt nach `etl.load_log`. Ungültige Zeilen werden mit Grund abgelehnt und gezählt, Duplikate entfernt (erste Zeile bleibt), Lager-Lücken mit dem Vortagesbestand fortgeschrieben und markiert. Die Regeln stehen in `docs/DATENMODELL.md`.

**Warum:** Jede Bereinigung ist so in T-SQL nachlesbar und im Protokoll in Zahlen sichtbar: Wer die Kennzahlen prüft, sieht, wie viele Zeilen entfernt, korrigiert oder ergänzt wurden. Ein Fehler bricht nur den betroffenen Schritt ab und lässt dessen alten Stand stehen. `dim`-Tabellen werden per `MERGE` statt Leeren abgeglichen, weil `core` per Fremdschlüssel auf sie zeigt.

## 28. Ausreißer-Korrektur nur bei Faktor ~100, Amazon-Datum in deutscher Zeit

**Entscheidung:** `etl` korrigiert einen Stückpreis nur, wenn er geteilt durch 100 innerhalb ±50 % des Listenpreises liegt (verrutschtes Komma), und markiert die Zeile mit `price_corrected = 1`. Amazon-Zeitstempel (UTC) werden mit `AT TIME ZONE 'W. Europe Standard Time'` in deutsche Zeit umgerechnet, bevor das Datum gebildet wird.

**Warum:** Ein Faktor 100 ist eindeutig ein Eingabefehler; der richtige Wert ist bekannt, also wird korrigiert statt verworfen, und die Bestellung zählt weiter für Umsatz und Abgleich (Settlement und Buchhaltung enthalten den richtigen Preis). Unklare Abweichungen rät `etl` nicht, die meldet `qa` (Meilenstein 3). Beim Datum zählt der Geschäftstag in Deutschland wie bei Otto und bol.com; eine Bestellung um 22:30 UTC am 30. Juni gehört in den Juli. In den synthetischen Daten liegen alle Bestellungen zwischen 6 und 22 Uhr, die Umrechnung ändert dort kein Datum; ein Test prüft den Grenzfall mit einer eingeschleusten Zeile.


## 29. Autocommit bei jeder Verbindung ausdrücklich setzen

**Entscheidung:** `cockpit_db.get_connection` setzt nach dem Verbindungsaufbau `conn.autocommit` ausdrücklich auf den gewünschten Wert. Das Connection-Pooling von pyodbc bleibt eingeschaltet.

**Warum:** Mit Pooling bekommt eine neue Verbindung oft die physische Verbindung eines früheren Nutzers. Hatte dieser Autocommit ausgeschaltet (z. B. der Loader), schaltet `pyodbc.connect(autocommit=True)` es nicht wieder ein: Die Sitzung läuft dann unbemerkt in einer Transaktion, die nie committet wird. Ihre Sperren blockieren andere Verbindungen, und am Ende wird alles zurückgerollt (gefunden bei C1, betraf die etl-Läufe in den Test-Fixtures und hätte später die API getroffen). Das ausdrückliche Setzen behebt den Fehler an der einen Stelle, über die alle Verbindungen laufen, ohne auf das Pooling zu verzichten. Ein Regressionstest in `tests/test_db_connection.py` prüft den Fall; eine nicht committete Verbindung mit `autocommit=False` wird beim Schließen sauber zurückgerollt.

## 30. Gelb heißt „auffällig, aber im etl bereinigt“

**Entscheidung:** Die Prüfungen auf Duplikate, Snapshot-Lücken und Preis-Ausreißer melden gelb, wenn das etl den Fehler behoben hat, sonst rot. Ob er behoben ist, liest die View aus `core` ab. Abgleiche (Umsatz, Auszahlung, Lagerbewegung) und Aktualität kennen kein Gelb: innerhalb der Toleranz grün, darüber rot (Umsatzabgleich bis 1 %, Aktualität bis 1 Tag hinter dem Stichtag). Die früheren gelben Zwischenstufen sind entfallen (Entscheidung der Leitung). `qa.v_check_summary` nennt den Befund zusätzlich in einem Satz, gebaut aus den Detail-Zeilen.

**Warum:** So wie im Mockup soll die Ampel sagen, ob jemand handeln muss. Ein bereinigter Lieferfehler verfälscht keine Kennzahl, sollte aber sichtbar bleiben. Die Annahme „das etl hat es schon gerichtet“ wäre gefährlich, deshalb prüft die View das Ergebnis in `core` (Zeile einmal da, `price_corrected`, `is_imputed`).

## 31. Snapshot-Export und API teilen sich eine Funktion

**Entscheidung:** `cockpit_db.views.read_view` liest eine `rpt`- oder `qa`-View und gibt sie im Format des Datenvertrags zurück. `loader/export_snapshot.py` schreibt damit je View eine JSON-Datei nach `frontend/public/data/`. Die API (D2) nutzt dieselbe Funktion. Die Liste der Views kommt aus `INFORMATION_SCHEMA.VIEWS` und ist zugleich die Whitelist. Der Snapshot wird committet.

**Warum:** Snapshot und Live-Daten sind so garantiert gleich aufgebaut, und das Frontend braucht nur einen Lader. Weil Namen nur aus der Liste der vorhandenen Views kommen, wird nie SQL aus Benutzereingaben zusammengesetzt. Eine neue View erscheint automatisch. Der Snapshot im Repo sorgt dafür, dass das Dashboard ohne Datenbank läuft (lokal und als statische Seite). Mit rund 0,7 MB ist er klein genug.

## 32. API als Azure Functions (Python v2), `cockpit_db` als Kopie im Build

**Entscheidung:** Die API liegt in `api/function_app.py` (Programmiermodell v2) und hat nur zwei lesende Endpunkte: `/api/health` und `/api/views/{name}`. Sie nutzt `cockpit_db` aus dem Repo, wie Loader und Export. Weil beim Deployment über Static Web Apps nur der Ordner `api/` hochgeladen wird, kopiert `scripts/build-api.sh` das Paket vor dem Deployment nach `api/cockpit_db/`. Die Kopie ist gitignored. Getestet wird ohne Core Tools: pytest ruft die registrierten Handler direkt auf.

**Warum:** Eine Kopie im Build ist die einfachste Lösung, die lokal und in Azure gleich funktioniert. Ein eigenes Paket auf PyPI oder in einer privaten Registry wäre für ein Paket mit drei Dateien zu viel Aufwand. Ein Pfad außerhalb von `api/` (`../cockpit_db`) existiert in Azure nicht. Eine dauerhafte Kopie im Repo würde auseinanderlaufen. So gibt es genau eine Quelle, und der Snapshot und die API liefern garantiert dasselbe JSON. Die Prüfung des Namens (Muster plus Liste der vorhandenen Views) läuft vor jeder Abfrage. Datenbankfehler werden zu einem 503 mit einem Hinweis zum Aufwachen der pausierten Serverless-Datenbank, ohne interne Details.

## 33. SQL-Skripte laufen lokal und auf Azure SQL

**Entscheidung:** Die Skripte bleiben eine Quelle für beide Ziele. Lokal führt `sqlcmd` sie aus und startet im `master`, deshalb beginnt jede Datei mit `USE DatenCockpit; GO`. Auf Azure SQL verbindet sich das Deployment direkt mit der Datenbank und überspringt Batches, die nur aus `USE DatenCockpit;` bestehen (Kommentare werden dabei ignoriert). `CREATE DATABASE` und `SET RECOVERY` laufen nur außerhalb von Azure (`SERVERPROPERTY('EngineEdition') <> 5`) und als dynamisches SQL, damit Azure sie nie übersetzen muss. Für `GENERATE_SERIES` wird der Kompatibilitätsgrad bei Bedarf auf 160 gehoben.

**Warum:** Azure SQL Database kann mit `USE` nicht zwischen Datenbanken wechseln. Die Datenbank wird dort im Portal angelegt (Free Offer), nicht per Skript. Zwei Fassungen der Skripte würden auseinanderlaufen. Ein Test prüft, dass jede Datei genau einen reinen USE-Batch hat und sich ohne ihn ausführen lässt.

## 34. Datenbank-Deployment mit Python statt sqlcmd im Container

**Entscheidung:** `loader/deploy_azure.py` (Aufruf: `scripts/deploy-azure-db.sh`) führt die Skripte per `pyodbc` aus, aufgeteilt an `GO` wie bei `sqlcmd`. Danach lädt es die Daten mit demselben Loader, startet das etl und legt den Lese-User an. Das Ziel steht in einer eigenen Datei `.env.azure` und muss auf `.database.windows.net` enden. Vor dem Start fragt das Skript nach. Es stoppt, wenn das Ziel keine Azure SQL Database ist.

**Warum:** Verbindung, Verschlüsselung, Zertifikatsprüfung und Treiberwahl sind dieselben wie bei Loader und API, und es muss nichts zusätzlich installiert werden. Das Admin-Passwort müsste sonst in den Docker-Container hineingereicht werden. Eine eigene Datei für das Azure-Ziel verhindert, dass ein lokaler Lauf versehentlich Azure trifft oder umgekehrt. Das Skript läuft einmal durch und misst jeden Schritt, weil die Rechenzeit (vCore-Sekunden) im Free Offer begrenzt ist. Für ein neues Lese-Passwort genügt `--only-reader`.

## 35. Lese-User cockpit_reader statt Admin-Login für die API

**Entscheidung:** Die API verbindet sich als `cockpit_reader`, mit `SELECT` nur auf die Schemas `rpt` und `qa`. Auf Azure ist das ein Datenbank-User mit Passwort (contained user), lokal (nur für Tests) Login + User. `sql/90_reader_user.sql` bekommt das Passwort zur Laufzeit über den Session Context, nie aus dem Repo. Ohne Passwort, also bei `db-init.sh`, ändert es nichts. Das Deployment prüft die Rechte am Ende und bricht ab, wenn es mehr sind.

**Warum:** Die eingebauten Functions einer Static Web App können keine Managed Identity nutzen, also braucht die API Benutzer und Passwort. Dann soll dieser Zugang so wenig wie möglich dürfen. Gerade weil die Firewall „Azure-Dienste zulassen“ offen ist, schützt das die Daten und das Schreiben. Die Views lesen ihre Tabellen über die Besitzerkette, deshalb reichen die Rechte auf die beiden Schemas.

## 36. Static Web App: Python 3.11, eigener Workflow, Snapshot bleibt Standard

**Entscheidung:** `platform.apiRuntime` ist `python:3.11`. Der Code läuft ab Python 3.10, und `cockpit_db` nimmt automatisch den ODBC Driver 17, wenn 18 fehlt. Bei Bedarf geht es also mit `python:3.10` weiter. Deployt wird über einen eigenen GitHub-Workflow mit Deploy-Token, nicht über den von Azure erzeugten Workflow. Ohne Token überspringt ein Push das Deployment mit Warnung, ein manueller Start schlägt fehl. Die API gibt mit `503` auf, bevor 45 s erreicht sind: Gesamtbudget 35 s je Aufruf, davon höchstens 10 s Anmeldung (Feinschliff nach dem Live-Test: Nr. 38).

**Warum:** Laut Doku gibt es Python für eingebaute Functions nur bis 3.10/3.11, und den ODBC Driver 18 bringen die Images sicher erst ab 3.11 mit. Mit dem automatischen Fallback ist beides abgedeckt, ohne den Code zu ändern. Ein eigener Workflow testet vor dem Deployment und bleibt im Repo nachvollziehbar. Bevor Azure eingerichtet ist, soll ein Push nicht rot werden; ein manueller Start ohne Token ist aber ein echter Fehler. Static Web Apps brechen API-Aufrufe nach 45 s ab. Die API gibt vorher selbst auf, damit beim Aufwachen der Datenbank eine verständliche Meldung kommt statt eines Gateway-Timeouts. Weil die Zeitlimits je Schritt gelten, zählt die Summe aller Schritte, nicht ein einzelnes Limit. Die restlichen 10 s bleiben für den Kaltstart der Function.

## 37. Azure: privates Abonnement, Datenbank in France Central

**Entscheidung:** Die Azure-Ressourcen laufen in einem privaten Abonnement (kostenlose Testversion), nicht im Studierenden-Abonnement der Hochschule. Der SQL-Server liegt in France Central, mit Free Offer, Auto-Pause und deaktivierter Overage-Abrechnung. Die Static Web App läuft im Free-Plan, ihre API in East US 2.

**Warum:** Das Hochschul-Abonnement unterliegt zentralen Azure Policies: nur zwei erlaubte Regionen, Pflicht-Tags an Ressourcengruppen und eine „Deny all“-Liste für Ressourcentypen. Damit lassen sich weder SQL-Server noch Datenbank anlegen. Im privaten Abonnement sind SQL-Server nur in wenigen Regionen freigegeben. Das ließ sich vorab über die Capabilities-Abfrage der Azure-REST-API prüfen, statt Regionen durchzuprobieren. In Austria East wäre ein Server erlaubt, aber das Free Offer fehlt dort (`ProvisioningDisabled`). Sweden Central und France Central bieten beides. Für die API einer Static Web App gibt es nur fünf Regionen. Die einzige europäische, West Europe, nahm keine neuen Kunden an, deshalb East US 2. Die Seite und die Snapshots liefert Azure weltweit aus; nur Live-Abfragen über die API gehen über den Atlantik. Die Daten sind synthetisch, die Region ist also nur eine Frage von Kosten und Latenz. Die Testversion muss nach 30 Tagen auf nutzungsbasierte Abrechnung umgestellt werden, damit der Live-Link bleibt. Free Offer, Free-Plan und ein Budget-Alarm halten die Kosten trotzdem bei 0 €.

## 38. „Live laden“: höchstens 4 Abfragen gleichzeitig, Restbudget je Abfrage, Teilausfall sichtbar

**Entscheidung:** Nach dem Live-Test (zwei von 20 Views kamen mit `503`):
- Das Frontend lädt höchstens 4 Views gleichzeitig statt 20 auf einmal.
- Die API speichert die Whitelist (Views mit Spaltenzahl) 10 Minuten im Prozess. Ein Aufruf braucht dann nur noch die Datenabfrage statt drei Abfragen.
- Statt fester 8 s je Abfrage bekommt jede Abfrage den Rest des Gesamtbudgets von 35 s.
- Scheitern einzelne Views trotzdem, behalten sie ihre Snapshot-Zeilen. Die Quelle heißt dann „gemischt“, und ein Hinweis nennt die Views.

**Warum:** 20 gleichzeitige Aufrufe öffnen 20 Verbindungen über den Atlantik (Function in East US 2, Datenbank in France Central). Sie stauen sich in der Function App und in der kleinen serverlosen Datenbank. Mit 4 gleichzeitig dauert „Live laden“ bei ~2 s je Aufruf etwa 10 s, und keine Abfrage wartet auf die anderen. Teuer an `qa.v_check_summary` ist vor allem das erste Kompilieren des Abfrageplans nach dem Aufwachen (lokal nach dem Neuaufbau 11 s, danach 1 s). Deshalb habe ich die View nicht umgebaut, die Geschäftslogik bleibt unverändert in T-SQL. Sie bekommt stattdessen das Restbudget. Ein stiller Teilausfall war das eigentliche Problem: Die Seite war leer und als „Live“ gekennzeichnet. Jetzt bleibt sichtbar, was live ist und was aus dem Snapshot kommt.
