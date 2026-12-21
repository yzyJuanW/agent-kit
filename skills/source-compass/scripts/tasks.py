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

import annotations
import bindings
import layers
import lifecycle
import segments
import transfers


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
    lifecycle.require_readable(root, record)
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
                lifecycle.register(root, path, initial, publish)
            except (OSError, ValueError, subprocess.CalledProcessError) as error:
                raise RuntimeError(f'pin failed; inspect {path} and {source}') from error
        hint = bindings.repository_hint(root)
        if hint:
            initial['repository_hint'] = hint
        bindings.register(root, path, initial, publish)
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
    if args.command in ('pin', 'capture', 'rebuild', 'plan', 'release', 'delete', 'restore', 'archive-release',
                         'rebind-plan', 'rebind', 'export-plan', 'export', 'import-plan', 'import'):
        overrides = ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR')
        if args.command in ('rebind-plan', 'rebind', 'export-plan', 'export', 'import-plan', 'import'):
            overrides += ('GIT_OBJECT_DIRECTORY', 'GIT_ALTERNATE_OBJECT_DIRECTORIES')
        for key in overrides:
            if key in os.environ:
                raise ValueError('remove Git override before worktree operations: ' + key)
    root, repo = repository()
    if args.command in ('import-plan', 'import'):
        return transfers.import_archive(root, repo, args, task_path, ensure_local_storage, publish, migrate)
    if args.command == 'rebind-plan':
        return bindings.plan(root, repo, args, task_path)[0]
    if args.command == 'rebind':
        return bindings.rebind(root, repo, args, task_path, ensure_local_storage, publish, migrate)
    if args.command == "new":
        return new_task(root, args.slug, repo)

    if args.command == 'pin':
        return pin_task(root, repo, args)
    if args.command in ('list', 'overview'):
        return project_summary(root, args)

    path = task_path(root, args.task)
    if not path.is_dir():
        raise ValueError('task does not exist: ' + args.task)
    if args.command in ('check', 'resume', 'replay', 'reuse'):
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
    if record:
        bindings.check(root, path, record)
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


def migrate(root, repo, path, record, saved, revision, bind=True):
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
    # A receiving stage is not the final local task directory. Its caller
    # registers only after checking/rebuilding everything for publication.
    if bind:
        hint = bindings.repository_hint(root)
        if hint:
            result['repository_hint'] = hint
        bindings.register(root, path, result, publish)
    publish(path / 'state.json', result)
    return result


# Only these fields belong to reading. In particular, an undo must not restore
# checkout bindings, captured personal layers, notes, diagrams or task identity.
READING_FIELDS = ('progress', 'files', 'segments', 'reading', 'learning', 'steps')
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


def reuse(root, target, args):
    """Read-only mechanical candidates, never a semantic equivalence verdict.

    Ownership comes from the publishing step, not the latest step or a copied
    reference. Every candidate must still be reviewed at its actual source.
    """
    target_record = read_task(root, target)[0] if target is not None else {}
    target_source = source_root(root, target_record)
    request = args.request
    if not isinstance(request, dict):
        raise ValueError('reuse request must be a JSON object')
    for field in ('path', 'symbol', 'scope', 'kind', 'depth', 'view'):
        if not isinstance(request.get(field), str) or not request[field].strip():
            raise ValueError('incomplete reuse request: ' + field)
    if request['depth'] not in ('概览', '实现', '细读'):
        raise ValueError('unknown requested depth')
    # Target marks are local: match its own segment identities by requested
    # range, never reuse a source segment ID as a target learning key.
    target_learning = target_record.get('learning', {})
    target_review = target_learning.get(request['scope']) == 'review' or any(
        target_learning.get(key) == 'review'
        and all(item[field] == request[field] for field in ('path', 'symbol', 'scope', 'kind'))
        for key, item in target_record.get('segments', {}).items())
    result = {'candidates': [], 'unavailable': [], 'policy': args.policy}
    if args.policy == 'reread':
        return result
    paths = ([task_path(root, name) for name in args.source] if args.source
             else sorted((root / '.source-compass').iterdir()))
    for path in paths:
        if path == target:
            continue
        if path.is_symlink():
            result['unavailable'].append({'task': path.name, 'reason': 'redirected task'})
            continue
        if not path.is_dir():
            continue
        try:
            record, _ = read_task(root, path)
            if not record.get('task_id') or 'progress' not in record:
                result['unavailable'].append({'task': path.name, 'reason': 'no published identity'})
                continue
            source = source_root(root, record)
            evidence = record.get('segments', {})
            locations = segments.locate(source, evidence, args.candidate)
            target_locations = (segments.locate(target_source, evidence, args.candidate)
                                if target is not None else locations)
            for step_id, step in record.get('steps', {}).items():
                for key in step['segments']:
                    item = evidence.get(key)
                    if not item or any(item[field] != request[field]
                                       for field in ('path', 'symbol', 'scope', 'kind')):
                        continue
                    location = locations[key]
                    if location['status'] != 'unchanged' or location.get('affected_by'):
                        continue
                    learning = record.get('learning', {}).get(key,
                               record.get('learning', {}).get(item['scope'], 'explained'))
                    depths = ('概览', '实现', '细读')
                    gap = (item['view'] != request['view'] or item['depth'] not in depths
                           or depths.index(item['depth']) < depths.index(request['depth']))
                    if step['delivery'] == 'interrupted':
                        action = 'replay'
                    elif target_review:
                        action = 'review'
                    elif learning in ('unspoken', 'skipped'):
                        action = 'explain'
                    elif (learning == 'review' or target_locations[key]['status'] != 'unchanged'
                          or target_locations[key].get('affected_by')):
                        action = 'review'
                    elif gap:
                        action = 'supplement'
                    elif args.policy == 'new-only':
                        action = 'omit'
                    else:
                        action = 'summarize' if learning == 'understood' else 'recap'
                    result['candidates'].append({'task': path.name, 'task_id': record['task_id'],
                        'step_id': step_id, 'segment_id': key, 'segment': item,
                        'learning': learning, 'delivery': step['delivery'], 'action': action,
                        'requires_review': True, 'source_root': str(source)})
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
            result['unavailable'].append({'task': path.name, 'reason': str(error)})
    return result


def project_summary(root, args):
    """List local records; count independently published, currently valid coverage.

    No source-tree scan, inferred mastery denominator or writes on empty projects.
    Archived tasks remain coverage owners and retain their resources.
    """
    storage = root / '.source-compass'
    if storage.is_symlink():
        raise ValueError('task storage must not be a symlink')
    result = {'tasks': [], 'unavailable': []}
    coverage = {}
    for path in sorted(storage.iterdir()) if storage.exists() else []:
        if not path.is_dir() or path.is_symlink():
            result['unavailable'].append({'task': path.name, 'reason': 'not a regular task directory'})
            continue
        try:
            record, _ = read_task(root, path)
            if not record:
                continue
            progress = record.get('progress', '')
            archived = record.get('archived', False)
            completed = bool(re.search(r'^Status:\s*completed\s*$', progress, re.MULTILINE))
            if args.command == 'overview' or args.all or not (archived or completed):
                result['tasks'].append({'task': path.name, 'task_id': record.get('task_id'),
                    'revision': record['revision'], 'archived': archived, 'completed': completed,
                    'progress': progress, 'learning': record.get('learning', {})})
            if args.command != 'overview':
                continue
            # ponytail: reuse the existing validity contract per recorded range;
            # cache by source task if large learning histories make this costly.
            for item in record.get('segments', {}).values():
                query = argparse.Namespace(request=item, source=[path.name], candidate=[], policy='smart')
                found = reuse(root, None, query)
                result['unavailable'].extend(found['unavailable'])
                for candidate in found['candidates']:
                    identity = tuple(candidate[key] for key in ('task_id', 'step_id', 'segment_id'))
                    coverage[identity] = {key: candidate[key] for key in
                        ('task', 'task_id', 'step_id', 'segment_id', 'segment', 'learning', 'delivery')}
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
            result['unavailable'].append({'task': path.name, 'reason': str(error)})
    if args.command == 'overview':
        return {**result, 'coverage': list(coverage.values()),
                'learning_counts': {state: sum(item['learning'] == state for item in coverage.values())
                                    for state in LEARNING_STATES}}
    return result


def operate(root, repo, path, args):
    record, saved = read_task(root, path)
    # Independent rebuild is a recovery path and never changes the old task.
    # All other task actions must leave unfinished lifecycle evidence intact.
    if args.command != 'rebuild':
        lifecycle.require_phase(root, record)
    if args.command in ('export-plan', 'export'):
        if args.command == 'export-plan':
            return transfers.export_plan(root, path, record, args)[0]
        return transfers.export(root, path, record, args)
    if args.command in ('plan', 'release', 'delete', 'restore', 'archive-release'):
        if git(root, 'ls-files', '--', '.source-compass'):
            raise ValueError('task storage is tracked; do not remove tracked files')
        if not record.get('task_id') or args.revision != record['revision']:
            raise ValueError('stale task or revision')
        if args.command == 'plan':
            return lifecycle.preview(root, path, record, args.action)
        if args.command == 'restore':
            result = lifecycle.restore(root, path, record, publish)
        else:
            result = lifecycle.perform(root, path, record, args, publish)
        if not result.get('deleted'):
            result['revision'] = result['task_id'] + ':' + uuid4().hex
            publish(path / 'state.json', result)
        return result
    if args.command in ('annotation-plan', 'annotate'):
        if not record.get('task_id') or args.revision != record['revision']:
            raise ValueError('stale task or revision')
        content = sys.stdin.buffer.read()
        source = source_root(root, record)
        return annotations.annotation(source, record, args, content)
    if args.command == 'note':
        if not record.get('task_id') or args.revision != record['revision']:
            raise ValueError('stale task or revision')
        content = sys.stdin.buffer.read().decode('utf-8')
        if not content.strip():
            raise ValueError('empty note')
        ensure_local_storage(root)
        folder = path / 'notes' / ('ai' if args.ai else 'raw')
        if folder.resolve() != folder:
            raise ValueError('redirected note storage')
        folder.mkdir(parents=True, exist_ok=True)
        note = folder / (uuid4().hex + '.md')
        with NamedTemporaryFile(mode='w', encoding='utf-8', dir=folder, delete=False) as stream:
            stream.write(content)
        Path(stream.name).replace(note)
        return {'note': str(note), 'kind': 'ai' if args.ai else 'raw', 'revision': record['revision']}
    if args.command == 'reuse':
        return reuse(root, path, args)
    if args.command == 'migrate':
        return migrate(root, repo, path, record, saved, args.revision)
    if args.command == 'replay':
        step = (record.get('steps', {}).get(args.step_id) if args.step_id
                else record.get('last_step'))
        if not step:
            raise ValueError('no reliable saved step; cannot replay')
        # Reading a saved explanation proves neither delivery nor understanding.
        # Do not refresh evidence, update markers, or consume the undo prestate.
        return {'task_id': record['task_id'], 'revision': record['revision'],
                'step_id': args.step_id or step['id'], 'content': step['content'], 'delivery': step['delivery']}
    snapshot = path / 'snapshot.json'
    if args.command == 'snapshot':
        if not record or 'progress' in record:
            raise ValueError('use migrate or save')
        return save_snapshot(root, repo, snapshot, saved, args, source_root(root, record))
    if args.command in ('save', 'capture', 'rebuild', 'refresh', 'mark', 'delivery', 'undo', 'archive', 'unarchive'):
        if (not record.get('task_id') or args.revision != record['revision']
                or not args.revision.startswith(record['task_id'] + ':')):
            raise ValueError('stale task or revision')
        if args.command in ('mark', 'delivery', 'undo', 'archive', 'unarchive'):
            if args.command in ('archive', 'unarchive'):
                record['archived'] = args.command == 'archive'
            elif args.command == 'mark':
                if not args.target.strip():
                    raise ValueError('empty learning target')
                record.setdefault('learning', {})[args.target] = args.state
            else:
                step = record.get('last_step')
                if not step:
                    raise ValueError('no reliable saved step; cannot ' + args.command)
                if args.command == 'delivery':
                    step['delivery'] = args.state
                    record.get('steps', {}).get(step['id'], {})['delivery'] = args.state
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
            step_id = uuid4().hex
            record['last_step'] = {'id': step_id, 'content': args.step,
                                   'delivery': 'unknown', 'before': before}
            # Keep only ownership/delivery in history, not recursive prestates.
            # References in reading never enter this independently taught set.
            record.setdefault('steps', {})[step_id] = {
                'segments': [item['id'] for item in args.segment], 'delivery': 'unknown',
                'content': args.step}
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
        for key in ('fixed_layer', 'personal_layer', 'reading', 'learning', 'archived', 'released'):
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
    for name in ('export-plan', 'export'):
        transfer = commands.add_parser(name, help='explicit carrier/path selection; records and patches may contain sensitive source')
        transfer.add_argument('task')
        transfer.add_argument('revision')
        transfer.add_argument('--select', action='append', default=[], help='exact file:PATH or fixed_layer:PATH/personal_layer:PATH from preview')
        if name == 'export':
            transfer.add_argument('token')
            transfer.add_argument('output', help='new private ZIP; never overwrite')
            transfer.add_argument('--confirm', required=True, action='store_true')
    for name in ('import-plan', 'import'):
        transfer = commands.add_parser(name, help='isolate archive, then verify and bind through the manual-copy contract')
        transfer.add_argument('archive')
        transfer.add_argument('--name')
        transfer.add_argument('--repository-hint')
        transfer.add_argument('--parent')
        if name == 'import':
            transfer.add_argument('token')
            transfer.add_argument('--confirm', required=True, action='store_true')
    for name in ('rebind-plan', 'rebind'):
        binding = commands.add_parser(name, help='verify a manually copied task; no old write or worktree authority is inherited')
        binding.add_argument('directory', help='copied task directory, retained unchanged')
        binding.add_argument('--name', help='desired local slug-YYYY-MM-DD[-NN] directory')
        binding.add_argument('--repository-hint', help='explicit expected sanitized origin when old records lack a clue')
        binding.add_argument('--parent', help='authorized outside parent for a fresh fixed/personal worktree')
        if name == 'rebind':
            binding.add_argument('token', help='exact token from rebind-plan')
            binding.add_argument('--confirm', action='store_true', required=True)
    for name in ('annotation-plan', 'annotate'):
        annotation = commands.add_parser(name, help='requested annotation bytes only; Agent verifies consent and comment-only semantics')
        annotation.add_argument('task')
        annotation.add_argument('revision')
        annotation.add_argument('file', help='existing read-source-relative UTF-8 file')
        annotation.add_argument('--request', action='store_true', required=True,
                                help='Agent declares explicit annotation request, never default permission')
        if name == 'annotate':
            annotation.add_argument('token', help='exact target and proposal token from annotation-plan')
            annotation.add_argument('--confirm', action='store_true', help='workspace proposal was shown and confirmed')
    note = commands.add_parser('note', help='save authorized original text or separate requested AI summary; never advance')
    note.add_argument('task')
    note.add_argument('revision')
    note.add_argument('--confirm', required=True, action='store_true')
    note.add_argument('--ai', action='store_true')
    plan = commands.add_parser('plan', help='preview exact release/delete scope; records remain unless delete is confirmed')
    plan.add_argument('task')
    plan.add_argument('revision')
    plan.add_argument('action', choices=('release', 'delete', 'archive-release'))
    for name in ('release', 'delete', 'archive-release', 'restore'):
        command = commands.add_parser(name, help='explicit local lifecycle operation; release breaks old source links, delete also removes records')
        command.add_argument('task')
        command.add_argument('revision')
        if name != 'restore':
            command.add_argument('token', help='exact preview token')
            command.add_argument('--discard', type=json.loads, action='append', default=[], help='one exact preview change object, explicitly authorized')
        command.add_argument('--confirm', action='store_true', required=True)
    listing = commands.add_parser('list', help='list unfinished unarchived local tasks, read-only')
    listing.add_argument('--all', action='store_true', help='include completed and archived tasks')
    commands.add_parser('overview', help='summarize valid recorded coverage, including archived tasks')
    for name in ('archive', 'unarchive'):
        archive = commands.add_parser(name, help='reversibly hide/show a task; never release or delete resources')
        archive.add_argument('task')
        archive.add_argument('revision')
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
    reuse_command = commands.add_parser('reuse', help='read-only cross-task candidates; review semantics before reuse')
    reuse_command.add_argument('task')
    reuse_command.add_argument('--request', type=json.loads, required=True)
    reuse_command.add_argument('--source', action='append', default=[], metavar='TASK')
    reuse_command.add_argument('--candidate', action='append', default=[], metavar='PATH')
    reuse_command.add_argument('--policy', choices=('smart', 'reread', 'new-only'), default='smart')
    replay = commands.add_parser('replay', help='read the last explanation without advancing')
    replay.add_argument('task')
    replay.add_argument('--step-id', help='read a still-valid historical source step')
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
