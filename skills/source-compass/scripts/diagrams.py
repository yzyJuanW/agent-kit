#!/usr/bin/env python3
"""Prepare task-local native diagram evidence; run only after task permission."""

import argparse
import hashlib
import json
import os
import re
import subprocess
from datetime import datetime

from tasks import git, read_task, repository, task_path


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


def prepare(root, task, head, args):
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
              "head": head, "revision": revision, "files": files}
    (folder / "manifest.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def check_snapshot(repo, info):
    # A missing nested .git must not silently bind the snapshot to its parent.
    if (repo.resolve() != repo or str(repo) != info["repo_root"]
            or git(repo, "rev-parse", "--show-toplevel") != str(repo)
            or origin(repo) != info["url"] or git(repo, "rev-parse", "HEAD") != info["revision"]):
        raise ValueError("snapshot repository drift")


def verify(root, task, head, version):
    """Recheck the sampled paths and actual pinned blobs immediately before handoff."""
    folder = task / "diagrams" / version
    manifest = folder / "manifest.json"
    if (not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", version)
            or manifest.resolve() != manifest):
        raise ValueError("invalid diagram version")
    info = read_record(manifest)
    if str(folder) != info["directory"] or head != info["head"] or origin(root) != info["url"]:
        raise ValueError("repository drift")
    repo = root if info["repo_root"] == str(root) else folder / "evidence"
    if repo != root:
        check_snapshot(repo, info)
    elif info["revision"] != head:
        raise ValueError("repository drift")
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
    args = parser.parse_args()
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
        os.environ.pop(key, None)
    os.environ.update(GIT_OPTIONAL_LOCKS="0", GIT_ALLOW_PROTOCOL="", GIT_NO_REPLACE_OBJECTS="1",
                      GIT_NO_LAZY_FETCH="1")
    root, repo = repository()
    task = task_path(root, args.task)
    record, saved = read_task(root, task)
    if record.get('mode') in ('pinned', 'personal'):
        raise ValueError('pinned source not supported for interactive diagrams; use a text diagram')
    # Also support callers using new + progress.md + snapshot before first save.
    if (not saved or not (record.get('progress') or (task / 'progress.md').is_file())
            or git(root, 'ls-files', '--', '.source-compass')):
        raise ValueError('expected an existing untracked task')
    git(root, "check-ignore", ".source-compass/probe")
    if not re.fullmatch("[0-9a-f]{40}", repo["head"] or ""):
        raise ValueError("expected a SHA-1 commit")
    if args.command == "prepare":
        result = prepare(root, task, repo["head"], args)
    else:
        result = verify(root, task, repo["head"], args.version)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
