# guarded-auto-skills (plugin folder)

This folder is the Claude Code plugin itself. Full documentation for users — install, what the hooks
do, what is written to disk, how to disable — is in `README.md` one level up, next to
`.claude-plugin/marketplace.json`.

Install (from the folder that contains this repository's `.claude-plugin/marketplace.json`):

```bash
claude plugin install guarded-auto-skills --marketplace ./guarded-auto-skills
```

- `.claude-plugin/plugin.json` — manifest.
- `hooks/hooks.json` — registers `hooks/run_guard.sh` for `SessionStart` (session note and `skills`), `PreToolUse`
  (Bash), `PostToolUse` and `PostToolUseFailure` (Bash) and `UserPromptSubmit` (guard and `hint`).
  Uses fixed shell-form commands: the exported `"$CLAUDE_PLUGIN_ROOT"` is quoted at runtime, not
  inserted into shell source. Event JSON is stdin data for the wrapper, never shell code.
  Missing/invalid root or inaccessible launcher is a hook failure (exit 2 for Bash PreToolUse; exit 1
  for other hooks). See the root README for Claude Code version requirements.
- `hooks/guard/` — the guard.
- `hooks/hint/` — skill hints without a model (`skill_hint.py`, calibrated `threshold.json`); started as
  `run_guard.sh hint` on `UserPromptSubmit`; off by default, on only with `GUARDED_AUTO_SKILLS_HINTS=on`.
- `skills/` — skills loaded automatically.

The tests are not shipped in this folder: they are in `tests/` one level up and run from there with
`python3.11 -B -m unittest discover -s tests -v` (Python 3.11 or newer; a bare `python3` may be older).

Logs and state go to `CLAUDE_PLUGIN_DATA`, never into this folder. Prompt and command text is not
stored, and neither is a plain hash of it: the decision log keeps the length only, and the observation and
refusal records keep HMAC-SHA256 values keyed with `install_key`; the hint hook stores nothing about the prompt.
