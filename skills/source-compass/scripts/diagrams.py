#!/usr/bin/env python3
"""Prepare task-local native diagram evidence; run only after task permission."""

import argparse
import hashlib
import json
import os
import re
import subprocess
from datetime import datetime

import lifecycle
from tasks import git, read_task, repository, source_root, task_path


def read_record(path):
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"cannot read {path}: {error}") from error


def origin(root):
    # Keep the transport and path; credentials must not enter any artifact.
    url = git(root, "remote", "get-url", "origin")
    url = re.sub(r"^(https?://)[^/]*@", r"\1", url)
    if not re.fullmatch(r"(?:https?://|ssh://git@|git@)[^@?#\s]+", url):
        raise ValueError("unsupported origin")
    return url


def new_folder(task, slug):
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise ValueError("use a lowercase ASCII diagram slug")
    parent = task / "diagrams"
    if parent.is_symlink():
        raise ValueError("redirected diagrams directory")
    parent.mkdir(mode=0o700, exist_ok=True)
    stem = slug + datetime.now().strftime("-%Y%m%d-%H%M%S")
    n = 1
    while True:
        folder = parent / (stem if n == 1 else f"{stem}-{n:02d}")
        try:
            folder.mkdir(mode=0o700)
            return folder
        except FileExistsError:
            n += 1


def snapshot(folder, url, contents):
    """One private root commit. Never inherit the source index, object store or hooks."""
    repo = folder / "evidence"
    repo.mkdir(mode=0o700)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="")

    def local(*args, data=None):
        return subprocess.check_output(["git", *args], input=data, cwd=repo, env=env).decode().strip()

    local("init", "--template=", "-q", "-b", "snapshot")
    local("config", "protocol.allow", "never")
    local("remote", "add", "origin", url)
    for name, data in contents.items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        # Hash stdin literally: a clean filter or newline conversion would change evidence.
        blob = local("hash-object", "-w", "--stdin", data=data)
        local("update-index", "--add", "--cacheinfo", "100644", blob, name)
    revision = local("-c", "user.name=Source Compass", "-c", "user.email=local@example.invalid",
                     "commit-tree", local("write-tree"), "-m", "Local reading snapshot")
    local("update-ref", "HEAD", revision)
    return repo, revision


def reviewed_path(root, name):
    """Mechanical exclusions supplement (never replace) the agent's sensitivity review."""
    path = root / name
    if (not re.fullmatch(r"[a-zA-Z0-9_.+ /-]+", name) or name.startswith("-")
            or any(part in ("", ".", "..", ".git", ".archify", ".source-compass")
                   for part in name.lower().split("/"))
            or re.search(r"(^|/)(\.env(\.|$)|id_rsa|id_ed25519|credentials|secrets?)|\.(pem|key|p12)$",
                         name, re.I)
            or path.resolve() != path or not path.is_file()
            or git(path.parent, "rev-parse", "--show-toplevel") != str(root)):
        raise ValueError("unsafe source: " + name)
    ignored = subprocess.run(["git", "check-ignore", "-q", "--no-index", "--", name], cwd=root)
    if ignored.returncode != 1:
        raise ValueError("unsafe or ignored source: " + name)
    return path


def source(root, head, name, allowed):
    """Keep separate HEAD/index/disk identities, even when the index is intermediate."""
    path = reviewed_path(root, name)
    stage = git(root, "ls-files", "--stage", "--", name)
    if stage and (len(stage.splitlines()) != 1 or stage.split()[2] != "0"):
        raise ValueError("conflict: " + name)
    if stage and not stage.startswith("100"):
        raise ValueError("unsafe index entry: " + name)
    if not stage and name not in allowed:
        raise ValueError("untracked: " + name)
    entry = git(root, "ls-tree", head, "--", name)
    data = path.read_bytes()
    if b"\0" in data:
        raise ValueError("unsafe binary source: " + name)
    blob = subprocess.check_output(["git", "hash-object", "--stdin"], cwd=root, input=data).decode().strip()
    return data, {"sha256": hashlib.sha256(data).hexdigest(), "blob": blob,
                  "head_blob": entry.split()[2] if entry.startswith("100") else None,
                  "index_blob": stage.split()[1] if stage else None}


def prepare(root, task, head, args, record):
    url = origin(root)
    files, contents = {}, {}
    for name in args.files:
        contents[name], files[name] = source(root, head, name, args.allow_untracked)
    changed = any(f["head_blob"] != f["blob"] for f in files.values())
    if changed and not args.allow_snapshot:
        raise ValueError("snapshot permission required")
    folder = new_folder(task, args.slug)
    repo, revision = snapshot(folder, url, contents) if changed else (root, head)
    result = {"directory": str(folder), "repo_root": str(repo), "url": url,
              "head": head, "revision": revision, "files": files,
              "task_id": record.get('task_id'), "source_root": str(root)}
    (folder / "manifest.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def check_snapshot(repo, info, historical=False):
    # A missing/linked/externally managed .git cannot borrow a parent's identity.
    if not lifecycle.diagram_evidence(repo.parents[2], repo):
        raise ValueError('snapshot repository drift or missing trusted local evidence')
    if (repo.resolve() != repo or (not historical and str(repo) != info["repo_root"])
            or git(repo, "rev-parse", "--show-toplevel") != str(repo)
            or origin(repo) != info["url"] or git(repo, "rev-parse", "HEAD") != info["revision"]):
        raise ValueError("snapshot repository drift")


def verify(root, task, head, version, record, historical=False):
    """Recheck the sampled paths and actual pinned blobs immediately before handoff."""
    folder = task / "diagrams" / version
    manifest = folder / "manifest.json"
    if (not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", version)
            or manifest.resolve() != manifest):
        raise ValueError("invalid diagram version")
    info = read_record(manifest)
    if not all(re.fullmatch('[0-9a-f]{40}', info[key]) for key in ('head', 'revision')):
        raise ValueError('expected immutable evidence revisions')
    if (not record.get('task_id') or info.get('task_id') != record['task_id']
            or origin(root) != info['url']):
        raise ValueError('repository or task identity drift')
    if historical:
        # Never follow the manifest's old absolute paths after a move/release.
        # Direct pins use the bound repository's object store, not its HEAD.
        local = info['revision'] != info['head']
        repo = folder / 'evidence' if local else root
        if local:
            check_snapshot(repo, info, historical=True)
        for name, saved in info['files'].items():
            if not re.fullmatch(r'[a-zA-Z0-9_.+ /-]+', name) or any(p in ('', '.', '..', '.git') for p in name.split('/')):
                raise ValueError('unsafe historical source')
            data = subprocess.check_output(['git', 'cat-file', 'blob', f"{info['revision']}:{name}"], cwd=repo)
            if hashlib.sha256(data).hexdigest() != saved['sha256']:
                raise ValueError('historical evidence drift: ' + name)
        return {'historical_verified': True, 'current_source': 'not-checked', 'manifest': info}
    root = source_root(root, record)
    head = record.get('source_head', head)
    if str(folder) != info['directory'] or head != info['head'] or str(root) != info.get('source_root', str(root)):
        raise ValueError('repository drift')
    repo = root if info['revision'] == info['head'] else folder / 'evidence'
    if repo != root:
        check_snapshot(repo, info)
    elif info['revision'] != head:
        raise ValueError('repository drift')
    for name, saved in info["files"].items():
        data, current = source(root, head, name, [name] if saved["index_blob"] is None else [])
        pinned = subprocess.check_output(["git", "cat-file", "blob", f"{info['revision']}:{name}"], cwd=repo)
        if current != saved or pinned != data:
            raise ValueError("source drift: " + name)
        if repo != root and reviewed_path(repo, name).read_bytes() != data:
            raise ValueError("snapshot drift: " + name)
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("prepare")
    create.add_argument("task")
    create.add_argument("slug")
    create.add_argument("files", nargs="+")
    create.add_argument("--allow-snapshot", action="store_true")
    create.add_argument("--allow-untracked", action="append", default=[], metavar="PATH")
    check = commands.add_parser("verify")
    check.add_argument("task")
    check.add_argument("version")
    check.add_argument('--historical', action='store_true', help='verify fixed evidence only, not current disk or old HTML receipts')
    args = parser.parse_args()
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
        os.environ.pop(key, None)
    os.environ.update(GIT_OPTIONAL_LOCKS="0", GIT_ALLOW_PROTOCOL="", GIT_NO_REPLACE_OBJECTS="1",
                      GIT_NO_LAZY_FETCH="1")
    root, repo = repository()
    task = task_path(root, args.task)
    record, saved = read_task(root, task)
    # Also support callers using new + progress.md + snapshot before first save.
    if (not saved or not (record.get('progress') or (task / 'progress.md').is_file())
            or git(root, 'ls-files', '--', '.source-compass')):
        raise ValueError('expected an existing untracked task')
    git(root, "check-ignore", ".source-compass/probe")
    if args.command == "prepare":
        if not record.get('task_id'):
            raise ValueError('migrate legacy task before creating diagram evidence')
        actual = source_root(root, record)
        head = record.get('source_head', repo['head'])
        if not re.fullmatch('[0-9a-f]{40}', head or ''):
            raise ValueError('expected a SHA-1 reading commit')
        result = prepare(actual, task, head, args, record)
    else:
        result = verify(root, task, repo['head'], args.version, record, args.historical)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
