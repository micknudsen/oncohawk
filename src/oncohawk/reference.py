"""Build the synthetic reference outside gwflow's managed storage."""

import fcntl
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile

from gwflow import Task, task_template

from oncohawk.images import RECIPES, checksum, verified_image

FASTA = "synthetic-v1.fa"
ANNOTATION = "synthetic-v1.gtf"
SOURCES = {
    FASTA: "3b371c2ec95e2a2746d570457e2664ece431aebc1fa12d26db988fb3f5966338",
    ANNOTATION: "33a8c758a871ba977d3b0191d89109a9e198d8d215b706582f0e2d53adce4012",
}
INDEXES = [f"{FASTA}.{suffix}" for suffix in ("amb", "ann", "bwt", "pac", "sa", "fai")]
TOOLS = ("bwa", "samtools")
DEFAULT_ALGORITHM = "is"


def reference_plan(bwa_algorithm=DEFAULT_ALGORITHM):
    if bwa_algorithm not in ("is", "rb2"):
        raise ValueError(f"Unknown synthetic BWA indexing algorithm: {bwa_algorithm}")
    return {
        "sources": SOURCES,
        "recipes": {tool: RECIPES[tool] for tool in TOOLS},
        "preparation": "reference-v1",
        "bwa_algorithm": bwa_algorithm,
    }


def identity(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()


def verify_sources(directory):
    for name, digest in SOURCES.items():
        path = directory / name
        if checksum(path) != digest:
            raise ValueError(f"Source checksum mismatch for {path}")


def verify_reference(directory, plan):
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError(f"Expected reference bundle directory: {directory}")
    path = directory / "manifest.json"
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing regular manifest: {path}")
    manifest = json.loads(path.read_text())
    if (not isinstance(manifest, dict) or manifest.get("identity") != identity(plan)
            or manifest.get("plan") != plan or not isinstance(manifest.get("sha256"), dict)):
        raise ValueError(f"Incompatible reference manifest: {path}")
    digests = manifest["sha256"]
    if set(digests) != set(SOURCES) | set(INDEXES):
        raise ValueError(f"Wrong reference inventory: {path}")
    # BWA can prefer unlisted alternate indexes to the verified files.
    for entry in directory.iterdir():
        if entry != path and entry.name not in digests:
            raise ValueError(f"Unexpected reference bundle entry: {entry}")
    for name, expected in digests.items():
        file = directory / name
        if file.is_symlink() or not file.is_file():
            raise ValueError(f"Missing regular reference file: {file}")
        if checksum(file) != expected or (name in SOURCES and SOURCES[name] != expected):
            raise ValueError(f"Reference checksum mismatch for {file}")


def build(directory, sources, images, plan):
    for name in SOURCES:
        shutil.copyfile(sources / name, directory / name)
    verify_sources(directory)

    commands = {}
    for tool in TOOLS:
        image = verified_image(images, tool)
        command = ["apptainer", "exec", "--cleanenv", image]
        if subprocess.check_output([*command, "cat", "/opt/fingerprint"]) != RECIPES[tool].encode():
            raise ValueError(f"{image}: embedded recipe mismatch")
        commands[tool] = [*command, tool]

    def run(tool, *args, data=None):
        return subprocess.check_output([*commands[tool], *args], cwd=directory, input=data, text=True)

    run("samtools", "faidx", FASTA)
    run("bwa", "index", "-a", plan["bwa_algorithm"], FASTA)
    dna = "".join((directory / FASTA).read_text().splitlines()[1:])
    region = run("samtools", "faidx", FASTA, "synthetic1")
    if "".join(region.splitlines()[1:]) != dna:
        raise ValueError("FASTA index failed the synthetic1 sequence check")
    for line in (directory / ANNOTATION).read_text().splitlines():
        contig, _, _, start, end, *_ = line.split("\t")
        if contig != "synthetic1" or not 1 <= int(start) <= int(end) <= len(dna):
            raise ValueError(f"Annotation outside the reference: {line}")
    aligned = run("bwa", "mem", FASTA, "-", data=f">probe\n{dna[470:570]}\n")
    if not any(row.startswith("probe\t0\tsynthetic1\t471\t") and row.split("\t")[5] == "100M"
               for row in aligned.splitlines()):
        raise ValueError("BWA index failed the synthetic1 alignment check")
    manifest = {
        "identity": identity(plan),
        "plan": plan,
        "sha256": {name: checksum(directory / name) for name in [*SOURCES, *INDEXES]},
    }
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


def publish(sources, images, bundle, algorithm):
    plan = reference_plan(algorithm)
    if bundle.name != identity(plan):
        raise ValueError("Reference plan changed after submission")
    root = bundle.parent
    root.mkdir(exist_ok=True, parents=True)
    with (root.parent / f".{bundle.name}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if bundle.exists() or bundle.is_symlink():
            verify_reference(bundle, plan)
            action = "reused"
        else:
            with tempfile.TemporaryDirectory(dir=root) as work:
                staged = Path(work) / "bundle"
                staged.mkdir()
                build(staged, sources, images, plan)
                verify_reference(staged, plan)
                staged.rename(bundle)
            action = "built"
    report = {"identity": bundle.name, "action": action}
    Path("report.json").write_text(json.dumps(report, indent=2) + "\n")


@task_template
def index_reference(sources, images, bundle, algorithm):
    inputs = [str(sources / name) for name in SOURCES]
    inputs.extend(str(images / tool / name) for tool in TOOLS for name in ("image.sif", "image.json"))
    task = Task(inputs=inputs)
    target = task.target("prepare", inputs=inputs, outputs=["report.json"])
    target << shlex.join([sys.executable, "-m", "oncohawk.reference", str(sources),
                          str(images), str(bundle), algorithm])
    task.retain("report", source=target.output("report.json"), path="report.json")
    return task


def prepare_reference(gwf, directory, *, bwa_algorithm=DEFAULT_ALGORITHM):
    if not os.environ.get("ONCOHAWK_IMAGES"):
        raise SystemExit("Set ONCOHAWK_IMAGES to the directory of verified local SIFs")
    images = Path(os.environ["ONCOHAWK_IMAGES"]).resolve()
    root = directory / "bundles" / "reference"
    plan = reference_plan(bwa_algorithm)
    bundle = root / identity(plan)
    report = Path(gwf.working_dir) / gwf.results_root / "reference/report.json"
    try:
        verify_sources(directory)
        for tool in TOOLS:
            verified_image(images, tool)
        # A reusable gwflow report alone cannot prove the external bundle still exists.
        if bundle.exists() or bundle.is_symlink():
            verify_reference(bundle, plan)
        elif report.exists() and json.loads(report.read_text())["identity"] == bundle.name:
            raise ValueError(f"Missing prepared reference bundle: {bundle}")
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from error
    gwf.task(index_reference(directory, images, bundle, bwa_algorithm), result_dir="reference")


if __name__ == "__main__":
    publish(*map(Path, sys.argv[1:4]), sys.argv[4])
