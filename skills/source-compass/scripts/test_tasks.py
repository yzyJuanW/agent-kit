"""Exercise the public CLI in disposable Git repositories, never the caller's repo."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path


class TaskTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # Inherited Git overrides must never direct sample writes to another index.
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.root = Path(tmp.name).resolve()
        self.git("init", "-q", "-b", "main")
        (self.root / ".gitignore").write_text("build/\n")
        self.source = self.root / "caller.py"
        self.source.write_text("x = 1\n")
        self.git("add", ".")
        self.git("commit", "-qm", "sample")

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
            cwd=self.root, env=self.env, text=True).strip()

    def task(self, *args, error=None, progress=None):
        result = subprocess.run(
            [sys.executable, '-B', str(Path(__file__).with_name("tasks.py")), *args],
            cwd=self.root, env=self.env, text=True, capture_output=True, input=progress)
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
            return {}
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_notes_preserve_original_and_reading_position(self):
        task = self.task('new', 'notes')
        saved = self.task('save', task['task'], task['revision'], progress='支线 S1；下一 S2；返回 N1')
        args = ('note', task['task'], saved['revision'])
        self.task(*args, progress='未授权', error='--confirm')
        raw = self.task(*args, '--confirm', progress='我的原文\r\n')
        summary = self.task(*args, '--confirm', '--ai', progress='AI整理\n')
        self.assertNotEqual(raw['note'], summary['note'])
        self.assertEqual(Path(raw['note']).read_bytes(), '我的原文\r\n'.encode())
        self.assertEqual(Path(summary['note']).read_text(), 'AI整理\n')
        self.assertEqual(self.task('resume', task['task'])['progress'], saved['progress'])

    def test_annotation_three_modes_drift_relocation_and_undo(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as parent:
            tasks = [self.task('new', 'workspace'),
                     self.task('pin', 'personal', 'HEAD', parent, '--confirm', '--personal'),
                     self.task('pin', 'fixed', 'HEAD', parent, '--confirm')]
            for task in tasks:
                name = task['task']
                source = Path(task.get('source_root', self.root)) / 'caller.py'
                mode = task.get('mode', 'workspace')
                item = {'id': 'A', 'kind': 'body', 'path': 'caller.py', 'symbol': 'x',
                        'scope': 'A', 'summary': 'x', 'start': 1, 'end': 1,
                        'depth': '实现', 'view': '运行过程'}
                baseline = self.task('save', name, task['revision'], progress='主线 N1')
                saved = self.task('save', name, baseline['revision'], '--step', '支线 A',
                                  '--segment', json.dumps(item), '--reading',
                                  '{"position":"S1","next":"S2","stack":["N1后半"]}',
                                  progress='支线 S1；下一 S2；返回 N1后半')
                args = ('annotation-plan', name, saved['revision'], 'caller.py')
                old = source.read_bytes()
                proposal = '# 学习批注\n' + old.decode()
                if mode == 'pinned':
                    self.task(*args, '--request', progress=proposal, error='read-only')
                    self.task('annotate', name, saved['revision'], 'caller.py', 'not-approved',
                              '--request', '--confirm', progress=proposal, error='read-only')
                    self.task('note', name, saved['revision'], '--confirm', progress='固定版独立笔记')
                    self.assertEqual(source.read_bytes(), old)
                    continue
                self.task(*args, progress=proposal, error='--request')
                plan = self.task(*args, '--request', progress=proposal)
                self.assertIn('+# 学习批注', plan['diff'])
                self.assertEqual(source.read_bytes(), old)
                apply = ('annotate', name, saved['revision'], 'caller.py', plan['token'], '--request')
                if mode == 'workspace':
                    self.task(*apply, progress=proposal, error='confirmation')
                source.write_bytes(old + b'# user edit\n')
                self.task(*apply, '--confirm', progress=proposal, error='drift')
                self.assertEqual(source.read_bytes(), old + b'# user edit\n')
                # Re-preview against the user's actual bytes; retain their edit.
                proposal = '# 学习批注\n' + source.read_text()
                plan = self.task(*args, '--request', progress=proposal)
                confirm = ['--confirm'] if mode == 'workspace' else []
                permissions = source.stat().st_mode
                self.task('annotate', name, saved['revision'], 'caller.py', plan['token'],
                          '--request', *confirm, progress=proposal)
                self.assertEqual(source.read_text(), proposal)
                self.assertEqual(source.stat().st_mode, permissions)
                self.assertEqual(self.git('-C', str(source.parent), 'diff', '--cached'), '')
                read = self.task('resume', name)
                self.assertEqual(read['progress'], saved['progress'])
                self.assertEqual(read['reading'], saved['reading'])
                self.assertEqual(read['locations']['A']['status'], 'candidate')
                match = read['locations']['A']['candidates'][0]
                updated = self.task('refresh', name, read['revision'], '--review',
                                    json.dumps(dict(id='A', **match)))
                self.assertEqual(updated['segments']['A']['start'], 2)
                note = self.task('note', name, updated['revision'], '--confirm', progress='原文笔记')
                undone = self.task('undo', name, updated['revision'], '--confirm')
                self.assertEqual(undone['progress'], baseline['progress'])
                self.assertEqual(source.read_text(), proposal)
                self.assertEqual(Path(note['note']).read_text(), '原文笔记')
                # Simulate an external lifecycle phase on this newly-created
                # private task; no real task or lifecycle receipt is touched.
                receipt = self.root / '.git/source-compass-local' / (task['task_id'] + '.json')
                receipt.parent.mkdir(exist_ok=True)
                receipt.write_text('{"phase":"deleting"}')
                self.task('note', name, undone['revision'], '--confirm', progress='不可写',
                          error='incomplete lifecycle')
                self.task('annotation-plan', name, undone['revision'], 'caller.py', '--request',
                          progress='# forbidden\n' + proposal, error='incomplete lifecycle')
                self.assertEqual(source.read_text(), proposal)
                self.assertEqual(Path(note['note']).read_text(), '原文笔记')

    def test_workspace_delete_failure_blocks_reading_and_repreview(self):
        task = self.task('new', 'workspace')
        item = {'id': 'A', 'kind': 'body', 'path': 'caller.py', 'symbol': 'x',
                'scope': 'A', 'summary': 'x', 'start': 1, 'end': 1,
                'depth': '实现', 'view': '运行过程'}
        saved = self.task('save', task['task'], task['revision'], '--step', 'A',
                          '--segment', json.dumps(item), progress='A')
        notes = Path(task['path'], 'notes')
        notes.mkdir()
        (notes / 'mine.md').write_text('keep me')
        target = self.task('new', 'reader')
        plan = self.task('plan', task['task'], saved['revision'], 'delete')
        script = Path(__file__).with_name('tasks.py').resolve()
        wrapper = ('import runpy,shutil,sys\n'
                   'sys.path.insert(0,' + repr(str(script.parent)) + ')\n'
                   'def fail(*a,**kw): raise OSError("injected delete failure")\n'
                   'shutil.rmtree=fail\n'
                   'sys.argv=' + repr([str(script), 'delete', task['task'], saved['revision'],
                                       plan['token'], '--confirm']) + '\n'
                   'runpy.run_path(' + repr(str(script)) + ',run_name="__main__")\n')
        result = subprocess.run([sys.executable, '-B', '-c', wrapper], cwd=self.root,
                                env=self.env, text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('deletion incomplete', result.stderr)
        state = Path(task['path'], 'state.json').read_bytes()
        revision = json.loads(state)['revision']
        receipt = self.root / '.git/source-compass-local' / (task['task_id'] + '.json')
        evidence = receipt.read_bytes()
        self.task('resume', task['task'], error='incomplete lifecycle')
        self.assertEqual(self.task('reuse', target['task'], '--request', json.dumps(item))['candidates'], [])
        self.assertEqual(self.task('overview')['coverage'], [])
        self.task('plan', task['task'], revision, 'delete', error='incomplete lifecycle')
        self.task('delete', task['task'], revision, plan['token'], '--confirm', error='incomplete lifecycle')
        self.assertEqual(receipt.read_bytes(), evidence)
        self.assertEqual(Path(task['path'], 'state.json').read_bytes(), state)
        self.assertEqual((notes / 'mine.md').read_text(), 'keep me')
        self.assertEqual(self.task('resume', target['task'])['status'], 'incomplete')
        legacy = self.root / '.source-compass' / 'legacy-2026-12-20'
        legacy.mkdir()
        (legacy / 'progress.md').write_text('旧记录，只读兼容')
        self.assertEqual(self.task('resume', legacy.name)['status'], 'legacy')

    def test_release_failure_retains_records_and_external_phase(self):
        parent = tempfile.TemporaryDirectory(dir='/tmp')
        self.addCleanup(parent.cleanup)
        task = self.task('pin', 'failure', 'HEAD', parent.name, '--confirm', '--personal')
        name, source = task['task'], Path(task['source_root'])
        (source / 'caller.py').write_text('saved\n')
        saved = self.task('capture', name, task['revision'], '--confirm', '--disk', 'caller.py')
        state = Path(task['path'], 'state.json')
        original = state.read_bytes()
        credential = self.root / '.git/source-compass-local' / (task['task_id'] + '.json')
        credential_bytes = credential.read_bytes()
        credential.unlink()
        self.task('plan', name, saved['revision'], 'release', error='no local creation credential')
        credential.write_bytes(credential_bytes)
        wrong = json.loads(original)
        wrong['source_root'] = str(self.root)
        state.write_text(json.dumps(wrong))
        self.task('plan', name, saved['revision'], 'release', error='ownership mismatch')
        state.write_bytes(original)
        self.git('-C', str(source), 'update-index', '--assume-unchanged', 'caller.py')
        self.task('plan', name, saved['revision'], 'release', error='masked')
        self.git('-C', str(source), 'update-index', '--no-assume-unchanged', 'caller.py')
        (source / 'caller.py').write_text('staged\n')
        self.git('-C', str(source), 'add', 'caller.py')
        (source / 'caller.py').write_text('disk\n')
        plan = self.task('plan', name, saved['revision'], 'release')
        change = plan['changes'][0]
        self.assertNotEqual(change['index'], change['expected_index'])
        self.assertNotEqual(change['disk'], change['expected_disk'])
        script = Path(__file__).with_name('tasks.py').resolve()
        # Inject failure at the Git subprocess boundary, only for the owned
        # synthetic checkout; proof checkouts still complete and are removed.
        wrapper = ('import runpy,subprocess,sys\n'
                   'sys.path.insert(0,' + repr(str(script.parent)) + ')\n'
                   'real=subprocess.run\n'
                   'def run(cmd,*a,**kw):\n'
                   ' if cmd[-2:]==["remove",' + repr(str(source)) + ']:\n'
                   '  raise subprocess.CalledProcessError(1,cmd)\n'
                   ' return real(cmd,*a,**kw)\n'
                   'subprocess.run=run\n'
                   'sys.argv=' + repr([str(script), 'release', name, saved['revision'], plan['token'],
                                       '--confirm', '--discard', json.dumps(change)]) + '\n'
                   'runpy.run_path(' + repr(str(script)) + ',run_name="__main__")\n')
        failed = subprocess.run([sys.executable, '-B', '-c', wrapper], cwd=self.root,
                                env=self.env, capture_output=True, text=True)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn('CalledProcessError', failed.stderr)
        self.assertEqual(state.read_bytes(), original)
        self.assertTrue(source.exists())
        receipt = self.root / '.git/source-compass-local' / (task['task_id'] + '.json')
        phase = json.loads(receipt.read_text())
        self.assertEqual(phase['phase'], 'removing')
        self.assertEqual(phase['plan']['changes'], plan['changes'])
        self.task('plan', name, saved['revision'], 'delete', error='incomplete lifecycle')
        self.task('resume', name, error='incomplete lifecycle')
        rebuilt = self.task('rebuild', name, saved['revision'], parent.name, '--confirm')
        self.assertEqual(Path(rebuilt['source_root'], 'caller.py').read_text(), 'saved\n')

    def test_release_rebuild_delete_safety_chain(self):
        import shutil
        parent = tempfile.TemporaryDirectory(dir='/tmp')
        self.addCleanup(parent.cleanup)
        self.source.write_text('fixed\n')
        task = self.task('pin', 'owned', 'HEAD', parent.name, '--confirm', '--personal', '--disk', 'caller.py')
        name = task['task']
        source = Path(task['source_root'])
        (source / 'caller.py').write_text('personal\n')
        saved = self.task('capture', name, task['revision'], '--confirm', '--disk', 'caller.py')
        # A portable record cannot claim even the exact same local worktree.
        copy = name + '-02'
        shutil.copytree(task['path'], self.root / '.source-compass' / copy)
        self.task('plan', copy, saved['revision'], 'release', error='local binding differs')
        self.git('worktree', 'lock', str(source))
        self.task('plan', name, saved['revision'], 'release', error='locked')
        self.git('worktree', 'unlock', str(source))
        (source / 'build').mkdir()
        ignored = source / 'build/private.txt'
        ignored.write_text('unsaved\n')
        plan = self.task('plan', name, saved['revision'], 'release')
        self.assertEqual(plan['changes'][0]['path'], 'build/private.txt')
        self.task('release', name, saved['revision'], plan['token'], '--confirm', error='unsaved')
        ignored.write_text('changed since consent\n')
        self.task('release', name, saved['revision'], plan['token'], '--confirm',
                  '--discard', json.dumps(plan['changes'][0]), error='preview changed')
        plan = self.task('plan', name, saved['revision'], 'release')
        released = self.task('release', name, saved['revision'], plan['token'], '--confirm',
                             '--discard', json.dumps(plan['changes'][0]))
        self.assertFalse(source.exists())
        self.assertTrue(Path(task['path'], 'state.json').exists())
        self.assertTrue(released['released'])
        self.assertEqual(self.task('overview')['coverage'], [])
        source.mkdir()
        (source / 'occupied.txt').write_text('do not overwrite\n')
        self.task('restore', name, released['revision'], '--confirm', error='not free')
        self.assertEqual((source / 'occupied.txt').read_text(), 'do not overwrite\n')
        (source / 'occupied.txt').unlink()
        source.rmdir()
        restored = self.task('restore', name, released['revision'], '--confirm')
        self.assertEqual(restored['source_root'], str(source))
        self.assertEqual((source / 'caller.py').read_text(), 'personal\n')
        self.assertEqual(self.task('resume', name)['source_root'], str(source))
        notes = Path(task['path'], 'notes.md')
        notes.write_text('before consent\n')
        plan = self.task('plan', name, restored['revision'], 'delete')
        self.assertIn('state.json', plan['records'])
        notes.write_text('after consent\n')
        self.task('delete', name, restored['revision'], plan['token'], '--confirm', error='preview changed')
        self.assertTrue(source.exists())
        self.assertEqual(notes.read_text(), 'after consent\n')
        plan = self.task('plan', name, restored['revision'], 'delete')
        self.task('delete', name, restored['revision'], plan['token'], error='--confirm')
        self.task('delete', name, restored['revision'], plan['token'], '--confirm')
        self.assertFalse(Path(task['path']).exists())
        self.assertFalse(source.exists())
        self.assertEqual(self.source.read_text(), 'fixed\n')
        ordinary = self.task('new', 'ordinary')
        self.task('plan', ordinary['task'], ordinary['revision'], 'release', error='ordinary workspace')
        plan = self.task('plan', ordinary['task'], ordinary['revision'], 'delete')
        self.task('delete', ordinary['task'], ordinary['revision'], plan['token'], '--confirm')
        self.assertTrue(self.source.exists())

    def test_archive_overview_and_source_invalidation(self):
        self.assertEqual(self.task('list')['tasks'], [])
        self.assertEqual(self.task('overview')['coverage'], [])
        self.assertFalse((self.root / '.source-compass').exists())
        parent = tempfile.TemporaryDirectory(dir='/tmp')
        self.addCleanup(parent.cleanup)
        source = self.task('pin', 'source', 'HEAD', parent.name, '--confirm', '--personal')
        source_file = Path(source['source_root'], 'caller.py')
        item = {'id': 'A', 'kind': 'body', 'path': 'caller.py', 'symbol': 'x',
                'scope': 'A', 'summary': 'x', 'start': 1, 'end': 1,
                'depth': '实现', 'view': '运行过程'}
        saved = self.task('save', source['task'], source['revision'], '--step', 'A',
                          '--segment', json.dumps(item), '--learning', '{"A":"understood"}',
                          progress='Status: active\n至 A')
        target = self.task('new', 'target')
        target_saved = self.task('save', target['task'], target['revision'], '--step', '引用 A',
                                 '--reading', json.dumps({'references': [{'task_id': source['task_id']}]}),
                                 progress='Status: paused\n下一 E')
        before = self.task('overview')
        self.assertEqual(len(before['coverage']), 1)
        self.assertEqual(before['learning_counts']['understood'], 1)
        archived = self.task('archive', source['task'], saved['revision'])
        self.assertEqual(archived['progress'], saved['progress'])
        self.assertEqual(archived['segments'], saved['segments'])
        self.assertEqual(source_file.read_text(), 'x = 1\n')
        self.assertEqual(archived['source_root'], source['source_root'])
        self.assertEqual([t['task'] for t in self.task('list')['tasks']], [target['task']])
        self.assertEqual(len(self.task('list', '--all')['tasks']), 2)
        self.assertEqual(self.task('overview')['coverage'], before['coverage'])
        query = ('reuse', target['task'], '--request', json.dumps(item))
        self.assertEqual(self.task(*query)['candidates'][0]['action'], 'summarize')
        self.task('unarchive', source['task'], saved['revision'], error='stale')
        restored = self.task('unarchive', source['task'], archived['revision'])
        self.assertEqual(len(self.task('list')['tasks']), 2)
        reviewed = self.task('mark', source['task'], restored['revision'], 'A', 'review')
        self.assertEqual(self.task('overview')['learning_counts']['review'], 1)
        source_file.write_text('x = 2\n')
        self.assertEqual(self.task('overview')['coverage'], [])
        self.assertEqual(self.task(*query)['candidates'], [])
        self.assertEqual(self.task('resume', target['task'])['revision'], target_saved['revision'])
        source_file.write_text('x = 1\n')
        self.task('undo', source['task'], reviewed['revision'], '--confirm')
        self.assertEqual(self.task('overview')['coverage'], [])
        self.assertEqual(self.task('resume', target['task'])['progress'], target_saved['progress'])

    def test_reuse_target_review_overrides_source_understanding(self):
        source = self.task('new', 'source')
        item = {'id': 'source-a', 'kind': 'body', 'path': 'caller.py', 'symbol': 'x',
                'scope': 'A', 'summary': 'x', 'start': 1, 'end': 1,
                'depth': '实现', 'view': '运行过程'}
        saved = self.task('save', source['task'], source['revision'], '--step', 'A',
                          '--segment', json.dumps(item), '--learning', '{"source-a":"understood"}',
                          progress='A')
        target = self.task('new', 'target')
        current = self.task('save', target['task'], target['revision'], '--segment',
                            json.dumps(dict(item, id='local-a')), progress='A')
        current = self.task('mark', target['task'], current['revision'], 'local-a', 'review')
        for policy in ('smart', 'new-only'):
            result = self.task('reuse', target['task'], '--request', json.dumps(item), '--policy', policy)
            self.assertEqual(result['candidates'][0]['action'], 'review')
        # An unrelated range must not inherit the source's coincident ID.
        current = self.task('mark', target['task'], current['revision'], 'local-a', 'understood')
        self.task('mark', target['task'], current['revision'], 'source-a', 'review')
        result = self.task('reuse', target['task'], '--request', json.dumps(item))
        self.assertEqual(result['candidates'][0]['action'], 'summarize')
        self.task('delivery', source['task'], saved['revision'], 'interrupted')
        result = self.task('reuse', target['task'], '--request', json.dumps(item))
        self.assertEqual(result['candidates'][0]['action'], 'replay')

    def test_reuse_historical_interruption_and_target_drift(self):
        source = self.task('new', 'source')
        item = {'id': 'A', 'kind': 'body', 'path': 'caller.py', 'symbol': 'x',
                'scope': 'A', 'summary': 'x', 'start': 1, 'end': 1,
                'depth': '实现', 'view': '运行过程'}
        saved = self.task('save', source['task'], source['revision'], '--step', 'A 的历史讲解',
                          '--segment', json.dumps(item), progress='至 A')
        first_id = saved['last_step']['id']
        saved = self.task('delivery', source['task'], saved['revision'], 'interrupted')
        other = dict(item, id='B', scope='B')
        self.task('save', source['task'], saved['revision'], '--step', '后来的 B',
                  '--segment', json.dumps(other), progress='至 B')
        with tempfile.TemporaryDirectory(dir='/tmp') as parent:
            target = self.task('pin', 'target', 'HEAD', parent, '--confirm', '--personal')
            args = ('reuse', target['task'], '--request', json.dumps(item))
            candidate = self.task(*args)['candidates'][0]
            self.assertEqual(candidate['step_id'], first_id)
            self.assertEqual(candidate['action'], 'replay')
            self.assertEqual(self.task('replay', source['task'], '--step-id', first_id)['content'],
                             'A 的历史讲解')
            # Reported interruption takes priority, even for a different target version.
            Path(target['source_root'], 'caller.py').write_text('x = 99\n')
            self.assertEqual(self.task(*args)['candidates'][0]['action'], 'replay')
            changed = self.task('reuse', target['task'], '--request', json.dumps(other))
            self.assertEqual(changed['candidates'][0]['action'], 'review')
            resumed = self.task('resume', source['task'])
            marked = self.task('mark', source['task'], resumed['revision'], 'A', 'review')
            self.assertEqual(marked['learning']['A'], 'review')

    def test_reuse_history_relations_and_whole_round_undo(self):
        origin = self.task('new', 'abcd')
        name = origin['task']
        def item(key, kind='body', view='运行过程', depth='实现'):
            return {'id': key, 'kind': kind, 'symbol': key, 'scope': key, 'summary': key,
                    'path': 'caller.py', 'start': 1, 'end': 1, 'view': view, 'depth': depth}
        saved = origin
        for key in ('A', 'B', 'C'):
            saved = self.task('save', name, saved['revision'], '--step', '讲 ' + key,
                              '--segment', json.dumps(item(key)), progress='至 ' + key)
            saved = self.task('mark', name, saved['revision'], key, 'understood')
        target = self.task('new', 'aefd')
        baseline = self.task('save', target['task'], target['revision'], progress='待讲 A E F D')
        def query(request, *args):
            return self.task('reuse', target['task'], '--request', json.dumps(request), *args)
        source_before = self.task('resume', name)
        common = query(item('A'))['candidates']
        self.assertEqual(len(common), 1)
        self.assertEqual(common[0]['action'], 'summarize')
        self.assertEqual(common[0]['task_id'], origin['task_id'])
        self.assertTrue(common[0]['requires_review'])
        self.assertEqual(query(item('D'))['candidates'], [])
        self.assertEqual(query(item('A', 'call'))['candidates'], [])
        self.assertEqual(query(item('A', view='数据流'))['candidates'][0]['action'], 'supplement')
        self.assertEqual(query(item('A', depth='细读'))['candidates'][0]['action'], 'supplement')
        self.assertEqual(query(item('A'), '--policy', 'reread')['candidates'], [])
        self.assertEqual(query(item('A'), '--policy', 'new-only')['candidates'][0]['action'], 'omit')
        self.assertEqual(query(item('A'), '--source', target['task'])['candidates'], [])
        step = self.task('save', target['task'], baseline['revision'], '--step', '回顾 A；补 A→E',
                         '--reading', json.dumps({'references': common}),
                         '--segment', json.dumps(item('AE', 'call')), progress='A 回顾；下一 E')
        # A pure source reference must not become an independent A-body owner.
        third = self.task('new', 'third')
        result = self.task('reuse', third['task'], '--request', json.dumps(item('A')))
        self.assertEqual(len(result['candidates']), 1)
        self.assertEqual(self.task('resume', name), source_before)
        # The latest source step is C, not A; retracting C leaves older A valid.
        self.task('undo', name, saved['revision'], '--confirm')
        self.assertEqual(len(query(item('A'))['candidates']), 1)
        self.assertEqual(query(item('C'))['candidates'], [])
        self.source.write_text('x = 2\n')
        self.assertEqual(query(item('A'))['candidates'], [])
        self.source.write_text('x = 1\n')
        Path(origin['path'], 'state.json').rename(Path(origin['path'], 'missing.json'))
        self.assertEqual(query(item('A'))['candidates'], [])
        self.assertEqual(self.task('resume', target['task'])['progress'], 'A 回顾；下一 E')
        undone = self.task('undo', target['task'], step['revision'], '--confirm')
        self.assertEqual(undone['progress'], baseline['progress'])
        self.assertNotIn('AE', undone.get('segments', {}))
        self.assertNotIn('reading', undone)

    def test_interrupted_step_replays_and_undoes_only_reading(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as parent:
            task = self.task('pin', 'study', 'HEAD', parent, '--confirm', '--personal')
            name = task['task']
            original = {'position': 'N1', 'next': 'N2', 'stack': [],
                        'depth': {'default': '实现'}, 'view': '运行过程',
                        'references': [{'task_id': 'source', 'step_id': 'A'}]}
            baseline = self.task('save', name, task['revision'], 'caller.py',
                                 '--reading', json.dumps(original),
                                 '--learning', '{"N1":"understood","N2":"unspoken"}',
                                 progress='主线 N1；下一 N2')
            branch = {'position': 'S1', 'next': 'S2', 'stack': [{'return': 'N2:后半'}],
                      'depth': {'default': '实现', 'temporary': '细读', 'until': 'S1结束'},
                      'view': '数据流', 'references': [{'task_id': 'source', 'step_id': 'B'}]}
            item = {'id': 'S1', 'kind': 'body', 'symbol': 'x', 'scope': 'S1',
                    'summary': 'x = 1', 'path': 'caller.py', 'start': 1, 'end': 1,
                    'depth': '细读', 'view': '数据流'}
            content = '回顾 N1，补讲支线 S1：x 初始化为 1。\n当前 S1；下一 S2。'
            step = self.task('save', name, baseline['revision'], '--reading', json.dumps(branch),
                             '--learning', '{"N1":"understood","S1":"explained"}',
                             '--segment', json.dumps(item), '--step', content,
                             progress='支线 S1；下一 S2；返回 N2:后半')
            # A successful save is not a delivery receipt; the user reports interruption later.
            self.assertEqual(self.task('replay', name)['delivery'], 'unknown')
            self.task('delivery', name, baseline['revision'], 'interrupted', error='stale')
            interrupted = self.task('delivery', name, step['revision'], 'interrupted')
            checkpoint = self.task('resume', name)
            for _ in range(2):
                replay = self.task('replay', name)
                self.assertEqual(replay['content'], content)
                self.assertEqual(replay['delivery'], 'interrupted')
                self.assertEqual(self.task('resume', name), checkpoint)
            # Short confirmation and review markers never move the branch or add coverage.
            marked = interrupted
            for target, state in [('S1', 'understood'), ('N3', 'skipped'), ('N4', 'review')]:
                marked = self.task('mark', name, marked['revision'], target, state)
                self.assertEqual(marked['reading'], branch)
                self.assertEqual(marked['segments'], step['segments'])
            source = Path(task['source_root']) / 'caller.py'
            source.write_text('x = 2\n')
            captured = self.task('capture', name, marked['revision'], '--confirm', '--disk', 'caller.py')
            notes = Path(task['path']) / 'notes.md'
            notes.write_text('我的原始笔记\n')
            diagram = Path(task['path']) / 'diagrams' / 'old.html'
            diagram.parent.mkdir()
            diagram.write_text('<html>historical</html>')
            other = self.task('new', 'other')
            other_saved = self.task('save', other['task'], other['revision'], progress='其他任务 N9')
            self.task('undo', name, marked['revision'], '--confirm', error='stale')
            self.task('undo', name, captured['revision'], error='--confirm')
            undone = self.task('undo', name, captured['revision'], '--confirm')
            for field in ('reading', 'learning', 'progress', 'files'):
                self.assertEqual(undone[field], baseline[field])
            self.assertNotIn('S1', undone.get('segments', {}))
            self.assertEqual(undone['personal_layer'], captured['personal_layer'])
            self.assertEqual(source.read_text(), 'x = 2\n')
            self.assertEqual(notes.read_text(), '我的原始笔记\n')
            self.assertEqual(diagram.read_text(), '<html>historical</html>')
            self.assertEqual(self.task('resume', other['task'])['revision'], other_saved['revision'])
            self.task('replay', name, error='no reliable')
            self.task('undo', name, undone['revision'], '--confirm', error='no reliable')

    def test_step_failure_and_old_state_never_invent_prestate(self):
        task = self.task('new', 'old')
        saved = self.task('save', task['task'], task['revision'], progress='旧任务 N1')
        before = self.task('resume', task['task'])
        self.task('undo', task['task'], saved['revision'], '--confirm', error='no reliable')
        self.task('replay', task['task'], error='no reliable')
        self.task('save', task['task'], saved['revision'], '--step', '不能发布的讲解',
                  '--segment', '{"id":"bad"}', progress='不得暴露的新位置', error='KeyError')
        self.assertEqual(self.task('resume', task['task']), before)
        current = self.task('save', task['task'], saved['revision'], '--step', '有效的最近一轮',
                            progress='当前 N2')
        replay = self.task('replay', task['task'])
        before = self.task('resume', task['task'])
        self.task('save', task['task'], current['revision'], '--step', '不能替换最近一轮',
                  '--segment', '{"id":"bad"}', progress='不得暴露 N3', error='KeyError')
        self.assertEqual(self.task('resume', task['task']), before)
        self.assertEqual(self.task('replay', task['task']), replay)
        undone = self.task('undo', task['task'], current['revision'], '--confirm')
        self.assertEqual(undone['progress'], '旧任务 N1')

    def test_dependency_move_needs_each_callers_review(self):
        task = self.task('new', 'links')
        name = task['task']
        args = []
        for key, text, deps in [('gate', 'def gate(): return True', []),
                                ('run', 'from gate import gate; gate()', ['gate']),
                                ('outer', 'import run', ['run'])]:
            path = key + '.py'
            (self.root / path).write_text(text + '\n')
            args.extend(['--segment', json.dumps({'id': key, 'symbol': key, 'kind': 'body',
                         'path': path, 'start': 1, 'end': 1, 'requires': deps, 'summary': key,
                         'depth': '实现', 'scope': 'N1', 'view': '运行过程'})])
        self.task('save', name, task['revision'], *args, progress='N1')
        (self.root / 'gate.py').rename(self.root / 'other.py')
        read = self.task('resume', name, '--candidate', 'other.py')
        self.assertEqual(read['locations']['run']['affected_by'], ['gate'])
        candidate = read['locations']['gate']['candidates'][0]
        self.task('refresh', name, read['revision'], '--candidate', 'other.py', '--review',
                  json.dumps(dict(id='gate', **candidate)))
        read = self.task('resume', name)
        for key in ('run', 'outer'):
            self.assertEqual(read['locations'][key]['affected_by'], ['gate'])
        # An unchanged caller cannot endorse a broken import by refreshing a link.
        self.task('refresh', name, read['revision'], '--review', '{"id":"run"}', error='unchanged')
        (self.root / 'run.py').write_text('from other import gate; gate()\n')
        replacement = json.loads(args[3])
        replacement.update(id='run2', summary='calls other.gate')
        self.task('save', name, read['revision'], '--segment', json.dumps(replacement), progress='N1')
        read = self.task('resume', name)
        self.assertNotIn('affected_by', read['locations']['run2'])
        self.assertIn('gate', read['locations']['outer']['affected_by'])
        self.assertEqual(read['progress'], 'N1')

    def test_inner_comment_and_stale_map_review(self):
        task = self.task('new', 'read')
        name = task['task']
        self.source.write_text('def foo():\n    return 1\n')
        item = {'id': 'x', 'kind': 'body', 'symbol': 'M.foo', 'scope': 'N1', 'summary': 'foo',
                'path': 'caller.py', 'start': 1, 'end': 2, 'depth': '实现', 'view': '数据流'}
        saved = self.task('save', name, task['revision'], '--segment', json.dumps(item), progress='N1')
        self.source.write_text('def foo():\n    # note\n    return 1\n')
        result = self.task('resume', name)
        self.assertEqual(result['locations']['x']['status'], 'candidate')
        match = result['locations']['x']['candidates'][0]
        self.assertEqual(match['end'], 3)
        self.source.write_text('def foo():\n    # note\n    return 2\n')
        self.task('refresh', name, saved['revision'], '--review', json.dumps(dict(id='x', **match)),
                  error='review')
        result = self.task('resume', name)
        self.assertEqual(result['revision'], saved['revision'])
        self.assertEqual(result['locations']['x']['symbol_hints'][0]['line'], 1)
        self.assertEqual(result['segments']['x']['end'], 2)

    def test_segment_only_pin_cannot_reanchor_hidden_drift(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as parent:
            task = self.task('pin', 'fixed', 'HEAD', parent, '--confirm')
            item = {'id': 'x', 'kind': 'body', 'symbol': 'x', 'scope': 'N1', 'summary': 'x',
                    'path': 'caller.py', 'start': 1, 'end': 1, 'depth': '实现', 'view': '数据流'}
            saved = self.task('save', task['task'], task['revision'], '--segment', json.dumps(item),
                              progress='N1')
            source = Path(task['source_root']) / 'caller.py'
            (self.root / '.git/info/attributes').write_text('caller.py text\n')
            source.write_bytes(b'x = 1\r\n')
            self.git('-C', str(source.parent), 'add', '--renormalize', source.name)
            self.task('resume', task['task'], error='drift')
            self.task('save', task['task'], saved['revision'], progress='N2', error='drift')
            self.task('refresh', task['task'], saved['revision'], '--review', json.dumps({'id': 'x'}),
                      error='drift')

    def test_segment_location_and_review_are_independent(self):
        task = self.task('new', 'read')
        name = task['task']
        body = 'def run():\n    return gate()\n'
        self.source.write_text(body)
        gate = self.root / 'gate.py'
        gate.write_text('def gate():\n    return True\n')
        progress = 'N1 → 下一待讲 N2；返回 S1'

        def segment(key, path, symbol, start, end, kind='body', requires=()):
            return json.dumps({'id': key, 'path': path, 'symbol': symbol, 'start': start, 'end': end,
                               'kind': kind, 'requires': requires, 'scope': 'N1', 'depth': '实现',
                               'view': '运行过程', 'summary': symbol + ' control flow'})

        saved = self.task('save', name, task['revision'],
                          '--segment', segment('run', 'caller.py', 'run', 1, 2),
                          '--segment', segment('gate', 'gate.py', 'gate', 1, 2),
                          '--segment', segment('call', 'caller.py', 'run', 2, 2, 'call', ['run', 'gate']),
                          progress=progress)
        self.source.write_text('# heading\n' + body)
        read = self.task('resume', name)
        self.assertEqual(read['revision'], saved['revision'])
        self.assertEqual(read['segments']['run']['start'], 1)
        self.assertEqual(read['locations']['run']['status'], 'candidate')
        self.assertEqual(read['locations']['gate']['status'], 'unchanged')
        self.assertEqual(read['locations']['run']['candidates'][0]['start'], 2)
        refreshed = self.task('refresh', name, read['revision'], '--review',
                              json.dumps(dict(id='run', **read['locations']['run']['candidates'][0])))
        self.assertEqual(refreshed['progress'], progress)
        self.assertEqual(refreshed['segments']['run']['start'], 2)
        moved = self.root / 'moved.py'
        self.source.rename(moved)
        duplicate = self.root / 'duplicate.py'
        duplicate.write_text(body)
        args = ('--candidate', moved.name, '--candidate', duplicate.name)
        ambiguous = self.task('resume', name, *args)
        self.assertEqual(ambiguous['locations']['run']['status'], 'ambiguous')
        choice = json.dumps(dict(id='run', **ambiguous['locations']['run']['candidates'][0]))
        self.task('refresh', name, refreshed['revision'], *args, '--review', choice, error='ambiguous')
        self.assertEqual(self.task('resume', name, *args), ambiguous)
        duplicate.unlink()
        moved_read = self.task('resume', name, '--candidate', moved.name)
        reviews = []
        for key in ('run', 'call'):
            candidate = moved_read['locations'][key]['candidates'][0]
            reviews.extend(['--review', json.dumps(dict(id=key, **candidate))])
        new = self.task('refresh', name, refreshed['revision'], '--candidate', moved.name, *reviews)
        self.assertEqual(new['segments']['call']['path'], moved.name)
        gate.write_text('def gate():\n    return False\n')
        check = self.task('resume', name)
        self.assertEqual(check['locations']['gate']['status'], 'review')
        self.assertEqual(check['locations']['call']['affected_by'], ['gate'])
        self.assertEqual(check['locations']['run']['status'], 'unchanged')
        self.task('save', name, new['revision'], 'gate.py', '--segment',
                  segment('other', 'gate.py', 'gate', 2, 2), progress=progress)
        result = self.task('resume', name)
        self.assertEqual(result['locations']['gate']['status'], 'review')
        self.assertEqual(result['locations']['other']['status'], 'unchanged')
        self.assertEqual(result['locations']['call']['affected_by'], ['gate'])
        self.assertEqual(result['progress'], progress)

    def test_rebuild_ignores_replacement_of_base_commit(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as parent:
            base = self.git('rev-parse', 'HEAD')
            self.source.write_text('fixed\n')
            task = self.task('pin', 'study', 'HEAD', parent, '--confirm', '--personal',
                             '--disk', 'caller.py')
            # B changes an unselected file, so patch preimages alone cannot detect it.
            (self.root / '.gitignore').write_text('other/\n')
            self.git('add', '.gitignore')
            self.git('commit', '-qm', 'replacement')
            replacement = self.git('rev-parse', 'HEAD')
            self.git('replace', base, replacement)
            rebuilt = self.task('rebuild', task['task'], task['revision'], parent, '--confirm')
            copy = Path(rebuilt['source_root'])
            self.assertEqual(rebuilt['source_head'], base)
            self.assertEqual((copy / '.gitignore').read_bytes(), b'build/\n')
            self.assertEqual((copy / 'caller.py').read_bytes(), b'fixed\n')
            self.assertEqual(self.git('rev-parse', 'refs/replace/' + base), replacement)
            self.assertEqual(self.git('show', base + ':.gitignore'), 'other/')

    def test_rebuild_failure_preserves_task_and_reports_conflict(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as parent:
            self.source.write_text('fixed\n')
            task = self.task('pin', 'study', 'HEAD', parent, '--confirm', '--personal',
                             '--disk', 'caller.py')
            name = task['task']
            source = Path(task['source_root']) / 'caller.py'
            source.write_text('personal\n')
            self.task('capture', name, task['revision'], '--disk', 'caller.py', error='--confirm')
            saved = self.task('capture', name, task['revision'], '--confirm', '--disk', 'caller.py')
            before = self.task('resume', name)
            folders = set(Path(parent).iterdir())
            args = ('rebuild', name, saved['revision'], parent)
            self.task(*args, error='--confirm')
            self.task('rebuild', name, saved['revision'], str(source.parent), '--confirm',
                      error='outside')
            patch = Path(task['path']) / (saved['fixed_layer']['sha256'] + '.patch')
            original = patch.read_bytes()
            patch.unlink()
            self.task(*args, '--confirm', error='missing or redirected patch')
            patch.write_bytes(b'corrupt')
            self.task(*args, '--confirm', error='checksum mismatch')
            patch.write_bytes(original)
            self.assertEqual(set(Path(parent).iterdir()), folders)
            # Force a different checkout preimage without touching any task files.
            (self.root / '.git/info/attributes').write_text('caller.py text eol=crlf\n')
            self.task(*args, '--confirm', error='preimage mismatch: caller.py')
            leftovers = set(Path(parent).iterdir()) - folders
            self.assertEqual(len(leftovers), 1)
            self.assertEqual((leftovers.pop() / 'caller.py').read_bytes(), b'x = 1\r\n')
            self.assertEqual(self.task('resume', name), before)
            self.assertEqual(source.read_text(), 'personal\n')
            self.assertEqual(self.source.read_text(), 'fixed\n')

    def test_disk_layer_permissions_and_fixed_drift(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as parent:
            old = self.git('rev-parse', 'HEAD')
            self.git('commit', '--allow-empty', '-qm', 'advance')
            self.source.write_text('fixed')
            (self.root / 'local').write_text('private')
            (self.root / 'link').symlink_to(self.source)
            self.task('pin', 'read', old, parent, '--confirm', '--disk', 'caller.py', error='current HEAD')
            args = ('pin', 'read', 'HEAD', parent, '--confirm')
            self.task(*args, '--disk', 'local', error='--untracked')
            self.task(*args, '--untracked', 'caller.py', error='--disk')
            self.task(*args, '--disk', 'caller.py', '--untracked', 'caller.py', error='exactly once')
            self.task(*args, '--untracked', 'link', error='unsafe')
            attrs = self.root / '.git/info/attributes'
            attrs.write_text('caller.py text eol=crlf\n')
            self.task(*args, '--disk', 'caller.py', error='conversion')
            attrs.unlink()
            self.assertFalse((self.root / '.source-compass').exists())
            self.assertEqual(list(Path(parent).iterdir()), [])
            task = self.task(*args, '--disk', 'caller.py')
            name = task['task']
            source = Path(task['source_root'])
            self.assertFalse((source / 'local').exists())
            self.assertEqual((source / 'caller.py').read_text(), 'fixed')
            saved = self.task('save', name, task['revision'], 'caller.py', progress='N1')
            self.task('capture', name, saved['revision'], '--confirm', '--disk', 'caller.py', error='personal')
            (source / 'caller.py').write_text('drift')
            self.task('resume', name, error='drift')
            self.assertEqual(self.source.read_text(), 'fixed')

    def test_two_layers_rebuild_exact_disk_and_executable_mode(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as parent:
            head = self.git('rev-parse', 'HEAD')
            self.source.write_text('staged\n')
            self.git('add', 'caller.py')
            self.source.write_bytes(b'fixed\x00disk')
            self.source.chmod(0o755)
            (self.root / 'extra').write_text('extra')
            index = self.root / '.git/index'
            before = index.read_bytes()
            task = self.task('pin', 'learn', 'HEAD', parent, '--personal', '--confirm',
                             '--disk', 'caller.py', '--untracked', 'extra')
            source = Path(task['source_root'])
            self.assertEqual((source / 'caller.py').read_bytes(), b'fixed\x00disk')
            self.assertTrue((source / 'caller.py').stat().st_mode & 0o100)
            (source / 'caller.py').write_bytes(b'personal\x00notes')
            (source / 'caller.py').chmod(0o644)
            (source / 'extra').unlink()
            (source / 'notes').write_text('notes')
            name = task['task']
            saved = self.task('save', name, task['revision'], 'caller.py', progress='N1')
            self.assertEqual(saved['mode'], 'personal')
            self.assertNotIn('personal_layer', saved)
            layer = self.task('capture', name, saved['revision'], '--confirm', '--disk', 'caller.py',
                              '--disk', 'extra', '--untracked', 'notes')
            (source / 'caller.py').write_text('later changes')
            rebuilt = self.task('rebuild', name, layer['revision'], parent, '--confirm')
            copy = Path(rebuilt['source_root'])
            self.assertNotEqual(copy, source)
            self.assertEqual(rebuilt['source_head'], head)
            self.assertEqual((copy / 'caller.py').read_bytes(), b'personal\x00notes')
            self.assertFalse((copy / 'caller.py').stat().st_mode & 0o100)
            self.assertFalse((copy / 'extra').exists())
            self.assertEqual((copy / 'notes').read_text(), 'notes')
            restored = self.task('resume', name)
            self.assertEqual(restored['revision'], layer['revision'])
            self.assertEqual(restored['source_root'], str(source))
            self.assertEqual(restored['changed'], ['caller.py'])
            self.assertEqual(self.git('branch', '--show-current'), 'main')
            self.assertEqual(self.git('rev-parse', 'HEAD'), head)
            self.assertEqual(index.read_bytes(), before)
            self.assertEqual(self.source.read_bytes(), b'fixed\x00disk')

    def test_pin_rejects_ambiguous_branch_and_tag(self):
        self.git('tag', 'main')
        self.git('commit', '--allow-empty', '-qm', 'advance')
        with tempfile.TemporaryDirectory(dir='/tmp') as parent:
            self.task('pin', 'flow', 'main', parent, '--confirm', error='ambiguous ref')
            self.assertFalse((self.root / '.source-compass').exists())
            self.assertEqual(list(Path(parent).iterdir()), [])
            created = self.task('pin', 'flow', 'refs/heads/main', parent, '--confirm')
            self.assertEqual(created['source_head'], self.git('rev-parse', 'HEAD'))

    def test_pinned_hidden_drift_blocks_all_updates(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as parent:
            task = self.task('pin', 'fixed', 'HEAD', parent, '--confirm')
            name = task['task']
            source = Path(task['source_root']) / 'caller.py'
            saved = self.task('save', name, task['revision'], 'caller.py', progress='N1')
            self.git('-C', str(source.parent), 'update-index', '--assume-unchanged', source.name)
            source.write_text('hidden')
            self.assertEqual(self.git('-C', str(source.parent), 'status', '--porcelain'), '')
            self.task('resume', name, error='drift')
            self.git('-C', str(source.parent), 'update-index', '--no-assume-unchanged', source.name)
            # Git canonicalizes CRLF here, but the reviewed disk bytes changed.
            (self.root / '.git/info/attributes').write_text('caller.py text\n')
            source.write_bytes(b'x = 1\r\n')
            self.git('-C', str(source.parent), 'add', '--renormalize', source.name)
            self.assertEqual(self.git('-C', str(source.parent), 'status', '--porcelain'), '')
            for command in ('resume', 'check'):
                self.task(command, name, error='drift')
            for args in ((), ('caller.py',), ('--remove', 'caller.py')):
                self.task('save', name, saved['revision'], *args, progress='N2', error='drift')
            self.assertEqual(source.read_bytes(), b'x = 1\r\n')
            self.assertEqual(self.source.read_bytes(), b'x = 1\n')
            source.write_bytes(b'x = 1\n')
            self.git('-C', str(source.parent), 'add', '--renormalize', source.name)
            restored = self.task('resume', name)
            self.assertEqual(restored['revision'], saved['revision'])
            self.assertEqual(restored['progress'], 'N1')

    def test_pin_preflight_does_not_create_tasks_or_worktrees(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as parent:
            before = self.git('worktree', 'list', '--porcelain')
            self.task('pin', 'flow', 'HEAD', parent, error='--confirm')
            self.task('pin', 'flow', 'HEAD', str(self.root), '--confirm', error='outside')
            self.source.write_text('disk')
            self.task('pin', 'flow', 'HEAD', parent, '--confirm', error='--commit-only')
            self.assertEqual(self.git('worktree', 'list', '--porcelain'), before)
            self.assertFalse((self.root / '.source-compass').exists())
            self.root = self.root / 'empty'
            self.root.mkdir()
            self.git('init', '-q', '-b', 'main')
            self.task('pin', 'flow', 'HEAD', parent, '--confirm', error='no commit')
            self.assertFalse((self.root / '.source-compass').exists())
            self.assertEqual(list(Path(parent).iterdir()), [])

    def test_pinned_reading_survives_branch_advance(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as parent:
            commit = self.git('rev-parse', 'HEAD')
            self.source.write_text('staged')
            self.git('add', 'caller.py')
            self.source.write_text('disk')
            index = self.root / '.git/index'
            before = index.read_bytes()
            task = self.task('pin', 'flow', 'main', parent, '--confirm', '--commit-only')
            source = Path(task['source_root'])
            self.assertEqual(source.parent, Path(parent).resolve())
            self.assertEqual(self.git('-C', str(source), 'rev-parse', '--abbrev-ref', 'HEAD'), 'HEAD')
            self.assertEqual(Path(task['path']).parent, self.root / '.source-compass')
            self.assertEqual(self.git('branch', '--show-current'), 'main')
            self.assertEqual(index.read_bytes(), before)
            self.assertEqual(self.source.read_text(), 'disk')
            name = task['task']
            link = f'vscode://file{source}/caller.py:1'
            self.task('save', name, task['revision'], 'caller.py', progress=link)
            self.git('commit', '-qm', 'advance')
            restored = self.task('resume', name)
            self.assertEqual(restored['mode'], 'pinned')
            self.assertEqual(restored['source_head'], commit)
            self.assertEqual(restored['source_root'], str(source))
            self.assertEqual(restored['progress'], link)
            self.assertEqual((source / 'caller.py').read_text(), 'x = 1\n')
            self.assertEqual(restored['unchanged'], ['caller.py'])
            self.assertEqual(self.task('check', name)['unchanged'], ['caller.py'])
            (source / 'caller.py').write_text('drift')
            self.task('resume', name, error='drift')
            self.task('save', name, restored['revision'], progress='bad', error='drift')
            self.assertEqual((source / 'caller.py').read_text(), 'drift')

    def test_resume_in_new_process(self):
        # Simulate a later local date without moving the bound task directory.
        self.env['TZ'] = 'UTC+12'
        task = self.task('new', 'flow')
        name = task['task']
        progress = ('# 目标：调用链\nStatus: paused\n路线 N1→N2(跳过)；待查错误路径\n'
                    '默认实现，S2 临时细读，数据流；下一处 caller.py:2\n'
                    '栈 N1:调用后/实现/运行过程 → S1:尾段/概览/接口')
        self.source.write_text('a = 1\nb = 2\n')
        self.task('save', name, task['revision'], 'caller.py', progress=progress)
        self.env['TZ'] = 'UTC-14'
        result = self.task('resume', name)
        self.assertEqual(result['task_id'], task['task_id'])
        self.assertEqual(result['progress'], progress)
        self.assertEqual(result['unchanged'], ['caller.py'])
        self.task('save', name, task['revision'], progress='stale', error='stale')
        self.assertEqual(self.task('resume', name), result)

        renamed = 'flow-2001-01-01'
        Path(task['path']).rename(self.root / '.source-compass' / renamed)
        self.task('resume', renamed, error='local binding differs')

    def test_first_save_only_publishes_reviewed_evidence(self):
        task = self.task('new', 'draft')
        name = task['task']
        self.task('snapshot', name, 'caller.py')
        self.source.write_text('unreviewed')
        self.task('save', name, task['revision'], progress='N1: no verified evidence')
        self.assertEqual(self.task('resume', name)['changed'], [])
        self.task('snapshot', name, 'caller.py', error='save')
        before = self.task('resume', name)
        self.task('save', name, before['revision'], 'missing.py', progress='N2', error='missing.py')
        self.assertEqual(self.task('resume', name), before)

    def test_parallel_publication_and_interruption(self):
        a, b = (self.task('new', 'flow') for _ in range(2))
        self.assertNotEqual(a['task_id'], b['task_id'])
        name = a['task']
        script = str(Path(__file__).with_name('tasks.py'))
        payload = b'N2\n' + b'x' * (2 ** 20)

        def start(revision):
            return subprocess.Popen([sys.executable, '-B', script, 'save', name, revision, 'caller.py'],
                                    cwd=self.root, env=self.env, stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)

        # More than a pipe buffer: the writer has consumed input but lacks EOF.
        with start(a['revision']) as writer:
            assert writer.stdin
            try:
                writer.stdin.write(payload)
                writer.stdin.flush()
                self.task('save', name, a['revision'], progress='collision', error='busy')
                self.task('save', b['task'], b['revision'], progress='B')
                self.assertEqual(self.task('resume', name)['status'], 'incomplete')
            finally:
                writer.kill()
        self.task('save', name, a['revision'], 'caller.py', progress='N1')
        self.source.write_text('x = 3\n')
        old = self.task('resume', name)
        self.assertEqual(old['changed'], ['caller.py'])
        with start(old['revision']) as writer:
            assert writer.stdin
            try:
                writer.stdin.write(payload)
                writer.stdin.flush()
                self.assertEqual(self.task('resume', name), old)
            finally:
                writer.kill()
        self.assertEqual(self.task('resume', name), old)
        # Interrupt after publication while the large stdout receipt is blocked.
        with start(old['revision']) as writer:
            assert writer.stdin and writer.stdout
            try:
                writer.stdin.write(payload)
                writer.stdin.close()
                self.assertEqual(writer.stdout.read(1), b'{')
            finally:
                writer.kill()
        new = self.task('resume', name)
        self.assertEqual(new['progress'], payload.decode())
        self.assertEqual(new['unchanged'], ['caller.py'])
        self.assertEqual(self.task('resume', b['task'])['progress'], 'B')
        self.task('save', name, b['revision'], progress='wrong task', error='stale')

    def test_legacy_progress_change_invalidates_migration_approval(self):
        task = 'legacy-2000-02-02'
        folder = self.root / '.source-compass' / task
        folder.mkdir(parents=True)
        progress = folder / 'progress.md'
        progress.write_text('Status: paused\nN1')
        inspected = self.task('resume', task)
        progress.write_text('Status: paused\nN2')
        before = {p: p.read_bytes() for p in folder.iterdir()}
        self.task('migrate', task, inspected['revision'], '--confirm', error='stale')
        self.assertEqual({p: p.read_bytes() for p in folder.iterdir()}, before)
        current = self.task('resume', task)
        self.assertEqual(current['status'], 'legacy')
        self.assertEqual(current['progress'], 'Status: paused\nN2')
        self.assertNotEqual(current['revision'], inspected['revision'])

    def test_legacy_mixed_commits(self):
        task = 'legacy-2000-02-01'
        folder = self.root / '.source-compass' / task
        folder.mkdir(parents=True)
        progress = folder / 'progress.md'
        progress.write_text('Status: paused\nN1 调用后')
        self.assertIsNone(self.task('resume', task)['saved_repository'])
        # Literal v0.1 format: caller fingerprint predates the recorded HEAD.
        import hashlib
        old = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.source.write_text('x = 2\n')
        helper = self.root / 'helper.py'
        helper.write_text('pass\n')
        self.git('add', 'caller.py', 'helper.py')
        self.git('commit', '-qm', 'second')
        snapshot = folder / 'snapshot.json'
        snapshot.write_text(json.dumps({
            'repository': {'root': str(self.root), 'head': self.git('rev-parse', 'HEAD')},
            'files': {'caller.py': old, 'helper.py': hashlib.sha256(helper.read_bytes()).hexdigest()}}))
        original = {p: p.read_bytes() for p in folder.iterdir()}
        legacy = self.task('resume', task)
        self.assertEqual(legacy['status'], 'legacy')
        self.task('snapshot', task, 'caller.py', error='migrate')
        self.task('migrate', task, legacy['revision'], error='--confirm')
        self.assertEqual({p: p.read_bytes() for p in folder.iterdir()}, original)
        self.task('migrate', task, legacy['revision'], '--confirm')
        result = self.task('resume', task)
        self.assertEqual(result['mode'], 'workspace')
        self.assertEqual(result['progress'], progress.read_text())
        self.assertEqual(result['changed'], ['caller.py'])
        self.assertEqual(result['unchanged'], ['helper.py'])
        self.assertTrue(result['legacy_origin'])
        self.assertEqual({p: p.read_bytes() for p in original}, original)
        self.task('migrate', task, legacy['revision'], '--confirm', error='stale')

    def test_isolation_and_local_exclude(self):
        exclude = self.root / ".git/info/exclude"
        exclude.write_text("# keep")
        first = self.task("new", "read-flow")
        self.assertEqual(first["task"], "read-flow-" + date.today().isoformat())
        progress = Path(first["path"]) / "progress.md"
        progress.write_text("# 支线\nStatus: paused\n")
        for suffix in ("-02", "-03"):
            self.assertEqual(self.task("new", "read-flow")["task"], first["task"] + suffix)
        self.assertEqual(progress.read_text(), "# 支线\nStatus: paused\n")
        self.assertEqual(exclude.read_text(), "# keep\n/.source-compass/\n")
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual((self.root / ".gitignore").read_text(), "build/\n")

    def test_identity_and_storage_boundaries(self):
        self.task("new", "中文", error="ASCII")
        first = self.task("new", "read")
        old = "read-2000-01-01"
        # Historical modern records predate local binding credentials. Build
        # that fixture explicitly; renaming a new bound task must now fail.
        historical = self.root / '.source-compass' / old
        Path(first['path']).rename(historical)
        record = json.loads((historical / 'state.json').read_text())
        record.pop('binding_id')
        (historical / 'state.json').write_text(json.dumps(record))
        (self.root / '.git/source-compass-bindings' / (first['task_id'] + '.json')).unlink()
        self.task("check", old, error="no snapshot")
        snapshot = self.root / ".source-compass" / old / "snapshot.json"
        snapshot.write_text("{")
        self.task("snapshot", old, self.source.name, error="invalid snapshot")
        self.assertEqual(snapshot.read_text(), "{")
        snapshot.unlink()
        self.task("snapshot", old, self.source.name)
        self.task("snapshot", old, "../outside", error="repository-relative")
        self.assertEqual(self.task("check", old)["unchanged"], [self.source.name])
        moved = self.root / "moved"
        moved.mkdir()
        for name in (".git", ".source-compass", self.source.name):
            (self.root / name).rename(moved / name)
        self.root = moved
        self.task("check", old, error="repository root differs")
        self.git("add", "-f", ".source-compass")
        self.task("new", "another", error="tracked")

    def test_resume_and_refresh_only_reviewed_sources(self):
        task = self.task("new", "read")["task"]
        helper = self.root / "helper.py"
        helper.write_text("return_value = 2\n")  # deliberately untracked
        saved = self.task("snapshot", task, self.source.name, helper.name)
        self.assertEqual(saved["repository"], {
            "root": str(self.root), "branch": "main", "head": self.git("rev-parse", "HEAD")})

        def assert_reusable():
            check = self.task("check", task)
            self.assertEqual(check["unchanged"], [self.source.name, helper.name])
            self.assertEqual(check["saved_repository"], saved["repository"])
            self.assertEqual(check["repository"]["head"], self.git("rev-parse", "HEAD"))
            self.assertEqual(check["repository"]["branch"], self.git("branch", "--show-current"))

        assert_reusable()
        os.utime(helper, (100, 100))
        assert_reusable()
        self.git("checkout", "-qb", "other")
        assert_reusable()
        self.git("commit", "--allow-empty", "-qm", "unrelated")
        assert_reusable()

        helper.write_text("return_value = 3\n")
        os.utime(helper, (100, 100))
        self.assertEqual(self.task("check", task)["changed"], [helper.name])
        self.source.rename(self.root / "moved.py")
        self.assertEqual(self.task("check", task)["missing"], ["caller.py"])
        self.task("snapshot", task, "moved.py", "--remove", "caller.py")
        check = self.task("check", task)
        self.assertEqual(check["missing"], [])
        self.assertEqual(check["unchanged"], ["moved.py"])
        self.assertEqual(check["changed"], [helper.name])
        helper.unlink()
        self.assertEqual(self.task("check", task)["missing"], [helper.name])
        self.task("snapshot", task, "--remove", helper.name)
        self.assertEqual(self.task("check", task)["missing"], [])


if __name__ == "__main__":
    unittest.main()
