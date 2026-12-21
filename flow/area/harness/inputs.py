"""The pinned inputs of the study and the check that each one is the pinned bytes.

An input arrives one of three ways:

  1. from a sibling checkout (`<siblings-root>/<repo name>`, this repository's parent directory by
     default) that has the pinned commit: `git show <commit>:<path>`;
  2. else from the pinned commit on `raw.githubusercontent.com`;
  3. for the PDK, from the host's install, which must carry the pinned bytes.

Nothing is written until every file has verified, so a mismatch leaves no partial tree behind.
"""

import hashlib
import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, replace

RAW = "https://raw.githubusercontent.com"
SHA256 = re.compile(r"^[0-9a-f]{64}$")
SHA1 = re.compile(r"^[0-9a-f]{40}$")
OWNER_REPO = re.compile(r"^[\w.-]+/[\w.-]+$")


class InputsError(Exception):
    pass


class PinsError(Exception):
    pass


@dataclass(frozen=True)
class Repository:
    url: str
    commit: str
    release: str | None = None
    variant: str | None = None
    file_list: str | None = None

    @property
    def name(self) -> str:
        return self.url.split("/")[-1]


@dataclass(frozen=True)
class File:
    repo: str
    role: str
    path: str
    sha256: str


@dataclass(frozen=True)
class Pins:
    repositories: dict[str, Repository]
    files: tuple[File, ...]
    spec_source: dict

    def commit(self, repo: str) -> str:
        return self.repositories[repo].commit


@dataclass(frozen=True)
class Resolved:
    file: File
    commit: str
    local: str
    via: str

    @property
    def role(self) -> str:
        return self.file.role

    @property
    def path(self) -> str:
        return self.file.path

    @property
    def sha256(self) -> str:
        return self.file.sha256

    @property
    def verified(self) -> bool:
        """Resolve raises on a file that is not its pinned bytes, so every resolved file is verified."""
        return True


def _record(data, where):
    problems = []
    repos = {}
    for name, repo in (data.get("repositories") or {}).items():
        url, commit = repo.get("url", ""), repo.get("commit", "")
        if not OWNER_REPO.match(url):
            problems.append(f"{where}: repository {name}: `url` must be <owner>/<repo>, got {url!r}")
        if not SHA1.match(commit):
            problems.append(f"{where}: repository {name}: `commit` must be a full 40-hex SHA, got {commit!r}")
        repos[name] = Repository(url, commit, repo.get("release"), repo.get("variant"), repo.get("file_list"))
    files = data.get("files")
    if not isinstance(files, list) or not files:
        problems.append(f"{where}: `files` must be a non-empty list")
        files = []
    records, seen = [], set()
    for f in files:
        tag = f.get("path") or "<no path>"
        if f.get("repo") not in repos:
            problems.append(f"{where}: {tag}: `repo` {f.get('repo')!r} is not declared under `repositories`")
        if not SHA256.match(f.get("sha256", "")):
            problems.append(f"{where}: {tag}: `sha256` must be 64 hex")
        path = f.get("path", "")
        if not path or os.path.isabs(path) or ".." in path.split("/"):
            problems.append(f"{where}: {tag}: `path` must be a relative path inside the repository")
        if (f.get("repo"), path) in seen:
            problems.append(f"{where}: {tag}: listed twice")
        seen.add((f.get("repo"), path))
        records.append(File(f.get("repo", ""), f.get("role", ""), path, f.get("sha256", "")))
    if data.get("schema") != 1:
        problems.append(f"{where}: `schema` must be 1, got {data.get('schema')!r}")
    if problems:
        raise PinsError("; ".join(problems))
    return Pins(repos, tuple(records), data.get("spec_source") or {})


def load(path=None):
    """`flow/area/pins.json`, validated."""
    path = path or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pins.json")
    try:
        with open(path) as fh:
            data = json.load(fh)
    except ValueError as e:
        raise PinsError(f"{path} is not valid JSON: {e}") from None
    return _record(data, os.path.basename(path))


def core_files(lock_text, url, commit):
    """`(upstream path, sha256)` of every file of the `url` import in a reuse lock, at the core pin."""
    try:
        lock = json.loads(lock_text)
    except ValueError as e:
        raise InputsError(f"the core lock is not valid JSON: {e}") from None
    for imp in lock.get("imports", []):
        if imp.get("from") == url:
            if imp.get("commit") != commit:
                raise InputsError(f"the core lock pins {url} at {imp.get('commit')}, the study at {commit}")
            return [(f["upstream"], f["sha256"]) for f in imp["files"]]
    raise InputsError(f"the core lock has no import of {url}")


def download(url):
    done = subprocess.run(["curl", "-fsS", "--retry", "2", "--max-time", "120", url], capture_output=True)
    if done.returncode:
        raise InputsError(f"download failed: {url} ({done.stderr.decode(errors='replace').strip()[:200]})")
    return done.stdout


def _from_sibling(siblings_root, repo, path):
    directory = os.path.join(siblings_root, repo.name)
    has = subprocess.run(["git", "-C", directory, "cat-file", "-e", repo.commit + "^{commit}"], capture_output=True)
    if has.returncode:
        return None
    shown = subprocess.run(["git", "-C", directory, "show", f"{repo.commit}:{path}"], capture_output=True)
    return shown.stdout if shown.returncode == 0 else None


def _fetch(pins, repo, path, sha256, siblings_root, staged, target):
    data = _from_sibling(siblings_root, repo, path) if siblings_root else None
    url = f"{RAW}/{repo.url}/{repo.commit}/{path}"
    via = f"sibling:{repo.name}" if data is not None else "pinned URL"
    if data is None:
        data = download(url)
    _verify(data, sha256, f"{repo.url} {repo.commit[:12]} {path}")
    staged[target] = data
    return Resolved(File(repo.name, "", path, sha256), repo.commit, "", via)


def _verify(data, sha256, what):
    got = hashlib.sha256(data).hexdigest()
    if got != sha256:
        raise InputsError(f"{what}: sha256 {got}, pinned {sha256}")


def resolve(pins, out_dir, siblings_root=None, pdk_root=None):
    """Fetch every pinned file into `out_dir` and return how each arrived. All or nothing."""
    siblings_root = os.path.abspath(siblings_root) if siblings_root else None
    staged, resolved = {}, []
    for f in pins.files:
        repo = pins.repositories[f.repo]
        target = os.path.join(out_dir, f.repo, f.path)
        if repo.variant:
            if not pdk_root:
                raise InputsError(f"no PDK root: {f.path} is read from the {repo.variant} install; pass pdk_root")
            local = os.path.join(pdk_root, f.path)
            try:
                with open(local, "rb") as fh:
                    data = fh.read()
            except OSError as e:
                raise InputsError(f"cannot read {f.path} under the PDK root {pdk_root}: {e}") from None
            _verify(data, f.sha256, f"{repo.url} {repo.commit[:12]} {f.path}")
            staged[target] = data
            resolved.append(Resolved(f, repo.commit, target, "PDK install"))
        else:
            got = _fetch(pins, repo, f.path, f.sha256, siblings_root, staged, target)
            resolved.append(replace(got, file=f, local=target))

    locks = [r for r in resolved if r.file.role == "core-lock"]
    core_key, core = next(((key, repo) for key, repo in pins.repositories.items() if repo.file_list), (None, None))
    if core is not None:
        if not locks:
            raise InputsError(f"no file with role `core-lock` to read the {core.url} file list from")
        entries = core_files(staged[locks[0].local], core.url, core.commit)
        for path, sha256 in entries:
            target = os.path.join(out_dir, core_key, path)
            got = _fetch(pins, core, path, sha256, siblings_root, staged, target)
            resolved.append(Resolved(File(core_key, "core", path, sha256), core.commit, target, got.via))

    if os.path.exists(out_dir):
        raise InputsError(f"{out_dir} already exists; remove it first")
    parent = os.path.dirname(os.path.abspath(out_dir))
    os.makedirs(parent, exist_ok=True)
    staging = tempfile.mkdtemp(dir=parent)
    try:
        for target, data in staged.items():
            path = os.path.join(staging, os.path.relpath(target, os.path.abspath(out_dir)))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(data)
        os.rename(staging, out_dir)
    except BaseException:
        import shutil

        shutil.rmtree(staging, ignore_errors=True)
        raise
    return resolved
