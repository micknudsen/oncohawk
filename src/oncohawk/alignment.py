"""Align paired Illumina reads using local BWA and SAMtools images."""

import gzip
from itertools import zip_longest
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
from urllib.parse import quote
import zlib

from gwflow import Task, task_template

from oncohawk.analysis import GROUP, validate_batch
from oncohawk.bundles import identity
from oncohawk.downloads import store_root
from oncohawk.images import image_path
from oncohawk.reference import FASTA, INDEXES, reference_plan

# Bump this command argument when processing changes affect the retained files.
METHOD = "alignment-v1"


def read_group(row):
    fields = [quote(row[key], safe="") for key in GROUP]
    sample, library, *_ = fields
    return rf"@RG\tID:{':'.join(fields)}\tSM:{sample}\tLB:{library}\tPL:ILLUMINA"


def read_name(header, mate):
    fields = header[1:].split()
    if not header.startswith(b"@") or not fields:
        raise ValueError(f"Invalid R{mate} FASTQ header")
    name = fields[0]
    labels = []
    if suffix := re.search(rb"/([0-9])$", name):
        labels.append(suffix[1])
        name = name[:-2]
    if len(fields) > 1 and (label := re.match(rb"([0-9])(?::|$)", fields[1])):
        labels.append(label[1])
    if any(label != str(mate).encode() for label in labels):
        raise ValueError(f"Incorrect mate label in R{mate}: {header!r}")
    if not name:
        raise ValueError(f"Missing R{mate} read identifier")
    return name


def fastq(stream, mate):
    if stream.peek(2).startswith(b"\x1f\x8b"):
        stream = gzip.GzipFile(fileobj=stream, mode="rb")
    for header in stream:
        name = read_name(header, mate)
        sequence = stream.readline().rstrip(b"\r\n")
        separator = stream.readline()
        quality = stream.readline().rstrip(b"\r\n")
        if not separator.startswith(b"+") or not sequence or len(quality) != len(sequence):
            raise ValueError(f"Malformed R{mate} record: {header!r}")
        yield name, b"@" + name + b"\n" + sequence + b"\n+\n" + quality + b"\n"


def interleave(row, output):
    with open(row["r1"], "rb") as first, open(row["r2"], "rb") as second:
        count = 0
        for r1, r2 in zip_longest(fastq(first, 1), fastq(second, 2)):
            if r1 is None or r2 is None:
                raise ValueError("Unequal FASTQ record counts")
            if r1[0] != r2[0]:
                raise ValueError(f"Different read identifiers: {r1[0]!r}, {r2[0]!r}")
            output.write(r1[1])
            output.write(r2[1])
            count += 1
        if not count:
            raise ValueError("Both input FASTQs are empty")


def align(rows, reference, images):
    bwa, samtools = (["apptainer", "exec", "--cleanenv", images[tool], tool]
                     for tool in ("bwa", "samtools"))
    groups = []
    for number, row in enumerate(rows):
        if row["adapters"] != "none":
            raise ValueError("This prototype requires adapters=none for alignment")
        command = [*bwa, "mem", "-p", "-R", read_group(row), FASTA, "-"]
        with open("reads.sam", "wb") as output:
            with subprocess.Popen(command, cwd=reference, stdin=subprocess.PIPE,
                                  stdout=output) as process:
                with process.stdin:
                    interleave(row, process.stdin)
            if process.returncode:
                raise subprocess.CalledProcessError(process.returncode, command)
        groups.append(f"group{number}.bam")
        subprocess.run([*samtools, "sort", "-o", groups[-1], "reads.sam"], check=True)
    subprocess.run([*samtools, "merge", "-o", "alignment.bam", *groups], check=True)
    subprocess.run([*samtools, "index", "alignment.bam"], check=True)


@task_template
def alignment(rows, reference, images):
    inputs = [row[mate] for row in rows for mate in ("r1", "r2")]
    inputs.extend(str(reference / name) for name in (FASTA, *INDEXES))
    inputs.extend(images.values())
    task = Task(inputs=inputs)
    bam = "alignment.bam"
    index = bam + ".bai"
    target = task.target("align", inputs=inputs, outputs=[bam, index])
    plan = {"method": METHOD, "rows": rows, "reference": str(reference), "images": images}
    target << shlex.join([sys.executable, "-m", "oncohawk.alignment", json.dumps(plan, sort_keys=True)])
    task.retain("bam", source=target.output(bam), path=bam)
    task.retain("bai", source=target.output(index), path=index)
    return task


def analyze(gwf, directory):
    samples = validate_batch(directory)
    reference = directory / "bundles/reference" / identity(reference_plan())
    downloads = store_root(directory)
    images = {tool: str(image_path(downloads, tool)) for tool in ("bwa", "samtools")}
    for sample, rows in samples.items():
        key = sample if re.fullmatch(r"[a-zA-Z0-9]{1,100}", sample) else "id_" + identity(sample)
        gwf.task(alignment(rows, reference, images), key=key, result_dir=key)


if __name__ == "__main__":
    plan = json.loads(sys.argv[1])
    try:
        if plan["method"] != METHOD:
            raise ValueError("Alignment method changed after submission")
        align(plan["rows"], Path(plan["reference"]), plan["images"])
    except (ValueError, EOFError, OSError, zlib.error, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Batch incomplete [{plan['rows'][0]['sample']}]: {error}") from error
