"""Explicit file/layer selection and isolated ZIP transfer; never transport Git stores.

The archive is data, not authority. Import delegates every source, identity and
publication decision to bindings; its outer token only makes isolation repeatable.
"""
import hashlib
import io
import json
import os
import re
import stat
import subprocess
import zipfile
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import bindings
import layers

EVIDENCE_NOTICE = 'Git not carried; local evidence unavailable; fixed references require independent target verification'


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def fingerprint(data):
    return hashlib.sha256(data).hexdigest()


def safe_name(name):
    path = Path(name)
    if (not name or not path.parts or path.is_absolute() or path.as_posix() != name or '\\' in name
            or any(part in ('.', '..', '.git', '.source-compass') for part in path.parts)):
        raise ValueError('unsafe archive path: ' + name)
    return path


def carrier(name):
    """Only task records, saved layers and explicit note/diagram assets travel."""
    relative = safe_name(name)
    if (name not in ('state.json', 'snapshot.json', 'progress.md')
            and relative.parts[0] not in ('notes', 'diagrams')
            and not re.fullmatch(r'[0-9a-f]{64}(?:\.partial)?\.patch', name)):
        raise ValueError('forbidden archive carrier: ' + name)
    return relative


def export_plan(root, folder, record, args):
    """Suggest tracked layer paths, but include nothing without exact selection.

    Records and explanations may themselves quote source; authorization is per
    actual carrier, not a promise of content redaction or semantic sanitization.
    """
    if args.revision != record['revision']:
        raise ValueError('stale revision')
    if record.get('legacy') or not record.get('task_id'):
        raise ValueError('migrate legacy task before export')
    _, inventory, _ = bindings.inspect_task(folder)
    candidates, payload, missing = {}, {}, []
    portable = deepcopy(record)
    for key in ('binding_id', 'source_root', 'released'):
        portable.pop(key, None)
    portable['repository']['root'] = ''
    if portable.get('repository_hint'):
        portable['repository_hint'] = bindings.canonical_hint(portable['repository_hint'])
    for name, description in inventory.items():
        relative = Path(name)
        if '.git' in relative.parts or name.endswith('.patch'):
            continue
        if name not in ('state.json', 'snapshot.json', 'progress.md') and relative.parts[0] not in ('notes', 'diagrams'):
            continue
        key = 'file:' + name
        risk = 'record/explanation may quote source, sensitive text and historical permission; no local authority transfers'
        if relative.parts[0] == 'diagrams':
            risk = 'HTML/receipts/evidence may embed source; omitted Git evidence cannot be reverified'
        elif relative.parts[0] == 'notes':
            risk = 'original or AI notes may contain private text and source'
        candidates[key] = {'suggested': False, 'risk': risk, **description}
    selected = args.select
    if len(set(selected)) != len(selected):
        raise ValueError('duplicate selection')
    # Layers are selected by source-relative path, never by the enclosing patch
    # filename: a single patch can contain unrelated unapproved files.
    known_layers = []
    for field in ('fixed_layer', 'personal_layer'):
        if field in record:
            layer = record[field]
            for name, before in layer['before'].items():
                if before == layer['after'][name]:
                    continue
                candidates[field + ':' + name] = {
                    'suggested': before is not None and before != layer['after'][name], 'risk': 'patch includes context/deleted source or whole added file',
                    'dependency': layer['base'], 'before': before, 'after': layer['after'][name]}
            known_layers.append((field, layer))
    unknown = set(selected) - candidates.keys()
    if unknown:
        raise ValueError('unknown or forbidden selection: ' + ', '.join(sorted(unknown)))
    for key in selected:
        if not key.startswith('file:'):
            continue
        name = key[5:]
        carrier(name)
        if name == 'state.json':
            data = encoded(portable)
        elif name == 'snapshot.json':
            snapshot = bindings.load_json(folder / name)
            snapshot.get('repository', {}).pop('root', None)
            data = encoded(snapshot)
        else:
            data = (folder / name).read_bytes()
        payload[name] = (data, inventory[name]['executable'])
    if 'state.json' not in payload:
        missing.append('file:state.json')
    if 'progress' not in record and 'snapshot.json' in inventory and 'snapshot.json' not in payload:
        missing.append('file:snapshot.json')
    # Materialize both sides privately. Only approved source paths enter the
    # new diff; original complete layer metadata remains in the record so a
    # partial bundle cannot silently pretend to be a complete reading copy.
    with TemporaryDirectory(prefix='source-compass-export-') as temporary:
        work = Path(temporary)
        old = work / 'old'
        old.mkdir()
        last = max((index for index, (field, layer) in enumerate(known_layers)
                    if any(field + ':' + name in selected for name in layer['before'])), default=-1)
        names = set().union(*(set(layer['before']) for _, layer in known_layers[:last + 1]))
        for name in names:
            layers.validate_path(old, name)
            layers.materialize(old, name, layers.base_image(root, record['source_head'], name))
        for index, (field, layer) in enumerate(known_layers):
            changed = {name for name in layer['before'] if layer['before'][name] != layer['after'][name]}
            approved = {name for name in changed if field + ':' + name in selected}
            missing.extend(field + ':' + name for name in changed if name not in approved)
            if not changed:
                missing.append(field + ':patch')
            if index > last:
                continue
            data = layers.load(folder, layer)
            if approved:
                # Regenerate even complete selections: original patch carriers
                # can contain ignored trailers not attributable to any path.
                view = work / field
                before, after = view / 'old', view / 'new'
                before.mkdir(parents=True)
                after.mkdir()
                for name in approved:
                    layers.materialize(before, name, layers.image(old, name))
                layers.apply(old, layer, data)
                for name in approved:
                    layers.materialize(after, name, layers.image(old, name))
                diff = subprocess.run(['git', 'diff', '--no-index', '--binary', '--no-renames',
                                       '--no-ext-diff', '--no-textconv', '--', 'old', 'new'],
                                      cwd=view, stdout=subprocess.PIPE)
                if diff.returncode != 1 or not diff.stdout:
                    raise ValueError('selected subpatch has no reproducible change')
                if approved == changed:
                    if diff.stdout != data:
                        raise ValueError('noncanonical layer carrier: ' + field)
                    name = layer['sha256'] + '.patch'
                else:
                    name = fingerprint(diff.stdout) + '.partial.patch'
                payload[name] = (diff.stdout, False)
                continue
            layers.apply(old, layer, data)
    if len({name.casefold() for name in payload}) != len(payload):
        raise ValueError('duplicate or ambiguous outgoing archive paths')
    files = {name: {'sha256': fingerprint(data), 'executable': executable}
             for name, (data, executable) in sorted(payload.items())}
    manifest = {'format': 1, 'task_name': folder.name, 'selected': selected,
                'required_commit': record.get('source_head', record['repository'].get('head')),
                'dependencies': {field: layer['base'] for field, layer in known_layers},
                'files': files, 'missing': sorted(missing),
                'local_git_evidence': EVIDENCE_NOTICE}
    excluded = sorted(name for name in inventory if 'file:' + name not in candidates)
    result = {'candidates': candidates, 'excluded_files': excluded, 'selected': selected, 'files': files,
              'missing': manifest['missing'], 'restorable': not missing,
              'dependencies': manifest['dependencies'], 'manifest': manifest,
              'source_revision': record['revision'], 'source_inventory': inventory}
    result['token'] = bindings.fingerprint(result)
    return result, manifest, payload


def export(root, folder, record, args):
    checked, manifest, payload = export_plan(root, folder, record, args)
    if checked['token'] != args.token:
        raise ValueError('export preview changed')
    output = Path(args.output).absolute()
    if output.resolve() != output or not output.parent.is_dir():
        raise ValueError('unsafe export destination')
    # Exclusive creation preserves every existing file, including previous ZIPs.
    with os.fdopen(os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as stream, \
            zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('transfer.json', encoded(manifest))
        for name, (data, executable) in sorted(payload.items()):
            entry = zipfile.ZipInfo('task/' + name)
            entry.external_attr = (stat.S_IFREG | (0o700 if executable else 0o600)) << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry, data)
    # Check the actual written carrier, not only the intended in-memory set.
    with zipfile.ZipFile(output) as archive:
        names = archive.namelist()
        if len(names) != len(payload) + 1 or set(names) != {'transfer.json', *('task/' + name for name in payload)}:
            raise ValueError('written archive member mismatch: ' + str(output))
        if archive.read('transfer.json') != encoded(manifest):
            raise ValueError('written archive manifest mismatch: ' + str(output))
        for name, (data, _) in payload.items():
            if archive.read('task/' + name) != data:
                raise ValueError('written archive content mismatch: ' + name)
    return {'archive': str(output), 'sha256': fingerprint(output.read_bytes()), **checked}


def unpack(data, temporary, task_path, root):
    """Validate the entire member set before writing any entry; never extractall."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        infos = archive.infolist()
        names = [entry.filename for entry in infos]
        if len({name.casefold() for name in names}) != len(names):
            raise ValueError('duplicate or ambiguous archive entries')
        for entry in infos:
            safe_name(entry.filename)
            mode = entry.external_attr >> 16
            if (entry.filename != entry.orig_filename or entry.is_dir() or entry.flag_bits & 1
                    or stat.S_IFMT(mode) not in (0, stat.S_IFREG)):
                raise ValueError('unsupported archive entry: ' + entry.filename)
        try:
            manifest = json.loads(archive.read('transfer.json'))
        except (KeyError, ValueError) as error:
            raise ValueError('invalid transfer.json: ' + str(error)) from error
        if manifest['format'] != 1:
            raise ValueError('unsupported transfer format')
        task_path(root, manifest['task_name'])
        files = manifest['files']
        if set(names) != {'transfer.json', *('task/' + name for name in files)}:
            raise ValueError('archive contains unlisted or missing files')
        if manifest['missing']:
            raise ValueError('partial transfer cannot restore: ' + ', '.join(manifest['missing']))
        if 'state.json' not in files:
            raise ValueError('archive missing required state.json')
        try:
            state = json.loads(archive.read('task/state.json'))
        except ValueError as error:
            raise ValueError('invalid archive state.json: ' + str(error)) from error
        if state.get('legacy'):
            raise ValueError('archive requires modern state; migrate legacy before export')
        incoming = temporary / manifest['task_name']
        incoming.mkdir(mode=0o700)
        for name, expected in files.items():
            relative = carrier(name)
            content = archive.read('task/' + name)
            if fingerprint(content) != expected['sha256']:
                raise ValueError('archive content mismatch: ' + name)
            if type(expected['executable']) is not bool:
                raise ValueError('invalid archive file mode: ' + name)
            target = incoming / relative
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            target.write_bytes(content)
            target.chmod(0o700 if expected['executable'] else 0o600)
    return incoming, manifest


def import_archive(root, repo, args, task_path, ensure_local_storage, publish, migrate):
    archive = Path(args.archive).absolute()
    if archive.resolve() != archive or not archive.is_file():
        raise ValueError('unsafe archive source')
    data = archive.read_bytes()
    with TemporaryDirectory(prefix='source-compass-import-') as temporary:
        incoming, manifest = unpack(data, Path(temporary), task_path, root)
        inner = SimpleNamespace(directory=str(incoming), name=args.name,
                                repository_hint=args.repository_hint, parent=args.parent)
        planned, _, _ = bindings.plan(root, repo, inner, task_path)
        stable = deepcopy(planned)
        for key in ('incoming', 'token'):
            stable.pop(key)
        outer = {'archive_sha256': fingerprint(data), 'target_plan': stable,
                 'missing': manifest['missing'], 'local_git_evidence': EVIDENCE_NOTICE}
        outer['token'] = bindings.fingerprint(outer)
        if args.command == 'import-plan':
            return outer
        if args.token != outer['token']:
            raise ValueError('import preview changed')
        inner.token = planned['token']
        result = bindings.rebind(root, repo, inner, task_path, ensure_local_storage, publish, migrate)
        if result.get('status') == 'duplicate':
            return {'status': 'duplicate', 'task': Path(result['existing']).name,
                    'path': result['existing'], 'task_id': result['task_id']}
        return result
