#!/usr/bin/env python3
"""原子化提交的临时文件辅助工具。

提供 snapshot / restore / apply / record / verify / preview / clean 七个子命令。
preview 仅在临时副本上演练，绝不修改真实文件。
"""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CHUNK_SIZE = 65536
TEMP_PREFIX = "git-repo-manager"


def sha256(path):
    """Compute SHA-256 of a file."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(content):
    """Compute SHA-256 of bytes."""
    return hashlib.sha256(content).hexdigest()


def emit(payload):
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def fail(message, code=1):
    emit({"error": message})
    sys.exit(code)


def resolve_repo(file_path):
    """Find repository root and the file's relative path within it."""
    path = Path(file_path).resolve()
    try:
        result = subprocess.run(
            ["git", "-C", str(path.parent), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError:
        fail("git executable not found")
    if result.returncode != 0:
        fail(f"not a git repository: {path}")
    root = Path(result.stdout.strip())
    try:
        rel = path.relative_to(root).as_posix()
    except ValueError:
        fail(f"file is outside repository root: {path}")
    return root, rel


def head_bytes(root, rel):
    """Read file content from HEAD."""
    result = subprocess.run(
        ["git", "show", f"HEAD:{rel}"],
        cwd=root,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        fail(
            f"cannot read HEAD:{rel} (file may be untracked or newly added). "
            "Use 'restore <file> --from <snapshot>' to restore it from a snapshot."
        )
    return result.stdout


def new_tempdir(kind):
    return Path(tempfile.mkdtemp(prefix=f"{TEMP_PREFIX}-{kind}-"))


def cmd_snapshot(args):
    # Preserve the caller's original file path string for output; resolve
    # only for the is_file() check.  On Windows, resolve() case-normalises
    # an existing path, so two calls would emit different strings.
    path = Path(args.file)
    if not path.is_file():
        fail(f"file not found: {path}")
    tempdir = new_tempdir("snapshot")
    target = tempdir / "target.original"
    shutil.copy2(path, target)
    emit(
        {
            "action": "snapshot",
            "file": args.file,
            "snapshot": str(target),
            "tempdir": str(tempdir),
            "sha256": sha256(target),
            "note": "Snapshot saved. Use this path with verify/preview/restore --from.",
        }
    )


def cmd_restore(args):
    path = Path(args.file).resolve()
    if args.source:
        # Preserve the caller's original path string for output: on Windows,
        # Path.resolve() case-normalises an existing file, so the emitted
        # "restored_from" would differ byte-for-byte from the "snapshot"
        # string that cmd_snapshot emitted earlier.  Resolve only for the
        # is_file() check and read.
        source_desc = args.source
        snapshot = Path(args.source)
        if not snapshot.is_file():
            fail(f"snapshot not found: {snapshot}")
        content = snapshot.read_bytes()
    else:
        root, rel = resolve_repo(args.file)
        path = (root / rel).resolve()
        content = head_bytes(root, rel)
        source_desc = f"HEAD:{rel}"
    path.write_bytes(content)
    emit(
        {
            "action": "restore",
            "file": str(path),
            "restored_from": source_desc,
            "sha256": sha256(path),
        }
    )


def cmd_apply(args):
    state = Path(args.state_file)
    if not state.is_file():
        fail(f"state file not found: {state}")
    path = Path(args.file)
    if not path.is_file():
        fail(f"target file not found: {path}")

    # Safety: back up the current content before overwriting, so a mistaken
    # apply can always be undone without relying on an earlier snapshot.
    backup = None
    if not args.no_backup:
        backupdir = new_tempdir("backup")
        backup = backupdir / "target.before-apply"
        shutil.copy2(path, backup)

    shutil.copy2(state, path)
    payload = {
        "action": "apply",
        "file": args.file,
        "state_file": args.state_file,
        "sha256": sha256(path),
    }
    if backup:
        payload["backup"] = str(backup)
        payload["backup_sha256"] = sha256(backup)
        payload["note"] = "Previous content backed up; restore it if this apply was wrong."
    emit(payload)


def cmd_record(args):
    """Save the file's current content as a numbered state file."""
    path = Path(args.file)
    if not path.is_file():
        fail(f"file not found: {path}")
    if args.group_index < 1:
        fail("group index must be >= 1")

    if args.dir:
        # Preserve the caller's original path string for output: on Windows,
        # Path.resolve() case-normalises an existing directory (e.g. C:\Users\foo
        # -> C:\USERS\foo), so two calls to the same --dir would emit different
        # strings and break byte-exact comparisons.  Only resolve internally
        # for the mkdir check.
        tempdir = Path(args.dir)
        resolved = tempdir.resolve()
        resolved.mkdir(parents=True, exist_ok=True)
        # Report the original path, not the resolved one, so the string is
        # stable across calls.
        emit_dir = args.dir
    else:
        tempdir = new_tempdir("state")
        emit_dir = str(tempdir)

    timestamp = time.strftime("%Y%m%d-%H%M%S")
    stem = path.name
    state = tempdir / f"{stem}.group{args.group_index:02d}.{timestamp}.state"
    if state.exists():
        fail(f"state file already exists: {state}")
    shutil.copy2(path, state)
    emit(
        {
            "action": "record",
            "file": args.file,
            "group_index": args.group_index,
            "state_file": str(state),
            "tempdir": emit_dir,
            "sha256": sha256(state),
        }
    )


def cmd_verify(args):
    path = Path(args.file)
    snapshot = Path(args.snapshot)
    if not path.is_file():
        fail(f"file not found: {path}")
    if not snapshot.is_file():
        fail(f"snapshot not found: {snapshot}")
    file_hash = sha256(path)
    snapshot_hash = sha256(snapshot)
    emit(
        {
            "action": "verify",
            "file": args.file,
            "snapshot": args.snapshot,
            "file_sha256": file_hash,
            "snapshot_sha256": snapshot_hash,
            "match": file_hash == snapshot_hash,
        }
    )


def cmd_preview(args):
    root, rel = resolve_repo(args.file)
    source = root / rel
    if not source.is_file():
        fail(f"file not found: {source}")

    state_files = [Path(p) for p in args.state_files]
    for state in state_files:
        if not state.is_file():
            fail(f"state file not found: {state}")

    tempdir = new_tempdir("preview")
    original = tempdir / "target.original"
    work = tempdir / "target.work"
    shutil.copy2(source, original)
    original_hash = sha256(original)

    head_content = head_bytes(root, rel)
    head_hash = sha256_bytes(head_content)

    checks = []
    failed = []

    def check(name, ok, detail):
        checks.append({"check": name, "ok": ok, "detail": detail})
        if not ok:
            failed.append(name)

    # Check 1: state files are pairwise distinct (a repeated state means a
    # missing, duplicated, or misordered group).
    state_hashes = [sha256(s) for s in state_files]
    distinct = len(set(state_hashes)) == len(state_hashes)
    check(
        "states_distinct",
        distinct,
        (
            "all state files have distinct content"
            if distinct
            else "two or more state files have identical content — a group is "
            "missing or recorded twice; re-record in group order"
        ),
    )

    # Check 2: no state equals the HEAD content (every cumulative state must
    # already include at least one group's change).
    head_collisions = [i + 1 for i, h in enumerate(state_hashes) if h == head_hash]
    check(
        "states_differ_from_head",
        not head_collisions,
        (
            "every state differs from HEAD content"
            if not head_collisions
            else f"state file(s) {head_collisions} equal the HEAD content — "
            "the corresponding group makes no change; re-record it"
        ),
    )

    # Check 3: applying the states in order ends exactly at the original
    # target content.
    steps = [{"state": "restored_from_HEAD", "sha256": head_hash}]
    work.write_bytes(head_content)
    for index, (state, state_hash) in enumerate(zip(state_files, state_hashes), start=1):
        previous_hash = steps[-1]["sha256"]
        shutil.copy2(state, work)
        steps.append(
            {
                "state": str(state),
                "order": index,
                "sha256": state_hash,
                "differs_from_previous": state_hash != previous_hash,
            }
        )
    final_hash = sha256(work)
    final_ok = final_hash == original_hash
    check(
        "final_matches_original",
        final_ok,
        (
            "last applied state equals the original target content"
            if final_ok
            else "MISMATCH: last applied state differs from the original target content"
        ),
    )

    ok = not failed
    emit(
        {
            "action": "preview",
            "file": args.file,
            "tempdir": str(tempdir),
            "original_sha256": original_hash,
            "final_sha256": final_hash,
            "state_count": len(state_files),
            "checks": checks,
            "match": ok,
            "steps": steps,
            "note": (
                "All checks passed on the temporary copy. "
                "Safe to apply to the real file."
                if ok
                else f"FAILED checks: {', '.join(failed)}. "
                "Do NOT apply to the real file. Investigate state files."
            ),
        }
    )
    if not ok:
        sys.exit(2)


def cmd_clean(args):
    """Remove a temp directory created by this tool (prefix-checked).

    Safety model: the *caller-supplied* path must carry the TEMP_PREFIX in
    its own name (checked before resolution), and the *resolved* target must
    live inside the system temp directory.  Both conditions gate the delete.

    Checking the prefix only after resolution is not enough: a symlink named
    without the prefix that points into the system temp at a directory whose
    name *does* carry the prefix would otherwise pass the check and cause
    ``shutil.rmtree`` to follow the link and delete the target.
    """
    original = Path(args.tempdir)
    tempdir = original.resolve()
    system_temp = Path(tempfile.gettempdir()).resolve()
    name_ok = TEMP_PREFIX in original.name
    inside_temp = False
    try:
        tempdir.relative_to(system_temp)
        inside_temp = True
    except ValueError:
        inside_temp = False
    if not name_ok or not inside_temp:
        fail(
            f"refusing to delete '{args.tempdir}': the caller-supplied path "
            f"must contain '{TEMP_PREFIX}-' in its own name, and the "
            f"resolved target must live inside the system temp directory"
        )
    if not tempdir.is_dir():
        fail(f"directory not found: {tempdir}")
    shutil.rmtree(tempdir)
    emit({"action": "clean", "tempdir": str(tempdir), "deleted": True})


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
        description="Atomic-commit temporary-file helper for git-repo-manager."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_snapshot = sub.add_parser("snapshot", help="Save current file content to tempdir.")
    p_snapshot.add_argument("file")
    p_snapshot.set_defaults(func=cmd_snapshot)

    p_restore = sub.add_parser(
        "restore", help="Restore file content from HEAD or from a snapshot."
    )
    p_restore.add_argument("file")
    p_restore.add_argument(
        "--from",
        dest="source",
        metavar="SNAPSHOT",
        help="Restore from a snapshot file instead of HEAD "
        "(needed for untracked / newly added files).",
    )
    p_restore.set_defaults(func=cmd_restore)

    p_apply = sub.add_parser(
        "apply", help="Apply a state file to a target file (backs up current content)."
    )
    p_apply.add_argument("file")
    p_apply.add_argument("state_file")
    p_apply.add_argument(
        "--no-backup",
        action="store_true",
        help="Skip the automatic backup of the current content (not recommended).",
    )
    p_apply.set_defaults(func=cmd_apply)

    p_record = sub.add_parser(
        "record",
        help="Save the file's current content as a numbered state file.",
    )
    p_record.add_argument("file")
    p_record.add_argument(
        "group_index",
        type=int,
        help="1-based index of the commit group this state represents.",
    )
    p_record.add_argument(
        "--dir",
        help="Reuse this directory for state files instead of creating a new one.",
    )
    p_record.set_defaults(func=cmd_record)

    p_verify = sub.add_parser("verify", help="Compare a file against a snapshot.")
    p_verify.add_argument("file")
    p_verify.add_argument("snapshot")
    p_verify.set_defaults(func=cmd_verify)

    p_preview = sub.add_parser(
        "preview", help="Rehearse all states on a temporary copy."
    )
    p_preview.add_argument("file")
    p_preview.add_argument("state_files", nargs="+")
    p_preview.set_defaults(func=cmd_preview)

    p_clean = sub.add_parser(
        "clean", help="Delete a git-repo-manager temp directory."
    )
    p_clean.add_argument("tempdir")
    p_clean.set_defaults(func=cmd_clean)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
