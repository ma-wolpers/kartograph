# Copilot Instructions (kartograph)

Arbeite in klarer Dokumenttrennung und halte Guardrails strikt ein.

Pflichtregeln:

1. Architektur-Referenz
- `docs/ARCHITEKTUR.md` beschreibt nur den aktuellen Zustand.
- Keine Abschluss-/Historienlisten im Architekturdokument.

2. Development-Log
- Bei Feature- und Architektur-Aenderungen immer `docs/DEVELOPMENT_LOG.md` im selben Zyklus aktualisieren.
- Bugfix-Only-Aenderungen sind davon ausgenommen.

3. Public Changelog
- Nutzerrelevante Aenderungen in `CHANGELOG.md` eintragen.
- Rein interne Aenderungen nicht in den CHANGELOG; ihren Eintrag in `docs/DEVELOPMENT_LOG.md` mit `- [intern]` beginnen.

4. PR-Disziplin
- `.github/pull_request_template.md` verwenden und Checkliste vollstaendig pflegen.

5. Guardrails sind bindend
- `tools/ci/check_ai_guardrails.py` muss lokal und in CI bestehen.

6. Zentrale UI-Module
- KeyBindings nur ueber den bw-gui-Keyboard-Contract (`bw_gui.contracts.keybinding`); Registrierung zentral in `kartograph/adapters/gui/_mixin_shortcuts.py`.
- Pop-up-Regeln kommen aus bw-gui (`bw_gui.contracts.popup`, Overlay-Stack).
- Neue Shortcut-/Popup-Features zuerst zentral registrieren, dann an Views anbinden.

7. Strict bw-gui-only-Policy
- Keine lokale tkinter/ttk-Widgetimplementierung in Repos.
- Neue wiederverwendbare GUI-Bausteine zuerst in bw-gui implementieren und erst danach in Repos anbinden.

8. Commit-/Push-Workflow
- Feature-Aenderungen als eigene Commits strukturieren.
- Push bleibt manuell; kein automatisches Pushen.
