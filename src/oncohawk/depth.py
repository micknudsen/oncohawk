"""Report one depth value per base of the prepared exon."""

import csv
import json
from pathlib import Path
import shlex
import subprocess
import sys

from gwflow import Task, shell, task_template

from oncohawk.bundles import identity

METHOD = "depth-v1"


@task_template
def exon_depth(sample, preset, knowledge, directory, alignment, image):
    bed = str(directory / "bundles/knowledge" / identity(knowledge) / "target.bed")
    files = {"bam": alignment["bam"], "bai": alignment["bai"], "bed": bed, "image": image}
    inputs = list(files.values())
    task = Task(inputs=inputs)
    target = task.target("depth", inputs=inputs, outputs=["depth.tsv"])
    plan = {"method": METHOD, "sample": sample, "preset": preset, **knowledge["definition"]}
    command = shlex.join([sys.executable, "-m", "oncohawk.depth", json.dumps(plan)])
    # gwflow shell templates reserve braces for file bindings.
    target << shell(command.replace("{", "{{").replace("}", "}}")
                    + " {bam} {bai} {bed} {image}", **files)
    task.retain("depth", source=target.output("depth.tsv"), path="depth.tsv")
    return task


def report(plan, bam, bai, bed, image):
    contig, start, end = bed.read_text().removesuffix("\n").split("\t")
    first, last = int(start) + 1, int(end)
    if not contig or not 1 <= first <= last:
        raise ValueError(f"Invalid target interval in {bed}")
    region = f"{contig}:{first}-{last}"
    command = ["apptainer", "exec", "--cleanenv", image, "samtools", "depth",
               "-aa", "-G", "DUP", "-r", region, "-X", bam.name, bai.name]
    lines = subprocess.check_output(command, cwd=bam.parent, text=True).splitlines()
    if len(lines) != last - first + 1:
        raise ValueError(f"Incomplete depth for {region}: received {len(lines)} positions")
    target = [plan["sample"], plan["preset"], plan["transcript"], plan["exon"]]
    with open("depth.tsv", "w", newline="") as output:
        writer = csv.writer(output, delimiter="\t", lineterminator="\n")
        writer.writerow(["sample", "preset", "transcript", "exon", "contig", "position", "depth"])
        for expected, line in enumerate(lines, first):
            name, position, depth = line.split("\t")
            if name != contig or position != str(expected) or not depth.isdecimal():
                raise ValueError(f"Invalid depth at {contig}:{expected}: {line!r}")
            writer.writerow([*target, name, position, depth])


if __name__ == "__main__":
    plan = json.loads(sys.argv[1])
    try:
        if plan["method"] != METHOD:
            raise ValueError("Depth method changed after submission")
        report(plan, *map(Path, sys.argv[2:]))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(
            f"Batch incomplete [{plan['sample']}]: {plan['preset']} exon depth: {error}"
        ) from error
