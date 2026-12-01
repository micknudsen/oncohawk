#!/usr/bin/env python3
"""Package the reviewed gene table and identify the supplied reference manifest."""

from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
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
        sys.exit("Unexpected disease or source group counts in the version 1 knowledge table")


table, reference_manifest = map(Path, sys.argv[1:])
data = table.read_bytes()
validate_table(data)
manifest = {
    "bundle_format": "oncohawk_knowledge_bundle",
    "bundle_format_version": 1,
    "genes_sha256": hashlib.sha256(data).hexdigest(),
    "reference_manifest_sha256": hashlib.sha256(reference_manifest.read_bytes()).hexdigest(),
}
bundle = Path("bundle")
bundle.mkdir()
(bundle / "genes.tsv").write_bytes(data)
(bundle / "bundle.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
