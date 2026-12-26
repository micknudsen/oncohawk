"""Build the synthetic reference outside gwflow's managed storage."""

import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

from gwflow import Task, task_template

from oncohawk.bundles import bundle_errors, check_existing, identity, publish_bundle
from oncohawk.downloads import checksum, preparation_store, resource
from oncohawk.images import RECIPES, image_path, pin, stage_images, verify_sif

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


def verify_sources(directory):
    for name, digest in SOURCES.items():
        path = directory / name
        if checksum(path) != digest:
            raise ValueError(f"Source checksum mismatch for {path}")


def reference_errors(directory, plan, *, full):
    return bundle_errors(directory, "reference", plan, set(SOURCES) | set(INDEXES),
                         full=full, sources=SOURCES)


def verify_reference(directory, plan):
    errors = reference_errors(directory, plan, full=True)
    if errors:
        raise ValueError("\n".join(errors))


def build(directory, sources, downloads, plan):
    for name, path in zip(SOURCES, sources, strict=True):
        shutil.copyfile(path, directory / name)
    verify_sources(directory)

    commands = {}
    for tool in TOOLS:
        image = image_path(downloads, tool)
        verify_sif(image, pin(tool)["sha256"])
        commands[tool] = ["apptainer", "exec", "--cleanenv", image, tool]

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


def publish(sources, downloads, bundle, algorithm):
    plan = reference_plan(algorithm)
    if bundle.name != identity(plan):
        raise ValueError("Reference plan changed after submission")
    publish_bundle(bundle, lambda staged: build(staged, sources, downloads, plan),
                   lambda staged: verify_reference(staged, plan))


@task_template
def index_reference(sources, downloads, bundle, algorithm):
    inputs = list(map(str, sources))
    inputs.extend(str(image_path(downloads, tool)) for tool in TOOLS)
    task = Task(inputs=inputs)
    target = task.target("prepare", inputs=inputs, outputs=["report.json"])
    target << shlex.join([sys.executable, "-m", "oncohawk.reference", str(downloads),
                          str(bundle), algorithm, *map(str, sources)])
    task.retain("report", source=target.output("report.json"), path="report.json")
    return task


def prepare_reference(gwf, directory, *, bwa_algorithm=DEFAULT_ALGORITHM):
    root = directory / "bundles" / "reference"
    plan = reference_plan(bwa_algorithm)
    bundle = root / identity(plan)
    try:
        downloads = preparation_store(gwf, directory)
        installed = Path(__file__).parent / "data/test"
        sources = [resource(downloads, directory / name, installed / name, digest)
                   for name, digest in SOURCES.items()]
        stage_images(downloads, TOOLS)
        check_existing(gwf, bundle, lambda path: verify_reference(path, plan))
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from error
    gwf.task(index_reference(sources, downloads, bundle, bwa_algorithm), result_dir="reference")


if __name__ == "__main__":
    publish(sys.argv[4:], Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
