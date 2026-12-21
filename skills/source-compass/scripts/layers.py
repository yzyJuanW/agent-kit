"""Local, explicitly selected layers. Never stage or commit in the source repository."""
import hashlib
import os
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4


def validate_path(root, name):
    """Check paths before reading bytes, including missing files under links."""
    path = root / name
    if (not name or Path(name).is_absolute() or '..' in Path(name).parts
            or Path(name).as_posix() != name or '.git' in Path(name).parts
            or '.source-compass' in Path(name).parts or path.resolve() != path
            or path.is_symlink() or (path.exists() and not path.is_file())):
        raise ValueError('unsafe layer path: ' + name)
    return path


def image(root, name):
    path = validate_path(root, name)
    if not path.exists():
        return None
    return path.read_bytes(), bool(path.stat().st_mode & 0o100)


def fingerprint(root, name):
    value = image(root, name)
    if value is None:
        return None
    data, executable = value
    return {'sha256': hashlib.sha256(data).hexdigest(), 'executable': executable}


def materialize(root, name, value):
    if value is not None:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value[0])
        path.chmod(0o755 if value[1] else 0o644)


def base_image(root, commit, name):
    entry = subprocess.check_output(['git', '--literal-pathspecs', 'ls-tree', '-z', commit,
                                     '--', name], cwd=root)
    if not entry:
        return None
    mode, kind, oid = entry.split(b'\t', 1)[0].split()
    if mode not in (b'100644', b'100755') or kind != b'blob':
        raise ValueError('unsupported base path: ' + name)
    return subprocess.check_output(['git', 'cat-file', 'blob', oid], cwd=root), mode == b'100755'


def verify(root, expected, phase):
    for name, value in expected.items():
        if fingerprint(root, name) != value:
            raise ValueError(f'{phase} mismatch: {name} in {root}')


def load(folder, layer):
    digest = layer['sha256']
    if not re.fullmatch('[0-9a-f]{64}', digest):
        raise ValueError('invalid patch id')
    path = folder / (digest + '.patch')
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'missing or redirected patch: {path}')
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f'patch checksum mismatch: {path}')
    return data


def apply(root, layer, data):
    verify(root, layer['before'], 'preimage')
    # Each diff was taken between two private directories (a/old, b/new).
    command = ['git', 'apply', '-p2', '--whitespace=nowarn']
    stats = subprocess.check_output([*command, '--numstat', '-z'], cwd=root, input=data)
    touched = {row.split(b'\t', 2)[2].decode() for row in stats.split(b'\0') if row}
    if set(layer['before']) != set(layer['after']) or not touched.issubset(layer['before']):
        raise ValueError('unexpected patch paths')
    subprocess.run([*command, '--check'], cwd=root, input=data, check=True)
    subprocess.run(command, cwd=root, input=data, check=True)
    verify(root, layer['after'], 'postimage')


def check_selection(source, name):
    path = validate_path(source, name)
    for parent in path.parents:
        if parent == source:
            break
        if (parent / '.git').exists():
            raise ValueError('nested repository: ' + name)
    attrs = subprocess.check_output(['git', 'check-attr', '-z', 'filter', 'ident', 'eol',
                                     'working-tree-encoding', 'text', '--', name], cwd=source)
    if any(value not in (b'unspecified', b'unset') for value in attrs.split(b'\0')[2::3]):
        raise ValueError('unsupported Git conversion: ' + name)
    if subprocess.check_output(['git', '--literal-pathspecs', 'ls-files', '-u', '--', name], cwd=source):
        raise ValueError('unresolved index conflict: ' + name)


def build(root, commit, source, args, fixed=None):
    """Build a binary patch against the commit or its exact fixed overlay.

    Only selected paths enter the diff. Recreate the fixed layer in scratch,
    not in the live checkout, so edits to the same file remain distinct.
    """
    selected = set(args.disk + args.untracked)
    if not selected or len(selected) != len(args.disk) + len(args.untracked):
        raise ValueError('select each layer path exactly once')
    with TemporaryDirectory() as work:
        old, new = Path(work).resolve() / 'old', Path(work).resolve() / 'new'
        old.mkdir()
        new.mkdir()
        for name in selected:
            check_selection(source, name)
        for name in selected | (set(fixed[0]['before']) if fixed else set()):
            validate_path(old, name)
            materialize(old, name, base_image(root, commit, name))
        if fixed:
            apply(old, *fixed)
        for name in selected:
            # Classify against this layer's baseline, not the live Git index.
            exists = (old / name).exists()
            if exists and name in args.untracked:
                raise ValueError('existing layer path requires --disk: ' + name)
            if not exists and name not in args.untracked:
                raise ValueError('explicit --untracked required: ' + name)
            materialize(new, name, image(source, name))
        # Unselected fixed files must not appear as personal deletions.
        if fixed:
            for name in set(fixed[0]['after']) - selected:
                materialize(new, name, image(old, name))
        before = {name: fingerprint(old, name) for name in sorted(selected)}
        after = {name: fingerprint(new, name) for name in sorted(selected)}
        diff = subprocess.run(['git', 'diff', '--no-index', '--binary', '--no-renames',
                               '--no-ext-diff', '--no-textconv', '--', 'old', 'new'],
                              cwd=work, stdout=subprocess.PIPE)
        if diff.returncode != 1 or not diff.stdout:
            raise ValueError('expected a nonempty, reproducible layer diff')
        layer = {'before': before, 'after': after, 'sha256': hashlib.sha256(diff.stdout).hexdigest(),
                 'base': fixed[0]['sha256'] if fixed else commit}
        apply(old, layer, diff.stdout)
        return layer, diff.stdout


def store(folder, layer, data):
    path = folder / (layer['sha256'] + '.patch')
    if path.exists():
        load(folder, layer)
    else:
        # Patches can contain entire files, including deleted private content.
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as stream:
            stream.write(data)


def checkout(root, source, commit, layers):
    """Only a fresh detached worktree may receive patches. Keep failures for inspection."""
    try:
        subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', 'worktree', 'add',
                        '--detach', str(source), commit], cwd=root, check=True, stdout=subprocess.PIPE)
        for layer, data in layers:
            apply(source, layer, data)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise RuntimeError(f'checkout failed; inspect {source}: {error}') from error


def rebuild(root, folder, record, parent):
    commit = record['source_head']
    if not re.fullmatch('[0-9a-f]{40}|[0-9a-f]{64}', commit):
        raise ValueError('expected a full commit ID')
    subprocess.run(['git', 'cat-file', '-e', commit + '^{commit}'], cwd=root, check=True)
    layers = []
    dependency = commit
    for key in ('fixed_layer', 'personal_layer'):
        if key in record:
            layer = record[key]
            if layer['base'] != dependency:
                raise ValueError(f'missing or mismatched dependency for {key}')
            layers.append((layer, load(folder, layer)))
            dependency = layer['sha256']
    source = parent / ('source-compass-' + uuid4().hex)
    checkout(root, source, commit, layers)
    return {'source_root': str(source), 'source_head': commit}
