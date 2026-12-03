#!/usr/bin/env python3
"""只读采集本地 Git 仓库事实，输出 JSON 供智能提交分析使用。

不修改仓库任何内容。所有 git 命令均为只读查询。
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

VERSION_FILES_EXACT = {
    "package.json",
    "Cargo.toml",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "VERSION",
    "VERSION.txt",
    "version.txt",
    "go.mod",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "gradle.properties",
    "composer.json",
    "Gemfile",
    "deno.json",
    "mix.exs",
    "Info.plist",
}

VERSION_FILES_GLOB = ("*.csproj", "*.fsproj", "*.vbproj", "*.podspec")

IDE_DIRS = (".idea", ".vscode", ".settings", ".history")

MAX_DIFF_BYTES = 200_000
DEFAULT_DIFF_LIMIT = 20_000

# Untracked files whose names suggest credentials / personal data.
SENSITIVE_RULES = (
    (
        re.compile(r"^\.env(?:\.(.+))?$"),
        lambda m: m.group(1) is None
        or m.group(1) not in ("example", "sample", "template", "dist"),
    ),
    (re.compile(r".*\.(pem|key|p12|pfx|jks|keystore|ppk|asc)$", re.I), lambda m: True),
    (re.compile(r"^id_(rsa|dsa|ecdsa|ed25519)(\..*)?$"), lambda m: True),
    (re.compile(r"^\.(netrc|npmrc)$", re.I), lambda m: True),
    (re.compile(r"^(credentials|secrets?)(\..*)?$", re.I), lambda m: True),
)

SKIP_DIRS = {
    ".git", "node_modules", "vendor", "dist", "build", "target",
    "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache",
    ".tox", ".gradle", ".next", ".nuxt", "coverage",
}

SOURCE_EXTENSIONS = {
    ".py", ".ts", ".tsx", ".js", ".jsx", ".rs", ".go", ".java", ".c", ".h",
    ".cpp", ".cc", ".cs", ".rb", ".php", ".sh", ".ps1", ".kt", ".swift",
    ".vue", ".svelte", ".scala", ".lua", ".pl", ".r",
}

COMMENT_PREFIXES = ("#", "//", "--", ";", "*", "/*", "%")

CONVENTIONAL_RE = re.compile(r"^(\w+)(\([^)]*\))?(!)?:\s")

DOC_SAMPLE_BYTES = 1_500
COMMENT_LINES_PER_FILE = 30
MAX_DOC_FILES = 6
MAX_SOURCE_FILES = 10


def git(args, cwd=None):
    """Run a read-only git command and return (returncode, stdout, stderr)."""
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError:
        return 127, "", "git executable not found"
    # Strip only trailing newlines: porcelain status encodes index/worktree
    # state in the first two columns, so leading spaces must be preserved.
    return result.returncode, result.stdout.rstrip("\r\n"), result.stderr.strip()


def truncate(text, max_bytes=MAX_DIFF_BYTES):
    """Truncate text to max_bytes, returning (text, was_truncated)."""
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= max_bytes:
        return text, False
    return (
        encoded[:max_bytes].decode("utf-8", errors="ignore")
        + "\n... [TRUNCATED by repo_context.py]",
        True,
    )


def parse_status(root):
    """Parse NUL-delimited porcelain v1 status into status lists.

    Use -z so paths are never quoted: non-ASCII filenames stay intact and
    renames are emitted as a pair of NUL-terminated fields.
    """
    _, out, _ = git(["status", "--porcelain=v1", "-z", "-uall"], cwd=root)
    staged, unstaged, untracked = [], [], []
    fields = out.split("\0")
    index = 0
    while index < len(fields):
        field = fields[index]
        index += 1
        if len(field) < 4:
            continue
        x, y, path = field[0], field[1], field[3:]
        if x in ("R", "C"):
            # Rename/copy emits the original path as the next field.
            original = fields[index] if index < len(fields) else ""
            index += 1
            path = {"from": original, "to": path}
        if x == "?" and y == "?":
            untracked.append(path)
            continue
        if x not in (" ", "?"):
            staged.append({"status": x, "path": path})
        if y not in (" ", "?"):
            unstaged.append({"status": y, "path": path})
    return {"staged": staged, "unstaged": unstaged, "untracked": untracked}


def sensitive_reason(rel_path):
    """Return the matching rule name if the path looks sensitive, else None."""
    name = Path(rel_path).name
    for pattern, predicate in SENSITIVE_RULES:
        match = pattern.match(name)
        if match and predicate(match):
            return pattern.pattern
    return None


def collect_untracked_details(root, rel_paths):
    """Size / line counts for untracked files plus sensitive-name detection."""
    details = []
    for rel in rel_paths:
        path = root / rel
        entry = {"path": rel, "sensitive_rule": sensitive_reason(rel)}
        if not path.is_file():
            entry["missing"] = True
            details.append(entry)
            continue
        try:
            size = path.stat().st_size
        except OSError:
            entry["missing"] = True
            details.append(entry)
            continue
        entry["bytes"] = size
        if size <= 2_000_000:
            try:
                content = path.read_text(encoding="utf-8", errors="replace")
                entry["lines"] = len(content.splitlines())
                if entry["sensitive_rule"] is None and entry["lines"] <= 40:
                    entry["content_preview"] = truncate(content, 4_000)[0]
            except OSError:
                entry["unreadable"] = True
        else:
            entry["likely_binary_or_large"] = True
        details.append(entry)
    return details


def detect_version_files(root):
    """Detect version metadata files at the repository root."""
    found = set()
    for name in VERSION_FILES_EXACT:
        if (root / name).is_file():
            found.add(name)
    for pattern in VERSION_FILES_GLOB:
        for path in root.glob(pattern):
            if path.is_file():
                found.add(path.relative_to(root).as_posix())
    return sorted(found)


def detect_ide_dirs(root):
    """Report IDE / editor directories with their tracking status.

    Batches the git calls: one ls-files and one log for all candidate dirs.
    """
    present = [name for name in IDE_DIRS if (root / name).is_dir()]
    if not present:
        return []
    pathspec = ["--", *present]

    _, tracked_out, _ = git(["ls-files", "-z", *pathspec], cwd=root)
    tracked_by_dir = {name: [] for name in present}
    for rel in tracked_out.split("\0"):
        if not rel:
            continue
        top = rel.split("/", 1)[0]
        if top in tracked_by_dir:
            tracked_by_dir[top].append(rel)

    # One history scan (capped) answers "ever committed?" for every dir.
    _, log_out, _ = git(
        ["log", "--all", "--name-only", "--pretty=format:%H", "-n", "200", *pathspec],
        cwd=root,
    )
    touched = set()
    for line in log_out.splitlines():
        line = line.strip()
        if not line or re.fullmatch(r"[0-9a-f]{40}", line):
            continue
        top = line.split("/", 1)[0]
        if top in tracked_by_dir:
            touched.add(top)

    return [
        {
            "dir": name,
            "tracked_now": len(tracked_by_dir[name]),
            "ever_committed": name in touched,
            "tracked_files": tracked_by_dir[name][:50],
        }
        for name in present
    ]


def detect_main_branches(root):
    """Detect main branch candidates."""
    _, remote_head, _ = git(
        ["symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"],
        cwd=root,
    )
    _, branches_out, _ = git(["branch", "--format=%(refname:short)"], cwd=root)
    branches = [b.strip() for b in branches_out.splitlines() if b.strip()]
    candidates = [b for b in ("main", "master", "develop") if b in branches]
    return {
        "remote_head": remote_head or None,
        "local_branches": branches,
        "main_candidates": candidates,
    }


def parse_conventional_subject(subject):
    """Classify one commit subject; returns (type, breaking, conventional)."""
    match = CONVENTIONAL_RE.match(subject)
    if not match:
        return None, False, False
    ctype = match.group(1)
    breaking = bool(match.group(3))
    return ctype, breaking, True


def collect_commits_since_tag(root, latest_tag, cap=200):
    """Commits after the latest tag, classified by conventional type.

    Supports the version-bump decision table in tag-management.md directly.
    """
    rng = f"{latest_tag}..HEAD" if latest_tag else "HEAD"
    _, out, _ = git(
        ["log", "-n", str(cap), "--pretty=format:%s%x1f%b%x1e", rng], cwd=root
    )
    entries = []
    for record in out.split("\x1e"):
        record = record.strip("\n")
        if not record.strip():
            continue
        subject, _, body = record.partition("\x1f")
        entries.append((subject.strip(), body))
    types = {}
    non_conventional = []
    breaking = []
    for subject, body in entries:
        if "BREAKING CHANGE" in body or "BREAKING-CHANGE" in body:
            breaking.append(subject)
        ctype, is_breaking, conventional = parse_conventional_subject(subject)
        if not conventional:
            non_conventional.append(subject)
            continue
        if is_breaking and subject not in breaking:
            breaking.append(subject)
        types[ctype] = types.get(ctype, 0) + 1
    return {
        "base_tag": latest_tag,
        "count": len(entries),
        "capped": len(entries) >= cap,
        "types": dict(sorted(types.items())),
        "breaking_subjects": breaking,
        "non_conventional_subjects": non_conventional,
        "subjects": [s for s, _ in entries],
    }


def read_text_sample(path, max_bytes=DOC_SAMPLE_BYTES):
    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    return truncate(content, max_bytes)[0]


def collect_language_samples(root, log_count):
    """Evidence for commit-message language detection (priority 1 and 2).

    Note: comment sampling walks the repo in lexicographic path order and
    caps at 40 source files.  In large, multilingual repos this can bias
    the sample toward whichever language happens to own the alphabetically
    earlier paths.  The caller (commit-language detection) should weigh
    this when the sample skews one language heavily; priority-1 evidence
    (commit bodies / recent subjects) takes precedence over priority-2
    (comments / docs) per commit-message.md.
    """
    _, bodies, _ = git(
        ["log", "-n", str(log_count), "--pretty=format:%B%x1e"], cwd=root
    )
    commit_bodies = [
        r.strip() for r in bodies.split("\x1e") if r.strip()
    ][:log_count]

    doc_candidates = sorted(root.glob("README*")) + sorted(root.glob("CHANGELOG*"))
    doc_candidates += sorted(root.glob("docs/**/*.md"))
    doc_samples = []
    for path in doc_candidates:
        if len(doc_samples) >= MAX_DOC_FILES:
            break
        if not path.is_file():
            continue
        sample = read_text_sample(path)
        if sample is None:
            continue
        doc_samples.append(
            {
                "path": path.relative_to(root).as_posix(),
                "content": sample,
            }
        )

    comment_samples = []
    scanned = 0
    for path in sorted(root.rglob("*")):
        if len(comment_samples) >= MAX_SOURCE_FILES or scanned >= 40:
            break
        if not path.is_file() or path.suffix.lower() not in SOURCE_EXTENSIONS:
            continue
        if SKIP_DIRS & set(path.relative_to(root).parts[:-1]):
            continue
        scanned += 1
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        comments = [
            ln.strip()
            for ln in lines
            if ln.strip().startswith(COMMENT_PREFIXES)
        ][:COMMENT_LINES_PER_FILE]
        if comments:
            comment_samples.append(
                {"path": path.relative_to(root).as_posix(), "comments": comments}
            )

    return {
        "commit_bodies": commit_bodies,
        "doc_samples": doc_samples,
        "comment_samples": comment_samples,
    }


def detect_gitignore(root):
    path = root / ".gitignore"
    if not path.is_file():
        return {"exists": False}
    content = read_text_sample(path, 8_000)
    return {"exists": True, "content": content, "truncated": content is not None
            and path.stat().st_size > 8_000}


def detect_hooks(root):
    """Report enabled git hooks; pre-commit hooks can reject commits."""
    _, hooks_path, _ = git(["config", "--get", "core.hooksPath"], cwd=root)
    if hooks_path:
        hooks_dir = (root / hooks_path).resolve()
        source = f"core.hooksPath={hooks_path}"
    else:
        _, git_dir, _ = git(["rev-parse", "--absolute-git-dir"], cwd=root)
        hooks_dir = (Path(git_dir) / "hooks") if git_dir else None
        source = "core.hooksPath (unset)"
    enabled = []
    if hooks_dir and hooks_dir.is_dir():
        enabled = sorted(
            p.name
            for p in hooks_dir.iterdir()
            if p.is_file() and not p.name.endswith(".sample")
        )
    return {"source": source, "dir": str(hooks_dir) if hooks_dir else None,
            "enabled_hooks": enabled,
            "pre_commit": "pre-commit" in enabled}


_DIFF_HEADER_A = re.compile(r'^diff --git "?a/(.*?)"? "?b/(.*?)"?$')


def split_diff_by_file(diff_text):
    """Split a unified diff into [(path, section)] preserving raw sections."""
    if not diff_text:
        return []
    sections = []
    current_path = None
    current_lines = []
    for line in diff_text.splitlines(keepends=True):
        if line.startswith("diff --git "):
            if current_path is not None:
                sections.append((current_path, "".join(current_lines)))
            match = _DIFF_HEADER_A.match(line.rstrip("\r\n"))
            current_path = match.group(2) if match else line[len("diff --git "):].strip()
            current_lines = [line]
        elif current_path is not None:
            current_lines.append(line)
    if current_path is not None:
        sections.append((current_path, "".join(current_lines)))
    return sections


def collect_diff(root, diff_args, per_file_limit, enabled):
    """Per-file structured diff with a per-file byte cap."""
    if not enabled:
        return None
    _, raw, _ = git(["diff", *diff_args], cwd=root)
    if not raw:
        return None
    files = []
    truncated = []
    for path, section in split_diff_by_file(raw):
        text, was_truncated = truncate(section, per_file_limit)
        if was_truncated:
            truncated.append(path)
        files.append({"path": path, "diff": text, "truncated": was_truncated})
    return {"files": files, "truncated_files": truncated}


def force_utf8_output():
    """Make stdout/stderr UTF-8 so non-ASCII output never raises.

    On Windows the console code page is the default for the standard streams,
    and a code page such as cp1252 cannot encode CJK text or non-ASCII paths.
    Printing the JSON payload would then abort with UnicodeEncodeError.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def main():
    force_utf8_output()
    parser = argparse.ArgumentParser(
        description="Read-only Git repository context collector for git-repo-manager."
    )
    parser.add_argument(
        "--repo", default=".", help="Repository path (default: current directory)."
    )
    parser.add_argument(
        "--log-count",
        type=int,
        default=30,
        help="Number of recent commit subjects to collect (default: 30).",
    )
    parser.add_argument(
        "--diff-limit",
        type=int,
        default=DEFAULT_DIFF_LIMIT,
        help="Per-file diff byte limit (default: %d)." % DEFAULT_DIFF_LIMIT,
    )
    parser.add_argument(
        "--no-diff",
        action="store_true",
        help="Skip diff collection entirely (status only, fastest).",
    )
    args = parser.parse_args()

    repo = Path(args.repo).resolve()
    rc, root_out, err = git(["rev-parse", "--show-toplevel"], cwd=repo)
    if rc != 0:
        print(
            json.dumps(
                {
                    "error": "not a git repository",
                    "path": str(repo),
                    "stderr": err,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        sys.exit(1)

    root = Path(root_out)

    _, current_branch, _ = git(["branch", "--show-current"], cwd=root)
    _, diff_stat, _ = git(["diff", "HEAD", "--stat"], cwd=root)
    _, log_out, _ = git(
        ["log", "-n", str(args.log_count), "--pretty=format:%s"], cwd=root
    )
    _, latest_tag, _ = git(["describe", "--tags", "--abbrev=0"], cwd=root)

    status = parse_status(root)
    diff_unstaged = collect_diff(root, [], args.diff_limit, not args.no_diff)
    diff_staged = collect_diff(
        root, ["--cached"], args.diff_limit, not args.no_diff
    )

    payload = {
        "repo_root": str(root),
        "current_branch": current_branch or None,
        "branch_info": detect_main_branches(root),
        "status": status,
        "untracked_details": collect_untracked_details(
            root, [p for p in status["untracked"] if isinstance(p, str)]
        ),
        "diff_stat": diff_stat or None,
        "diff_unstaged": diff_unstaged,
        "diff_staged": diff_staged,
        "recent_commit_subjects": [
            line for line in log_out.splitlines() if line.strip()
        ],
        "commits_since_last_tag": collect_commits_since_tag(root, latest_tag or None),
        "latest_tag": latest_tag or None,
        "language_samples": collect_language_samples(root, args.log_count),
        "gitignore": detect_gitignore(root),
        "hooks": detect_hooks(root),
        "version_files": detect_version_files(root),
        "ide_dirs": detect_ide_dirs(root),
    }

    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
