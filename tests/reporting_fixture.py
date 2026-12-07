"""Compact target-region inputs for the public knowledge-preparation workflow."""

import csv
import gzip
import io
import json
import os
import random
from pathlib import Path
import subprocess
import tarfile

from annotation_fixture import CACHE, HGNC, VEP_IMAGE
from knowledge_expectations import EXPECTED_GROUPS


TP53 = Path(__file__).parent / "data/vep116/tp53"


def tp53_sequence():
    """Keep chr17 coordinates, with genuine genomic bases at 7660001–7690000."""
    return b"N" * 7660000 + gzip.decompress((TP53 / "genomic-sequence.txt.gz").read_bytes())


FIXTURE_CONTIG = ">fixture\nACGTTGCAACGTACGT\n"


def reporting_cache(directory, tp53_source="refseq"):
    """Use the genuine TP53 block by default or a tiny stand-in for alignment-only tests."""
    if tp53_source not in {"refseq", "fixture", "absent"}:
        raise ValueError(f"Unknown TP53 fixture source: {tp53_source}")
    targets = {symbol for group in EXPECTED_GROUPS.values() for symbol in group}
    transcripts = []
    with HGNC.open() as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            if row["symbol"] not in targets or (row["symbol"] == "TP53" and tp53_source != "fixture"):
                continue
            spans = [("NM", 1, 8)]
            if row["symbol"] == "FLT3":
                spans = [("NM", 2, 6), ("NM", 4, 8), ("NR", 12, 16), ("XM", 9, 11), ("XR", 8, 12)]
            for kind, start, end in spans:
                transcripts.append({"stable_id": f"{kind}_{len(transcripts) + 1}.1",
                                    "_gene_stable_id": row["entrez_id"], "start": start, "end": end})
    # Serialize the small fixture in the same portable Storable format as VEP.
    # Use the same image as the native VEP fixture checks.
    serialize = "local $/; nstore_fd(decode_json(<STDIN>), \\*STDOUT) or die $!"
    binary = subprocess.run(["docker", "run", "--rm", "-i", "--network=none", "--platform=linux/amd64",
                             VEP_IMAGE,
                             "perl", "-MJSON::PP", "-MStorable=nstore_fd", "-e", serialize],
                            input=json.dumps({"fixture": transcripts}).encode(), capture_output=True, check=True).stdout
    block = gzip.compress(binary, mtime=0)
    member = tarfile.TarInfo("homo_sapiens_refseq/116_GRCh38/fixture/1-1000000.gz")
    member.size = len(block)
    archive = directory / "reporting-cache.tar.gz"
    with tarfile.open(CACHE) as original, tarfile.open(archive, "w:gz") as result:
        for entry in original:
            result.addfile(entry, original.extractfile(entry) if entry.isfile() else None)
        result.addfile(member, io.BytesIO(block))
        if tp53_source == "refseq":
            result.add(TP53 / "7000001-8000000.gz",
                       arcname="homo_sapiens_refseq/116_GRCh38/17/7000001-8000000.gz")
    return archive


def prepare_analysis_knowledge(reference):
    """Prepare a matching knowledge bundle for a public analysis fixture."""
    project = Path(__file__).resolve().parents[1]
    output = reference.with_name(reference.name + "-knowledge")
    result = subprocess.run([
        os.environ.get("NEXTFLOW", "nextflow"), "run", str(project), "-profile", "docker,test",
        "--workflow", "prepare_knowledge_bundle", "--reference_bundle", str(reference), "--outdir", str(output),
    ], cwd=reference.parent, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if result.returncode:
        raise AssertionError(result.stdout)
    return output


def sample_reads(directory, sample, variants):
    """Simulate paired reads with one quarter of fragments carrying each supplied allele."""
    generator = random.Random(20261121)
    mates = [directory / f"{sample}_R{mate}.fastq.gz" for mate in (1, 2)]
    with gzip.open(mates[0], "wt") as first, gzip.open(mates[1], "wt") as second:
        for variant, (sequence, position, reference, alternate) in enumerate(variants):
            assert sequence[position - 1:position - 1 + len(reference)] == reference
            for number in range(600):
                start = position - 1 - generator.randrange(310)
                fragment = sequence[start:start + generator.randrange(240, 380)]
                offset = position - 1 - start
                if number % 4 == 0 and offset + len(reference) <= len(fragment):
                    fragment = fragment[:offset] + alternate + fragment[offset + len(reference):]
                for handle, mate, read in [(first, 1, fragment[:150]),
                                           (second, 2, fragment[-150:].translate(str.maketrans("ACGTN", "TGCAN"))[::-1])]:
                    handle.write(f"@{sample}_{variant}_{number}/{mate}\n{read}\n+\n{'I' * len(read)}\n")
    return [sample, "L1", "FC1", "1", *map(str, mates)]
