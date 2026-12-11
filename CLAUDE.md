# agent-kb-trial: notes for agents

- Standard library Python only (3.9+); keep `python3 -m unittest discover -s tests` passing offline.
- Never edit PREREGISTRATION.md in place once the `prereg-v1` tag exists; add a dated amendment instead.
- Arms get their authors' own instructions; do not tune one arm's prompts to win.
- No real client or employer data in this repo: the corpus is synthetic. Results and run logs stay out of git (`runs/`).

## Agent skills

### Issue tracker

Issues and specs live as GitHub issues on `MechTee/agent-kb-trial` (use the `gh` CLI). See `docs/agents/issue-tracker.md`.

### Triage labels

The five default triage labels: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root, created when first needed. See `docs/agents/domain.md`.
