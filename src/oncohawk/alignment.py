"""Trim and align paired Illumina reads and mark duplicates per library."""

from collections import defaultdict
from contextlib import contextmanager
import csv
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
from oncohawk.depth import exon_depth
from oncohawk.downloads import store_root
from oncohawk.images import image_path
from oncohawk.knowledge import knowledge_plan
from oncohawk.reference import FASTA, INDEXES, reference_plan

# Bump this command argument when processing changes affect the retained files.
METHOD = "alignment-v3"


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
        return count


@contextmanager
def pipe_to(command, output, *, cwd=None):
    with subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE, stdout=output) as process:
        with process.stdin:
            yield process.stdin
    if process.returncode:
        raise subprocess.CalledProcessError(process.returncode, command)


def stream_pairs(row, reads, images):
    if row["adapters"] is None:
        count = interleave(row, reads)
        return count, count
    r1, r2 = row["adapters"]
    report = Path("cutadapt.json")
    trim = ["apptainer", "exec", "--cleanenv", images["cutadapt"], "cutadapt",
            "--interleaved", "-a", r1, "-A", r2, "--no-match-adapter-wildcards",
            "--minimum-length", "1", "--pair-filter=any", "--json", report, "-"]
    with pipe_to(trim, reads) as pairs:
        count = interleave(row, pairs)
    stats = json.loads(report.read_text())["read_counts"]
    if stats["input"] != count:
        raise ValueError("Cutadapt input count differs from the number of validated pairs")
    return count, stats["output"]


def align(rows, reference, images):
    bwa, samtools = (["apptainer", "exec", "--cleanenv", images[tool], tool]
                     for tool in ("bwa", "samtools"))
    libraries = defaultdict(list)
    qc = []
    for number, row in enumerate(rows):
        command = [*bwa, "mem", "-p", "-R", read_group(row), FASTA, "-"]
        with open("reads.sam", "wb") as output, pipe_to(command, output, cwd=reference) as reads:
            count, surviving = stream_pairs(row, reads, images)
        status = "OK" if surviving else "WARNING"
        qc.append([status, *(row[key] for key in GROUP), count, surviving])
        # BWA emits mates together. Fix them before combining groups that
        # may reuse read names, and before coordinate sorting separates mates.
        group = f"group{number}.bam"
        subprocess.run([*samtools, "fixmate", "-m", "reads.sam", "mates.bam"], check=True)
        subprocess.run([*samtools, "sort", "-o", group, "mates.bam"], check=True)
        libraries[row["library"]].append(group)

    marked = []
    for number, groups in enumerate(libraries.values()):
        library = f"library{number}.bam"
        output = f"marked{number}.bam"
        subprocess.run([*samtools, "merge", "-o", library, *groups], check=True)
        subprocess.run([*samtools, "markdup", library, output], check=True)
        marked.append(output)
    subprocess.run([*samtools, "merge", "-o", "alignment.bam", *marked], check=True)
    subprocess.run([*samtools, "index", "alignment.bam"], check=True)
    with open("qc.tsv", "w", newline="") as output:
        writer = csv.writer(output, delimiter="\t", lineterminator="\n")
        writer.writerow(["status", *GROUP, "input_pairs", "surviving_pairs"])
        writer.writerows(qc)


@task_template
def alignment(rows, reference, images):
    inputs = [row[mate] for row in rows for mate in ("r1", "r2")]
    inputs.extend(str(reference / name) for name in (FASTA, *INDEXES))
    inputs.extend(images.values())
    task = Task(inputs=inputs)
    bam = "alignment.bam"
    index = bam + ".bai"
    target = task.target("align", inputs=inputs, outputs=[bam, index, "qc.tsv"])
    plan = {"method": METHOD, "rows": rows, "reference": str(reference), "images": images}
    target << shlex.join([sys.executable, "-m", "oncohawk.alignment", json.dumps(plan, sort_keys=True)])
    task.retain("bam", source=target.output(bam), path=bam)
    task.retain("bai", source=target.output(index), path=index)
    task.retain("qc", source=target.output("qc.tsv"), path="qc.tsv")
    return task


def analyze(gwf, directory):
    knowledge = knowledge_plan()
    samples = validate_batch(directory, knowledge)
    reference = directory / "bundles/reference" / identity(reference_plan())
    downloads = store_root(directory)
    images = {tool: str(image_path(downloads, tool)) for tool in ("bwa", "samtools")}
    for sample, rows in samples.items():
        tools = images.copy()
        if any(row["adapters"] for row in rows):
            tools["cutadapt"] = str(image_path(downloads, "cutadapt"))
        key = sample if re.fullmatch(r"[a-zA-Z0-9]{1,100}", sample) else "id_" + identity(sample)
        retained = gwf.task(alignment(rows, reference, tools), key=key, result_dir=key)
        depth = exon_depth(sample, "test", knowledge, directory, retained.outputs, images["samtools"])
        gwf.task(depth, key=key, result_dir=f"exon-depth/{key}/test")


if __name__ == "__main__":
    plan = json.loads(sys.argv[1])
    try:
        if plan["method"] != METHOD:
            raise ValueError("Alignment method changed after submission")
        align(plan["rows"], Path(plan["reference"]), plan["images"])
    except (ValueError, EOFError, OSError, zlib.error, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Batch incomplete [{plan['rows'][0]['sample']}]: {error}") from error
