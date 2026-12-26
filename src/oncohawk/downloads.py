"""Preparation-only retrieval of release-pinned files."""

import fcntl
import hashlib
import os
from pathlib import Path
import shutil
import tempfile
from urllib.request import urlopen


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def store_root(directory):
    configured = os.environ.get("ONCOHAWK_DOWNLOADS")
    if configured and not Path(configured).is_absolute():
        raise ValueError("ONCOHAWK_DOWNLOADS must be an absolute path")
    return (Path(configured) if configured else directory / "downloads").resolve()


def preparation_store(gwf, directory):
    root = store_root(directory)
    working = Path(gwf.working_dir)
    protected = [directory / "bundles", working, working / gwf.work_root,
                 working / gwf.results_root]
    if gwf.results_staging_root:
        protected.append(working / gwf.results_staging_root)
    protected.extend(script.parent for script in directory.glob("*/workflow.py"))
    for path in protected:
        path = path.resolve()
        if root.is_relative_to(path) or path.is_relative_to(root):
            raise ValueError(f"ONCOHAWK_DOWNLOADS overlaps {path}: {root}")
    return root


def mirror_url(name):
    mirror = os.environ.get("ONCOHAWK_MIRROR")
    return f"{mirror.rstrip('/')}/{name}" if mirror else None


def fetch(url, destination):
    try:
        with urlopen(url, timeout=60) as response, destination.open("xb") as output:
            shutil.copyfileobj(response, output)
    except OSError as error:
        raise ValueError(f"Cannot retrieve {url}: {error}") from error


def install(root, digest, filename, retrieve, verify):
    """Lock the checksum across nodes and publish verified bytes in one rename."""
    path = root / digest / filename
    root.mkdir(exist_ok=True, parents=True)
    with (root / f".{digest}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.parent.is_symlink() or path.is_symlink():
            raise ValueError(f"Unexpected download symlink: {path}")
        if path.exists():
            verify(path)
        else:
            path.parent.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(dir=path.parent) as work:
                staged = Path(work) / path.name
                retrieve(staged)
                verify(staged)
                staged.rename(path)
    return path


def resource(root, local, installed, digest):
    def verify(path):
        if not path.is_file() or checksum(path) != digest:
            raise ValueError(f"Source checksum mismatch for {local.name}: {path}")

    if local.exists() or local.is_symlink():
        verify(local)
        return local
    url = mirror_url(local.name) or installed.as_uri()
    return install(root, digest, "resource", lambda path: fetch(url, path), verify)
