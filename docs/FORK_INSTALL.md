# Installationsprotokoll für Agenten

## Eingaben und Vorbedingungen

- Autorisierter Checkout des Forks oder verifiziertes Laufzeitpaket. Python 3.11+. Führe Befehle aus dem Projekt- oder Build-Root aus.
- Start- und Endmonat als `YYYY-MM-01`. Der Endmonat ist exklusiv. Setze den Start ausdrücklich, damit der Standardwert der Systemuhr die Eingabe nicht ersetzt.
- Neuer DB-Pfad außerhalb des Codeverzeichnisses. Bei bestehender Instanz gilt stattdessen der [Betriebsablauf](AGENT_OPERATIONS.md).
- Für Drive den privaten Zielordner identifizieren. Bei eingeschränkten Berechtigungen den lokalen Status erhalten und die konkrete fehlende Fähigkeit melden.

## Initialisieren

```sh
python tools/init_instance.py --db ../finanzplan-daten/work.sqlite \
  --start 2030-01-01 --until 2031-01-01
python finance_dashboard/migration/actions.py describe \
  --db ../finanzplan-daten/work.sqlite
```

Die Beispielmonate sind synthetisch. Der Setup-Befehl erstellt Revision 1 mit einer neuen Instanz-ID und schützt vorhandene Dateien vor Überschreiben. Wähle bei einem vorhandenen Ziel entweder den bestehenden Betriebsablauf oder einen ausdrücklich gewünschten neuen Dateipfad.

## Optionale Startkonfiguration

Übergib eine private Datei mit `--config PFAD`. Die äußeren Schlüssel sind optional. [Synthetische Beispielkonfiguration](../examples/instance-setup.json).

| Schlüssel | Form und Bedeutung |
| --- | --- |
| `categories` | Liste eindeutiger, nichtleerer Kategorien. Standard ist `Haushalt`. |
| `accounts` | Liste von Objekten mit `id` und `name`, jeweils nichtleere Strings. Optional `institution`, `account_type`, `ownership`. Eigentümer ist `household`, `person_a` oder `person_b`. `space` und `joint_bank_account` erscheinen in der Beitragsansicht. Verwende die Konto-ID in Actions. |
| `openings` | Mapping von `household`, `person_a` oder `person_b` auf bestätigte Anfangsbeträge als vorzeichenbehaftete EUR-Dezimalstrings. Ausgelassene Scopes bleiben unbekannt. |
| `actions` | Geordnete Liste aus Objekten mit exakt `action` und `values`. Die Initialisierung wendet sie auf die neu erzeugte DB innerhalb von Revision 1 an. Spätere Änderungen verwenden den vollständigen [Action-Vertrag](FORK_ACTIONS.md). |

Übernimm nur bestätigte Werte. Erhebe für beide Personen das Einkommen für jeden Monat im Zeitraum, auch wenn ein Monat tatsächlich null ist. Ein fehlender Wert bleibt offen. Solange Einkommen fehlt, können Actions erfasst werden, aber der Report stellt einen Einrichtungsstatus anstelle der vollständigen Basisplanung dar.

Kategorien, Konten und Anfangswerte sind Setup-Eingaben. Das portable CLI bietet dafür keine eigenen Stammdaten-Actions. Erzeuge zur späteren Stammdatenpflege nicht still eine Ersatzinstanz. Kläre die gewünschte Änderung, falls die unterstützten Actions dafür nicht reichen.

## Abnahme

Notiere Instanz-ID, Revision, Zeitraum und die vorgesehenen Scopes. Prüfe die zurückgegebenen Stammdaten mit `describe` und kontrolliere mindestens einen Monat per `show-month`. Sobald der Plan vollständig ist, berechne ihn lokal nach [Betriebsablauf](AGENT_OPERATIONS.md). Veröffentliche bei entsprechendem Auftrag über das [Drive-Protokoll](FORK_PUBLISH.md).
