"""Verify a manually copied task before publishing a fresh local binding.

Inspection is read-only except private, disposable patch-check scratch space.
Portable reading identity is not a local worktree or write-authorization token.
No archive parsing or Git-object transport is performed here.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from urllib.parse import urlsplit
from uuid import uuid4

import layers
import lifecycle


def canonical_hint(url):
    """A repository clue, not proof: omit auth, query/fragment and local paths."""
    if not isinstance(url, str) or any(char.isspace() for char in url):
        return None
    if re.fullmatch(r'[^/@:]+@[^/:]+:.+', url):
        host, path = url.split('@', 1)[1].split(':', 1)
        url = 'ssh://' + host + '/' + path
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in ('http', 'https', 'ssh') or not parsed.hostname or not parsed.path:
            return None
        host = parsed.hostname.lower()
        if ':' in host:
            host = '[' + host + ']'
        port = ':' + str(parsed.port) if parsed.port else ''
        return parsed.scheme + '://' + host + port + parsed.path
    except ValueError:
        return None


def repository_hint(root):
    result = subprocess.run(['git', '-C', str(root), 'remote', 'get-url', 'origin'],
                            text=True, capture_output=True)
    return canonical_hint(result.stdout.strip()) if result.returncode == 0 else None


def binding_path(root, task_id):
    if not re.fullmatch('[0-9a-f]{32}', task_id):
        raise ValueError('invalid task identity')
    common = Path(lifecycle.git(root, 'rev-parse', '--path-format=absolute', '--git-common-dir'))
    folder = common / 'source-compass-bindings'
    if folder.resolve() != folder:
        raise ValueError('redirected local binding registry')
    return folder / (task_id + '.json')


def register(root, path, record, publish):
    """A copied state alone cannot recreate this common-dir-local credential."""
    receipt = binding_path(root, record['task_id'])
    if receipt.exists() or receipt.is_symlink():
        raise ValueError('local binding already exists; do not replace it')
    receipt.parent.mkdir(mode=0o700, exist_ok=True)
    record['binding_id'] = uuid4().hex
    publish(receipt, {'binding_id': record['binding_id'], 'task_path': str(path), 'root': str(root)})


def check(root, path, record):
    # Existing modern records predate this credential; never invent one on read.
    if 'binding_id' not in record:
        receipt = binding_path(root, record['task_id'])
        if receipt.exists() or receipt.is_symlink():
            raise ValueError('record lacks the current local binding; select the rebound task')
        return
    receipt = binding_path(root, record['task_id'])
    if receipt.is_symlink() or not receipt.is_file():
        raise ValueError('no local binding; inspect copied task with rebind-plan')
    local = load_json(receipt)
    if local != {'binding_id': record['binding_id'], 'task_path': str(path), 'root': str(root)}:
        raise ValueError('local binding differs; inspect copied task with rebind-plan')


def load_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise ValueError('unreadable record: ' + str(path)) from error


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def validate_paths(scratch, value):
    """Validate current and historical path-bearing fields without following old roots."""
    if isinstance(value, list):
        for item in value:
            validate_paths(scratch, item)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key == 'path':
                layers.validate_path(scratch, item)
            if key == 'files':
                for name in item:
                    layers.validate_path(scratch, name)
            validate_paths(scratch, item)
        if {'sha256', 'base', 'before', 'after'} <= value.keys():
            for name in set(value['before']) | set(value['after']):
                layers.validate_path(scratch, name)


def inspect_task(incoming):
    if (incoming.resolve() != incoming or not incoming.is_dir()
            or '.git' in incoming.parts or (incoming / '.git').exists()):
        raise ValueError('unsafe incoming task directory')
    inventory = lifecycle.tree(incoming)
    for name in inventory:
        relative = Path(name)
        if relative.name == 'HEAD' and '.git' not in relative.parts:
            parent = (incoming / relative).parent
            if (((parent / 'objects').is_dir() and (parent / 'config').is_file())
                    or (parent / 'commondir').is_file() or (parent / 'gitdir').is_file()):
                raise ValueError('foreign Git administration: ' + str(parent))
    state = incoming / 'state.json'
    if state.is_file():
        record = load_json(state)
        if (not re.fullmatch('[0-9a-f]{32}', record.get('task_id', ''))
                or not record.get('revision', '').startswith(record['task_id'] + ':')):
            raise ValueError('invalid task identity or revision')
        return record, inventory, None
    progress = incoming / 'progress.md'
    if not progress.is_file() or not progress.read_text().strip():
        raise ValueError('no modern state or legacy reading progress')
    snapshot = load_json(incoming / 'snapshot.json') if (incoming / 'snapshot.json').exists() else None
    legacy = {'legacy': True, 'progress': progress.read_text(),
              'revision': fingerprint([str(incoming), progress.read_text(), snapshot])}
    record = {**legacy, 'mode': 'workspace', 'files': snapshot['files'] if snapshot else {},
              'repository': snapshot['repository'] if snapshot else {}}
    return record, inventory, snapshot


def verify_sources(root, incoming, record):
    """Check all dependencies before applying layers in private, non-worktree scratch."""
    mode = record.get('mode', 'workspace')
    if mode not in ('workspace', 'pinned', 'personal'):
        raise ValueError('unsupported reading mode')
    # Two-file legacy fingerprints may span commits. Keep them as review
    # evidence; their saved HEAD is not a reproducible source dependency.
    commit = (record.get('source_head') if mode != 'workspace'
              else None if record.get('legacy') else record['repository'].get('head'))
    # Only references owned by this task are internal dependencies. Reading
    # references may name absent *other* tasks, and old optional lists may be absent.
    items = record.get('segments', {})
    missing = []
    for key, item in items.items():
        for field in ('requires', 'basis'):
            for dependency in item.get(field, []):
                if dependency not in items:
                    missing.append(f'segment {key} {field} {dependency}')
    for key, step in record.get('steps', {}).items():
        for segment in step.get('segments', []):
            if segment not in items:
                missing.append(f'step {key} segments {segment}')
    if missing:
        raise ValueError('missing internal segment references: ' + '; '.join(missing))
    errors, overlays = [], []
    if commit:
        if not re.fullmatch('[0-9a-f]{40}|[0-9a-f]{64}', commit):
            errors.append('invalid commit ID')
        elif subprocess.run(['git', 'cat-file', '-e', commit + '^{commit}'], cwd=root,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
            errors.append('missing commit: ' + commit)
    elif mode != 'workspace':
        errors.append('missing fixed commit')
    dependency = commit
    for key in ('fixed_layer', 'personal_layer'):
        if key in record:
            layer = record[key]
            if mode == 'workspace' or layer['base'] != dependency:
                errors.append('missing or mismatched dependency: ' + key)
            try:
                overlays.append((layer, layers.load(incoming, layer)))
            except (OSError, ValueError) as error:
                errors.append(str(error))
            dependency = layer['sha256']
    with TemporaryDirectory(prefix='source-compass-verify-') as temporary:
        scratch = Path(temporary).resolve()
        validate_paths(scratch, record)
        expected = dict(record.get('files', {}))
        for item in record.get('segments', {}).values():
            for evidence in [item, *item.get('basis', {}).values()]:
                if evidence['path'] in expected and expected[evidence['path']] != evidence['file_sha256']:
                    errors.append('inconsistent recorded evidence: ' + evidence['path'])
                expected[evidence['path']] = evidence['file_sha256']
        if errors:
            raise ValueError('unresolved dependencies: ' + '; '.join(errors))
        if mode != 'workspace':
            names = set(expected)
            for layer, _ in overlays:
                names.update(layer['before'])
            for name in names:
                layers.materialize(scratch, name, layers.base_image(root, commit, name))
            for layer, data in overlays:
                layers.apply(scratch, layer, data)
            source = scratch
        else:
            source = root
        changed = []
        for name, expected_hash in expected.items():
            path = layers.validate_path(source, name)
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected_hash:
                changed.append(name)
        if changed and not record.get('legacy'):
            raise ValueError('source content missing or changed: ' + ', '.join(changed))
        return {'commit': commit, 'files': sorted(expected), 'legacy_review': changed,
                'layers': [layer['sha256'] for layer, _ in overlays]}


def semantic(record, inventory, folder):
    portable = deepcopy(record)
    for key in ('revision', 'binding_id', 'source_root', 'released', 'repository_hint'):
        portable.pop(key, None)
    portable.get('repository', {}).pop('root', None)
    assets = {name: value for name, value in inventory.items() if name != 'state.json'}
    if 'snapshot.json' in assets:
        snapshot = load_json(folder / 'snapshot.json')
        snapshot.get('repository', {}).pop('root', None)
        assets['snapshot.json'] = {'content': snapshot}
    return fingerprint([portable, assets])


def destination(root, incoming, name, task_path):
    """Choose a display directory without overwriting even a same-name other task."""
    stem = name or incoming.name
    task_path(root, stem)
    matched = re.fullmatch(r'(.*-\d{4}-\d{2}-\d{2})(?:-\d{2,})?', stem)
    if not matched:
        raise ValueError('expected a task directory name')
    base = matched.group(1)
    target, number = task_path(root, stem), 2
    while target.exists():
        target = task_path(root, base + f'-{number:02d}')
        number += 1
    if target.is_relative_to(incoming) or incoming.is_relative_to(target):
        raise ValueError('incoming and publication directory must not be nested')
    return target


def existing_task(root, incoming, record, identity):
    """Compare reading/assets independently of revision and machine-local bindings."""
    storage = root / '.source-compass'
    status, existing = 'ready', None
    if not record.get('task_id'):
        return status, existing
    credential = binding_path(root, record['task_id'])
    if credential.is_symlink():
        raise ValueError('redirected local binding receipt')
    local = load_json(credential) if credential.exists() else None
    unbound_fork = False
    if (record.get('binding_id') and incoming.parent == storage
            and record.get('repository', {}).get('root') == str(root) and local
            and local['task_path'] == str(incoming)):
        check(root, incoming, record)
        status, existing = 'duplicate', str(incoming)
    for candidate in sorted(storage.glob('*')):
        if candidate == incoming or not candidate.is_dir() or candidate.is_symlink():
            continue
        state = candidate / 'state.json'
        if not state.is_file() or state.is_symlink():
            continue
        other = load_json(state)
        if other.get('task_id') != record['task_id']:
            continue
        same = semantic(other, lifecycle.tree(candidate), candidate) == identity
        if (other.get('repository', {}).get('root') != str(root)
                or (local and local['task_path'] != str(candidate))
                or (other.get('binding_id') and not local)):
            # Retained inputs are historical assets, not additional active
            # bindings. A known local binding remains the comparison authority.
            unbound_fork |= not same
            continue
        check(root, candidate, other)
        if not same:
            raise ValueError('same identity fork; do not overwrite or merge')
        status, existing = 'duplicate', str(candidate)
    if status != 'duplicate' and unbound_fork:
        raise ValueError('same identity unbound fork; resolve explicitly, do not merge')
    receipt = lifecycle.receipt_path(root, record['task_id'])
    if status != 'duplicate' and (credential.exists() or receipt.exists()):
        raise ValueError('local identity credential exists without a matching task; inspect before rebinding')
    return status, existing


def plan(root, repo, args, task_path):
    incoming = Path(args.directory).absolute()
    record, inventory, legacy_snapshot = inspect_task(incoming)
    storage = root / '.source-compass'
    if storage.resolve() != storage or lifecycle.git(root, 'ls-files', '--', '.source-compass'):
        raise ValueError('task storage is tracked or redirected')
    recorded = canonical_hint(record.get('repository_hint'))
    provided = canonical_hint(args.repository_hint) if args.repository_hint else None
    actual = repository_hint(root)
    if (not actual or (record.get('repository_hint') and recorded != actual)
            or (args.repository_hint and provided != actual) or (not recorded and not provided)):
        raise ValueError('repository clue missing or conflicting; provide a verifiable --repository-hint, never override a recorded conflict')
    if record.get('task_id'):
        receipt = lifecycle.receipt_path(root, record['task_id'])
        if receipt.is_symlink():
            raise ValueError('redirected local lifecycle receipt')
        if receipt.exists() and load_json(receipt).get('phase') == 'deleted':
            raise ValueError('identity deleted on this host; ordinary rebind cannot restore it')
        lifecycle.require_phase(root, record)
    sources = verify_sources(root, incoming, record)
    parent = None
    if record.get('mode', 'workspace') != 'workspace':
        if not args.parent:
            raise ValueError('fixed/personal rebind requires explicit --parent for a fresh local copy')
        parent = Path(args.parent).absolute()
        common = Path(lifecycle.git(root, 'rev-parse', '--path-format=absolute', '--git-common-dir'))
        if (parent.resolve() != parent or not parent.is_dir() or parent.is_relative_to(incoming)
                or parent.is_relative_to(root) or parent.is_relative_to(common)
                or any((path / '.git').exists() for path in (parent, *parent.parents))):
            raise ValueError('unsafe new worktree parent; must not nest incoming or target')
    elif args.parent:
        raise ValueError('workspace rebind does not create a worktree')
    target = destination(root, incoming, args.name, task_path)
    identity = semantic(record, inventory, incoming)
    status, existing = existing_task(root, incoming, record, identity)
    if existing is not None:
        target = Path(existing)
    result = {'status': status, 'incoming': str(incoming), 'target': str(target),
              'task_id': record.get('task_id'), 'revision': record['revision'],
              'repository_clues': {'recorded': recorded, 'provided': provided, 'local': actual},
              'sources': sources, 'parent': str(parent) if parent else None,
              'legacy': bool(record.get('legacy')), 'existing': existing,
              'inventory': inventory, 'semantic': identity, 'local_authority_inherited': False,
              'destination_head': repo['head'],
              'local_metadata': {
                  'bindings': str(binding_path(root, record['task_id']).parent) if record.get('task_id')
                              else str(Path(lifecycle.git(root, 'rev-parse', '--path-format=absolute', '--git-common-dir')) / 'source-compass-bindings'),
                  'worktree_credentials': str(lifecycle.receipt_path(root, record['task_id']).parent) if parent else None,
                  'exclude': str(root / lifecycle.git(root, 'rev-parse', '--git-path', 'info/exclude'))}}
    result['token'] = fingerprint(result)
    return result, record, legacy_snapshot


def rebind(root, repo, args, task_path, ensure_local_storage, publish, migrate):
    """Recheck under locks; retain incoming and any failed fresh checkout for inspection."""
    incoming = Path(args.directory).absolute()
    if incoming.resolve() != incoming or not incoming.is_dir():
        raise ValueError('unsafe incoming task directory')
    import fcntl
    common = Path(lifecycle.git(root, 'rev-parse', '--path-format=absolute', '--git-common-dir'))
    descriptors = []
    try:
        for folder in (common, incoming):
            descriptor = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            descriptors.append(descriptor)
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError('binding or incoming task busy') from None
        checked, record, snapshot = plan(root, repo, args, task_path)
        if args.token != checked['token']:
            raise ValueError('rebind preview changed; inspect again')
        if checked['status'] == 'duplicate':
            return checked
        target = Path(checked['target'])
        if record.get('task_id') and (binding_path(root, record['task_id']).exists()
                                    or lifecycle.receipt_path(root, record['task_id']).exists()):
            raise ValueError('local identity credential already exists; do not replace it')
        ensure_local_storage(root)
        (root / '.source-compass').mkdir(mode=0o700, exist_ok=True)
        stage = Path(mkdtemp(prefix='.rebind-', dir=root / '.source-compass'))
        created_source = None
        try:
            shutil.copytree(incoming, stage, dirs_exist_ok=True, symlinks=True)
            if lifecycle.tree(stage) != checked['inventory'] or lifecycle.tree(incoming) != checked['inventory']:
                raise ValueError('incoming changed during copy')
            if record.get('legacy'):
                saved = deepcopy(snapshot)
                if saved:
                    saved['repository']['root'] = str(root)
                record = migrate(root, repo, stage, record, saved, record['revision'], bind=False)
            else:
                record = deepcopy(record)
                record['repository']['root'] = str(root)
            record['repository_hint'] = checked['repository_clues']['local']
            if checked['parent']:
                rebuilt = layers.rebuild(root, stage, record, Path(checked['parent']))
                created_source = rebuilt['source_root']
                record.update(rebuilt)
                record.pop('released', None)
                lifecycle.register(root, target, record, publish)
            else:
                record.pop('source_root', None)
            if 'progress' not in record and (stage / 'snapshot.json').exists():
                snapshot = load_json(stage / 'snapshot.json')
                snapshot['repository']['root'] = str(root)
                publish(stage / 'snapshot.json', snapshot)
            record['revision'] = record['task_id'] + ':' + uuid4().hex
            register(root, target, record, publish)
            publish(stage / 'state.json', record)
            target.mkdir(mode=0o700)
            stage.rename(target)
        except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
            raise RuntimeError(f'rebind not published; inspect staging {stage}, new checkout {created_source}, '
                               f'local registries under {common}, and any checkout path in the error; '
                               f'incoming unchanged: {error}') from error
        return dict(record, task=target.name, path=str(target))
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)
