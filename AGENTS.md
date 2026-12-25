# Agent Guardrails (kartograph)

Dieses Repository hat verbindliche Leitplanken fuer KI-Programmierer.

Ziel in einfachen Worten:
- Architektur als stabilen Ist-Zustand dokumentieren.
- Aenderungsverlauf getrennt und nachvollziehbar fuehren.
- Oeffentliche Kommunikation konsistent ueber Changelog und Releases pflegen.

Verbindliche Regeln:

1. Architektur-Dokumentrolle
- `docs/ARCHITEKTUR.md` enthaelt nur den aktuellen Zustand.
- Historie/Abschluesse gehoeren nicht in diese Datei.

2. Development-Log-Pflicht
- Bei Feature- und Architektur-Aenderungen muss `docs/DEVELOPMENT_LOG.md` im selben Zyklus aktualisiert werden.
- Reine Bugfix-Only-Changes koennen ohne Development-Log-Eintrag erfolgen.

3. Public-Kommunikation
- Nutzerrelevante Aenderungen werden in `CHANGELOG.md` gepflegt.
- Rein interne Aenderungen (Refactor, Tooling, Tests) bekommen keinen Changelog-Eintrag; ihr Eintrag in `docs/DEVELOPMENT_LOG.md` enthaelt dann den Satz `Kein CHANGELOG-Eintrag` (vom Guardrail geprueft, gleiche Regel in allen Programmen).
- PRs verwenden die Checkliste in `.github/pull_request_template.md`.

4. Automatische Gates
- Lokaler Check und CI pruefen die Guardrails ueber `tools/ci/check_ai_guardrails.py`.
- Ein Verstoss blockiert den Build.

5. Zentrale UI-Steuerung
- KeyBindings laufen ueber den bw-gui-Keyboard-Contract (`bw_gui.contracts.keybinding`) und werden zentral ueber die `KeybindingRegistry` in `kartograph/adapters/gui/_mixin_shortcuts.py` registriert.
- Pop-up-Regeln kommen aus bw-gui (`bw_gui.contracts.popup`, Overlay-Stack).
- bw-gui ist per `-e ../../bw-gui` (`requirements.txt`) installiert; eine lokale `bw_libs`-Kopie gibt es nicht mehr (Guardrail).
- Neue Shortcuts und neue Pop-ups werden zuerst in diesen Zentralmodulen definiert und danach in Views angebunden.

6. Strict bw-gui-only-Policy
- Keine lokale tkinter/ttk-Widgetimplementierung in Repos.
- Neue wiederverwendbare GUI-Bausteine zuerst in bw-gui implementieren und erst danach in Repos anbinden.

7. Feature-Commit und Push-Disziplin
- Feature-Aenderungen werden in eigenstaendigen Commits gebuendelt.
- Push erfolgt manuell durch den Nutzer; kein Auto-Push.
