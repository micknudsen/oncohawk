#!/usr/bin/env python3
"""Build a sample's versioned small-variant findings from its annotated callset."""

from collections import defaultdict
import csv
import gzip
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote


def read_knowledge(table, bed, mapping):
    genes = {}
    regions = defaultdict(list)
    candidates = defaultdict(set)
    with open(table, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle, delimiter="\t", quoting=csv.QUOTE_NONE):
            hgnc = row.pop("hgnc_id")
            symbol = row.pop("symbol")
            gene = genes.setdefault(hgnc, {"hgnc_id": hgnc, "symbol": symbol, "memberships": []})
            gene["memberships"].append(row)
    with open(bed, encoding="utf-8") as handle:
        for line in handle:
            chrom, start, end, gene = line.rstrip("\n").split("\t")
            regions[chrom].append((int(start), int(end), gene))
    with open(mapping, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            candidates[row["ncbi_gene_id"]].add(row["hgnc_id"])
    unique_ids = {ncbi: next(iter(ids)) for ncbi, ids in candidates.items() if len(ids) == 1}
    return genes, regions, unique_ids


def affected_span(pos, ref, alt):
    """BED coordinates of changed bases, or both neighbors of a pure insertion."""
    start = pos - 1
    while ref and alt and ref[0] == alt[0]:
        start += 1
        ref, alt = ref[1:], alt[1:]
    while ref and alt and ref[-1] == alt[-1]:
        ref, alt = ref[:-1], alt[:-1]
    if not ref:
        return start - 1, start + 1
    return start, start + len(ref)


def measurement(value, index, convert):
    values = value.split(",")
    if index >= len(values) or values[index] in {"", "."}:
        return None
    return convert(values[index])


def evidence(tumor, alt_number, filters):
    return {"caller": "Mutect2", "filter": filters,
            "dp": measurement(tumor.get("DP", "."), 0, int),
            "ref_ad": measurement(tumor.get("AD", "."), 0, int),
            "alt_ad": measurement(tumor.get("AD", "."), alt_number, int),
            "af": measurement(tumor.get("AF", "."), alt_number - 1, float)}


def transcript_consequence(row):
    mane = None
    if row["MANE_SELECT"]:
        mane = "MANE Select"
    elif row["MANE_PLUS_CLINICAL"]:
        mane = "MANE Plus Clinical"
    return {"transcript": row["Feature"], "terms": row["Consequence"].split("&"),
            "hgvsc": unquote(row["HGVSc"]) or None, "hgvsp": unquote(row["HGVSp"]) or None, "mane": mane}


def matched_genes(rows, alt_number, targets, genes, unique_ids):
    consequences = defaultdict(list)
    for row in rows:
        if row["ALLELE_NUM"] != str(alt_number) or not re.fullmatch(r"N[MR]_\d+\.\d+", row["Feature"]):
            continue
        supplied = row["HGNC_ID"]
        hgnc = ("HGNC:" + supplied if supplied.isdecimal() else supplied) or unique_ids.get(row["Gene"])
        if hgnc in targets:
            consequences[hgnc].append(transcript_consequence(row))
    result = []
    for hgnc, transcripts in sorted(consequences.items()):
        transcripts.sort(key=lambda t: (t["mane"] != "MANE Select", t["transcript"]))
        result.append({**genes[hgnc], "consequences": transcripts})
    return result


def build_report(sample, vcf, genes, regions, unique_ids):
    findings = []
    with gzip.open(vcf, "rt", encoding="utf-8") as handle:
        for line in handle:
            if line.startswith("##INFO=<ID=CSQ,"):
                fields = line.split("Format: ", 1)[1].split('"', 1)[0].split("|")
            elif line.startswith("#CHROM\t"):
                sample_column = line.rstrip("\n").split("\t").index(sample, 9)
            elif not line.startswith("#"):
                record = line.rstrip("\n").split("\t")
                chrom, pos, _, ref, alts, _, filters, info, fmt = record[:9]
                pos = int(pos)
                if chrom not in regions:
                    continue
                tumor = dict(zip(fmt.split(":"), record[sample_column].split(":")))
                for number, alt in enumerate(alts.split(","), 1):
                    start, end = affected_span(pos, ref, alt)
                    targets = {hgnc for left, right, hgnc in regions[chrom] if start < right and end > left}
                    if not targets:
                        continue
                    csq = next((v[4:] for v in info.split(";") if v.startswith("CSQ=")), "")
                    rows = (dict(zip(fields, entry.split("|"))) for entry in csq.split(",") if entry)
                    matches = matched_genes(rows, number, targets, genes, unique_ids)
                    if matches:
                        findings.append({"chrom": chrom, "pos": pos, "ref": ref, "alt": alt,
                                         "evidence": [evidence(tumor, number, filters)], "genes": matches})
    findings.sort(key=lambda f: f["evidence"][0]["filter"] != "PASS")
    return {"schema_version": 1, "sample": sample, "findings": findings, "needs_review": []}


if __name__ == "__main__":
    sample, vcf, table, bed, mapping, output = sys.argv[1:]
    report = build_report(sample, vcf, *read_knowledge(table, bed, mapping))
    Path(output).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
