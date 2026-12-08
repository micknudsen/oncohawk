#!/usr/bin/env python3
"""Render a version 1 small-variant report as one offline HTML document."""

from html import escape
import json
from pathlib import Path
import sys


def text(value):
    return "." if value is None else escape(str(value))


def table(headers, rows):
    heading = "".join(f'<th scope="col">{text(label)}</th>' for label in headers)
    body = "".join("<tr>" + "".join(f"<td>{text(value)}</td>" for value in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{heading}</tr></thead><tbody>{body}</tbody></table>"


def render_finding(finding):
    locus = f'{finding["chrom"]}:{finding["pos"]} {finding["ref"]}>{finding["alt"]}'
    items = [f"<article><h3>{text(locus)}</h3>"]
    items.append(table(["Caller", "FILTER", "DP", "Ref AD", "Alt AD", "AF"],
                       ([row[key] for key in ("caller", "filter", "dp", "ref_ad", "alt_ad", "af")]
                        for row in finding["evidence"])))
    for gene in finding["genes"]:
        items.append(f'<h4>{text(gene["symbol"])} ({text(gene["hgnc_id"])})</h4>')
        items.append(table(["Disease", "Source group", "Citation", "Alteration note"],
                           ([m[key] for key in ("disease", "source_group", "citation", "note")]
                            for m in gene["memberships"])))
        items.append(table(["RefSeq transcript", "Consequence", "Coding change", "Protein change", "MANE"],
                           ((t["transcript"], ", ".join(t["terms"]), t["hgvsc"], t["hgvsp"], t["mane"])
                            for t in gene["consequences"])))
    return "\n".join([*items, "</article>"])


def render_inspection(item):
    locus = f'{item["chrom"]}:{item["pos"]} {item["ref"]}>{item["alt"]}'
    heading = f'{item["symbol"]} ({item["hgnc_id"]}) at {locus}'
    identifiers = item["supplied_identifiers"]
    details = ""
    if identifiers:
        details = table(["Transcript", "NCBI Gene ID", "Supplied HGNC ID", "Supplied symbol"],
                        ([row[k] for k in ("transcript", "gene_id", "hgnc_id", "symbol")] for row in identifiers))
    return f'<article><h3>{text(heading)}</h3><p>{text(item["reason"])}</p>{details}</article>'


def render(report):
    sample = text(report["sample"])
    findings = report["findings"]
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{sample} | Small-variant report</title>
<style>
body {{margin: 2rem auto; padding: 0 1rem; max-width: 76rem; font: 1rem/1.5 system-ui, sans-serif; color: #172936}}
table {{width: 100%; border-collapse: collapse; margin-bottom: 1rem}}
th, td {{padding: .4rem; border-bottom: 1px solid #adb9c2; text-align: left; vertical-align: top; overflow-wrap: anywhere}}
th {{background: #ebf1f3}} article {{margin-bottom: 2rem}}
</style></head><body><main>
<h1>Small-variant report for {sample}</h1>
<p>Findings: {len(findings)} · Needs review: {len(report["needs_review"])}</p>
<section><h2>Small-variant findings</h2>
{''.join(render_finding(finding) for finding in findings) or '<p>No findings.</p>'}
</section><section><h2>Needs review</h2>
{''.join(render_inspection(item) for item in report["needs_review"]) or '<p>No items.</p>'}
</section>
</main></body></html>
"""


if __name__ == "__main__":
    source, output = map(Path, sys.argv[1:])
    output.write_text(render(json.loads(source.read_text(encoding="utf-8"))), encoding="utf-8")
