"""Per-segment disk evidence. Locations are hints, never semantic approvals."""
import hashlib
import re
from pathlib import Path


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(root, name):
    path = root / name
    if (not name or Path(name).is_absolute() or '..' in Path(name).parts
            or Path(name).as_posix() != name or path.resolve() != path
            or {'.git', '.source-compass'}.intersection(Path(name).parts)):
        raise ValueError('unsafe segment path: ' + name)
    try:
        data = path.read_bytes()
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        return None
    return sha(data), data.decode('utf-8').splitlines()


def anchors(name, lines):
    # Full-line comments and whitespace are search noise, not a proof of
    # equivalence. In particular do not discard C preprocessor directives.
    extension = Path(name).suffix
    prefix = {'.py': '#', '.sh': '#', '.rs': '//', '.js': '//', '.ts': '//',
              '.c': '//', '.cc': '//', '.cpp': '//', '.h': '//', '.hpp': '//', '.go': '//'}
    skip = prefix.get(extension, ())
    return [(i, sha(' '.join(line.split()).encode())) for i, line in enumerate(lines, 1)
            if line.strip() and not line.lstrip().startswith(skip)]


def context(lines, start, end):
    """Adjacent lines help a reviewer distinguish repeated short statements."""
    return [sha(lines[i].strip().encode()) if 0 <= i < len(lines) else None
            for i in (start - 2, end)]


def add(root, record, items):
    segments = record.setdefault('segments', {})
    for item in items:
        key = item['id']
        if key in segments or not all(isinstance(item[field], str) and item[field].strip()
                                      for field in ('id', 'path', 'symbol', 'scope', 'summary', 'depth', 'view')):
            raise ValueError('duplicate or incomplete segment')
        if item['kind'] not in ('body', 'call', 'branch', 'dependency'):
            raise ValueError('unknown segment kind')
        file = read(root, item['path'])
        start, end = item['start'], item['end']
        if not file or not 1 <= start <= end <= len(file[1]):
            raise ValueError('invalid segment range: ' + key)
        lines = file[1][start - 1:end]
        hashes = [value for _, value in anchors(item['path'], lines)]
        if not hashes:
            raise ValueError('empty segment: ' + key)
        segments[key] = {**item, 'file_sha256': file[0], 'anchor': hashes,
                         'context': context(file[1], start, end)}
    for item in items:
        requires = item.get('requires', [])
        if not isinstance(requires, list) or any(key not in segments for key in requires):
            raise ValueError('unknown segment dependency')
        segments[item['id']]['requires'] = requires
    for item in items:
        key = item['id']
        segments[key]['basis'] = {dep: identity(segments[dep]) for dep in dependencies(segments, key)}


def identity(item):
    # A rename can break imports even when every byte is unchanged.
    return {'path': item['path'], 'file_sha256': item['file_sha256']}


def dependencies(segments, key):
    # Snapshot indirect dependencies too: reviewing an intermediate caller
    # must not silently update the evidence of its own callers.
    pending = [key]
    visited = set()
    while pending:
        current = pending.pop()
        if current not in visited:
            visited.add(current)
            pending.extend(segments[current]['requires'])
    return sorted(visited - {key})


def matches(name, file, item):
    digest, lines = file
    indexed = anchors(name, lines)
    indexes = [i for i, _ in indexed]
    hashes = [value for _, value in indexed]
    wanted = item['anchor']
    for i, value in enumerate(hashes):
        if value == wanted[0] and hashes[i:i + len(wanted)] == wanted:
            start, end = indexes[i], indexes[i + len(wanted) - 1]
            yield {'path': name, 'start': start, 'end': end, 'file_sha256': digest,
                   'context': context(lines, start, end)}


def locate(root, segments, candidates):
    """Search only the original file plus explicitly nominated movement candidates."""
    if len(candidates) > 8:
        raise ValueError('at most eight candidate files')
    cache = {}
    result = {}
    for key, item in segments.items():
        name = item['path']
        if name not in cache:
            cache[name] = read(root, name)
        original = cache[name]
        if original and original[0] == item['file_sha256']:
            result[key] = {'status': 'unchanged'}
            continue
        found, hints = [], []
        symbol = re.split(r'::|\.', item['symbol'])[-1].split('(')[0]
        for path in dict.fromkeys([name, *candidates]):
            if path not in cache:
                cache[path] = read(root, path)
            file = cache[path]
            if not file:
                continue
            for match in matches(path, file, item):
                found.append(match)
                if len(found) == 2:
                    break
            if len(found) == 2:
                break
            for number, line in enumerate(file[1], 1):
                if len(hints) >= 8:
                    break
                if symbol and symbol in line:
                    hints.append({'path': path, 'line': number})
        status = ('review', 'candidate', 'ambiguous')[len(found)]
        result[key] = {'status': status, 'candidates': found, 'symbol_hints': hints,
                       'same_context': [m['context'] == item['context'] for m in found]}
    mark_dependencies(segments, result)
    return result


def mark_dependencies(segments, result):
    # Even after a dependency is re-anchored, its callers retain their own
    # reviewed basis. Do not silently validate them through a newer segment.
    for key in segments:
        pending = [key]
        visited = set()
        affected = set()
        while pending:
            current = pending.pop()
            if current in visited:
                continue
            visited.add(current)
            for dep, old in segments[current]['basis'].items():
                if identity(segments[dep]) != old or result[dep]['status'] != 'unchanged':
                    affected.add(dep)
                pending.append(dep)
        if affected:
            result[key]['affected_by'] = sorted(affected)


def refresh(root, record, candidates, reviews):
    segments = record['segments']
    locations = locate(root, segments, candidates)
    for review in reviews:
        key = review['id']
        location = locations[key]
        if location['status'] != 'candidate':
            raise ValueError(f"{key}: {location['status']}; retain prior evidence")
        match = location['candidates'][0]
        if review != {'id': key, **match}:
            raise ValueError('stale or mismatched review: ' + key)
        segments[key].update(match)
    # Rebind only dependencies explicitly reviewed in this same batch.
    reviewed = {review['id'] for review in reviews}
    for key in reviewed:
        for dep in reviewed.intersection(segments[key]['basis']):
            segments[key]['basis'][dep] = identity(segments[dep])
