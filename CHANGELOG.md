# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Unreleased changes are promoted to a dated section on release; the SKILL.md
`version` field tracks the next release candidate.

## [Unreleased]

## [0.1.1] - 2026-12-03

### Fixed

- **Non-ASCII output no longer crashes on Windows**: `repo_context.py` and
  `atomic_helper.py` now force UTF-8 on stdout/stderr. Previously they printed
  the JSON payload through the system ANSI code page (cp1252 on an
  English-locale Windows), so any CJK text or non-ASCII path aborted the
  script with `UnicodeEncodeError` and exit code 1. Regression tests cover
  this (`tests/test_repo_context.py::TestNonAsciiOutputEncoding`), bringing
  the suite to 39 tests.

### Changed

- CI matrix keeps Python 3.9–3.12 but runs 3.9 on `ubuntu-24.04`: the
  end-of-life 3.9 has no build for `ubuntu-latest` (now 26.04).
- `actions/checkout` and `actions/setup-python` upgraded to v6 (Node 24).

## [0.1.0] - 2026-12-02

### Added

- **Smart atomic commits**: four-stage change grouping (initial → basic → logical → commit)
  producing one-conventional-type-per-commit atomic commits, with Conventional Commits
  message generation and commit-language detection.
- **Branch management**: main-branch detection, destructive-change classification, and
  target-branch decision rules.
- **Tag management**: Semantic Versioning guidance, version-bump decisions based on
  commit types since the last tag, and version-file detection.
- `scripts/repo_context.py`: read-only repository fact collector — status parsing
  (rename/copy, non-ASCII paths), per-file diffs with `--diff-limit` / `--no-diff`,
  untracked-file details with sensitive-filename detection, commit classification since
  the last tag, language samples (commit bodies, docs, comments), `.gitignore` content,
  hooks status, version-file and IDE-directory detection.
- `scripts/atomic_helper.py`: atomic-commit helper with `snapshot`, `restore`
  (`--from <snapshot>` for untracked files), `record`, `apply` (auto-backup),
  `verify`, `preview` (three safety checks, exit code 2 on mismatch), and `clean`.
- Full reference documentation under `references/` (change analysis, grouping,
  commit messages, atomic commits, branch management, tag management).
- Test suite (36 tests as of v0.1.0 release) and GitHub Actions CI (Windows + Ubuntu, Python 3.9–3.12).
