# Arbeitsanweisungen für Finanzplaner-Agenten

Gilt für dieses Repository und das daraus gepackte Laufzeitpaket. Verwende Python 3.11+ zur Berechnung. Gib alle Finanzwerte, Konten, Berichte und Anfragen nur im autorisierten Kontext aus. Speichere sie außerhalb des Git-Checkouts. Committe ausschließlich Programmcode, Dokumentation und synthetische Beispiele.

## Einstieg pro Auftrag

| Auftrag | Einstieg | Abschluss |
| --- | --- | --- |
| Neue Instanz | [Installationsprotokoll](docs/FORK_INSTALL.md) | Neue Instanz-ID, Revision und validierter Planungsstatus |
| Bestehende Instanz lesen | [Betriebsablauf](docs/AGENT_OPERATIONS.md) | Antwort aus der geprüften Revision |
| Daten ändern | [Betriebsablauf](docs/AGENT_OPERATIONS.md) und [Action-Vertrag](docs/FORK_ACTIONS.md) | Geprüfte Arbeitsrevision und, falls beauftragt, verifizierter Drive-Stand |
| Veröffentlichen oder wiederherstellen | [Drive-Protokoll](docs/FORK_PUBLISH.md) | Aktueller Pointer aus Drive erneut gelesen und verifiziert |
| Monatsabschluss | [Abschlussprotokoll](docs/CLOSING.md) | Prüfreport oder freigegebene Änderung mit geprüfter Revision |

Identifiziere zuerst, ob eine neue Instanz, eine lokale Datei oder ein konkreter Drive-Ordner gemeint ist. Frage gezielt nach fehlenden fachlichen Werten oder dem Zielordner. Die Instanzdaten bestimmen Personen-Zuordnungen, Konten, Kategorien und Regeln. Beispiele und frühere Sitzungen sind keine Datenquelle.

Bei einem reinen Leseauftrag beschränke dich auf Abfragen und lokale Berechnungen. Bearbeite bei Änderungsaufträgen eine getrennte Arbeitskopie. Lass fehlende Beträge offen. Verwende einen expliziten Nullwert nur als tatsächliche Angabe. Wende Actions mit geprüfter Vorschau und Revisionskontrolle an. Zahlungen und Überweisungen verbleiben außerhalb des Tools.

Bei Änderungen am Repository prüfe Markdown-Links und aktualisiere das Laufzeitinventar `PORTABLE`, wenn Dateien zum Paket hinzukommen. Prüfe neue Beispiele mit synthetischen Daten. Das öffentlich sichtbare README ist der Einstieg für Menschen. Technische Betriebsanweisungen gehören nach `AGENTS.md`, `docs/` oder in den Skill.
