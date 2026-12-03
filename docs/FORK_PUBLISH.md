# Drive-Protokoll für Agenten

## Ziel und Zugriff prüfen

Der Auftrag muss den privaten Drive-Ordner eindeutig bestimmen. Verwende die ID aus dessen URL als `FOLDER_ID`. Verifiziere die Elternordner und Dateinamen über Drive-Metadaten. Für Leseaufträge brauchst du Originaldownloads und Python. Zur Veröffentlichung kommen Upload neuer Dateien und gegebenenfalls das Ersetzen des bestehenden Pointers per Datei-ID hinzu. Erstelle keine öffentlichen Links und ändere keine Freigaben als Teil der Veröffentlichung.

Arbeite mit genau einem Writer. Der Bytevergleich vor dem Umschalten erkennt einen zwischenzeitlichen Wechsel, bildet aber keine atomare Sperre. Nutze ein leeres lokales Ziel für jede Veröffentlichung und jedes Readback. Behalte den vorigen Stand und seine Artefakte.

## Bestehenden Stand laden

1. Ermittle `instance.current.json` direkt im angegebenen Ordner. Bei doppeltem Namen oder unklarer Zuordnung abbrechen. Lade die Originalbytes, sichere sie zum Vergleich und lese Instanz-ID, Ordner-ID, Veröffentlichungs-ID und Datenrevision.
2. Lade das im Pointer per `file_id` referenzierte Manifest. Prüfe Dateiname, Größe und SHA-256 gegen den Pointer und den Elternordner in Drive. Lade genau die referenzierten Artefakte der Rollen `database`, `dashboard`, `build`, `instructions` anhand ihrer `file_id`. Behalte die Originalnamen in einem separaten lokalen Readback-Ordner.
3. Verwende `verify` aus einem passenden vertrauenswürdigen Checkout oder Runtime-Stand.

   ```sh
   python tools/portable_publication.py verify --directory "$READBACK" --folder-id "$FOLDER_ID"
   ```

   Der Befehl überprüft Ordner-ID, Übereinstimmung von Pointer und Manifest, Namen, Größen und Hashes, DB-Identität und Revision, SQLite-Integrität und die Build-Dateien. Die Elternordner und die Herkunft nach Datei-ID überprüfst du über Drive. Entpacke nach erfolgreicher Prüfung den Build in ein leeres lokales Verzeichnis. Verwende dessen Code für die weitere Arbeit. Kopiere die DB zur Pflege an einen separaten Arbeitspfad.

## Erstveröffentlichung oder Aktualisierung vorbereiten

Bei der Erstveröffentlichung darf kein Pointer existieren. Bei einer Aktualisierung sichere zuerst den aktuellen Stand. Führe `stage` aus einem sauberen Git-Checkout der neutralen Ausgabe oder dem entpackten, verifizierten Build aus. Definiere `STAGE` als neues Verzeichnis außerhalb des Codes und `DB` als geprüfte Arbeitsdatei.

```sh
python tools/portable_publication.py stage --db "$DB" --output "$STAGE" --folder-id "$FOLDER_ID"
```

Lies `staged.json`. Prüfe Instanz-ID, Revision und Zielordner. Die SQLite-Datei ist eine konsistente Momentaufnahme, das Dashboard wird daraus abgeleitet. Öffne das HTML bei Bedarf lokal. Im Zustand `missing_income` zeigt es die Einrichtungsansicht.

## Artefakte hochladen und Pointer zuletzt umschalten

1. Lade die vier in `staged.json` referenzierten Artefakte unter ihren vorgesehenen Namen unveränderlich hoch. Lade die Originale zur Kontrolle wieder herunter und vergleiche Größe und SHA-256. Stelle über Metadaten sicher, dass jede Datei im Zielordner liegt. Erstelle lokal eine JSON-Datei `IDS` mit exakt den vier Rollenschlüsseln und den tatsächlichen Datei-IDs als Stringwerten.
2. Erzeuge das Manifest, lade es unter dem ausgegebenen Namen hoch und verifiziere den Originaldownload. Erfasse seine tatsächliche Datei-ID als `MANIFEST_ID`.

   ```sh
   python tools/portable_publication.py manifest --directory "$STAGE" --ids "$IDS"
   python tools/portable_publication.py pointer --manifest "$MANIFEST_PATH" --manifest-id "$MANIFEST_ID"
   ```

3. Unmittelbar vor dem Pointer-Update den Inhalt im Zielordner erneut prüfen. Bei einer Erstveröffentlichung ist der Pointer weiterhin abwesend. Bei einem Update müssen seine Originalbytes mit der gesicherten Ausgangsversion identisch sein. Bei Abweichung abbrechen, lokale Ergebnisse erhalten und den neuen Stand prüfen.
4. Übertrage `instance.current.json` zuletzt. Ersetze bei einem Update die Dateiversion des bestehenden Pointers anhand seiner ID. Lade anschließend den vollständigen Stand erneut wie oben beschrieben und führe `verify` aus. Vergleiche Veröffentlichungs-ID und Revision mit dem vorbereiteten Stand. Gib den Dashboard-Link aus den verifizierten Drive-Metadaten zurück.

## Fehlerbehandlung und Wiederherstellung

| Situation | Vorgehen |
| --- | --- |
| Upload oder lokaler Build scheitert vor dem Pointer-Wechsel | Die aktive Veröffentlichung bleibt erreichbar. Behalte die lokale Arbeitsrevision und setze am fehlgeschlagenen Schritt an. |
| Pointer-Update meldet einen unklaren Fehler | Lade den Pointer erneut und entscheide anhand der tatsächlichen Veröffentlichungs-ID und des verifizierten Readbacks. |
| Hash-, Ordner- oder Revisionskonflikt | Stoppe die Veröffentlichung. Identifiziere das betroffene Artefakt und lade die Originaldatei bzw. den aktuellen Pointer erneut. Ersetze keine referenzierten Artefakte anhand bloßer Namensähnlichkeit. |
| Autorisierter Rollback | Verifiziere das ältere Manifest und seine Artefakte als vollständigen Stand derselben Instanz. Erzeuge in einem neuen lokalen Verzeichnis einen Pointer für die bestehende Manifest-ID. Vergleiche den aktuellen Pointer erneut, ersetze ihn zuletzt und führe den Readback aus. |

Bei einer fehlenden oder widersprüchlichen Veröffentlichung lege keine Ersatzinstanz an. Bewahre alte Manifeste und referenzierte Dateien für die Wiederherstellung auf. Eine neue lokale Revision allein belegt keinen veröffentlichten Stand.
