# Contributing

Thanks for your interest in improving git-repo-manager.

## Development setup

```sh
python -m pip install pytest
python -m pytest tests/
```

- Python 3.9+, standard library only for anything under `scripts/`.
- Tests create throwaway git repositories in the system temp directory; they never touch your real repositories.
- **Scripts always emit UTF-8**: `repo_context.py` and `atomic_helper.py` reconfigure
  stdout/stderr to UTF-8 before printing. Keep it that way — a plain `print()` of
  non-ASCII text uses the console code page (cp1252 on an English-locale Windows)
  and raises `UnicodeEncodeError`.

## Ground rules

- **Scripts stay read-only where promised**: `repo_context.py` must never modify the repository.
- **No destructive git commands** in scripts or documented workflows (`reset --hard`, `clean -fd`, `push --force`, `--no-verify`, …). Anything risky requires explicit user consent in the skill's docs.
- **Docs and code stay in sync**: `SKILL.md` references `references/*.md` for rules; if you change a rule, update both the reference and any duplicate mention.
- **Every new script behavior gets a test** in `tests/`.

## Pull requests

1. Open an issue first for large changes so the design can be discussed.
2. Keep each PR focused on one concern.
3. Make sure `python -m pytest tests/` passes locally.
4. Update `CHANGELOG.md` under an `Unreleased` section.

## Reporting bugs

Include the script name, the exact command you ran, its JSON output (redact anything sensitive), your OS, Python version, and Git version.
