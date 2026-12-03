"""Tests for atomic_helper.py: all subcommands plus failure paths."""

import json
import shutil
from pathlib import Path

from conftest import parse_json, run_git, run_script


def write(repo, name, text):
    path = repo / name
    path.write_text(text, encoding="utf-8")
    return path


class TestSnapshotVerify:
    def test_snapshot_then_verify_match(self, repo):
        target = write(repo, "file.txt", "hello\n")
        snap = parse_json(run_script("atomic_helper.py", "snapshot", str(target)))
        assert snap["action"] == "snapshot"
        verify = parse_json(
            run_script("atomic_helper.py", "verify", str(target), snap["snapshot"])
        )
        assert verify["match"] is True

    def test_verify_mismatch(self, repo):
        target = write(repo, "file.txt", "hello\n")
        snap = parse_json(run_script("atomic_helper.py", "snapshot", str(target)))
        target.write_text("changed\n", encoding="utf-8")
        verify = parse_json(
            run_script("atomic_helper.py", "verify", str(target), snap["snapshot"])
        )
        assert verify["match"] is False


class TestRecord:
    def test_naming_contains_basename_group_and_timestamp(self, repo):
        target = write(repo, "file.txt", "content\n")
        out = parse_json(
            run_script("atomic_helper.py", "record", str(target), "2")
        )
        name = Path(out["state_file"]).name
        assert name.startswith("file.txt.group02.")
        assert name.endswith(".state")
        assert Path(out["state_file"]).read_text(encoding="utf-8") == "content\n"

    def test_rejects_group_index_below_one(self, repo):
        target = write(repo, "file.txt", "content\n")
        result = run_script("atomic_helper.py", "record", str(target), "0")
        assert result.returncode == 1
        assert "group index" in json.loads(result.stdout)["error"]

    def test_dir_option_reuses_directory(self, repo):
        target = write(repo, "file.txt", "v1\n")
        out = parse_json(
            run_script("atomic_helper.py", "record", str(target), "1")
        )
        state_dir = out["tempdir"]
        out2 = parse_json(
            run_script(
                "atomic_helper.py", "record", str(target), "2", "--dir", state_dir
            )
        )
        assert out2["tempdir"] == state_dir
        assert out2["state_file"] != out["state_file"]


class TestRestore:
    def test_restore_tracked_file_from_head(self, repo):
        target = write(repo, "file.txt", "original\n")
        run_git(repo, "add", "-A")
        run_git(repo, "commit", "-m", "feat: add file")
        target.write_text("dirty\n", encoding="utf-8")
        out = parse_json(run_script("atomic_helper.py", "restore", str(target)))
        assert out["restored_from"] == "HEAD:file.txt"
        assert target.read_text(encoding="utf-8") == "original\n"

    def test_restore_untracked_fails_without_from(self, repo):
        target = write(repo, "new.txt", "untracked\n")
        result = run_script("atomic_helper.py", "restore", str(target))
        assert result.returncode == 1
        assert "--from" in json.loads(result.stdout)["error"]

    def test_restore_untracked_from_snapshot(self, repo):
        target = write(repo, "new.txt", "untracked\n")
        snap = parse_json(run_script("atomic_helper.py", "snapshot", str(target)))
        target.write_text("damaged\n", encoding="utf-8")
        out = parse_json(
            run_script(
                "atomic_helper.py", "restore", str(target), "--from", snap["snapshot"]
            )
        )
        assert out["restored_from"] == snap["snapshot"]
        assert target.read_text(encoding="utf-8") == "untracked\n"


class TestApply:
    def test_apply_creates_backup_and_writes_state(self, repo):
        target = write(repo, "file.txt", "current\n")
        state = repo / "state.state"
        state.write_text("new-content\n", encoding="utf-8")
        out = parse_json(
            run_script("atomic_helper.py", "apply", str(target), str(state))
        )
        assert out["action"] == "apply"
        assert target.read_text(encoding="utf-8") == "new-content\n"
        backup = Path(out["backup"])
        assert backup.is_file()
        assert backup.read_text(encoding="utf-8") == "current\n"
        # Backup can undo a mistaken apply.
        target.write_bytes(backup.read_bytes())
        assert target.read_text(encoding="utf-8") == "current\n"

    def test_missing_state_file_fails(self, repo):
        target = write(repo, "file.txt", "x\n")
        result = run_script(
            "atomic_helper.py", "apply", str(target), str(repo / "absent.state")
        )
        assert result.returncode == 1


class TestPreview:
    def _states(self, repo, target, *contents):
        states = []
        for index, text in enumerate(contents, start=1):
            target.write_text(text, encoding="utf-8")
            out = parse_json(
                run_script(
                    "atomic_helper.py", "record", str(target), str(index),
                    "--dir", str(repo / "states"),
                )
            )
            states.append(out["state_file"])
        return states

    def test_preview_match(self, repo):
        target = write(repo, "file.txt", "v0\n")
        run_git(repo, "add", "-A")
        run_git(repo, "commit", "-m", "feat: add file")
        target.write_text("v0\nv1\nv2\n", encoding="utf-8")
        states = self._states(repo, target, "v0\nv1\n", "v0\nv1\nv2\n")
        result = run_script("atomic_helper.py", "preview", str(target), *states)
        assert result.returncode == 0
        out = json.loads(result.stdout)
        assert out["match"] is True
        assert all(c["ok"] for c in out["checks"])

    def test_preview_final_mismatch_exits_2(self, repo):
        target = write(repo, "file.txt", "v0\n")
        run_git(repo, "add", "-A")
        run_git(repo, "commit", "-m", "feat: add file")
        target.write_text("v0\nv1\n", encoding="utf-8")
        wrong = repo / "wrong.state"
        wrong.write_text("WRONG\n", encoding="utf-8")
        result = run_script("atomic_helper.py", "preview", str(target), str(wrong))
        assert result.returncode == 2
        out = json.loads(result.stdout)
        assert out["match"] is False
        failed = [c["check"] for c in out["checks"] if not c["ok"]]
        assert "final_matches_original" in failed

    def test_preview_duplicate_states_rejected(self, repo):
        target = write(repo, "file.txt", "v0\n")
        run_git(repo, "add", "-A")
        run_git(repo, "commit", "-m", "feat: add file")
        target.write_text("v0\nv1\n", encoding="utf-8")
        states = self._states(repo, target, "v0\nv1\n", "v0\nv1\n")
        result = run_script("atomic_helper.py", "preview", str(target), *states)
        assert result.returncode == 2
        out = json.loads(result.stdout)
        failed = [c["check"] for c in out["checks"] if not c["ok"]]
        assert "states_distinct" in failed

    def test_preview_state_equal_to_head_rejected(self, repo):
        target = write(repo, "file.txt", "v0\n")
        run_git(repo, "add", "-A")
        run_git(repo, "commit", "-m", "feat: add file")
        target.write_text("v0\nv1\n", encoding="utf-8")
        # First state equals HEAD content: that group changes nothing.
        states = self._states(repo, target, "v0\n", "v0\nv1\n")
        result = run_script("atomic_helper.py", "preview", str(target), *states)
        assert result.returncode == 2
        out = json.loads(result.stdout)
        failed = [c["check"] for c in out["checks"] if not c["ok"]]
        assert "states_differ_from_head" in failed


class TestClean:
    def test_cleans_prefixed_dir(self, repo):
        victim = repo / "git-repo-manager-test-abc"
        victim.mkdir()
        (victim / "junk.txt").write_text("x", encoding="utf-8")
        out = parse_json(run_script("atomic_helper.py", "clean", str(victim)))
        assert out["deleted"] is True
        assert not victim.exists()

    def test_refuses_dir_without_prefix(self, repo):
        # Inside the system temp but not created by this tool.
        victim = repo / "random-dir"
        victim.mkdir()
        result = run_script("atomic_helper.py", "clean", str(victim))
        assert result.returncode == 1
        assert "refusing" in json.loads(result.stdout)["error"]
        assert victim.exists()

    def test_refuses_system_temp_itself(self, repo):
        import tempfile

        result = run_script("atomic_helper.py", "clean", tempfile.gettempdir())
        assert result.returncode == 1

    def test_refuses_symlink_bypass(self, tmp_path):
        """A symlink whose *name* lacks the prefix but whose target sits in
        the system temp must be refused: the prefix check gates on the
        caller-supplied path, not the resolved target.
        """
        import os
        import tempfile

        system_temp = Path(tempfile.gettempdir())
        target = system_temp / "git-repo-manager-symtest-target"
        link = system_temp / "my-symtest-link"
        target.mkdir(exist_ok=True)
        (target / "junk.txt").write_text("x", encoding="utf-8")
        if link.exists() or link.is_symlink():
            link.unlink()
        os.symlink(target, link, target_is_directory=True)
        try:
            # The link's own name carries no TEMP_PREFIX -> refused, even
            # though it resolves into the system temp at a prefixed dir.
            result = run_script("atomic_helper.py", "clean", str(link))
            assert result.returncode == 1
            assert "refusing" in json.loads(result.stdout)["error"]
            # The target must survive.
            assert target.exists()
            assert (target / "junk.txt").exists()

            # Deleting the target directly (prefixed name, inside system
            # temp) is allowed and works.
            ok = parse_json(run_script("atomic_helper.py", "clean", str(target)))
            assert ok["deleted"] is True
            assert not target.exists()
            # The now-dangling symlink still exists on disk but points at
            # nothing; clean it up ourselves.
            assert os.path.islink(link)
        finally:
            if link.exists() or link.is_symlink():
                link.unlink()
            if target.exists():
                shutil.rmtree(target)
