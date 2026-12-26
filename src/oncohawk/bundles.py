"""Content identities and atomic publication shared by both preparations."""

import fcntl
import hashlib
import json
from pathlib import Path
import re
import stat
import tempfile

from oncohawk.downloads import checksum


def read_json(path, duplicate_error="Duplicate JSON key"):
    def unique(pairs):
        fields = dict(pairs)
        if len(pairs) != len(fields):
            raise ValueError(f"{duplicate_error}: {path}")
        return fields

    return json.loads(path.read_text(), object_pairs_hook=unique)


def identity(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()


def regular_file_stat(path):
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"Expected a regular file: {path}")
    return info


def readable_file(path):
    regular_file_stat(path)
    with path.open("rb"):
        pass  # Confirm readability without reading the stream.


def bundle_errors(directory, kind, plan, names, *, full, sources=None):
    """Check all expected paths, even when the manifest itself is damaged."""
    try:
        if directory.is_symlink() or not directory.is_dir():
            return [f"Expected {kind} bundle directory: {directory}"]
    except OSError as error:
        return [f"{directory}: {error}"]
    errors = []
    manifest = directory / "manifest.json"
    digests = {}
    try:
        # BWA can prefer unlisted alternate indexes to the verified files.
        for entry in directory.iterdir():
            if entry != manifest and entry.name not in names:
                errors.append(f"Unexpected {kind} bundle entry: {entry}")
        if manifest.is_symlink() or not manifest.is_file():
            raise ValueError("Missing regular manifest")
        record = read_json(manifest)
        if (not isinstance(record, dict) or set(record) != {"identity", "plan", "sha256"}
                or record["identity"] != identity(plan)
                or identity(record["plan"]) != identity(plan)
                or not isinstance(record["sha256"], dict)):
            raise ValueError(f"Incompatible {kind} manifest")
        digests = record["sha256"]
        if set(digests) != names:
            errors.append(f"Wrong {kind} inventory: {manifest}")
    except (OSError, ValueError) as error:
        errors.append(f"{manifest}: {error}")

    for name in sorted(names):
        path = directory / name
        try:
            if path.is_symlink():
                raise ValueError("Unexpected symlink")
            readable_file(path)
            if name in digests:
                digest = digests[name]
                if (not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)
                        or (sources and name in sources and digest != sources[name])
                        or (full and checksum(path) != digest)):
                    errors.append(f"{kind} checksum mismatch for {path}")
        except (OSError, ValueError) as error:
            errors.append(f"{path}: {error}")
    return errors


def check_existing(gwf, bundle, verify):
    # A reusable gwflow report alone cannot prove the external bundle still exists.
    kind = bundle.parent.name
    report = Path(gwf.working_dir) / gwf.results_root / kind / "report.json"
    if bundle.exists() or bundle.is_symlink():
        verify(bundle)
    elif report.exists() and read_json(report)["identity"] == bundle.name:
        raise ValueError(f"Missing prepared {kind} bundle: {bundle}")


def publish_bundle(bundle, build_staged, verify):
    root = bundle.parent
    root.mkdir(exist_ok=True, parents=True)
    with (root.parent / f".{bundle.name}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if bundle.exists() or bundle.is_symlink():
            verify(bundle)
            action = "reused"
        else:
            with tempfile.TemporaryDirectory(dir=root) as work:
                staged = Path(work) / "bundle"
                staged.mkdir()
                build_staged(staged)
                verify(staged)
                staged.rename(bundle)
            action = "built"
    report = {"identity": bundle.name, "action": action}
    Path("report.json").write_text(json.dumps(report, indent=2) + "\n")
