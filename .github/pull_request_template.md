## Summary
- What changed?

## Guardrails Checklist
- [ ] `docs/ARCHITEKTUR.md` remains current-state only (no history section)
- [ ] `docs/DEVELOPMENT_LOG.md` updated for feature/architecture changes
- [ ] `CHANGELOG.md` updated for user-facing changes
- [ ] Purely internal change: development-log entry starts with `- [intern]` (no `CHANGELOG.md` entry)
- [ ] New shortcuts are registered centrally in `kartograph/adapters/gui/_mixin_shortcuts.py` (bw-gui keybinding contract)
- [ ] New popups register with the bw-gui overlay stack
- [ ] Feature work is grouped in dedicated commit(s)
- [ ] No auto-push required; push stays manual
- [ ] `tools/ci/check_ai_guardrails.py` passes locally
