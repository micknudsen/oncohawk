#!/usr/bin/env python3
"""Publish the small, versioned alignment reference bundle contract."""

import base64
import hashlib
import json
from pathlib import Path
import shutil
import sys


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


fasta, index, fai, dictionary, validation, annotation, gene_mapping, metadata, versions = sys.argv[1:]
metadata = json.loads(base64.b64decode(metadata))
tools = json.loads(base64.b64decode(versions))
bundle = Path("bundle")
(bundle / "bwamem2").mkdir(parents=True)
shutil.copyfile(fasta, bundle / "reference.fa")
for path in Path(index).iterdir():
    shutil.copyfile(path, bundle / "bwamem2" / path.name)
shutil.copyfile(fai, bundle / "reference.fa.fai")
shutil.copyfile(dictionary, bundle / "reference.dict")
shutil.copytree(annotation, bundle / "annotation")
annotation_report = json.loads((bundle / "annotation/resource_metadata.json").read_text())
mapping_path = "annotation/ncbi_gene_to_hgnc.tsv"
shutil.copyfile(gene_mapping, bundle / mapping_path)
if checksum(bundle / mapping_path) != "3bb2371f097c49d6d2e2ff1956e3ae35f10bb6bb169a176c9a587b1bbc2c0b40":
    sys.exit("HGNC identifier mapping differs from the pinned HGNC complete set projection")
annotation_report["annotation"]["ncbi_gene_to_hgnc"] = mapping_path
metadata["sources"]["hgnc_complete_set"] = {
    "uri": "https://storage.googleapis.com/public-download-files/hgnc/archive/archive/quarterly/tsv/"
           "hgnc_complete_set_2026-10-06.tsv",
    "identity": {"dataset": "HGNC complete set", "release": "2026-10-06"},
    "sha256": "8bf6f686e640dbc864a346484626953621b0500d900d26cd085a35c2782d725d",
}
report = json.loads(Path(validation).read_text())
report["sources"].update(annotation_report["sources"])
metadata.update({
    "annotation": annotation_report["annotation"],
    "fasta": "reference.fa",
    "fasta_index": "reference.fa.fai",
    "sequence_dictionary": "reference.dict",
    "bwamem2_index": "bwamem2/reference.fa",
    "omitted_exclusions_bed_entries": report["omitted_exclusions_bed_entries"],
    "contigs": report["contigs"],
    "tools": [{"process": p, "tool": t, "version": v} for p, t, v in tools],
    "metadata_python": sys.version.split()[0],
    "checksums": {str(p.relative_to(bundle)): checksum(p)
                  for p in sorted(bundle.rglob("*")) if p.is_file()},
})
for key, checksums in report["sources"].items():
    metadata["sources"][key].update(checksums)
manifest = {"bundle_format_version": 4, **metadata}
(bundle / "bundle.json").write_text(json.dumps(manifest, indent=2) + "\n")
