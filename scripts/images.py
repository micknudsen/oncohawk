"""Look up and prepare one prototype SIF for the installed example."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPOSITORY = "micknudsen/oncohawk"
TYPES = ("application/vnd.oci.image.manifest.v1+json",
         "application/vnd.docker.distribution.manifest.v2+json")
SHA = r"[0-9a-f]{64}"
BUILD = ["--arch", "amd64", "--disable-cache"]
BUILDERS = {
    "apptainer": ["apptainer version 1.5.4",
                  "696989c49393d06ba8cc87ea8a9cc2cf3991ac2d5728d205f491d83c1c2eba42"],
    "mksquashfs": ["mksquashfs version 4.7.5 (2026/03/01)",
                   "b70860751eb552d55e364724faedbfebecada1ffeb964783e1ed251cad21309d"],
}


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def fingerprint(root, tool):
    definition = root / "Apptainer.def"
    text = definition.read_text()
    bases = re.findall(r"^\s*From:\s*(\S+)", text, re.M | re.I)
    if len(bases) != 1 or not re.fullmatch(r".+@sha256:" + SHA, bases[0]):
        raise ValueError("Pin the base by SHA-256 digest")
    sections = re.findall(r"^\s*%files\b([^%]*)", text, re.M | re.I)
    if len(sections) != 1 or sections[0].split() != [
        "fingerprint", "/opt/fingerprint", "conda.lock", "/opt/conda.lock", "check.sh", "/opt/check.sh"
    ]:
        raise ValueError("Unexpected %files inputs")
    packages(root / tool / "conda.lock")
    files = [definition, root / tool / "conda.lock", root / tool / "check.sh"]
    inputs = {
        "tool": tool, "arguments": BUILD, "builders": BUILDERS,
        "files": {p.name: checksum(p) for p in files},
    }
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def packages(lock):
    entries = [s for s in lock.read_text().splitlines() if s and not s.startswith("#")]
    url = r"https://conda\.anaconda\.org/(conda-forge|bioconda)/(linux-64|noarch)/[^/#?]+#"
    if len(entries) < 2 or entries[0] != "@EXPLICIT" or any(
        not re.fullmatch(url + SHA, entry) for entry in entries[1:]
    ):
        raise ValueError(f"{lock} requires explicit Linux package URLs with SHA-256")
    return dict(entry.rsplit("/", 1)[1].split("#") for entry in entries[1:])


class NoRedirect(HTTPRedirectHandler):
    # A 404 from any other endpoint cannot confirm a registry miss.
    def redirect_request(self, *args):
        return None


def published(tag):
    request = Request(f"https://ghcr.io/v2/{REPOSITORY}/manifests/{tag}",
                      headers={"Authorization": "Bearer QQ==", "Accept": ", ".join(TYPES)})
    try:
        with build_opener(NoRedirect).open(request, timeout=60) as response:
            if response.status != 200 or response.headers["Content-Type"].split(";")[0] not in TYPES:
                raise ValueError("Unexpected registry response")
            body = response.read()
            digest = response.headers["Docker-Content-Digest"]
    except HTTPError as error:
        if error.code != 404:
            raise
        errors = json.load(error).get("errors")
        if not isinstance(errors, list) or not errors or not all(
            item.get("code") in ("MANIFEST_UNKNOWN", "NAME_UNKNOWN") for item in errors
        ):
            raise
        return None
    if digest != "sha256:" + hashlib.sha256(body).hexdigest():
        raise ValueError("GHCR manifest digest mismatch")
    manifest = json.loads(body)
    layer, = manifest["layers"]
    if (manifest["schemaVersion"] != 2 or layer["mediaType"] != "application/vnd.sylabs.sif.layer.v1.sif"
            or not re.fullmatch("sha256:" + SHA, layer["digest"])):
        raise ValueError("Expected one native SIF layer")
    return {"ref": f"oras://ghcr.io/{REPOSITORY}@{digest}", "sha256": layer["digest"][7:]}


def cache_key(tool, key):
    ref = re.fullmatch(r"refs/pull/([1-9][0-9]*)/merge", os.getenv("GITHUB_REF", ""))
    if ref and os.getenv("GITHUB_EVENT_NAME") == "pull_request":
        return f"sif-pr-{ref[1]}-{tool}-{key}"
    return ""


def lookup(root, tool):
    key = fingerprint(root, tool)
    tag = f"build-{tool}-{key}"
    manifest = published(tag)
    return {"fingerprint": key, "published": manifest,
            "cache_key": "" if manifest else cache_key(tool, key)}


def build(root, tool, image, key):
    with tempfile.TemporaryDirectory() as work:
        for path in (root / "Apptainer.def", root / tool / "conda.lock", root / tool / "check.sh"):
            shutil.copy(path, work)
        (Path(work) / "fingerprint").write_text(key)
        for path in Path(work).iterdir():
            path.chmod(0o644)
        subprocess.run(["sudo", "/usr/bin/apptainer", "build", *BUILD, image, "Apptainer.def"],
                       cwd=work, check=True)


def verify(root, tool, image, key):
    def read(*args):
        return subprocess.run(["/usr/bin/apptainer", *args], stdout=subprocess.PIPE,
                              check=True).stdout

    if read("inspect", "--deffile", image) != (root / "Apptainer.def").read_bytes():
        raise ValueError(f"{image}: definition mismatch")
    execute = ["exec", "--cleanenv", image]
    for name in ("fingerprint", "conda.lock", "check.sh"):
        expected = key.encode() if name == "fingerprint" else (root / tool / name).read_bytes()
        if read(*execute, "cat", f"/opt/{name}") != expected:
            raise ValueError(f"{image}: {name} mismatch")
    records = read(*execute, "sh", "-ec",
                   r"""for f in /opt/tools/conda-meta/*.json; do cat "$f"; printf '\000'; done""")
    installed = [json.loads(row) for row in records.split(b"\0") if row]
    locked = packages(root / tool / "conda.lock")
    if len(installed) != len(locked) or {p["fn"]: p["sha256"] for p in installed} != locked:
        raise ValueError(f"{image}: installed packages differ from lock")
    subprocess.run(["/usr/bin/apptainer", "test", "--cleanenv", image], check=True)


def prepare(root, tool, output, plan, restored):
    key = fingerprint(root, tool)
    manifest = plan["published"]
    expected_cache = "" if manifest else cache_key(tool, key)
    if plan["fingerprint"] != key or plan["cache_key"] != expected_cache:
        raise ValueError("Recipe or cache scope changed since lookup")
    image = output / "image.sif"
    identity = output / "image.json"
    if restored:
        if restored != expected_cache:
            raise ValueError("Unexpected PR cache key")
        cached = json.loads(identity.read_text())
        if cached["cache_key"] != restored or cached["fingerprint"] != key:
            raise ValueError("Wrong cached recipe or PR")
        expected = cached["sha256"]
        source = "cache"
    else:
        output.mkdir(parents=True)
        if manifest:
            subprocess.run(["/usr/bin/apptainer", "pull", "--disable-cache", image, manifest["ref"]],
                           check=True)
            expected = manifest["sha256"]
            source = "published"
        else:
            build(root, tool, image, key)
            expected = checksum(image)
            source = "build"
    if checksum(image) != expected:
        raise ValueError(f"{image}: SIF checksum mismatch")
    verify(root, tool, image, key)
    record = {"tool": tool, "fingerprint": key, "sha256": expected,
              "ref": manifest["ref"] if manifest else None,
              "cache_key": expected_cache, "source": source}
    identity.write_text(json.dumps(record, indent=2) + "\n")
    return record


def check_builders():
    # The pinned DEB uses its bundled mksquashfs ahead of binaries on PATH.
    for path, option in [
        (Path("/usr/bin/apptainer"), "--version"),
        (Path("/usr/libexec/apptainer/bin/mksquashfs"), "-version"),
    ]:
        version, sha = BUILDERS[path.name]
        if checksum(path) != sha:
            raise ValueError(f"{path}: builder checksum mismatch")
        if subprocess.check_output([path, option], text=True).splitlines()[0] != version:
            raise ValueError(f"{path}: expected {version}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["lookup", "prepare", "local"])
    parser.add_argument("tool", choices=["bwa", "samtools", "cutadapt"])
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1] / "images"
    check_builders()
    if args.command == "lookup":
        print(json.dumps(lookup(root, args.tool)))
        return
    if args.command == "prepare":
        plan = json.loads(os.environ["PLAN"])
        restored = os.environ["RESTORED"]
    else:
        plan = lookup(root, args.tool)
        restored = ""
    output = Path(os.environ["ONCOHAWK_IMAGES"]).resolve() / args.tool
    print(json.dumps(prepare(root, args.tool, output, plan, restored), indent=2))


if __name__ == "__main__":
    main()
