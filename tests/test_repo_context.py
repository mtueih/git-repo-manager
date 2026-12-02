"""Tests for repo_context.py: status parsing, diffs, detection helpers."""

import json

from conftest import load_script_module, parse_json, run_git, run_script

ctx = load_script_module("repo_context")


def collect(repo, *extra):
    result = run_script("repo_context.py", "--repo", str(repo), *extra)
    return parse_json(result)


def commit_all(repo, message):
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-m", message)


class TestRepoNotGit:
    def test_error_payload_and_exit_code(self, tmp_path):
        result = run_script("repo_context.py", "--repo", str(tmp_path))
        assert result.returncode == 1
        payload = json.loads(result.stdout)
        assert payload["error"] == "not a git repository"


class TestStatusClassification:
    def test_staged_unstaged_untracked(self, repo):
        (repo / "new.txt").write_text("untracked\n", encoding="utf-8")
        (repo / "README.md").write_text("# edited\n", encoding="utf-8")
        run_git(repo, "add", "README.md")
        (repo / "README.md").write_text("# edited again\n", encoding="utf-8")

        payload = collect(repo)
        staged = payload["status"]["staged"]
        unstaged = payload["status"]["unstaged"]
        assert [(e["status"], e["path"]) for e in staged] == [("M", "README.md")]
        assert [(e["status"], e["path"]) for e in unstaged] == [("M", "README.md")]
        assert payload["status"]["untracked"] == ["new.txt"]

    def test_rename_emits_from_to_pair(self, repo):
        run_git(repo, "mv", "README.md", "README-EN.md")
        payload = collect(repo)
        rename = [e for e in payload["status"]["staged"] if e["status"] == "R"]
        assert rename and rename[0]["path"]["to"] == "README-EN.md"
        assert rename[0]["path"]["from"] == "README.md"

    def test_chinese_filename_survives(self, repo):
        (repo / "中文文件.md").write_text("内容\n", encoding="utf-8")
        payload = collect(repo)
        assert "中文文件.md" in payload["status"]["untracked"]
        details = {d["path"]: d for d in payload["untracked_details"]}
        assert details["中文文件.md"]["lines"] == 1


class TestUntrackedDetails:
    def test_sensitive_env_flagged_example_not_flagged(self, repo):
        (repo / ".env").write_text("API_KEY=abc\n", encoding="utf-8")
        (repo / ".env.example").write_text("API_KEY=\n", encoding="utf-8")
        payload = collect(repo)
        details = {d["path"]: d for d in payload["untracked_details"]}
        assert details[".env"]["sensitive_rule"] is not None
        assert details[".env.example"]["sensitive_rule"] is None

    def test_private_key_patterns_flagged(self, repo):
        (repo / "id_rsa").write_text("PRIVATE\n", encoding="utf-8")
        (repo / "server.pem").write_text("x\n", encoding="utf-8")
        payload = collect(repo)
        details = {d["path"]: d for d in payload["untracked_details"]}
        assert details["id_rsa"]["sensitive_rule"] is not None
        assert details["server.pem"]["sensitive_rule"] is not None


class TestDiffHandling:
    def test_diff_split_per_file(self, repo):
        # git diff only reports tracked changes; commit first, then modify.
        (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
        (repo / "b.py").write_text("y = 2\n", encoding="utf-8")
        run_git(repo, "add", "-A")
        run_git(repo, "commit", "-m", "feat: add a and b")
        (repo / "a.py").write_text("x = 2\n", encoding="utf-8")
        (repo / "b.py").write_text("y = 3\n", encoding="utf-8")
        payload = collect(repo)
        paths = [f["path"] for f in payload["diff_unstaged"]["files"]]
        assert sorted(paths) == ["a.py", "b.py"]
        for section in payload["diff_unstaged"]["files"]:
            assert section["diff"].startswith("diff --git ")
            assert section["truncated"] is False

    def test_per_file_limit_truncates(self, repo):
        (repo / "big.py").write_text("x = 0\n", encoding="utf-8")
        run_git(repo, "add", "-A")
        run_git(repo, "commit", "-m", "feat: add big")
        (repo / "big.py").write_text(
            "".join(f"line_{i} = {i}\n" for i in range(500)), encoding="utf-8"
        )
        payload = collect(repo, "--diff-limit", "500")
        section = payload["diff_unstaged"]["files"][0]
        assert section["truncated"] is True
        assert "TRUNCATED by repo_context.py" in section["diff"]
        assert section["path"] in payload["diff_unstaged"]["truncated_files"]

    def test_no_diff_flag_skips_diffs(self, repo):
        (repo / "x.py").write_text("x\n", encoding="utf-8")
        run_git(repo, "add", "-A")
        run_git(repo, "commit", "-m", "feat: add x")
        (repo / "x.py").write_text("x\ny\n", encoding="utf-8")
        payload = collect(repo, "--no-diff")
        assert payload["diff_unstaged"] is None
        assert payload["diff_staged"] is None
        assert payload["diff_stat"] is not None  # stat is independent
        assert "x.py" in payload["diff_stat"]


class TestCommitsSinceTag:
    def test_types_classified_after_tag(self, repo):
        run_git(repo, "tag", "v0.0.1")
        (repo / "f.py").write_text("f\n", encoding="utf-8")
        commit_all(repo, "feat: add f")
        (repo / "g.py").write_text("g\n", encoding="utf-8")
        commit_all(repo, "fix: repair g")
        payload = collect(repo)
        since = payload["commits_since_last_tag"]
        assert since["base_tag"] == "v0.0.1"
        assert since["count"] == 2
        assert since["types"] == {"feat": 1, "fix": 1}

    def test_breaking_change_in_body_detected(self, repo):
        run_git(repo, "tag", "v0.0.1")
        (repo / "h.py").write_text("h\n", encoding="utf-8")
        run_git(repo, "add", "-A")
        run_git(
            repo,
            "commit",
            "-m",
            "refactor: drop legacy api",
            "-m",
            "BREAKING CHANGE: legacy api removed",
        )
        payload = collect(repo)
        since = payload["commits_since_last_tag"]
        assert since["breaking_subjects"] == ["refactor: drop legacy api"]

    def test_non_conventional_subject_listed(self, repo):
        (repo / "n.py").write_text("n\n", encoding="utf-8")
        commit_all(repo, "random work without convention")
        payload = collect(repo)
        since = payload["commits_since_last_tag"]
        assert since["base_tag"] is None
        assert since["non_conventional_subjects"] == ["random work without convention"]


class TestDetectionHelpers:
    def test_version_files_detected(self, repo):
        (repo / "package.json").write_text('{"version": "1.0.0"}\n', encoding="utf-8")
        (repo / "lib.csproj").write_text("<Project />\n", encoding="utf-8")
        payload = collect(repo, "--no-diff")
        assert payload["version_files"] == ["lib.csproj", "package.json"]

    def test_gitignore_content_collected(self, repo):
        (repo / ".gitignore").write_text("node_modules/\n", encoding="utf-8")
        payload = collect(repo, "--no-diff")
        assert payload["gitignore"]["exists"] is True
        assert "node_modules/" in payload["gitignore"]["content"]

    def test_pre_commit_hook_reported(self, repo):
        hook = repo / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        payload = collect(repo, "--no-diff")
        assert payload["hooks"]["pre_commit"] is True
        assert "pre-commit" in payload["hooks"]["enabled_hooks"]

    def test_ide_dir_tracking_states(self, repo):
        idea = repo / ".idea"
        idea.mkdir()
        (idea / "workspace.xml").write_text("<workspace/>\n", encoding="utf-8")
        payload = collect(repo, "--no-diff")
        entry = {e["dir"]: e for e in payload["ide_dirs"]}[".idea"]
        assert entry["tracked_now"] == 0
        assert entry["ever_committed"] is False

        commit_all(repo, "chore: track .idea")
        payload = collect(repo, "--no-diff")
        entry = {e["dir"]: e for e in payload["ide_dirs"]}[".idea"]
        assert entry["tracked_now"] == 1
        assert entry["ever_committed"] is True

    def test_language_samples_include_commit_bodies_and_docs(self, repo):
        (repo / "README.md").write_text(
            "# 项目说明\n这是文档。\n", encoding="utf-8"
        )
        commit_all(repo, "docs: update readme")
        payload = collect(repo, "--no-diff")
        samples = payload["language_samples"]
        assert any("docs: update readme" in b for b in samples["commit_bodies"])
        assert samples["doc_samples"][0]["path"] == "README.md"
        assert "项目说明" in samples["doc_samples"][0]["content"]


class TestNonAsciiOutputEncoding:
    """Regression tests: scripts must emit UTF-8 regardless of console code page.

    On an English-locale Windows runner the standard streams default to
    cp1252, which cannot encode CJK text or non-ASCII paths.  Printing the
    JSON payload there used to abort with UnicodeEncodeError.
    """

    def test_chinese_output_survives_cp1252_console(self, repo):
        (repo / "中文文件.md").write_text("内容\n", encoding="utf-8")
        result = run_script(
            "repo_context.py",
            "--repo",
            str(repo),
            "--no-diff",
            env={"PYTHONIOENCODING": "cp1252"},
        )
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert "中文文件.md" in payload["status"]["untracked"]

    def test_chinese_doc_content_survives_cp1252_console(self, repo):
        (repo / "README.md").write_text("# 项目说明\n这是文档。\n", encoding="utf-8")
        result = run_script(
            "repo_context.py",
            "--repo",
            str(repo),
            "--no-diff",
            env={"PYTHONIOENCODING": "cp1252"},
        )
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert "项目说明" in payload["language_samples"]["doc_samples"][0]["content"]

    def test_helper_output_survives_cp1252_console(self, repo):
        target = repo / "中文.txt"
        target.write_text("内容\n", encoding="utf-8")
        result = run_script(
            "atomic_helper.py",
            "snapshot",
            str(target),
            env={"PYTHONIOENCODING": "cp1252"},
        )
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["file"] == str(target)


class TestSplitDiffByFile:
    def test_splits_two_files(self):
        diff = (
            "diff --git a/a.txt b/a.txt\nindex 1..2\n--- a/a.txt\n+++ b/a.txt\n"
            "@@ -1 +1 @@\n-x\n+y\n"
            "diff --git a/b.txt b/b.txt\nindex 3..4\n--- a/b.txt\n+++ b/b.txt\n"
            "@@ -1 +1 @@\n-p\n+q\n"
        )
        sections = ctx.split_diff_by_file(diff)
        assert [p for p, _ in sections] == ["a.txt", "b.txt"]
        assert sections[0][1].count("diff --git") == 1

    def test_empty_diff(self):
        assert ctx.split_diff_by_file("") == []
        assert ctx.split_diff_by_file(None) == []
