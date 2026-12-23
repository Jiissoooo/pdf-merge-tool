"""用 dulwich 把项目推送到 GitHub（git smart HTTP）。

用法：python tools/git_push.py
默认从 DSH 的 GitHub 连接配置读取 token。
"""
from __future__ import annotations

import json
import os
import stat as statmod
import sys
import time

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OWNER = "Jiissoooo"
REPO_NAME = "pdf-merge-tool"
TOKEN_FILE = r"D:\Deepseek Harness\documents\.dsh-github-connect\auth.json"

EXCLUDE_DIRS = {".git", "__pycache__", "build", "dist", "_testdata", "_shots", ".venv", ".venv-pdfmerger"}
EXCLUDE_FILES = {"PDF合并工具.spec", "tools/git_push.py"}
EXCLUDE_PREFIXES = ("tools/_",)


def load_token() -> str:
    with open(TOKEN_FILE, encoding="utf-8") as f:
        return json.load(f)["token"]


def collect_files() -> list[str]:
    out = []
    for root, dirs, files in os.walk(PROJ):
        dirs[:] = sorted(d for d in dirs if d not in EXCLUDE_DIRS)
        for name in sorted(files):
            if name in EXCLUDE_FILES or name.endswith((".pyc", ".pyo", ".tmp")):
                continue
            rel = os.path.relpath(os.path.join(root, name), PROJ).replace("\\", "/")
            if any(rel.startswith(p) for p in EXCLUDE_PREFIXES):
                continue
            out.append(rel)
    return out


def main():
    from dulwich import porcelain
    from dulwich.objects import Blob, Commit
    from dulwich.repo import Repo

    token = load_token()
    if not os.path.isdir(os.path.join(PROJ, ".git")):
        porcelain.init(PROJ)
    repo = Repo(PROJ)
    index = repo.open_index()
    files = collect_files()
    wanted = {p.encode("utf-8") for p in files}
    for path in list(index.paths()):
        if path not in wanted:
            del index[path]
    index.write()

    from dulwich.index import IndexEntry

    for rel in files:
        abs_path = os.path.join(PROJ, rel)
        with open(abs_path, "rb") as f:
            data = f.read()
        blob = Blob.from_string(data)
        repo.object_store.add_object(blob)
        st = os.stat(abs_path)
        mode = 0o100755 if (st.st_mode & statmod.S_IXUSR) else 0o100644
        entry = IndexEntry(
            ctime=int(st.st_ctime),
            mtime=int(st.st_mtime),
            dev=int(st.st_dev),
            ino=int(st.st_ino),
            mode=mode,
            uid=0,
            gid=0,
            size=int(st.st_size),
            sha=blob.id,
            flags=0,
            extended_flags=0,
        )
        index[rel.encode("utf-8")] = entry
    index.write()
    tree_id = index.commit(repo.object_store)

    try:
        parent = repo.refs[b"refs/heads/main"]
    except KeyError:
        parent = None
    commit = Commit()
    commit.tree = tree_id
    commit.author = b"Jiissoooo <Jiissoooo@users.noreply.github.com>"
    commit.committer = commit.author
    commit.message = "Initial commit: PDF 合并工具（单文件 Windows 桌面软件）".encode("utf-8")
    now = int(time.time())
    commit.commit_time = now
    commit.author_time = now
    commit.commit_timezone = 480
    commit.author_timezone = 480
    if parent:
        commit.parents = [parent]
    repo.object_store.add_object(commit)
    repo.refs[b"refs/heads/main"] = commit.id
    print("local commit:", commit.id.decode(), "files:", len(files))

    # 用带凭据的 URL 推送（纯 HTTP Basic）
    url = f"https://x-access-token:{token}@github.com/{OWNER}/{REPO_NAME}.git"
    try:
        result = porcelain.push(repo, url, "refs/heads/main:refs/heads/main", outstream=sys.stdout.buffer, errstream=sys.stderr.buffer)
        print("\npush result:", result)
    except Exception as exc:  # noqa: BLE001
        print("push failed:", type(exc).__name__, str(exc)[:400])
        sys.exit(1)
    print("PUSH OK:", commit.id.decode())


if __name__ == "__main__":
    main()
