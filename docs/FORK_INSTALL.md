# Finanzplaner im eigenen Google Drive

Voraussetzungen sind ein GitHub-Fork, Python 3.11 oder neuer und ein neuer,
privater Google-Drive-Ordner. Lade die HTML-Ansicht zum Öffnen im Browser
herunter. Drive speichert Dateien. Python läuft lokal oder in der
Agentenumgebung.

## Lokale Arbeitsdatenbank

Lege den Planungszeitraum fest. Das Ende ist exklusiv. Speichere persönliche
Daten außerhalb des Git-Checkouts. Die folgenden Beispiele verwenden eine
POSIX-Shell und frei erfundene Daten.

```sh
python tools/init_instance.py --db ../finanzplan-daten/work.sqlite \
  --start 2030-01-01 --until 2031-01-01
python finance_dashboard/migration/actions.py describe \
  --db ../finanzplan-daten/work.sqlite
```

Der Setup-Befehl schützt vorhandene Dateien. Optional kann eine eigene
JSON-Datei über `--config` Konten, Kategorien, Anfangsbestände und initiale
Actions setzen. [Beispiel für die Einrichtung](../examples/instance-setup.json).
Die Kontotypen `space` und `joint_bank_account` erscheinen in der
Beitragsplanung. Kategorien und Konten werden beim Setup festgelegt.
Fixkosten, Einkommen, Sparregeln und Budgets verwendest du anschließend
über die [Actions](FORK_ACTIONS.md).
Eine Vorschau verwendet denselben Request wie die spätere Anwendung.
`describe` liefert die aktuelle Revision und die Platzhalter für die
beiden Personen. Hinterlege für beide die Monatseinkommen im gesamten
Zeitraum. Bis dahin zeigt der Report den Einrichtungsstatus an, und
Actions speichern Änderungen mit dem Status `missing_income`.

Für die erste Installation steht die Basisplanung zur Verfügung. Persönliche
Historie ist optional. Fachregeln für Beträge und Aufteilungen gehören in die
Datenbank der eigenen Instanz.

## Veröffentlichung

Der Zielordner ist ein eigener, privater Ordner. Verwende einen Writer zur
Zeit und behalte die vorige Veröffentlichung für die Wiederherstellung.
[Drive-Veröffentlichung](FORK_PUBLISH.md)
