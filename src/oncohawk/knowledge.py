"""Resolve a release-supplied exon against a prepared reference."""

import json
from pathlib import Path
import re
import shlex
import sys

from gwflow import Task, task_template

from oncohawk.bundles import check_existing, identity, publish_bundle, read_json
from oncohawk.downloads import checksum, preparation_store, resource
from oncohawk.images import stage_images
from oncohawk.reference import ANNOTATION, reference_plan, verify_reference

DEFINITION = Path(__file__).parent / "data/test/knowledge.json"


def load_definition(path):
    target = read_json(path, "Ambiguous target definition")
    if (not isinstance(target, dict) or set(target) != {"transcript", "exon"}
            or not isinstance(target["transcript"], str) or type(target["exon"]) is not int):
        raise ValueError(f"Expected a transcript and integer exon in {path}")
    return target


def knowledge_plan(definition=DEFINITION):
    return {
        "reference": identity(reference_plan()),
        "definition": load_definition(definition),
        "preparation": "knowledge-v1",
    }


def resolve(annotation, definition):
    transcript = definition["transcript"]
    exon = definition["exon"]
    matches = []
    for line in annotation.read_text().splitlines():
        contig, _, feature, start, end, _, _, _, attributes = line.split("\t")
        fields = dict(re.findall(r'(\w+) "([^"]+)"', attributes))
        if (feature == "exon" and fields.get("transcript_id") == transcript
                and fields.get("exon_number") == str(exon)):
            # GTF is one-based and inclusive. BED excludes the right endpoint.
            matches.append(f"{contig}\t{int(start) - 1}\t{end}\n")
    if len(matches) != 1:
        reason = "Ambiguous" if matches else "Unknown"
        raise ValueError(f"{reason} target {transcript} exon {exon} in {annotation}")
    return matches[0]


def prepare_target(directory, definition, path):
    plan = knowledge_plan(definition)
    reference = directory / "bundles/reference" / plan["reference"]
    verify_reference(reference, reference_plan())
    annotation = reference / ANNOTATION
    if checksum(path) != checksum(definition):
        # Keep target diagnostics for a changed staged definition, but only
        # use the verified release definition to prepare the bundle.
        detail = f"does not match the installed definition {definition}"
        try:
            resolve(annotation, load_definition(path))
        except ValueError as error:
            detail = str(error)
        raise ValueError(f"Source checksum mismatch for {path}: {detail}")
    return plan, resolve(annotation, plan["definition"])


def publish(directory, definition, bundle, path):
    plan, bed = prepare_target(directory, definition, path)
    if bundle.name != identity(plan):
        raise ValueError("Knowledge plan changed after submission")

    def build(staged):
        target = staged / "target.bed"
        target.write_text(bed)
        manifest = {"identity": bundle.name, "plan": plan, "sha256": {target.name: checksum(target)}}
        (staged / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

    publish_bundle(bundle, build, lambda staged: verify_knowledge(staged, plan, bed))


def verify_knowledge(directory, plan, bed):
    target = directory / "target.bed"
    manifest = directory / "manifest.json"
    if (directory.is_symlink() or not directory.is_dir()
            or set(directory.iterdir()) != {manifest, target}
            or any(p.is_symlink() or not p.is_file() for p in (manifest, target))):
        raise ValueError(f"Wrong knowledge inventory: {directory}")
    expected = {"identity": identity(plan), "plan": plan, "sha256": {target.name: checksum(target)}}
    actual = read_json(manifest)
    # Numeric equality alone can hide a different serialized plan (2.0 vs. 2).
    if actual != expected or identity(actual["plan"]) != expected["identity"]:
        raise ValueError(f"Incompatible knowledge manifest or checksum: {manifest}")
    if target.read_bytes() != bed.encode():
        raise ValueError(f"Wrong resolved BED interval: {target}")


@task_template
def resolve_exon(directory, definition, reference, bundle, path):
    inputs = [str(path), str(reference / "manifest.json"),
              str(reference / ANNOTATION)]
    task = Task(inputs=inputs)
    target = task.target("prepare", inputs=inputs, outputs=["report.json"])
    target << shlex.join([sys.executable, "-m", "oncohawk.knowledge",
                          str(directory), str(definition), str(bundle), str(path)])
    task.retain("report", source=target.output("report.json"), path="report.json")
    return task


def prepare_knowledge(gwf, directory, *, definition=DEFINITION):
    try:
        root = preparation_store(gwf, directory)
        path = directory / "knowledge.json"
        if not path.exists():
            path = resource(root, path, definition, checksum(definition))
        plan, bed = prepare_target(directory, definition, path)
        bundle = directory / "bundles/knowledge" / identity(plan)
        check_existing(gwf, bundle, lambda path: verify_knowledge(path, plan, bed))
        stage_images(root)
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from error
    reference = directory / "bundles/reference" / plan["reference"]
    gwf.task(resolve_exon(directory, definition, reference, bundle, path), result_dir="knowledge")


if __name__ == "__main__":
    publish(*map(Path, sys.argv[1:]))
