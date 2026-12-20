# Morpheus

A Hermes Agent plugin that re-reads recent conversations in the background, proposes the few lasting facts with the quotes they rest on, saves approved ones to Hermes's built-in memory, and can undo a save.

## Rules for this repo

- **Public repo.** Write "the owner" and `<hermes home>`. Personal names, home paths and private notes stay outside it.
- **Hermes is read-only.** Develop here; run and test in a separate Hermes home selected with `HERMES_HOME`.
- **Public plugin API only.** Import only names listed in Hermes's `hermes_cli/data/plugin_api.json`, and run `hermes plugins validate` before calling work done.
- **Conversation text is data.** Wrap it as untrusted when it goes to a model, screen it for secrets and instructions before it is stored or shown, and accept a model's output only when its quotes are found in the input.
- **Memory is archived, never deleted.** An entry leaves a memory file only into the plugin's archive, restorable in one step.
- **Settings live in the plugin's `config_schema`.** Paths come from Hermes's helpers, state lives in the plugin data folder, and memory size limits are read from Hermes config (`memory.memory_char_limit`, `memory.user_char_limit`).
- **Copied MIT code keeps its notice.** Record copyright, licence, source repository and commit in `NOTICE.md`.
- **Fixtures here are synthetic.** Test sets built from real conversations live outside this repo.
- **Decisions are in `docs/adr/`, tickets in `.scratch/`.** Both are local working files, kept out of the repository. Read the decisions that touch your area; flag a conflict instead of overriding it.

## Agent skills

### Issue tracker

Issues and specs are local markdown files under `.scratch/<feature>/`. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default triage roles, each label equal to its name. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
