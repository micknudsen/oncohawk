#!/usr/bin/env python3
"""Compile the reviewed gene table and its labelled RefSeq reporting regions."""

from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


def validate_table(data):
    fields = ["disease", "symbol", "hgnc_id", "source_group", "citation", "note"]
    reader = csv.reader(data.decode("utf-8").splitlines(), delimiter="\t", quoting=csv.QUOTE_NONE)
    if next(reader, None) != fields:
        sys.exit("Invalid knowledge table header")
    counts = Counter()
    seen_ids = set()
    seen_symbols = set()
    for line, row in enumerate(reader, start=2):
        if len(row) != len(fields) or any(not value.strip() for value in row):
            sys.exit(f"Knowledge table line {line} requires six nonempty fields")
        disease, symbol, hgnc_id, group, _, _ = row
        if not re.fullmatch(r"HGNC:[1-9][0-9]*", hgnc_id):
            sys.exit(f"Invalid HGNC ID on knowledge table line {line}")
        if (disease, hgnc_id) in seen_ids or (disease, symbol) in seen_symbols:
            sys.exit(f"Duplicate disease–gene entry on knowledge table line {line}")
        seen_ids.add((disease, hgnc_id))
        seen_symbols.add((disease, symbol))
        counts[disease, group] += 1
    if counts != {("AML", "eln_diagnostic_actionable"): 16, ("AML", "eln_additional"): 20,
                  ("MDS", "ipss_m"): 31}:
        sys.exit("Unexpected disease or source group counts in the knowledge table")
    targets = {hgnc for _, hgnc in seen_ids}
    if len(targets) != 40:
        sys.exit("Expected 40 distinct HGNC IDs in the knowledge table")
    return targets


def paired_cache_contigs(cache, compatibility):
    assembly = {row["annotation"]: (row["alignment"], row["length"])
                for row in json.loads(compatibility.read_bytes())["contigs"]}
    synonyms = defaultdict(set)
    synonym_file = cache / "chr_synonyms.txt"
    if synonym_file.is_file():
        for line in synonym_file.read_text().splitlines():
            names = line.split()
            for name in names:
                synonyms[name].update(names)
    paired = {}
    for path in cache.iterdir():
        if path.is_dir():
            matches = ({path.name} | synonyms[path.name]) & assembly.keys()
            if len(matches) > 1:
                sys.exit(f"Ambiguous RefSeq cache contig {path.name}: {sorted(matches)}")
            if matches:
                paired[path.name] = assembly[matches.pop()]
    return paired


def reporting_regions(targets, cache, compatibility, mapping, reader):
    contigs = paired_cache_contigs(cache, compatibility)
    candidates = defaultdict(set)
    with mapping.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            candidates[row["ncbi_gene_id"]].add(row["hgnc_id"])

    spans = defaultdict(set)
    command = ["perl", reader, cache, *sorted(contigs)]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as process:
        for line in process.stdout:
            contig, start, end, ncbi, supplied = line.rstrip("\n").split("\t")
            mapped = candidates.get(ncbi, set())
            if supplied:
                gene = "HGNC:" + supplied if supplied.isdecimal() else supplied
                if mapped and gene not in mapped and (gene in targets or targets & mapped):
                    sys.exit(f"Conflicting RefSeq gene identifiers: NCBI {ncbi}, {gene}, mapped {sorted(mapped)}")
            elif len(mapped) == 1:
                gene, = mapped
            else:
                continue
            if gene in targets:
                chromosome, length = contigs[contig]
                start, end = int(start), int(end)
                if 1 <= start <= end <= length:
                    spans[gene, chromosome].add((start - 1, end))
        if process.wait():
            sys.exit("Failed to read the prepared RefSeq transcript cache")
    missing = targets - {gene for gene, _ in spans}
    if missing:
        sys.exit(f"No usable RefSeq reporting region for {', '.join(sorted(missing))}")

    regions = []
    for (gene, chromosome), intervals in spans.items():
        merged = []
        for start, end in sorted(intervals):
            if merged and start <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        regions.extend((chromosome, start, end, gene) for start, end in merged)
    return "".join(f"{chrom}\t{start}\t{end}\t{gene}\n" for chrom, start, end, gene in sorted(regions)).encode("utf-8")


table, table_sha256, manifest_sha256, *inputs = sys.argv[1:]
cache, compatibility, mapping, reader = map(Path, inputs)
data = Path(table).read_bytes()
if hashlib.sha256(data).hexdigest() != table_sha256:
    sys.exit("Reviewed gene table changed during knowledge preparation")
bed = reporting_regions(validate_table(data), cache, compatibility, mapping, reader)
manifest = {
    "bundle_format": "oncohawk_knowledge_bundle",
    "bundle_format_version": 2,
    "genes_sha256": table_sha256,
    "reporting_regions_sha256": hashlib.sha256(bed).hexdigest(),
    "reference_manifest_sha256": manifest_sha256,
}
bundle = Path("bundle")
bundle.mkdir()
(bundle / "genes.tsv").write_bytes(data)
(bundle / "reporting_regions.bed").write_bytes(bed)
(bundle / "bundle.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
