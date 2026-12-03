# Betriebsablauf für Agenten

## Auftrag und Bezugsstand ermitteln

1. Identifiziere die Zielinstanz anhand einer ausdrücklich angegebenen lokalen DB oder eines privaten Drive-Ordners. Verwende keinen Ordner aus einem Beispiel.
2. Bei Drive lade den aktuellen Pointer und das referenzierte Manifest samt Artefakten nach [Drive-Protokoll](FORK_PUBLISH.md). Behalte die Originalbytes für den Vergleich vor einer späteren Veröffentlichung. Verwende für Berechnung und Pflege den geprüften Build dieses Stands.
3. Frage die Revision und erlaubte Werte über `actions.py describe` ab. Verwende `show --position-id ID` für einen bekannten Record und `show-month --month YYYY-MM-01` für Monatseinkommen und BAR-IST. Ordne mehrdeutige Namen anhand der aktuellen Records zu. Frage nach, wenn mehrere Zuordnungen offenbleiben.
4. Bei einer rein lokalen DB verwende die autorisierte lokale Kopie und einen dazu passenden Checkout. Prüfe die SQLite-Integrität mit `PRAGMA integrity_check` und `PRAGMA foreign_key_check` über eine Read-only-Verbindung. Für Drive übernimmt dies `portable_publication.py verify`.

## Analyse

```sh
python finance_dashboard/migration/runtime.py --db "$DB" --output "$OUT/plan.json"
```

Der Standardzeitraum endet am exklusiven Ende der Instanz. `--until YYYY-MM-01` kann ihn verkürzen. Der Plan enthält je Scope Monatszeilen, Beträge, Abweichungen und Hinweise. Rechne mit den exakten Beträgen aus `amounts_exact` weiter. Verwende Anzeige-Beträge aus `amounts` für die Ausgabe. Fehlendes Einkommen verhindert eine vollständige Rechnung. Ein fehlender Anfangswert kann einen BAR-Kontext offen lassen. Gib an, ob ein Wert ein beobachteter IST-Wert oder eine SOLL-Fortschreibung ist.

Verwende `actions.py export --db "$DB" --output "$OUT/snapshot"` für konsistente CSV- und JSON-Ausgaben. Das Zielverzeichnis muss neu sein. Bei Analyse verbleiben die Ergebnisse lokal. Das HTML-Dashboard ist eine abgeleitete Ansicht.

## Änderungen

Kopiere den verifizierten Stand vor der ersten Änderung. Bewahre ihn als Ausgangspunkt auf. Führe für jede Änderung den [Action-Ablauf](FORK_ACTIONS.md) aus. Nach mehreren zusammengehörigen Aktionen prüfe die letzte lokale Revision, ihre fachlichen Auswirkungen und die SQLite-Integrität. Bei einem Teilfehler benenne angewendete Request-IDs und halte die bearbeitete Arbeitskopie fest. Ein fehlgeschlagener Upload erfordert keine erneute Finanz-Action.

Falls der Auftrag eine Veröffentlichung umfasst, baue sie nach [Drive-Protokoll](FORK_PUBLISH.md) aus der abschließend geprüften DB. Lokaler Erfolg und Erfolg im Drive sind verschiedene Status. Gib den Drive-Link erst aus, wenn die erneut heruntergeladene Veröffentlichung verifiziert ist.

## Rückgabe

Gib je nach Auftrag Instanz, Revision, betroffene Records und Monate, wesentliche Beträge oder Änderungen sowie offene Daten an. Verwende bei einer Blockade konkrete Angaben wie fehlender Originaldownload, fehlende Python-Ausführung, Revisionskonflikt oder fehlende Upload-Rechte. Melde, ob der Stand lokal angewendet, in Drive verifiziert oder nach einem Teilfehler noch unveröffentlicht ist. Führe keine Daten oder Dateiverweise aus anderen Haushalten an.
