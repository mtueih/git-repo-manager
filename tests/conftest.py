"""Shared fixtures: temp git repositories and script runners."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"


def run_git(repo, *args, ok_codes=(0,)):
    result = subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert result.returncode in ok_codes, result.stderr
    return result.stdout


def run_script(name, *args, cwd=None, env=None):
    """Run a script from scripts/; returns the completed process."""
    if env is not None:
        env = {**os.environ, **env}
    return subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / name), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )


def parse_json(result):
    assert result.returncode in (0, 2), result.stderr or result.stdout
    return json.loads(result.stdout)


def load_script_module(name):
    import importlib.util

    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def repo(tmp_path):
    """A fresh git repo on branch main with one conventional commit."""
    run_git(tmp_path, "init", "-b", "main")
    run_git(tmp_path, "config", "user.email", "test@example.com")
    run_git(tmp_path, "config", "user.name", "Test User")
    # Byte-exact comparisons in tests: disable line-ending conversion.
    run_git(tmp_path, "config", "core.autocrlf", "false")
    # Never depend on (or block on) the developer's global signing setup.
    run_git(tmp_path, "config", "commit.gpgSign", "false")
    run_git(tmp_path, "config", "tag.gpgSign", "false")
    (tmp_path / "README.md").write_text("# Test project\n", encoding="utf-8")
    run_git(tmp_path, "add", ".")
    run_git(tmp_path, "commit", "-m", "feat: initial commit")
    return tmp_path
