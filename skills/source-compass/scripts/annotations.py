"""Apply an explicitly requested, reviewed annotation proposal to its exact source.

This is a byte-level write boundary, not a comment parser or a semantic checker.
The Agent must show the target/diff, obtain required human consent and verify
that the proposal changes only comments. Tokens bind the approved bytes and
current source, not the truth of a caller's authorization declaration.
"""
import difflib
import hashlib
import json
import os
import stat
from pathlib import Path
from tempfile import NamedTemporaryFile

import layers


def annotation(source, record, args, content):
    """Preview or apply one existing UTF-8 file; preserve permission bits and progress."""
    mode = record.get('mode', 'workspace')
    if mode == 'pinned':
        raise ValueError('fixed source is read-only; use an independent note or personal copy')
    if mode not in ('workspace', 'personal'):
        raise ValueError('unknown source mode')
    path = layers.validate_path(source, args.file)
    before = path.read_bytes()
    permissions = stat.S_IMODE(path.stat().st_mode)
    if content == before:
        raise ValueError('empty annotation diff')
    diff = ''.join(difflib.unified_diff(before.decode('utf-8').splitlines(keepends=True),
                                      content.decode('utf-8').splitlines(keepends=True),
                                      fromfile='a/' + args.file, tofile='b/' + args.file))
    plan = {'task_id': record['task_id'], 'revision': record['revision'], 'mode': mode,
            'source_root': str(source), 'path': args.file, 'permissions': permissions,
            'before': hashlib.sha256(before).hexdigest(),
            'after': hashlib.sha256(content).hexdigest(), 'diff': diff}
    plan['token'] = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
    if args.command == 'annotation-plan':
        return plan
    if plan['token'] != args.token:
        raise ValueError('source or proposal drift; preview and obtain consent again')
    if mode == 'workspace' and not args.confirm:
        raise ValueError('workspace requires confirmation after showing the target and proposal')
    # Write beside the target, then recheck actual bytes, path and permissions.
    # This does not lock the source against external editors after the check.
    with NamedTemporaryFile(mode='wb', dir=path.parent, delete=False) as stream:
        stream.write(content)
        os.fchmod(stream.fileno(), permissions)
    temporary = Path(stream.name)
    try:
        layers.validate_path(source, args.file)
        if path.read_bytes() != before or stat.S_IMODE(path.stat().st_mode) != permissions:
            raise ValueError('source drift before write; preview again')
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return {**plan, 'applied': True}
