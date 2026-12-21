"""Transfer checks use only new private /tmp repositories and public CLIs."""
import hashlib
import io
import json
import stat
import unittest
import zipfile
from pathlib import Path

import test_rebind


class TransferTests(unittest.TestCase):
    a: Path
    b: Path
    base: Path
    # Reuse only the fresh synthetic-repository fixture and CLI adapter, not
    # Ticket 11 test methods: its accepted evidence is not rerun by this suite.
    setUp = test_rebind.RebindTests.setUp
    git = test_rebind.RebindTests.git
    cli = test_rebind.RebindTests.cli

    def test_partial_layer_excludes_new_file_then_complete_personal_copy_restores(self):
        for root in (self.a, self.b):
            (root / 'unchanged.py').write_text('UNCHANGED_SOURCE_MUST_NOT_BE_CARRIED\n')
            self.git(root, 'add', 'unchanged.py')
            self.git(root, 'commit', '-qm', 'same baseline')
        (self.a / 'sample.py').write_text('x = 2\n')
        (self.a / 'private.py').write_text('UNSELECTED_SOURCE_SENTINEL\n')
        task = self.cli(self.a, 'pin', 'layers', 'HEAD', str(self.base), '--confirm', '--personal',
                        '--disk', 'sample.py', '--disk', 'unchanged.py', '--untracked', 'private.py')
        source = Path(task['source_root'])
        (source / 'sample.py').write_text('x = 3\n')
        captured = self.cli(self.a, 'capture', task['task'], task['revision'], '--confirm', '--disk', 'sample.py')
        saved = self.cli(self.a, 'save', task['task'], captured['revision'], 'sample.py', content='S1')
        local = self.cli(self.a, 'prepare', task['task'], 'local', 'sample.py', '--allow-snapshot', module='diagrams')
        local_folder = Path(local['directory'])
        version = local_folder.name
        manifest_bytes = (local_folder / 'manifest.json').read_bytes()
        # Synthetic view/receipt bytes only; no native-renderer or browser claim.
        (local_folder / 'index.html').write_text('<html>historical synthetic view</html>')
        (local_folder / 'receipt.txt').write_bytes(b'synthetic prior receipt; not native validation\n')
        # Raw patches are data carriers too: an ignored trailing text payload
        # must not be exported merely because the changed paths were approved.
        selected = ['file:state.json', 'fixed_layer:sample.py', 'personal_layer:sample.py']
        flags = [part for key in selected for part in ('--select', key)]
        partial = self.cli(self.a, 'export-plan', task['task'], saved['revision'], *flags)
        self.assertFalse(partial['restorable'])
        self.assertIn('fixed_layer:private.py', partial['missing'])
        self.assertTrue(partial['candidates']['fixed_layer:sample.py']['suggested'])
        self.assertFalse(partial['candidates']['fixed_layer:private.py']['suggested'])
        package = self.base / 'partial.zip'
        self.cli(self.a, 'export', task['task'], saved['revision'], partial['token'], str(package), *flags, '--confirm')
        with zipfile.ZipFile(package) as archive:
            self.assertNotIn(b'UNSELECTED_SOURCE_SENTINEL', b''.join(archive.read(n) for n in archive.namelist()))
        parent = self.base / 'destination'
        parent.mkdir()
        self.cli(self.b, 'import-plan', str(package), '--parent', str(parent), error='partial transfer cannot restore')
        self.assertFalse((self.b / '.source-compass').exists())
        flags += ['--select', 'fixed_layer:private.py']
        for name in ('manifest.json', 'index.html', 'receipt.txt', 'evidence/sample.py'):
            flags += ['--select', 'file:diagrams/' + version + '/' + name]
        complete = self.cli(self.a, 'export-plan', task['task'], saved['revision'], *flags)
        package = self.base / 'complete.zip'
        self.assertTrue(complete['restorable'])
        self.cli(self.a, 'export', task['task'], saved['revision'], complete['token'], str(package), *flags, '--confirm')
        with zipfile.ZipFile(package) as archive:
            self.assertNotIn(b'UNCHANGED_SOURCE_MUST_NOT_BE_CARRIED', b''.join(archive.read(n) for n in archive.namelist()))
        preview = self.cli(self.b, 'import-plan', str(package), '--parent', str(parent))
        restored = self.cli(self.b, 'import', str(package), preview['token'], '--parent', str(parent), '--confirm')
        self.assertEqual((Path(restored['source_root']) / 'sample.py').read_text(), 'x = 3\n')
        self.assertEqual((Path(restored['source_root']) / 'private.py').read_text(), 'UNSELECTED_SOURCE_SENTINEL\n')
        self.assertEqual((self.b / 'sample.py').read_text(), 'x = 1\n')
        self.assertEqual(self.cli(self.b, 'resume', restored['task'])['mode'], 'personal')
        moved_diagram = Path(restored['path']) / 'diagrams' / version
        self.assertEqual((moved_diagram / 'manifest.json').read_bytes(), manifest_bytes)
        self.assertEqual((moved_diagram / 'receipt.txt').read_bytes(), (local_folder / 'receipt.txt').read_bytes())
        self.assertFalse((moved_diagram / 'evidence/.git').exists())
        self.cli(self.b, 'verify', restored['task'], version, '--historical', module='diagrams',
                 error='missing trusted local evidence')
        self.assertEqual((local_folder / 'manifest.json').read_bytes(), manifest_bytes)
        folder = Path(task['path'])
        record = json.loads((folder / 'state.json').read_bytes())
        extra = (folder / (record['fixed_layer']['sha256'] + '.patch')).read_bytes() + b'\n# UNAUTHORIZED_TRAILER\n'
        digest = hashlib.sha256(extra).hexdigest()
        (folder / (digest + '.patch')).write_bytes(extra)
        record['fixed_layer']['sha256'] = digest
        record['personal_layer']['base'] = digest
        (folder / 'state.json').write_text(json.dumps(record))
        self.cli(self.a, 'export-plan', task['task'], saved['revision'], *flags,
                 error='noncanonical layer carrier')

    def test_missing_objects_layers_and_preimages_reject_without_consuming_identity(self):
        (self.a / 'sample.py').write_text('x = 2\n')
        task = self.cli(self.a, 'pin', 'dependency', 'HEAD', str(self.base), '--confirm', '--disk', 'sample.py')
        saved = self.cli(self.a, 'save', task['task'], task['revision'], 'sample.py', content='S1')
        flags = ['--select', 'file:state.json', '--select', 'fixed_layer:sample.py']
        export = self.cli(self.a, 'export-plan', task['task'], saved['revision'], *flags)
        package = self.base / 'dependencies.zip'
        self.cli(self.a, 'export', task['task'], saved['revision'], export['token'], str(package), *flags, '--confirm')
        # Missing source layers do not prevent a records-only partial backup;
        # selected layer materialization still requires its actual dependencies.
        layer_path = Path(task['path']) / (saved['fixed_layer']['sha256'] + '.patch')
        held = self.base / 'held.patch'
        layer_path.rename(held)
        records_only = self.cli(self.a, 'export-plan', task['task'], saved['revision'], '--select', 'file:state.json')
        self.assertFalse(records_only['restorable'])
        self.assertEqual(records_only['manifest']['required_commit'], saved['source_head'])
        held.rename(layer_path)
        parent = self.base / 'fresh'
        parent.mkdir()
        options = ['--parent', str(parent)]
        commit = saved['source_head']
        obj = self.b / '.git/objects' / commit[:2] / commit[2:]
        backup = self.base / 'missing-object'
        obj.rename(backup)
        self.cli(self.b, 'import-plan', str(package), *options, error='missing commit')
        backup.rename(obj)
        with zipfile.ZipFile(package) as archive:
            members = {name: archive.read(name) for name in archive.namelist()}
        for conflict in (False, True):
            altered = dict(members)
            manifest = json.loads(altered['transfer.json'])
            if conflict:
                record = json.loads(altered['task/state.json'])
                record['fixed_layer']['before']['sample.py']['sha256'] = '0' * 64
                altered['task/state.json'] = json.dumps(record).encode()
                manifest['files']['state.json']['sha256'] = hashlib.sha256(altered['task/state.json']).hexdigest()
            else:
                patch = saved['fixed_layer']['sha256'] + '.patch'
                del manifest['files'][patch]
                del altered['task/' + patch]
            altered['transfer.json'] = json.dumps(manifest).encode()
            damaged = self.base / 'damaged.zip'
            with zipfile.ZipFile(damaged, 'w') as archive:
                for name, data in altered.items():
                    archive.writestr(name, data)
            self.cli(self.b, 'import-plan', str(damaged), *options,
                     error='preimage mismatch' if conflict else 'missing or redirected patch')
            self.assertEqual(list(parent.iterdir()), [])
            self.assertFalse((self.b / '.source-compass').exists())
            self.assertFalse((self.b / '.git/source-compass-bindings').exists())
        preview = self.cli(self.b, 'import-plan', str(package), *options)
        restored = self.cli(self.b, 'import', str(package), preview['token'], *options, '--confirm')
        self.assertEqual(restored['task_id'], task['task_id'])
        self.assertEqual((Path(restored['source_root']) / 'sample.py').read_text(), 'x = 2\n')
        self.assertEqual(self.cli(self.b, 'resume', restored['task'])['unchanged'], ['sample.py'])

    def test_archive_boundaries_and_outer_token_stop_before_publication(self):
        task = self.cli(self.a, 'new', 'boundaries')
        saved = self.cli(self.a, 'save', task['task'], task['revision'], 'sample.py', content='S1')
        flags = ['--select', 'file:state.json']
        note = Path(task['path']) / 'notes/raw/note.md'
        note.parent.mkdir(parents=True)
        note.write_text('private optional note')
        plan = self.cli(self.a, 'export-plan', task['task'], saved['revision'], *flags)
        package = self.base / 'safe.zip'
        self.cli(self.a, 'export', task['task'], saved['revision'], plan['token'], str(package),
                 *flags, '--select', 'file:notes/raw/note.md', '--confirm', error='export preview changed')
        self.assertFalse(package.exists())
        state = Path(task['path']) / 'state.json'
        original_state = state.read_bytes()
        changed = json.loads(original_state)
        changed['progress'] = 'changed without updating revision'
        state.write_text(json.dumps(changed))
        self.cli(self.a, 'export', task['task'], saved['revision'], plan['token'], str(package),
                 *flags, '--confirm', error='export preview changed')
        self.assertFalse(package.exists())
        state.write_bytes(original_state)
        self.cli(self.a, 'export', task['task'], saved['revision'], plan['token'], str(package), *flags, '--confirm')
        original = package.read_bytes()
        self.cli(self.a, 'export', task['task'], saved['revision'], plan['token'], str(package),
                 *flags, '--confirm', error='File exists')
        self.assertEqual(package.read_bytes(), original)
        with zipfile.ZipFile(io.BytesIO(original)) as archive:
            members = {name: archive.read(name) for name in archive.namelist()}
        for name, declared, mode in [('task/extra.txt', False, stat.S_IFREG),
                                     ('task/../escape', True, stat.S_IFREG),
                                     ('task/.git/config', True, stat.S_IFREG),
                                     ('task/.gitconfig', True, stat.S_IFREG),
                                     ('task/STATE.json', True, stat.S_IFREG),
                                     ('task/notes/link', True, stat.S_IFLNK)]:
            manifest = json.loads(members['transfer.json'])
            if declared:
                manifest['files'][name[5:]] = {'sha256': hashlib.sha256(b'external').hexdigest(), 'executable': False}
            malformed = self.base / 'malformed.zip'
            with zipfile.ZipFile(malformed, 'w') as archive:
                archive.writestr('transfer.json', json.dumps(manifest))
                archive.writestr('task/state.json', members['task/state.json'])
                entry = zipfile.ZipInfo(name)
                entry.external_attr = (mode | 0o600) << 16
                archive.writestr(entry, b'external')
            self.cli(self.b, 'import-plan', str(malformed), error='archive')
            self.assertFalse((self.b / '.source-compass').exists())
            self.assertFalse((self.b / '.git/source-compass-bindings').exists())
        manifest = json.loads(members['transfer.json'])
        fake_legacy = json.loads(members['task/state.json'])
        fake_legacy['legacy'] = True
        fake_bytes = json.dumps(fake_legacy).encode()
        manifest['files']['state.json']['sha256'] = hashlib.sha256(fake_bytes).hexdigest()
        with zipfile.ZipFile(malformed, 'w') as archive:
            archive.writestr('transfer.json', json.dumps(manifest))
            archive.writestr('task/state.json', fake_bytes)
        self.cli(self.b, 'import-plan', str(malformed), error='archive requires modern state')
        manifest = json.loads(members['transfer.json'])
        manifest['files']['state.json']['executable'] = 'false'
        with zipfile.ZipFile(malformed, 'w') as archive:
            archive.writestr('transfer.json', json.dumps(manifest))
            archive.writestr('task/state.json', members['task/state.json'])
        self.cli(self.b, 'import-plan', str(malformed), error='invalid archive file mode')
        preview = self.cli(self.b, 'import-plan', str(package))
        package.write_bytes(original + b'changed bytes')
        self.cli(self.b, 'import', str(package), preview['token'], '--confirm', error='import preview changed')
        package.write_bytes(original)
        occupied = self.cli(self.b, 'new', 'boundaries')
        self.cli(self.b, 'import', str(package), preview['token'], '--confirm', error='import preview changed')
        new = self.cli(self.b, 'import-plan', str(package))
        result = self.cli(self.b, 'import', str(package), new['token'], '--confirm')
        self.assertNotEqual(result['task'], occupied['task'])
        self.assertTrue(Path(occupied['path'], 'state.json').exists())

    def test_selected_workspace_roundtrip_preserves_position_and_excludes_unselected_notes(self):
        task = self.cli(self.a, 'new', 'transfer')
        saved = self.cli(self.a, 'save', task['task'], task['revision'], 'sample.py',
                         '--reading', '{"next":"S2","depth":"实现","stack":["N1"]}', content='S1')
        folder = Path(task['path'])
        (folder / 'private.txt').write_text('UNAUTHORIZED_SENTINEL')
        diagram = self.cli(self.a, 'prepare', task['task'], 'fixed', 'sample.py', module='diagrams')
        version = Path(diagram['directory']).name
        manifest = Path(diagram['directory'], 'manifest.json').read_bytes()
        selected = ['--select', 'file:state.json', '--select', 'file:diagrams/' + version + '/manifest.json']
        plan = self.cli(self.a, 'export-plan', task['task'], saved['revision'], *selected)
        archive = self.base / 'reading.zip'
        self.cli(self.a, 'export', task['task'], saved['revision'], plan['token'], str(archive),
                 *selected, '--confirm')
        with zipfile.ZipFile(archive) as bundle:
            self.assertEqual(set(bundle.namelist()), {'transfer.json', 'task/state.json',
                                                     'task/diagrams/' + version + '/manifest.json'})
            self.assertNotIn(b'UNAUTHORIZED_SENTINEL', b''.join(bundle.read(n) for n in bundle.namelist()))
            portable = json.loads(bundle.read('task/state.json'))
            self.assertNotIn('binding_id', portable)
            self.assertNotIn('source_root', portable)
        preview = self.cli(self.b, 'import-plan', str(archive))
        self.assertEqual(preview['missing'], [])
        result = self.cli(self.b, 'import', str(archive), preview['token'], '--confirm')
        resumed = self.cli(self.b, 'resume', result['task'])
        self.assertEqual(resumed['reading']['next'], 'S2')
        self.assertEqual(resumed['reading']['stack'], ['N1'])
        self.assertEqual(result['task_id'], saved['task_id'])
        self.assertTrue(self.cli(self.b, 'verify', result['task'], version, '--historical', module='diagrams')['historical_verified'])
        self.assertEqual(Path(result['path'], 'diagrams', version, 'manifest.json').read_bytes(), manifest)
        duplicate_plan = self.cli(self.b, 'import-plan', str(archive))
        duplicate = self.cli(self.b, 'import', str(archive), duplicate_plan['token'], '--confirm')
        self.assertEqual(duplicate['status'], 'duplicate')
        self.assertEqual(duplicate['task'], result['task'])
        self.assertEqual(duplicate['path'], result['path'])
        self.assertEqual(json.loads((folder / 'state.json').read_text())['revision'], saved['revision'])

