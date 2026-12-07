"""Compact target-region inputs for the public knowledge-preparation workflow."""

import csv
import gzip
import io
import json
from pathlib import Path
import subprocess
import tarfile

from annotation_fixture import CACHE, HGNC
from knowledge_expectations import EXPECTED_GROUPS


TP53 = Path(__file__).parent / "data/vep116/tp53"


def tp53_sequence():
    """Keep chr17 coordinates, with genuine genomic bases at 7660001–7690000."""
    return b"N" * 7660000 + gzip.decompress((TP53 / "genomic-sequence.txt.gz").read_bytes())


def reporting_cache(directory, include_tp53=True):
    """Combine the 39 synthetic targets with the genuine TP53 transcript subset."""
    targets = {symbol for group in EXPECTED_GROUPS.values() for symbol in group}
    transcripts = []
    with HGNC.open() as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            if row["symbol"] not in targets or row["symbol"] == "TP53":
                continue
            spans = [("NM", 1, 8)]
            if row["symbol"] == "FLT3":
                spans = [("NM", 2, 6), ("NM", 4, 8), ("NR", 12, 16), ("XM", 9, 11), ("XR", 8, 12)]
            for kind, start, end in spans:
                transcripts.append({"stable_id": f"{kind}_{len(transcripts) + 1}.1",
                                    "_gene_stable_id": row["entrez_id"], "start": start, "end": end})
    # Serialize the small fixture in the same portable Storable format as VEP.
    # The pinned knowledge-preparation image already provides Perl and Storable.
    serialize = "local $/; nstore_fd(decode_json(<STDIN>), \\*STDOUT) or die $!"
    binary = subprocess.run(["docker", "run", "--rm", "-i", "--network=none", "--platform=linux/amd64",
                             "python@sha256:a5bab0ff300f91231c2e68bf73a8a8d60762ac39ce1c50eaf6803e4c38a9062b",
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
        if include_tp53:
            result.add(TP53 / "7000001-8000000.gz",
                       arcname="homo_sapiens_refseq/116_GRCh38/17/7000001-8000000.gz")
    return archive
