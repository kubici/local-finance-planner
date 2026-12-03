# In einem eigenen Google-Drive-Ordner veröffentlichen

Erstelle einen neuen privaten Ordner in deinem Drive. Für `FOLDER_ID`
verwende die ID aus dessen URL. Speichere den Ordnerlink für den späteren
Aufruf. Die folgenden Befehle laufen aus dem sauberen Git-Checkout des
neutralen Repos oder einem entpackten, verifizierten Laufzeitpaket. Neben dem Repo liegt hier `finanzplan-daten` mit der
Arbeits-DB und den Veröffentlichungsordnern.

```sh
python tools/portable_publication.py stage --db ../finanzplan-daten/work.sqlite \
  --output ../finanzplan-daten/publish-1 --folder-id FOLDER_ID
```

1. Lade die vier Dateien aus `staged.json` in den gewählten Ordner hoch
   und lade ihre Originale zur Kontrolle wieder herunter. Vergleiche die
   SHA-256-Werte mit `staged.json`. Behalte veröffentlichte Dateien unter
   ihren vorhandenen Namen. Die Dateien in dieser Veröffentlichung sind
   lokale Momentaufnahmen. Die SQLite-Arbeitsdatei wird weiterhin lokal
   gepflegt.
2. Erstelle lokal eine JSON-Datei mit den vier Schlüsseln `database`,
   `dashboard`, `build`, `instructions` und den tatsächlichen Datei-IDs
   als Zeichenketten. Öffne für jede ID die entsprechende Drive-Datei im
   Zielordner.

   ```sh
   python tools/portable_publication.py manifest \
     --directory ../finanzplan-daten/publish-1 --ids ../finanzplan-daten/drive-ids.json
   ```

3. Lade das ausgegebene `publication-*.json` hoch und prüfe dessen
   zurückgeladene Originalbytes. Verwende seine Datei-ID im nächsten Befehl.

   ```sh
   python tools/portable_publication.py pointer \
     --manifest PFAD_ZUR_MANIFESTDATEI --manifest-id MANIFEST_ID
   ```

4. Prüfe den bisherigen Drive-Pointer unmittelbar vor der Aktualisierung.
   Bei der ersten Veröffentlichung darf im Zielordner noch kein Pointer
   existieren. Bei einer Aktualisierung müssen die Bytes mit dem zu Beginn
   aus diesem Ordner geladenen Pointer übereinstimmen. Bei einer Abweichung
   abbrechen. Lade `instance.current.json` zuletzt hoch. Ersetze bei
   Aktualisierungen die Dateiversion des bestehenden Pointers.
5. Lade Pointer, referenziertes Manifest und die referenzierten
   Originaldateien nach Datei-ID aus dem Zielordner in einen leeren lokalen
   Ordner herunter. Behalte ihre Dateinamen bei und prüfe den Stand.

   ```sh
   python tools/portable_publication.py verify \
     --directory ../finanzplan-daten/readback --folder-id FOLDER_ID
   ```

Öffne die heruntergeladene HTML-Datei im Browser. Für die nächste Änderung
nimmst du eine lokale Kopie der mit `verify` geprüften aktuellen
Datenbank und verwendest die [Actions](FORK_ACTIONS.md). Veröffentliche
aus dieser Kopie mit einem neuen Ausgabeordner. Die bisherige
Veröffentlichung bleibt bis zum Pointer-Wechsel lesbar. Ein unverändertes
altes, geprüftes Manifest kann zur Wiederherstellung erneut im Pointer
referenziert werden.

Optional kannst du den mitgelieferten Skill in einem unterstützten Client
installieren. Gib beim Aufruf deinen privaten Ordnerlink an. Der Client
braucht Zugriff auf diesen Ordner und Python-Codeausführung zur
Verifikation und Berechnung.
