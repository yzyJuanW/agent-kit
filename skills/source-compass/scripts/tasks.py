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
from copy import deepcopy
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

import layers
import segments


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


def source_root(root, record):
    """Validate a pinned checkout before using it, including before first save."""
    if record.get('mode') not in ('pinned', 'personal'):
        return root
    source = Path(record['source_root'])
    common = git(root, 'rev-parse', '--path-format=absolute', '--git-common-dir')
    if (source.resolve() != source or not (source / '.git').is_file()
            or git(source, 'rev-parse', '--show-toplevel') != str(source)
            or git(source, 'rev-parse', '--path-format=absolute', '--git-common-dir') != common
            or git(source, 'rev-parse', 'HEAD') != record['source_head']
            or git(source, 'rev-parse', '--abbrev-ref', 'HEAD') != 'HEAD'):
        raise ValueError(f'pinned source drift: {source}; stop and confirm')
    if record['mode'] == 'personal':
        return source
    expected = record.get('fixed_layer', {}).get('after', {})
    layers.verify(source, expected, 'fixed source drift')
    status = subprocess.check_output(['git', '--no-optional-locks', 'status', '--porcelain', '-z',
                                      '--no-renames', '--ignored', '--untracked-files=all',
                                      '--ignore-submodules=none'], cwd=source)
    for entry in status.split(b'\0'):
        if entry and (entry[:1] not in (b' ', b'?') or os.fsdecode(entry[3:]) not in expected):
            raise ValueError(f'pinned source drift: {source}; stop and confirm')
    # Lowercase tags denote assume-unchanged; S denotes skip-worktree.
    # Both can hide edits from status even before the first fingerprint.
    entries = git(source, 'ls-files', '-v', '-z').split('\0')
    if any(entry and (entry[0].islower() or entry[0] == 'S') for entry in entries):
        raise ValueError(f'pinned source drift: masked index entries in {source}')
    # Segment-only saves need the same protection as legacy file fingerprints.
    for name, expected_hash in {(s['path'], s['file_sha256']) for s in record.get('segments', {}).values()}:
        if digest(source, name) != expected_hash:
            raise ValueError(f'pinned segment drift: {name}')
    return source


def new_task(root, slug, repo, pin=None):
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
        if pin:
            parent, commit, mode, fixed = pin
            source = parent / ('source-compass-' + task_id)
            initial.update(mode=mode, source_root=str(source), source_head=commit)
            if fixed:
                layers.store(path, *fixed)
                initial['fixed_layer'] = fixed[0]
            # Do not run the project's post-checkout hook. Never retry or remove
            # a partial worktree automatically: report both paths for inspection.
            try:
                layers.checkout(root, source, commit, [fixed] if fixed else [])
                source_root(root, initial)
            except (OSError, ValueError, subprocess.CalledProcessError) as error:
                raise RuntimeError(f'pin failed; inspect {path} and {source}') from error
        publish(path / 'state.json', initial)
        return dict(task=name, path=str(path), **initial)


def save_snapshot(root, repo, snapshot, saved, args, source):
    if args.command == 'snapshot' and not args.files and not args.remove:
        raise ValueError("specify reviewed files or --remove")
    ensure_local_storage(root)
    # Merge only explicitly reviewed files. Never bless unread changed files.
    files = dict(saved["files"]) if saved else {}
    for relative in args.remove:
        del files[relative]
    for relative in args.files:
        files[relative] = digest(source, relative)
    result = {"repository": repo, "files": files}
    if args.command == 'snapshot':
        publish(snapshot, result)
    return result


def outside_parent(root, directory):
    parent = Path(directory).resolve(strict=True)
    common = Path(git(root, 'rev-parse', '--path-format=absolute', '--git-common-dir'))
    # In particular, never nest a rebuild inside the original personal copy.
    if (not parent.is_dir() or parent.is_relative_to(root) or parent.is_relative_to(common)
            or any((ancestor / '.git').exists() for ancestor in (parent, *parent.parents))):
        raise ValueError('choose an existing directory outside the repository')
    return parent


def pin_task(root, repo, args):
    """Resolve the moving ref once, before writing either directory."""
    parent = outside_parent(root, args.parent)
    if not repo['head']:
        raise ValueError('no commit available to pin')
    # --verify alone may silently select a tag over a same-named branch.
    # Resolve only a unique symbolic name or a hexadecimal object ID.
    ref = args.ref
    if ref != 'HEAD' and not ref.startswith('refs/'):
        candidates = ('refs/' + ref, 'refs/tags/' + ref, 'refs/heads/' + ref,
                      'refs/remotes/' + ref, 'refs/remotes/' + ref + '/HEAD')
        names = git(root, 'for-each-ref', '--format=%(refname)', '--', *candidates).splitlines()
        matches = set(names).intersection(candidates)
        if len(matches) > 1 or (matches and re.fullmatch('[0-9a-fA-F]{4,64}', ref)):
            raise ValueError('ambiguous ref; specify a full ref or object ID')
        if matches:
            ref = matches.pop()
        elif not re.fullmatch('[0-9a-fA-F]{4,64}', ref):
            raise ValueError('expected a branch, HEAD or commit ID')
    commit = git(root, 'rev-parse', '--verify', '--end-of-options', ref + '^{commit}')
    fixed = None
    if args.disk or args.untracked:
        if args.commit_only or commit != repo['head']:
            raise ValueError('disk selection requires current HEAD without --commit-only')
        fixed = layers.build(root, commit, root, args)
    elif not args.commit_only and git(root, '--no-optional-locks', 'status', '--porcelain',
                                    '--untracked-files=all', '--ignore-submodules=none'):
        raise ValueError('local changes; confirm --commit-only to exclude them')
    mode = 'personal' if args.personal else 'pinned'
    return new_task(root, args.slug, repo, (parent, commit, mode, fixed))


def run(args):
    # Git environment overrides take precedence over cwd, including inside a
    # scratch patch check. Refuse to direct writes into another checkout/index.
    if args.command in ('pin', 'capture', 'rebuild'):
        for key in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR'):
            if key in os.environ:
                raise ValueError('remove Git override before worktree operations: ' + key)
    root, repo = repository()
    if args.command == "new":
        return new_task(root, args.slug, repo)

    if args.command == 'pin':
        return pin_task(root, repo, args)

    path = task_path(root, args.task)
    if not path.is_dir():
        raise ValueError('task does not exist: ' + args.task)
    if args.command in ('check', 'resume', 'replay'):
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


# Only these fields belong to reading. In particular, an undo must not restore
# checkout bindings, captured personal layers, notes, diagrams or task identity.
READING_FIELDS = ('progress', 'files', 'segments', 'reading', 'learning')
LEARNING_STATES = ('unspoken', 'explained', 'understood', 'skipped', 'review')


def reading_updates(args):
    """Validate explicit navigation and learning data before publishing a step."""
    updates = {}
    if args.reading is not None:
        if not isinstance(args.reading, dict):
            raise ValueError('reading must be a JSON object')
        updates['reading'] = args.reading
    if args.learning is not None:
        if (not isinstance(args.learning, dict)
                or any(not key.strip() or value not in LEARNING_STATES
                       for key, value in args.learning.items())):
            raise ValueError('invalid learning state')
        updates['learning'] = args.learning
    return updates


def operate(root, repo, path, args):
    record, saved = read_task(root, path)
    if args.command == 'migrate':
        return migrate(root, repo, path, record, saved, args.revision)
    if args.command == 'replay':
        step = record.get('last_step')
        if not step:
            raise ValueError('no reliable saved step; cannot replay')
        # Reading a saved explanation proves neither delivery nor understanding.
        # Do not refresh evidence, update markers, or consume the undo prestate.
        return {'task_id': record['task_id'], 'revision': record['revision'],
                'step_id': step['id'], 'content': step['content'], 'delivery': step['delivery']}
    snapshot = path / 'snapshot.json'
    if args.command == 'snapshot':
        if not record or 'progress' in record:
            raise ValueError('use migrate or save')
        return save_snapshot(root, repo, snapshot, saved, args, source_root(root, record))
    if args.command in ('save', 'capture', 'rebuild', 'refresh', 'mark', 'delivery', 'undo'):
        if (not record.get('task_id') or args.revision != record['revision']
                or not args.revision.startswith(record['task_id'] + ':')):
            raise ValueError('stale task or revision')
        if args.command in ('mark', 'delivery', 'undo'):
            if args.command == 'mark':
                if not args.target.strip():
                    raise ValueError('empty learning target')
                record.setdefault('learning', {})[args.target] = args.state
            else:
                step = record.get('last_step')
                if not step:
                    raise ValueError('no reliable saved step; cannot ' + args.command)
                if args.command == 'delivery':
                    step['delivery'] = args.state
                else:
                    # Restore only reading, never the whole record: capture or
                    # other independent work may have happened since this step.
                    before = step.get('before')
                    if not isinstance(before, dict):
                        raise ValueError('no reliable reading prestate; cannot undo')
                    for key in READING_FIELDS:
                        record.pop(key, None)
                        if key in before:
                            record[key] = before[key]
                    del record['last_step']
            ensure_local_storage(root)
            record['revision'] = record['task_id'] + ':' + uuid4().hex
            publish(path / 'state.json', record)
            return record
        if args.command == 'refresh':
            source = source_root(root, record)
            compare(source, repo, record, saved, 'check')
            segments.refresh(source, record, args.candidate, args.review)
            ensure_local_storage(root)
            record['revision'] = record['task_id'] + ':' + uuid4().hex
            publish(path / 'state.json', record)
            return record
        if args.command == 'rebuild':
            if record.get('mode') not in ('pinned', 'personal'):
                raise ValueError('no fixed version')
            return layers.rebuild(root, path, record, outside_parent(root, args.parent))
        if args.command == 'capture':
            if record.get('mode') != 'personal':
                raise ValueError('capture requires a personal checkout')
            source = source_root(root, record)
            ensure_local_storage(root)
            layer = record.get('fixed_layer')
            fixed = (layer, layers.load(path, layer)) if layer else None
            personal = layers.build(root, record['source_head'], source, args, fixed)
            layers.store(path, *personal)
            record.update(personal_layer=personal[0], revision=record['task_id'] + ':' + uuid4().hex)
            publish(path / 'state.json', record)
            return record
        updates = reading_updates(args)
        if args.step is not None and not args.step.strip():
            raise ValueError('empty step explanation')
        before = {key: deepcopy(record[key]) for key in READING_FIELDS if key in record}
        progress = sys.stdin.read()
        if not progress.strip():
            raise ValueError('empty progress')
        # Standalone snapshots have no associated reading step. Only carry
        # forward evidence from a previously published step of this task.
        previous = saved if 'progress' in record else None
        # stdin may block: check the checkout after receiving the full step.
        source = source_root(root, record)
        if previous and record.get('mode') == 'pinned':
            # Check the entire published set before applying removals or updates.
            compare(source, repo, record, previous, 'check')
        evidence = save_snapshot(root, repo, snapshot, previous, args, source)
        if args.segment:
            segments.add(source, record, args.segment)
        record.update(updates)
        if args.step is not None:
            record['last_step'] = {'id': uuid4().hex, 'content': args.step,
                                   'delivery': 'unknown', 'before': before}
        record.setdefault('mode', 'workspace')
        record.update(evidence, progress=progress,
                      revision=record['task_id'] + ':' + uuid4().hex)
        publish(path / 'state.json', record)
        return record
    source = source_root(root, record)
    result = compare(source, repo, record, saved, args.command)
    if record.get('segments'):
        result['segments'] = record['segments']
        result['locations'] = segments.locate(source, record['segments'], args.candidate)
    return result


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
                      progress=record.get('progress'), mode=record.get('mode', 'workspace'),
                      source_root=str(root), source_head=record.get('source_head', repo['head']))
        for key in ('fixed_layer', 'personal_layer', 'reading', 'learning'):
            if key in record:
                result[key] = record[key]
        if 'last_step' in record:
            result['last_step'] = {key: record['last_step'][key] for key in ('id', 'delivery')}
    if not saved:
        return result
    for relative, old in saved["files"].items():
        try:
            current = digest(root, relative)
        except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
            result["missing"].append(relative)
            continue
        result["unchanged" if current == old else "changed"].append(relative)
    if record.get('mode') == 'pinned' and (result['changed'] or result['missing']):
        raise ValueError(f"pinned source drift: changed={result['changed']} missing={result['missing']}")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("new").add_argument("slug")
    pin = commands.add_parser('pin')
    pin.add_argument('slug')
    pin.add_argument('ref')
    pin.add_argument('parent')
    pin.add_argument('--confirm', action='store_true', required=True)
    pin.add_argument('--commit-only', action='store_true')
    pin.add_argument('--personal', action='store_true')
    capture = commands.add_parser('capture')
    rebuild = commands.add_parser('rebuild')
    for command in (capture, rebuild):
        command.add_argument('task')
        command.add_argument('revision')
        command.add_argument('--confirm', action='store_true', required=True)
    rebuild.add_argument('parent')
    for command in (pin, capture):
        command.add_argument('--disk', action='append', default=[], metavar='PATH')
        command.add_argument('--untracked', action='append', default=[], metavar='PATH')
    snapshot = commands.add_parser("snapshot")
    snapshot.add_argument("task")
    snapshot.add_argument("files", nargs="*")
    snapshot.add_argument("--remove", action="append", default=[], metavar="OLD_PATH")
    refresh = commands.add_parser('refresh')
    for command in (commands.add_parser('check'), commands.add_parser('resume'), refresh):
        command.add_argument('task')
        command.add_argument('--candidate', action='append', default=[], metavar='PATH')
    refresh.add_argument('revision')
    refresh.add_argument('--review', type=json.loads, action='append', required=True)
    migration = commands.add_parser('migrate')
    migration.add_argument('task')
    migration.add_argument('revision')
    migration.add_argument('--confirm', action='store_true', required=True)
    save = commands.add_parser('save')
    save.add_argument('task')
    save.add_argument('revision')
    save.add_argument('files', nargs='*')
    save.add_argument('--remove', action='append', default=[])
    save.add_argument('--segment', type=json.loads, action='append', default=[])
    save.add_argument('--reading', type=json.loads, help='complete navigation object, including references')
    save.add_argument('--learning', type=json.loads, help='complete target-to-learning-state map')
    save.add_argument('--step', help='saved explanation for this reading step (not a delivery receipt)')
    replay = commands.add_parser('replay', help='read the last explanation without advancing')
    replay.add_argument('task')
    mark = commands.add_parser('mark', help='mark learning without advancing')
    delivery = commands.add_parser('delivery', help='record user-reported delivery, never infer from save')
    undo = commands.add_parser('undo', help='undo the latest reading step, preserving independent work')
    for command in (mark, delivery, undo):
        command.add_argument('task')
        command.add_argument('revision')
    mark.add_argument('target')
    mark.add_argument('state', choices=LEARNING_STATES)
    delivery.add_argument('state', choices=('unknown', 'interrupted', 'received'))
    undo.add_argument('--confirm', action='store_true', required=True)
    # Pin object identity across every Git child, including layers.py and the
    # checkout subprocesses spawned by worktree add. Leave user refs intact.
    os.environ['GIT_NO_REPLACE_OBJECTS'] = '1'
    print(json.dumps(run(parser.parse_args()), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
