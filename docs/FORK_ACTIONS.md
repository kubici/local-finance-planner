# Finanzdaten pflegen

Das CLI `finance_dashboard/migration/actions.py` bietet `describe`, `show`,
`show-month`, `apply` und `export`. Gib die lokale Arbeitsdatei mit
`--db` an. `describe` liefert die verfügbaren Actions, Felder, Kategorien,
Konten und die Revision. Beträge sind EUR-Dezimalstrings. Monate haben das
Format YYYY-MM-01. Datumsintervalle enden exklusiv.

Ein Request hat fünf Schlüssel. Dies ist ein rein synthetisches Beispiel.

```json
{
  "request_id": "einkommen-monat-1",
  "action": "income.set",
  "expected_revision": 1,
  "reason": "Monatseinkommen erfassen",
  "values": {"owner": "person_a", "month": "2030-01-01", "amount": "1300.00"}
}
```

Speichere die Datei außerhalb des Checkouts. Führe `apply --request DATEI
--preview` aus, prüfe die Rückgabe und verwende anschließend denselben
Aufruf ohne `--preview`. Die Wiederholung desselben Requests ist
idempotent. Bei einem Revisionskonflikt zuerst die aktuelle Arbeitskopie
und die gewünschte Änderung prüfen. Der Report wird nach den Änderungen
neu abgeleitet und kann im Browser gelesen werden.
