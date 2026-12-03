<div align="right">

**English** | [中文](README.zh-CN.md)

</div>

# git-repo-manager

An agent skill for managing local Git repositories: smart atomic Conventional Commits, branch management, and Semantic Versioning tag management.

## What it does

| Capability | Description |
|------------|-------------|
| **Smart commits** | Analyzes every change down to the string level, then groups changes through four stages (initial → basic → logical → commit) so that each commit contains exactly one Conventional Commits type. Generates commit messages in the language already used by the project. |
| **Branch management** | Classifies commits as destructive or non-destructive; destructive commits are routed to an appropriate non-main branch, non-destructive commits go to the main branch (unless the repository defines its own rules). |
| **Tag management** | Semantic Versioning guidance: picks the next version from the commit types since the last tag, updates version metadata files, and creates annotated tags on the main branch. Never executes unless explicitly asked. |

Two hard rules apply throughout: every step is reported to the user, and the skill aborts and consults the user instead of guessing or running destructive operations.

## Repository layout

```
git-repo-manager/
├── SKILL.md                 # Skill entry point: workflow, constraints, decision tree
├── references/              # Deep-dive criteria, loaded on demand
│   ├── change-analysis.md    #   change meaning, ignore rules, IDE directory handling
│   ├── change-grouping.md    #   the four-stage grouping criteria + report templates
│   ├── commit-message.md     #   Conventional Commits spec + language detection
│   ├── atomic-commit.md      #   atomic split-commit technique & safety checks
│   ├── branch-management.md  #   destructive classification, target branch rules
│   └── tag-management.md     #   semver, version bumping, tag workflow
├── scripts/
│   ├── repo_context.py       #   read-only repository fact collector (JSON output)
│   └── atomic_helper.py      #   snapshot / restore / record / apply / verify / preview / clean
└── tests/                    # pytest suite for both scripts
```

## Requirements

- Git
- Python 3.9+ — scripts use the standard library only, no third-party dependencies
- pytest (only for running the test suite)

## Installation

Copy this directory into your agent's skills folder, for example:

```sh
# OpenCode / similar agent harnesses
cp -r git-repo-manager ~/.config/opencode/skill/
```

Then ask your agent things like *"commit my changes"*, *"analyze what changed"*, *"create a v1.2.0 tag"*, or *"switch to a branch for this refactor"*.

## Usage in a conversation

- **"分析变更"** — runs `repo_context.py`, produces a change list and grouping report. Read-only: nothing is written.
- **"提交"** — after analysis passes, executes the atomic commits group by group, verifying on a temporary copy before touching real files.
- **"打 tag / 发布版本"** — proposes the next semver from `commits_since_last_tag`, updates version files if present, creates the annotated tag on the main branch.

### Script quick reference

```sh
# Collect repository facts (JSON on stdout)
python scripts/repo_context.py [--repo PATH] [--log-count N] [--diff-limit PER_FILE_BYTES] [--no-diff]

# Atomic-commit helpers
python scripts/atomic_helper.py snapshot <file>
python scripts/atomic_helper.py record <file> <group-index> [--dir DIR]
python scripts/atomic_helper.py restore <file> [--from <snapshot>]
python scripts/atomic_helper.py apply <file> <state-file>     # auto-backs up current content
python scripts/atomic_helper.py verify <file> <snapshot>
python scripts/atomic_helper.py preview <file> <state-file>... # exit 2 if any check fails
python scripts/atomic_helper.py clean <tempdir>
```

> `--diff-limit` caps the **per-file** diff byte size (default `20000`); it is not a total-diff limit. Use `--no-diff` to skip diff collection entirely.

## Safety guarantees

- `repo_context.py` is strictly read-only; all git invocations are read queries.
- Destructive commands (`git reset --hard`, `git clean -fd`, `git push --force`, …) are never run automatically.
- Atomic commits must pass `preview` rehearsal on a temporary copy before real files are modified; `apply` keeps an automatic backup.
- Sensitive untracked files (`.env`, private keys, credentials) are flagged and trigger an abort-and-ask flow.
- Commits use `git commit -m` (non-interactive); a rejecting `pre-commit` hook aborts the flow instead of being bypassed.

## Development

```sh
python -m pip install pytest
python -m pytest tests/
```

CI runs the suite on Windows and Ubuntu across Python 3.9–3.12 (`.github/workflows/ci.yml`).
Python 3.9 runs on `ubuntu-24.04` because it is end-of-life and has no build for `ubuntu-latest` (26.04).

## License

[MIT](LICENSE)
