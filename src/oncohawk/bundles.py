"""Content identities and atomic publication shared by both preparations."""

import fcntl
import hashlib
import json
from pathlib import Path
import tempfile


def identity(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()


def check_existing(gwf, bundle, verify):
    # A reusable gwflow report alone cannot prove the external bundle still exists.
    kind = bundle.parent.name
    report = Path(gwf.working_dir) / gwf.results_root / kind / "report.json"
    if bundle.exists() or bundle.is_symlink():
        verify(bundle)
    elif report.exists() and json.loads(report.read_text())["identity"] == bundle.name:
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
