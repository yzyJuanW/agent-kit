"""Local worktree creation credentials, deliberately outside portable task records.

A copied task cannot acquire another task's worktree. Destructive operations must
also validate current Git registration, head, index, disk and explicit consent;
this module supplies only the local ownership prerequisite.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import layers


def git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()


def receipt_path(root, task_id):
    if not re.fullmatch('[0-9a-f]{32}', task_id):
        raise ValueError('invalid local task identity')
    common = Path(git(root, 'rev-parse', '--path-format=absolute', '--git-common-dir'))
    folder = common / 'source-compass-local'
    if folder.is_symlink() or folder.resolve() != folder:
        raise ValueError('redirected local ownership registry')
    return folder / (task_id + '.json')


def register(root, folder, record, publish, restoring=False):
    """Called only after this process successfully created and checked a worktree."""
    source = Path(record['source_root'])
    admin = Path(git(source, 'rev-parse', '--absolute-git-dir'))
    marker = admin / 'source-compass-instance'
    token = uuid4().hex
    with os.fdopen(os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as stream:
        stream.write(token)
    receipt = receipt_path(root, record['task_id'])
    receipt.parent.mkdir(mode=0o700, exist_ok=True)
    if receipt.exists() and not restoring:
        raise ValueError('local creation credential already exists')
    # Never replace an older local claim without the released-instance protocol.
    payload = {'task_id': record['task_id'], 'task_path': str(folder.resolve()),
               'source_root': str(source), 'source_head': record['source_head'],
               'admin': str(admin), 'instance': token, 'phase': 'created'}
    publish(receipt, payload)
    return payload


def local_claim(root, folder, record):
    """A claim stays local even after its worktree has been released."""
    receipt = receipt_path(root, record['task_id'])
    if receipt.is_symlink() or not receipt.is_file():
        raise ValueError('no local creation credential; do not claim this worktree')
    try:
        claim = json.loads(receipt.read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError('unreadable local creation credential: ' + str(receipt)) from error
    for key, expected in (('task_id', record['task_id']), ('task_path', str(folder.resolve())),
                          ('source_root', record.get('source_root')),
                          ('source_head', record.get('source_head'))):
        if claim.get(key) != expected:
            raise ValueError('local ownership mismatch: ' + key)
    return claim


def require_phase(root, record, allowed=('created', 'released')):
    """Use the same local phase gate for workspace and checkout tasks.

    Historical records without stable identities predate local lifecycle state;
    keep their read-only compatibility instead of inventing a receipt identity.
    """
    if not record.get('task_id'):
        return
    receipt = receipt_path(root, record['task_id'])
    if receipt.is_symlink():
        raise ValueError('redirected local lifecycle receipt')
    if receipt.exists():
        try:
            phase = json.loads(receipt.read_text())['phase']
        except (OSError, ValueError, KeyError) as error:
            raise ValueError('unreadable local lifecycle phase') from error
        if phase not in allowed:
            raise ValueError('incomplete lifecycle phase; inspect local receipt')


def require_readable(root, record):
    """An interrupted destructive phase is not a usable reading source."""
    if record.get('released'):
        raise ValueError('source released; explicitly restore before continuing')
    require_phase(root, record, allowed=('created',))


def ownership(root, folder, record):
    """Validate the live instance as well as the local creation claim."""
    claim = local_claim(root, folder, record)
    source = Path(claim['source_root'])
    admin = Path(claim['admin'])
    common = Path(git(root, 'rev-parse', '--path-format=absolute', '--git-common-dir'))
    if (source == root or source.resolve() != source or source.is_relative_to(root)
            or admin.resolve() != admin or admin.parent != common / 'worktrees'):
        raise ValueError('unsafe owned worktree path')
    marker = admin / 'source-compass-instance'
    if (marker.is_symlink() or not marker.is_file()
            or marker.read_text() != claim['instance']
            or git(source, 'rev-parse', '--absolute-git-dir') != str(admin)
            or (admin / 'gitdir').read_text().strip() != str(source / '.git')
            or git(source, 'rev-parse', '--path-format=absolute', '--git-common-dir') != str(common)
            or git(source, 'rev-parse', '--abbrev-ref', 'HEAD') != 'HEAD'
            or git(source, 'rev-parse', 'HEAD') != claim['source_head']):
        raise ValueError('local worktree instance or registration mismatch')
    if (admin / 'locked').exists() or (admin / 'index.lock').exists():
        raise ValueError('worktree locked; do not unlock automatically')
    if (source / '.git').is_symlink():
        raise ValueError('redirected worktree registration')
    return claim


def diagram_evidence(folder, nested):
    """Accept only task-bound standalone diagram evidence, never old absolute paths.

    This is a narrow asset exception, not permission to skip its .git subtree.
    """
    relative = nested.relative_to(folder).parts
    if (len(relative) != 3 or relative[0] != 'diagrams' or relative[2] != 'evidence'
            or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', relative[1])):
        return False
    manifest = nested.parent / 'manifest.json'
    admin = nested / '.git'
    if (manifest.is_symlink() or not manifest.is_file() or admin.is_symlink()
            or not admin.is_dir() or nested.resolve() != nested):
        return False
    # Check links before invoking Git, which might otherwise read a linked
    # config/object file before the outer inventory reaches that entry.
    for current, directories, files in os.walk(nested, followlinks=False):
        for name in directories + files:
            entry = Path(current) / name
            if entry.is_symlink() or not (entry.is_file() or entry.is_dir()):
                return False
    try:
        if re.search(r'^\s*\[include', (admin / 'config').read_text(), re.MULTILINE | re.IGNORECASE):
            return False
        info = json.loads(manifest.read_text())
        record = json.loads((folder / 'state.json').read_text())
        if (not record.get('task_id') or info.get('task_id') != record['task_id']
                or info['revision'] == info['head']
                or git(nested, 'rev-parse', '--absolute-git-dir') != str(admin)
                or git(nested, 'rev-parse', '--path-format=absolute', '--git-common-dir') != str(admin)
                or git(nested, 'rev-parse', 'HEAD') != info['revision']
                or git(nested, 'remote', 'get-url', 'origin') != info['url']
                or git(nested, 'config', 'protocol.allow') != 'never'
                or (admin / 'objects/info/alternates').exists()):
            return False
        for name, saved in info['files'].items():
            target = layers.validate_path(nested, name)
            if hashlib.sha256(target.read_bytes()).hexdigest() != saved['sha256']:
                return False
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError):
        return False
    return True


def tree(folder, source=False):
    """Fingerprint every ordinary disk file, including ignored and untracked data."""
    result = {}
    for current, dirs, files in os.walk(folder, followlinks=False):
        base = Path(current)
        if source and base == folder:
            files = [name for name in files if name != '.git']
        for name in dirs:
            nested = base / name
            if nested.is_symlink() or ((nested / '.git').exists()
                    and (source or not diagram_evidence(folder, nested))):
                raise ValueError('unknown nested directory: ' + str(nested))
        for name in files:
            path = base / name
            if path.is_symlink() or not path.is_file():
                raise ValueError('unsupported disk entry: ' + str(path))
            result[path.relative_to(folder).as_posix()] = layers.fingerprint(folder, path.relative_to(folder).as_posix()) if source else {
                'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                'executable': bool(path.stat().st_mode & 0o100)}
    return result


def index(source):
    flags = git(source, 'ls-files', '-v', '-z').split('\0')
    if any(row and (row[0].islower() or row[0] == 'S') for row in flags):
        raise ValueError('masked index entries; stop and inspect')
    entries = {}
    for row in git(source, 'ls-files', '--stage', '-z').split('\0'):
        if row:
            info, name = row.split('\t', 1)
            if not info.endswith(' 0') or info.split()[0] not in ('100644', '100755'):
                raise ValueError('unmerged or unsupported index; stop and inspect')
            entries[name] = info
    return entries


def undo_layers(source, folder, record):
    for key in ('personal_layer', 'fixed_layer'):
        if key not in record:
            continue
        layer = record[key]
        data = layers.load(folder, layer)
        layers.verify(source, layer['after'], 'release layer')
        command = ['git', '-C', str(source), 'apply', '-R', '-p2', '--whitespace=nowarn']
        subprocess.run([*command, '--check'], input=data, check=True)
        subprocess.run(command, input=data, check=True)
        layers.verify(source, layer['before'], 'release reverse layer')


def proof(root, folder, record):
    """Prove full checkout plus ordered layers. Retain any failed checkout for inspection."""
    parent = Path(tempfile.mkdtemp(prefix='source-compass-proof-', dir='/tmp'))
    rebuilt = layers.rebuild(root, folder, record, parent)
    source = Path(rebuilt['source_root'])
    disk, staged = tree(source, True), index(source)
    # Return the private proof to its clean commit before ordinary removal.
    undo_layers(source, folder, record)
    subprocess.run(['git', '-C', str(root), 'worktree', 'remove', str(source)], check=True)
    parent.rmdir()
    return disk, staged


def preview(root, folder, record, action):
    """Consent covers exact disk/index images, record files, identity and action."""
    require_phase(root, record)
    result = {'task_id': record['task_id'], 'task_path': str(folder), 'action': action,
              'revision': record['revision'], 'records': tree(folder), 'changes': [],
              'warning': 'Release removes only the owned checkout; old links may fail. Delete also removes task records, notes, diagrams and knowledge sources.'}
    if record.get('mode') not in ('pinned', 'personal'):
        if record.get('source_root') or record.get('source_head'):
            raise ValueError('unknown associated source; do not delete its task record')
        if action != 'delete':
            raise ValueError('ordinary workspace cannot be released')
        if receipt_path(root, record['task_id']).exists():
            # A copied or edited record cannot overwrite another local claim,
            # even when it presents itself as an ordinary workspace task.
            local_claim(root, folder, record)
    elif record.get('released'):
        claim = local_claim(root, folder, record)
        if claim['phase'] != 'released' or Path(claim['source_root']).exists():
            raise ValueError('released state mismatch; inspect local receipt')
        result['claim'] = claim
    else:
        claim = ownership(root, folder, record)
        if claim['phase'] != 'created':
            raise ValueError('incomplete lifecycle phase; inspect local receipt')
        source = Path(claim['source_root'])
        expected, expected_index = proof(root, folder, record)
        disk, staged = tree(source, True), index(source)
        result.update(claim=claim, disk=disk, index=staged)
        for name in sorted(set(disk) | set(staged) | set(expected) | set(expected_index)):
            if disk.get(name) != expected.get(name) or staged.get(name) != expected_index.get(name):
                result['changes'].append({'path': name, 'disk': disk.get(name), 'index': staged.get(name),
                    'expected_disk': expected.get(name), 'expected_index': expected_index.get(name)})
    result['token'] = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    return result


def perform(root, folder, record, args, publish):
    """Recheck consent under the caller's task lock; never force or unlock."""
    plan = preview(root, folder, record, args.command)
    if plan['token'] != args.token:
        raise ValueError('preview changed; stop and preview again')
    if sorted(args.discard, key=lambda x: x['path']) != plan['changes']:
        raise ValueError('unsaved changes; export first or explicitly authorize each exact change')
    claim = plan.get('claim')
    if claim and not record.get('released'):
        source = Path(claim['source_root'])
        # The verified proof supplies actual saved bytes for explicitly discarded paths.
        parent = Path(tempfile.mkdtemp(prefix='source-compass-discard-', dir='/tmp'))
        rebuilt = layers.rebuild(root, folder, record, parent)
        replacement = Path(rebuilt['source_root'])
        ownership(root, folder, record)
        if (tree(source, True) != plan['disk'] or index(source) != plan['index']
                or tree(folder) != plan['records']):
            raise ValueError('preview changed during preflight; inspect retained proof ' + str(parent))
        claim.update(phase='releasing', plan=deepcopy(plan))
        receipt = receipt_path(root, record['task_id'])
        publish(receipt, claim)
        for change in plan['changes']:
            name = change['path']
            path = layers.validate_path(source, name)
            if path.exists():
                path.unlink()
            layers.materialize(source, name, layers.image(replacement, name))
            # Restore only authorized staged changes; disk remains the saved layered image.
            if change['index'] != change['expected_index']:
                subprocess.run(['git', '-C', str(source), '--literal-pathspecs', 'restore',
                                '--staged', '--source=HEAD', '--', name], check=True)
        undo_layers(replacement, folder, record)
        subprocess.run(['git', '-C', str(root), 'worktree', 'remove', str(replacement)], check=True)
        parent.rmdir()
        ownership(root, folder, record)
        expected, expected_index = proof(root, folder, record)
        if tree(source, True) != expected or index(source) != expected_index:
            raise ValueError('source changed during release; inspect local phase record')
        undo_layers(source, folder, record)
        claim['phase'] = 'removing'
        publish(receipt, claim)
        subprocess.run(['git', '-C', str(root), 'worktree', 'remove', str(source)], check=True)
        claim['phase'] = 'released'
        publish(receipt, claim)
        record['released'] = True
    if args.command == 'archive-release':
        record['archived'] = True
    if args.command == 'delete':
        # Keep authoritative state until all other files are removed. The local
        # receipt retains the pre-delete manifest and state if a deletion fails.
        if tree(folder) != plan['records']:
            raise ValueError('task record files changed; preserve records and preview again')
        receipt = receipt_path(root, record['task_id'])
        receipt.parent.mkdir(mode=0o700, exist_ok=True)
        record['revision'] = record['task_id'] + ':' + uuid4().hex
        publish(receipt, {**(claim or {}), 'task_id': record['task_id'], 'task_path': str(folder),
                          'phase': 'deleting', 'plan': plan, 'state': record})
        publish(folder / 'state.json', record)
        for child in folder.iterdir():
            if child.name != 'state.json':
                if child.is_dir():
                    try:
                        shutil.rmtree(child)
                    except OSError as error:
                        raise RuntimeError(f'deletion incomplete; preserve {folder} and {receipt}') from error
                else:
                    child.unlink()
        (folder / 'state.json').unlink()
        try:
            folder.rmdir()
        except OSError:
            publish(folder / 'state.json', record)
            raise
        publish(receipt, {**(claim or {}), 'task_id': record['task_id'], 'task_path': str(folder),
                          'phase': 'deleted', 'plan': plan})
        return {'deleted': True, 'task_id': record['task_id'], 'warning': plan['warning']}
    return record


def restore(root, folder, record, publish):
    claim = local_claim(root, folder, record)
    source = Path(claim['source_root'])
    registered = git(root, 'worktree', 'list', '--porcelain')
    if (not record.get('released') or claim['phase'] != 'released' or source.exists()
            or str(source) in registered or source.resolve() != source):
        raise ValueError('original restore location is not free or not locally released')
    proof(root, folder, record)
    claim['phase'] = 'restoring'
    publish(receipt_path(root, record['task_id']), claim)
    selected = [(record[key], layers.load(folder, record[key]))
                for key in ('fixed_layer', 'personal_layer') if key in record]
    layers.checkout(root, source, record['source_head'], selected)
    register(root, folder, record, publish, restoring=True)
    ownership(root, folder, record)
    record['released'] = False
    return record
