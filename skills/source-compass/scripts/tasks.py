#!/usr/bin/env python3
"""Mechanical task directories and source fingerprints; no reading-state decisions.

Run in the target Git repository after permission. New tasks also ensure
local Git exclusion. Resume and check are read-only. Save reads Markdown on stdin.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4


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


def publish(path, record):
    # Readers open one file once. A process killed before replace leaves only
    # an unreferenced temporary file; a kill after replace exposes the full step.
    with NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as temp:
        json.dump(record, temp, ensure_ascii=False, indent=2)
        temp.write('\n')
    Path(temp.name).replace(path)


def new_task(root, slug, repo):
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
        except FileExistsError:
            number += 1
            continue
        task_id = uuid4().hex
        initial = {'task_id': task_id, 'revision': task_id + ':' + uuid4().hex, 'repository': repo}
        publish(path / 'state.json', initial)
        return dict(task=name, path=str(path), **initial)


def save_snapshot(root, repo, snapshot, saved, args):
    if args.command == 'snapshot' and not args.files and not args.remove:
        raise ValueError("specify reviewed files or --remove")
    ensure_local_storage(root)
    # Merge only explicitly reviewed files. Never bless unread changed files.
    files = dict(saved["files"]) if saved else {}
    for relative in args.remove:
        del files[relative]
    for relative in args.files:
        files[relative] = digest(root, relative)
    result = {"repository": repo, "files": files}
    if args.command == 'snapshot':
        publish(snapshot, result)
    return result


def run(args):
    root, repo = repository()
    if args.command == "new":
        return new_task(root, args.slug, repo)

    path = task_path(root, args.task)
    if not path.is_dir():
        raise ValueError('task does not exist: ' + args.task)
    if args.command in ('check', 'resume'):
        return operate(root, repo, path, args)

    # Local POSIX directory lock; re-read identity and revision inside it.
    import fcntl
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('task busy') from None
        return operate(root, repo, path, args)
    finally:
        os.close(fd)


def read_task(root, path):
    state = path / 'state.json'
    if state.is_symlink():
        raise ValueError('task files must not be symlinks')
    try:
        record = json.loads(state.read_text(encoding='utf-8'))
        if not record.get('task_id') or not record.get('revision'):
            raise ValueError('invalid task identity')
    except FileNotFoundError:
        record = {}
    except json.JSONDecodeError as error:
        raise ValueError(f'invalid state: {state}: {error}') from error
    if record and record['repository']['root'] != str(root):
        raise ValueError('repository root differs')
    if 'progress' in record:
        return record, record
    return read_unpublished(root, path, record)


def read_unpublished(root, path, record):
    """Read pre-publication snapshots and historical two-file tasks without writing."""
    snapshot = path / 'snapshot.json'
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
    if not record and (path / 'progress.md').is_file():
        progress = (path / 'progress.md').read_text(encoding='utf-8')
        # Legacy files have no identity. Bind approval to this directory and
        # the pair actually inspected, never to a guessed historical commit.
        payload = json.dumps([str(path), progress, saved]).encode()
        record = {'legacy': True, 'progress': progress,
                  'revision': hashlib.sha256(payload).hexdigest()}
    return record, saved


def migrate(root, repo, path, record, saved, revision):
    if not record.get('legacy') or revision != record['revision']:
        raise ValueError('stale or non-legacy task')
    if not record['progress'].strip():
        raise ValueError('empty legacy progress')
    ensure_local_storage(root)
    task_id = uuid4().hex
    result = {'task_id': task_id, 'revision': task_id + ':' + uuid4().hex,
              'mode': 'workspace', 'progress': record['progress'], 'legacy_origin': True,
              'repository': saved['repository'] if saved else repo,
              'files': saved['files'] if saved else {}}
    publish(path / 'state.json', result)
    return result


def operate(root, repo, path, args):
    record, saved = read_task(root, path)
    if args.command == 'migrate':
        return migrate(root, repo, path, record, saved, args.revision)
    snapshot = path / 'snapshot.json'
    if args.command == 'snapshot':
        if not record or 'progress' in record:
            raise ValueError('use migrate or save')
        return save_snapshot(root, repo, snapshot, saved, args)
    if args.command == 'save':
        if (not record.get('task_id') or args.revision != record['revision']
                or not args.revision.startswith(record['task_id'] + ':')):
            raise ValueError('stale task or revision')
        progress = sys.stdin.read()
        if not progress.strip():
            raise ValueError('empty progress')
        # Standalone snapshots have no associated reading step. Only carry
        # forward evidence from a previously published step of this task.
        previous = saved if 'progress' in record else None
        evidence = save_snapshot(root, repo, snapshot, previous, args)
        record.update(evidence, progress=progress, mode='workspace',
                      revision=record['task_id'] + ':' + uuid4().hex)
        publish(path / 'state.json', record)
        return record
    return compare(root, repo, record, saved, args.command)


def compare(root, repo, record, saved, command):
    if saved is None and command == 'check':
        raise ValueError("no snapshot; cannot claim source is unchanged")
    result = {"saved_repository": saved['repository'] if saved else None, "repository": repo,
              "unchanged": [], "changed": [], "missing": []}
    if command == 'resume':
        status = 'published' if 'progress' in record else 'incomplete'
        result.update(status='legacy' if record.get('legacy') else status,
                      legacy_origin=record.get('legacy_origin', False),
                      task_id=record.get('task_id'), revision=record.get('revision'),
                      progress=record.get('progress'), mode='workspace')
    if not saved:
        return result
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
    commands.add_parser('check').add_argument('task')
    commands.add_parser('resume').add_argument('task')
    migration = commands.add_parser('migrate')
    migration.add_argument('task')
    migration.add_argument('revision')
    migration.add_argument('--confirm', action='store_true', required=True)
    save = commands.add_parser('save')
    save.add_argument('task')
    save.add_argument('revision')
    save.add_argument('files', nargs='*')
    save.add_argument('--remove', action='append', default=[])
    print(json.dumps(run(parser.parse_args()), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
