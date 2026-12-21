"""Ticket 11 public CLI checks, exclusively in fresh /tmp synthetic repositories."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class RebindTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='sc-rebind-', dir='/tmp')
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1', TMPDIR=str(self.base),
                        GIT_AUTHOR_DATE='2020-01-01T00:00:00Z', GIT_COMMITTER_DATE='2020-01-01T00:00:00Z')
        self.a, self.b = self.base / 'a', self.base / 'b'
        for root in (self.a, self.b):
            root.mkdir()
            self.git(root, 'init', '-q', '-b', 'main')
            self.git(root, 'remote', 'add', 'origin', 'https://example.invalid/team/demo.git')
            (root / 'sample.py').write_text('x = 1\n')
            self.git(root, 'add', 'sample.py')
            self.git(root, 'commit', '-qm', 'synthetic')
        self.assertEqual(self.git(self.a, 'rev-parse', 'HEAD'), self.git(self.b, 'rev-parse', 'HEAD'))

    def git(self, root, *args):
        return subprocess.check_output(['git', '-c', 'user.name=Synthetic', '-c',
                                        'user.email=sample@example.invalid', *args],
                                       cwd=root, env=self.env, text=True).strip()

    def cli(self, root, *args, content=None, error=None, module='tasks') -> dict:
        result = subprocess.run([sys.executable, '-B', str(Path(__file__).with_name(module + '.py')), *args],
                                cwd=root, env=self.env, text=True, input=content, capture_output=True)
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
            return {'stderr': result.stderr}
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_missing_internal_segment_references_block_both_plan_and_execution(self):
        task = self.cli(self.a, 'pin', 'segments', 'HEAD', str(self.base), '--confirm')
        a = {'id': 'A', 'kind': 'body', 'path': 'sample.py', 'symbol': 'x', 'scope': 'A',
             'summary': 'A', 'start': 1, 'end': 1, 'depth': '实现', 'view': '运行过程'}
        b = {**a, 'id': 'B', 'scope': 'B', 'summary': 'B', 'requires': ['A']}
        saved = self.cli(self.a, 'save', task['task'], task['revision'], 'sample.py',
                         '--segment', json.dumps(a), '--segment', json.dumps(b), '--step', 'A和B讲解',
                         '--reading', '{"references":[{"task_id":"other","step_id":"missing","segment_id":"foreign"}]}',
                         content='S1；下一S2')
        pending = self.base / task['task']
        shutil.copytree(task['path'], pending)
        state = pending / 'state.json'
        original = state.read_bytes()
        parent = self.base / 'new-copies'
        parent.mkdir()
        args = ('--parent', str(parent))
        valid = self.cli(self.b, 'rebind-plan', str(pending), *args)
        broken = json.loads(original)
        del broken['segments']['A']
        state.write_text(json.dumps(broken))
        damaged = state.read_bytes()
        for command in [('rebind-plan', str(pending), *args),
                        ('rebind', str(pending), valid['token'], '--confirm', *args)]:
            error = self.cli(self.b, *command, error='missing internal segment references')['stderr']
            self.assertIn('segment B requires A', error)
            self.assertIn('segment B basis A', error)
            self.assertIn('step ' + next(iter(saved['steps'])) + ' segments A', error)
            self.assertEqual(state.read_bytes(), damaged)
            self.assertEqual(Path(task['path'], 'state.json').read_bytes(), original)
            self.assertEqual(list(parent.iterdir()), [])
            self.assertFalse((self.b / '.source-compass').exists())
            self.assertFalse((self.b / '.git/source-compass-bindings').exists())
            self.assertFalse((self.b / '.git/source-compass-local').exists())
            self.assertEqual(self.git(self.b, 'worktree', 'list', '--porcelain').count('worktree '), 1)
        # Restoring the missing body must allow retry. Optional old fields and
        # cross-task pure references do not become mandatory internal edges.
        repaired = json.loads(original)
        repaired['segments']['A'].pop('requires', None)
        repaired['steps']['old-optional'] = {'content': 'old explanation', 'delivery': 'unknown'}
        state.write_text(json.dumps(repaired))
        repaired_bytes = state.read_bytes()
        plan = self.cli(self.b, 'rebind-plan', str(pending), *args)
        bound = self.cli(self.b, 'rebind', str(pending), plan['token'], '--confirm', *args)
        self.assertEqual(self.cli(self.b, 'resume', bound['task'])['unchanged'], ['sample.py'])
        self.assertEqual(bound['task_id'], saved['task_id'])
        self.assertEqual(Path(task['path'], 'state.json').read_bytes(), original)
        self.assertEqual(state.read_bytes(), repaired_bytes)

    def test_missing_layers_objects_conflicts_and_unsafe_input_stop_before_publication(self):
        (self.a / 'sample.py').write_text('x = 2\n')
        task = self.cli(self.a, 'pin', 'fixed', 'HEAD', str(self.base), '--confirm', '--disk', 'sample.py')
        saved = self.cli(self.a, 'save', task['task'], task['revision'], 'sample.py', content='S1')
        pending = self.base / task['task']
        shutil.copytree(task['path'], pending)
        args = ('--parent', str(self.base))
        commit = saved['source_head']
        object_path = self.b / '.git/objects' / commit[:2] / commit[2:]
        object_path.rename(self.base / 'missing-object')
        patch = pending / (saved['fixed_layer']['sha256'] + '.patch')
        patch.rename(self.base / 'missing.patch')
        result = self.cli(self.b, 'rebind-plan', str(pending), *args, error='missing commit')
        self.assertIn('missing or redirected patch', result['stderr'])
        (self.base / 'missing-object').rename(object_path)
        (self.base / 'missing.patch').rename(patch)
        self.env['GIT_OBJECT_DIRECTORY'] = str(self.a / '.git/objects')
        self.cli(self.b, 'rebind-plan', str(pending), *args, error='GIT_OBJECT_DIRECTORY')
        del self.env['GIT_OBJECT_DIRECTORY']
        original = (pending / 'state.json').read_bytes()
        invalid = json.loads(original)
        invalid['fixed_layer']['before']['sample.py']['sha256'] = '0' * 64
        (pending / 'state.json').write_text(json.dumps(invalid))
        self.cli(self.b, 'rebind-plan', str(pending), *args, error='preimage mismatch')
        invalid = json.loads(original)
        invalid['personal_layer'] = {**invalid['fixed_layer'], 'base': 'f' * 64}
        (pending / 'state.json').write_text(json.dumps(invalid))
        self.cli(self.b, 'rebind-plan', str(pending), *args, error='mismatched dependency')
        invalid = json.loads(original)
        invalid['files'] = {'../outside.py': '0' * 64}
        (pending / 'state.json').write_text(json.dumps(invalid))
        self.cli(self.b, 'rebind-plan', str(pending), *args, error='unsafe layer path')
        (pending / 'state.json').write_bytes(original)
        outside = self.base / 'outside.py'
        outside.write_text('private synthetic sentinel')
        (pending / 'redirect').symlink_to(outside)
        self.cli(self.b, 'rebind-plan', str(pending), *args, error='unsupported disk entry')
        (pending / 'redirect').unlink()
        self.cli(self.b, 'rebind-plan', str(pending / '..' / pending.name), *args,
                 error='unsafe incoming task directory')
        bare = pending / 'unknown-bare'
        self.git(self.b, 'init', '--bare', '-q', str(bare))
        self.cli(self.b, 'rebind-plan', str(pending), *args, error='foreign Git administration')
        bare.rename(self.base / 'unknown-bare')
        self.cli(self.b, 'rebind-plan', str(pending), '--parent', str(pending), error='unsafe new worktree parent')
        self.assertFalse((self.b / '.source-compass').exists())
        self.assertEqual(outside.read_text(), 'private synthetic sentinel')
        self.assertEqual(self.git(self.b, 'worktree', 'list', '--porcelain').count('worktree '), 1)
        plan = self.cli(self.b, 'rebind-plan', str(pending), *args)
        exclude = self.b / '.git/info/exclude'
        exclude.rename(exclude.with_name('saved-exclude'))
        exclude.symlink_to(outside)
        self.cli(self.b, 'rebind', str(pending), plan['token'], '--confirm', *args, error='exclusion is redirected')
        self.assertFalse((self.b / '.source-compass').exists())
        self.assertEqual(outside.read_text(), 'private synthetic sentinel')
        self.assertEqual(Path(task['path'], 'state.json').read_bytes(), original)
        exclude.unlink()
        exclude.with_name('saved-exclude').rename(exclude)
        plan = self.cli(self.b, 'rebind-plan', str(pending), *args)
        bound = self.cli(self.b, 'rebind', str(pending), plan['token'], '--confirm', *args)
        self.assertEqual(bound['mode'], 'pinned')
        resumed = self.cli(self.b, 'resume', bound['task'])
        self.assertEqual(resumed['unchanged'], ['sample.py'])
        self.assertEqual((Path(resumed['source_root']) / 'sample.py').read_text(), 'x = 2\n')
        self.assertEqual((self.b / 'sample.py').read_text(), 'x = 1\n')

    def test_local_deleted_identity_is_not_revived_by_ordinary_rebind(self):
        task = self.cli(self.a, 'new', 'deleted')
        saved = self.cli(self.a, 'save', task['task'], task['revision'], 'sample.py', content='S1')
        pending = self.base / task['task']
        shutil.copytree(task['path'], pending)
        original = (pending / 'state.json').read_bytes()
        plan = self.cli(self.b, 'rebind-plan', str(pending))
        bound = self.cli(self.b, 'rebind', str(pending), plan['token'], '--confirm')
        deletion = self.cli(self.b, 'plan', bound['task'], bound['revision'], 'delete')
        self.cli(self.b, 'delete', bound['task'], bound['revision'], deletion['token'], '--confirm')
        self.cli(self.b, 'rebind-plan', str(pending), error='identity deleted on this host')
        self.assertFalse(Path(bound['path']).exists())
        self.assertEqual((pending / 'state.json').read_bytes(), original)
        self.assertEqual(saved['progress'], 'S1')

    def test_collision_fork_source_drift_and_repository_conflict_do_not_overwrite(self):
        self.git(self.a, 'remote', 'set-url', 'origin',
                 'https://alice:secret@example.invalid/team/demo.git?token=drop#fragment')
        task = self.cli(self.a, 'new', 'reading')
        self.assertEqual(task['repository_hint'], 'https://example.invalid/team/demo.git')
        saved = self.cli(self.a, 'save', task['task'], task['revision'], 'sample.py', content='S1')
        pending = self.base / task['task']
        shutil.copytree(task['path'], pending)
        original = (pending / 'state.json').read_bytes()
        clue_copy = self.base / 'clue-copy'
        shutil.copytree(pending, clue_copy)
        clue = json.loads(original)
        clue['repository_hint'] = 'https://alice:secret@example.invalid/team/demo.git?token=drop#fragment'
        (clue_copy / 'state.json').write_text(json.dumps(clue))
        clue_plan = self.cli(self.b, 'rebind-plan', str(clue_copy), '--name', task['task'])
        self.assertNotIn('secret', json.dumps(clue_plan))
        self.assertEqual(clue_plan['repository_clues']['recorded'], task['repository_hint'])
        plan = self.cli(self.b, 'rebind-plan', str(pending))
        (self.b / 'sample.py').write_text('wrong version\n')
        self.cli(self.b, 'rebind', str(pending), plan['token'], '--confirm', error='source content missing or changed')
        self.assertFalse((self.b / '.source-compass').exists())
        (self.b / 'sample.py').write_text('x = 1\n')
        self.git(self.b, 'remote', 'set-url', 'origin', 'https://example.invalid/other/repo.git')
        self.cli(self.b, 'rebind-plan', str(pending), '--repository-hint',
                 'https://example.invalid/other/repo.git', error='conflicting')
        self.git(self.b, 'remote', 'set-url', 'origin', 'https://example.invalid/team/demo.git')
        existing = self.cli(self.b, 'new', 'reading')
        before = Path(existing['path'], 'state.json').read_bytes()
        self.cli(self.b, 'rebind', str(pending), plan['token'], '--confirm', error='preview changed')
        plan = self.cli(self.b, 'rebind-plan', str(pending))
        bound = self.cli(self.b, 'rebind', str(pending), plan['token'], '--confirm')
        self.assertNotEqual(bound['task'], existing['task'])
        self.assertNotEqual(bound['task_id'], existing['task_id'])
        self.assertEqual(Path(existing['path'], 'state.json').read_bytes(), before)
        bound_before = Path(bound['path'], 'state.json').read_bytes()
        fork = json.loads(original)
        fork['reading'] = {'position': 'S9'}
        (pending / 'state.json').write_text(json.dumps(fork))
        self.cli(self.b, 'rebind-plan', str(pending), error='same identity fork')
        self.assertEqual(Path(bound['path'], 'state.json').read_bytes(), bound_before)
        self.assertEqual(Path(task['path'], 'state.json').read_bytes(), original)
        self.assertEqual(saved['progress'], 'S1')

    def test_internal_copy_and_missing_hint_require_explicit_local_evidence(self):
        task = self.cli(self.a, 'new', 'old-modern')
        saved = self.cli(self.a, 'save', task['task'], task['revision'], 'sample.py', content='S1')
        source_state = Path(task['path']) / 'state.json'
        record = json.loads(source_state.read_text())
        record.pop('repository_hint')
        record.pop('binding_id')
        source_state.write_text(json.dumps(record))
        (self.a / '.git/source-compass-bindings' / (task['task_id'] + '.json')).unlink()
        self.assertEqual(self.cli(self.a, 'resume', task['task'])['progress'], 'S1')
        pending = self.b / '.source-compass' / task['task']
        shutil.copytree(task['path'], pending)
        original = (pending / 'state.json').read_bytes()
        self.cli(self.b, 'rebind-plan', str(pending), error='repository clue missing')
        args = ('--repository-hint', 'https://example.invalid/team/demo.git')
        plan = self.cli(self.b, 'rebind-plan', str(pending), *args)
        self.assertIsNone(plan['repository_clues']['recorded'])
        self.assertEqual(plan['repository_clues']['provided'], plan['repository_clues']['local'])
        bound = self.cli(self.b, 'rebind', str(pending), plan['token'], '--confirm', *args)
        self.assertNotEqual(bound['task'], task['task'])
        self.assertEqual(bound['task_id'], saved['task_id'])
        self.assertEqual(self.cli(self.b, 'resume', bound['task'])['progress'], 'S1')
        self.assertEqual((pending / 'state.json').read_bytes(), original)
        another = self.base / task['task']
        shutil.copytree(pending, another)
        self.assertEqual(self.cli(self.b, 'rebind-plan', str(another), *args)['status'], 'duplicate')

    def test_legacy_copy_retains_mixed_evidence_without_inventing_fixed_version(self):
        pending = self.base / 'legacy-2020-01-01'
        pending.mkdir()
        (pending / 'progress.md').write_text('支线S1；深度细读；返回N1\n')
        snapshot = {'repository': {'root': '/nonexistent/old-machine', 'head': 'f' * 40, 'branch': 'old'},
                    'files': {'sample.py': '0' * 64}}
        (pending / 'snapshot.json').write_text(json.dumps(snapshot))
        original = (pending / 'snapshot.json').read_bytes()
        args = ('--repository-hint', 'https://example.invalid/team/demo.git')
        plan = self.cli(self.b, 'rebind-plan', str(pending), *args)
        self.assertTrue(plan['legacy'])
        self.assertEqual(plan['sources']['legacy_review'], ['sample.py'])
        bound = self.cli(self.b, 'rebind', str(pending), plan['token'], '--confirm', *args)
        self.assertEqual(bound['mode'], 'workspace')
        self.assertTrue(bound['legacy_origin'])
        self.assertNotIn('source_head', bound)
        self.assertNotIn('learning', bound)
        self.assertEqual(self.cli(self.b, 'resume', bound['task'])['changed'], ['sample.py'])
        self.assertEqual((pending / 'snapshot.json').read_bytes(), original)
        self.assertEqual(Path(bound['path'], 'snapshot.json').read_bytes(), original)

    def test_personal_layers_rebuild_without_old_paths_or_old_authority(self):
        (self.a / 'sample.py').write_text('x = 2\n')
        task = self.cli(self.a, 'pin', 'personal', 'HEAD', str(self.base), '--confirm',
                        '--personal', '--disk', 'sample.py')
        old_source = Path(task['source_root'])
        (old_source / 'sample.py').write_text('x = 3\n')
        captured = self.cli(self.a, 'capture', task['task'], task['revision'], '--confirm', '--disk', 'sample.py')
        saved = self.cli(self.a, 'save', task['task'], captured['revision'], 'sample.py',
                         '--reading', '{"position":"S1","next":"S2","stack":["N1"],"depth":"细读"}',
                         content='S1；下一S2；返回N1')
        diagram = self.cli(self.a, 'prepare', task['task'], 'scope', 'sample.py',
                           '--allow-snapshot', module='diagrams')
        version = Path(diagram['directory']).name
        manifest_before = Path(diagram['directory'], 'manifest.json').read_bytes()
        pending = self.base / task['task']
        shutil.copytree(task['path'], pending)
        (old_source / 'sample.py').write_text('x = 999\n')
        parent = self.base / 'new-copies'
        parent.mkdir()
        self.cli(self.b, 'rebind-plan', str(pending), error='requires explicit --parent')
        plan = self.cli(self.b, 'rebind-plan', str(pending), '--parent', str(parent))
        self.assertEqual(list(parent.iterdir()), [])
        bound = self.cli(self.b, 'rebind', str(pending), plan['token'], '--parent', str(parent), '--confirm')
        source = Path(bound['source_root'])
        self.assertNotEqual(source, old_source)
        self.assertEqual((source / 'sample.py').read_text(), 'x = 3\n')
        self.assertEqual((self.b / 'sample.py').read_text(), 'x = 1\n')
        self.assertEqual((old_source / 'sample.py').read_text(), 'x = 999\n')
        self.assertEqual(self.cli(self.b, 'resume', bound['task'])['reading'], saved['reading'])
        historical = self.cli(self.b, 'verify', bound['task'], version, '--historical', module='diagrams')
        self.assertTrue(historical['historical_verified'])
        self.assertEqual(historical['current_source'], 'not-checked')
        self.assertEqual(Path(bound['path'], 'diagrams', version, 'manifest.json').read_bytes(), manifest_before)
        self.cli(self.b, 'note', bound['task'], saved['revision'], '--confirm', content='old consent', error='stale')
        release = self.cli(self.b, 'plan', bound['task'], bound['revision'], 'release')
        self.cli(self.b, 'release', bound['task'], bound['revision'], release['token'], '--confirm')
        self.assertFalse(source.exists())
        self.assertTrue(old_source.exists())
        self.assertTrue(self.cli(self.b, 'verify', bound['task'], version, '--historical',
                                 module='diagrams')['historical_verified'])
        released_state = json.loads(Path(bound['path'], 'state.json').read_text())
        restored = self.cli(self.b, 'restore', bound['task'], released_state['revision'], '--confirm')
        self.assertEqual(restored['binding_id'], bound['binding_id'])
        self.assertEqual((source / 'sample.py').read_text(), 'x = 3\n')
        self.assertEqual(self.cli(self.b, 'resume', bound['task'])['reading'], saved['reading'])

    def test_workspace_copy_preserves_position_and_requires_fresh_local_binding(self):
        task = self.cli(self.a, 'new', 'reading')
        reading = {'position': 'S1', 'next': 'S2', 'stack': ['N1后半'],
                   'depth': {'default': '实现', 'temporary': '细读', 'expires': 'S2'}, 'view': '运行过程'}
        saved = self.cli(self.a, 'save', task['task'], task['revision'], 'sample.py',
                         '--reading', json.dumps(reading), '--step', 'S1讲解', content='支线S1；返回N1')
        pending = self.base / task['task']
        shutil.copytree(task['path'], pending)
        original = (pending / 'state.json').read_bytes()
        exclude = (self.b / '.git/info/exclude').read_bytes()
        plan = self.cli(self.b, 'rebind-plan', str(pending))
        self.assertEqual((self.b / '.git/info/exclude').read_bytes(), exclude)
        self.assertFalse((self.b / '.source-compass').exists())
        bound = self.cli(self.b, 'rebind', str(pending), plan['token'], '--confirm')
        self.assertEqual(bound['task_id'], saved['task_id'])
        self.assertNotEqual(bound['revision'], saved['revision'])
        self.assertNotEqual(bound['binding_id'], saved['binding_id'])
        resumed = self.cli(self.b, 'resume', bound['task'])
        self.assertEqual(resumed['reading'], reading)
        self.assertEqual(resumed['progress'], saved['progress'])
        self.assertEqual(resumed['unchanged'], ['sample.py'])
        self.assertEqual(self.cli(self.b, 'replay', bound['task'])['content'], 'S1讲解')
        duplicate = self.cli(self.b, 'rebind-plan', str(pending))
        self.assertEqual(duplicate['status'], 'duplicate')
        self.assertEqual((pending / 'state.json').read_bytes(), original)
        self.assertEqual(Path(task['path'], 'state.json').read_bytes(), original)
        forged = self.b / '.source-compass' / 'copied-2020-01-01'
        shutil.copytree(pending, forged)
        copied = json.loads((forged / 'state.json').read_text())
        copied['repository']['root'] = str(self.b)
        (forged / 'state.json').write_text(json.dumps(copied))
        self.cli(self.b, 'resume', forged.name, error='local binding differs')
