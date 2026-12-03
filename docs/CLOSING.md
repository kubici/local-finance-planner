# Monatsabschluss und CSV-Abgleich für Agenten

Verwende diesen Ablauf für einen ausdrücklich beauftragten Abgleich. Der Prüfreport enthält mögliche Zuordnungen zu Planwerten, Umbuchungen oder Erstattungen. Behandle sie als Kandidaten und lege dem Auftraggeber Konflikte und offene Zuordnungen zur Entscheidung vor.

## Report erzeugen

Die Arbeits-DB muss eine berechenbare Basisplanung liefern. CSV-Dateien, Konfiguration, Report und Freigabe liegen außerhalb des Repositories. Verwende `start` und das exklusive `end` als Monatsanfänge. Pfade in `sources` beziehen sich auf das Verzeichnis der Konfiguration.

```json
{
  "start": "2030-01-01",
  "end": "2030-02-01",
  "sources": [
    {
      "id": "beispiel-jan",
      "path": "beispiel.csv",
      "account": "haushalt",
      "delimiter": ";",
      "decimal_separator": ",",
      "columns": {"date": "Buchungstag", "amount": "EUR"}
    }
  ]
}
```

Bei abweichenden Quellen kann die Spezifikation `encoding`, `date_format`, `group_separator` und `currency` setzen. Die Spaltenabbildung kann zusätzlich `currency`, `reference`, `external_id` und `category` enthalten. Optional ordnet `categories` CSV-Werte den im [Quellcode](../finance_dashboard/migration/closing.py) definierten Klassen zu.

```sh
python finance_dashboard/migration/closing.py --db "$DB" stage \
  --config "$CONFIG" --output "$REPORT"
```

Sichere die ausgegebene Prüfsumme `report_sha256` und die Revision. Berichte über `source_conflicts`, passende Kandidaten und SOLL-/IST-Abweichungen. Prüfe explizit, ob ein Vorgang schon im IST enthalten ist, bevor du daraus Änderungen ableitest.

## Freigegebene Änderungen anwenden

Die Freigabedatei enthält `confirmed: true`, `report_sha256`, `request_id`, `reason` und `changes`. Optionale `transaction_decisions` ordnen echte Transaktions-IDs aus dem Report jeweils einem Objekt mit booleschem `already_in_ist` und einer nichtleeren `note` zu. Jede Änderung enthält exakt `action`, `values`, `reason` und `phase`. Verwende `historical` für das Abschlussintervall oder `future` ab dessen exklusivem Ende. Prüfe die für die Phase erlaubten Actions im [Quellcode](../finance_dashboard/migration/closing.py). Bei reinem Abgleich reicht der Report.

```sh
python finance_dashboard/migration/closing.py --db "$DB" apply \
  --report "$REPORT" --approval "$APPROVAL"
python finance_dashboard/migration/closing.py --db "$DB" apply \
  --report "$REPORT" --approval "$APPROVAL" --commit
```

Der erste Aufruf ist eine Vorschau. Führe den zweiten erst nach Prüfung der bestätigten Änderungen aus. Der Batch erhöht die Revision einmal und wird bei Fehlern vollständig verworfen. Hat sich die Revision seit dem Report geändert, erstelle einen neuen Report und prüfe die Änderungen erneut mit dem Auftraggeber. Bankexporte und der Abschlussreport verbleiben im privaten Arbeitsbereich.
