#!/usr/bin/env python3
"""Mechanical task directories and source fingerprints; no reading-state decisions.

Run in the target Git repository after permission. New tasks also ensure
local Git exclusion, as do snapshot updates. Check is read-only.
"""
import argparse
import hashlib
import json
import re
import subprocess
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def repository():
    root = Path(git(Path.cwd(), "rev-parse", "--show-toplevel")).resolve()
    # Quiet rev-parse also supports repositories with no first commit.
    head = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "--quiet", "HEAD"],
                          text=True, capture_output=True)
    if head.returncode not in (0, 1):
        raise RuntimeError(head.stderr)
    if head.returncode == 0:
        branch = git(root, "rev-parse", "--abbrev-ref", "HEAD")
    else:
        branch = git(root, "symbolic-ref", "--short", "HEAD")
    return root, {"root": str(root), "branch": branch, "head": head.stdout.strip() or None}


def ensure_local_storage(root):
    """Never put private progress in tracked files or a redirected directory."""
    if (root / ".source-compass").is_symlink() or git(root, "ls-files", "--", ".source-compass"):
        raise ValueError("task storage is tracked or redirected")
    exclude = root / git(root, "rev-parse", "--git-path", "info/exclude")
    if exclude.is_symlink() or exclude.parent.is_symlink():
        raise ValueError("local Git exclusion is redirected")
    rule = b"/.source-compass/"
    existing = exclude.read_bytes() if exclude.exists() else b""
    if rule not in existing.splitlines():
        with exclude.open("ab") as stream:
            if existing and not existing.endswith(b"\n"):
                stream.write(b"\n")
            stream.write(rule + b"\n")
    git(root, "check-ignore", ".source-compass/probe")


def task_path(root, name):
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*-\d{4}-\d{2}-\d{2}(?:-\d{2,})?", name):
        raise ValueError("task must be slug-YYYY-MM-DD[-NN]")
    path = root / ".source-compass" / name
    if path.resolve() != path:
        raise ValueError("task storage must not be a symlink")
    return path


def digest(root, relative):
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError("source path must be repository-relative: " + relative)
    absolute = root / path
    if not absolute.resolve().is_relative_to(root):
        raise ValueError("source escapes repository: " + relative)
    return hashlib.sha256(absolute.read_bytes()).hexdigest()


def new_task(root, slug):
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise ValueError("slug must use lowercase ASCII words, digits and hyphens")
    # Never overwrite, including two same-day tasks with the same slug.
    ensure_local_storage(root)
    stem = slug + "-" + date.today().isoformat()
    number = 1
    while True:
        name = stem if number == 1 else f"{stem}-{number:02d}"
        path = task_path(root, name)
        try:
            path.mkdir(parents=True)
            return {"task": name, "path": str(path)}
        except FileExistsError:
            number += 1


def save_snapshot(root, repo, snapshot, saved, args):
    if not args.files and not args.remove:
        raise ValueError("specify reviewed files or --remove")
    ensure_local_storage(root)
    # Merge only explicitly reviewed files. Never bless unread changed files.
    files = dict(saved["files"]) if saved else {}
    for relative in args.remove:
        del files[relative]
    for relative in args.files:
        files[relative] = digest(root, relative)
    result = {"repository": repo, "files": files}
    with NamedTemporaryFile(mode="w", dir=snapshot.parent, delete=False) as temporary:
        json.dump(result, temporary, ensure_ascii=False, indent=2)
        temporary.write("\n")
    Path(temporary.name).replace(snapshot)
    return result


def run(args):
    root, repo = repository()
    if args.command == "new":
        return new_task(root, args.slug)

    path = task_path(root, args.task)
    snapshot = path / "snapshot.json"
    if not path.is_dir():
        raise ValueError("task does not exist: " + args.task)
    if snapshot.is_symlink() or (path / "progress.md").is_symlink():
        raise ValueError("task files must not be symlinks")
    try:
        saved = json.loads(snapshot.read_text())
    except FileNotFoundError:
        saved = None
    except json.JSONDecodeError as error:
        raise ValueError(f"invalid snapshot: {snapshot}: {error}") from error
    if saved is not None and saved["repository"]["root"] != str(root):
        raise ValueError("repository root differs; confirm task identity before relocation")
    if args.command == "snapshot":
        return save_snapshot(root, repo, snapshot, saved, args)

    if saved is None:
        raise ValueError("no snapshot; cannot claim source is unchanged")
    result = {"saved_repository": saved["repository"], "repository": repo,
              "unchanged": [], "changed": [], "missing": []}
    for relative, old in saved["files"].items():
        try:
            current = digest(root, relative)
        except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
            result["missing"].append(relative)
            continue
        result["unchanged" if current == old else "changed"].append(relative)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("new").add_argument("slug")
    snapshot = commands.add_parser("snapshot")
    snapshot.add_argument("task")
    snapshot.add_argument("files", nargs="*")
    snapshot.add_argument("--remove", action="append", default=[], metavar="OLD_PATH")
    commands.add_parser("check").add_argument("task")
    print(json.dumps(run(parser.parse_args()), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
