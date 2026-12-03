# Action-Vertrag für Agenten

## Ist-Zustand und Feldschema

Beginne auf der Ziel-Arbeitskopie mit `python finance_dashboard/migration/actions.py describe --db "$DB"`. Die Antwort liefert Revision, Planungshorizont, Pflichtfelder, erlaubte Kategorien, Konto-IDs, Scopes und vorhandene Regeln. Nutze `show --db "$DB" --position-id ID` für einen konkreten Planposten und `show-month --db "$DB" --month YYYY-MM-01` für Monatseinkommen und BAR-Beobachtungen.

| Bedarf | Action und fachliche Wirkung |
| --- | --- |
| Einzelnes Einkommen oder Zeitraum | `income.set` gilt für genau einen Monat. `income.set_period` ersetzt Monatswerte in einem angegebenen Zeitraum mit exklusivem Ende. |
| Monat erfassen | `month.record` speichert mindestens ein nichtleeres Mapping `income` oder `ist` für einen Monat. Änderungen des Aufrufs sind atomar. |
| BAR beobachten oder Beobachtung entfernen | `bar.set_ist` und `bar.clear_ist` wirken auf eine DB-bekannte Kombination aus Scope und Monat. Das Entfernen setzt die SOLL-Fortschreibung wieder in Kraft. Eine Beobachtung ist kein zusätzlicher Zahlungsstrom. |
| Fixkosten | `fixed.create` legt Position und erste Komponente an. `fixed.change` betrifft einen datierten Zustand der Komponente. `fixed.end` beendet die Komponente ab dem Datum. Folgeänderungen nur mit ausdrücklicher Entscheidung verwerfen. `fixed.update` ändert Stammdaten bzw. Einbezug der gesamten Position und kann frühere Ansichten verändern. |
| Größere Ausgabe | `large.create`, `large.update`, `large.set_included`. Eingeschlossene Posten brauchen Monat und Zuordnung. Wirksame Felder aus `describe` und `show` ableiten. |
| Sparbeitrag | `savings.set_period` unterstützt Festbetrag oder Anteil. Anteil als Dezimalstring zwischen 0 und 1, etwa `"0.15"`. Pflicht bei prozentualer Regel sind Anteil und Rundungsschritt, die Rundung erfolgt abwärts. Ein befristeter Override ersetzt den überlappenden Abschnitt und lässt eine frühere Regel danach wieder greifen. |
| Variables Budget | `budget.set_period` setzt einen Zeitraum mit `household_total` oder `per_person` gemäß Budget-ID und Zuordnung. `budget.reset_period` setzt den Zeitraum auf die Basisregel zurück bzw. entfernt einen zusätzlichen Budgetabschnitt. |
| Abschlussbatch | Verwende den [Monatsabschluss](CLOSING.md) zur Vorbereitung und Freigabe. |

Monate müssen am Ersten liegen. Verwende exklusive Enddaten und `null` für offene Intervalle nur dort, wo die Action dies zulässt. Beträge sind EUR-Dezimalstrings mit bis zu zwei Nachkommastellen. Bei Planposten bestimmt `kind` die Wirkung des Betrags. BAR-IST kann vorzeichenbehaftet sein. Die Basisplanung verwendet `person_a`, `person_b` und `household` gemäß dem jeweiligen Feld. Benutze keine erfundenen Szenario-IDs.

## Ausführung und Rückgabe

Speichere einen Request außerhalb des Codes. Das folgende Beispiel setzt ein frei erfundenes Monatseinkommen für eine neue Instanz auf Revision 1.

```json
{
  "request_id": "einkommen-monat-1",
  "action": "income.set",
  "expected_revision": 1,
  "reason": "Monatseinkommen erfassen",
  "values": {"owner": "person_a", "month": "2030-01-01", "amount": "1300.00"}
}
```

```sh
python finance_dashboard/migration/actions.py apply --db "$DB" --request "$REQUEST" --preview
python finance_dashboard/migration/actions.py apply --db "$DB" --request "$REQUEST"
```

1. Prüfe in der Vorschau `before`, `after`, `impacts`, `issues` und `plan_status`. `missing_income` bedeutet, dass die Änderungen gespeichert werden können, die Plan-Auswirkungen aber noch nicht vollständig berechenbar sind. Fehlende Auswirkungen sind in diesem Fall kein Beleg für Gleichstand.
2. Führe erst nach fachlicher Prüfung denselben Request aus. Kontrolliere `committed` und die neue Revision. Verwende für Folgeaktionen die IDs aus dem tatsächlich gespeicherten Ergebnis, da Preview-IDs neu erzeugt werden können.
3. Bewahre Request-ID und Inhalt auf. Ein identischer Retry liefert das frühere Ergebnis mit `replayed`. Ändere einen bereits ausgeführten Request nicht unter derselben ID.
4. Bei `REVISION_CONFLICT` lade den aktuellen Stand, prüfe die Absicht gegen die neuen Records und berechne eine neue Vorschau. Bei `REQUEST_ID_CONFLICT` vergleiche den gespeicherten Request. Bei `NO_CHANGE` prüfe, ob der gewünschte Wert bereits vorhanden ist.

Prüfe nach dem letzten Write die Auswirkungen auf dem endgültigen Stand und veröffentliche gegebenenfalls nach [Drive-Protokoll](FORK_PUBLISH.md).
