# Finanzplaner

Plane Einnahmen, Fixkosten, größere Ausgaben und Sparbeiträge für deinen Haushalt. Deine Arbeitsdatenbank ist eine SQLite-Datei. Der Finanzplaner erzeugt daraus ein HTML-Dashboard, das du herunterladen und im Browser öffnen kannst.

## So fängst du an

1. Forke dieses Repository auf GitHub.
2. Lege einen privaten Google-Drive-Ordner für deine Finanzplanung an.
3. Gib deinem Agenten den Link zu deinem Fork und zu deinem privaten Ordner. Ein möglicher Auftrag lautet:

   > Richte den Finanzplaner aus meinem Fork ein. Lies zuerst `AGENTS.md`. Frag mich nach dem Planungszeitraum und den benötigten Angaben. Speichere meine Finanzdaten nur in meiner privaten Instanz.

Der Agent braucht Python 3.11 oder neuer und für die Veröffentlichung Zugriff auf deinen Drive-Ordner. Du entscheidest, welche Finanzdaten du bereitstellst. Das öffentliche Repository enthält den Programmcode und frei erfundene Beispiele. Deine Beträge, Konten und das daraus erzeugte Dashboard gehören in deinen privaten Ordner.

Der Planer unterstützt die Basisplanung für zwei Personen und den Haushalt. Er führt keine Zahlungen aus.

[Agenten-Dokumentation](AGENTS.md) · [Optionaler Finanzplan-Skill](skills/finanzplan/SKILL.md)
