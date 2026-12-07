"""Public reads-to-report acceptance with the genuine compact GRCh38 TP53 locus."""

import csv
import gzip
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from annotation_fixture import annotation_arguments
from reporting_fixture import FIXTURE_CONTIG, reporting_cache, sample_reads, tp53_sequence

PROJECT = Path(__file__).resolve().parents[1]


class OfflineDocument(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []
        self.dependencies = []
        self.table_rows = []
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "link", "img", "iframe", "object", "embed", "base"}:
            self.dependencies.append(tag)
        if tag == "tr":
            self.table_rows.append([])
        if tag in {"th", "td"}:
            self.cell = []

    def handle_endtag(self, tag):
        if tag in {"th", "td"}:
            self.table_rows[-1].append("".join(self.cell))
            self.cell = None

    def handle_data(self, data):
        self.text.append(data)
        if self.cell is not None:
            self.cell.append(data)


class ReportingTests(unittest.TestCase):
    def test_tp53_reads_to_json_and_offline_html(self):
        root = PROJECT / ".local/tests"
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="report-", dir=root) as temporary:
            directory = Path(temporary)
            self.check_report(directory)

    def check_report(self, directory):
        sequence = tp53_sequence().decode()
        fasta = directory / "genomic.fa"
        fasta.write_text(">chr17\n" + sequence + "\n" + FIXTURE_CONTIG)
        bed = directory / "mask.bed"
        bed.write_text("# Unmasked TP53 locus\n")
        bundle = directory / "reference"
        config = directory / "test.config"
        # Let the Linux test runner remove the container-created work directories.
        config.write_text("docker.fixOwnership = true\n")

        def run(*arguments):
            result = subprocess.run([os.environ.get("NEXTFLOW", "nextflow"), "-c", str(config), "run", str(PROJECT),
                                     "-profile", "docker,test", *map(str, arguments)], cwd=directory,
                                    text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            self.assertEqual(result.returncode, 0, result.stdout)

        run("--workflow", "prepare_reference_bundle", "--outdir", bundle, "--fasta", fasta, "--exclusions_bed", bed,
            *annotation_arguments(directory, fasta.read_bytes(), reporting_cache(directory)))
        knowledge = directory / "knowledge"
        run("--workflow", "prepare_knowledge_bundle", "--reference_bundle", bundle, "--outdir", knowledge)
        sheet = directory / "samples.csv"
        with sheet.open("w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["sample", "library", "flowcell", "lane", "fastq_1", "fastq_2"])
            writer.writerow(sample_reads(directory, "Case1", [(sequence, 7675088, "C", "T")]))
        run("--input", sheet, "--reference_bundle", bundle, "--knowledge_bundle", knowledge)
        sample = directory / "results/samples/Case1"
        with gzip.open(sample / "variants/Case1.mutect2.vcf.gz", "rt") as handle:
            call, = [line.rstrip().split("\t") for line in handle if not line.startswith("#")]
        self.assertEqual(call[:2] + call[3:5], ["chr17", "7675088", "C", "T"])
        tumor = dict(zip(call[8].split(":"), call[9].split(":")))
        ref_ad, alt_ad = map(int, tumor["AD"].split(","))
        evidence = {"caller": "Mutect2", "filter": call[6], "dp": int(tumor["DP"]),
                    "ref_ad": ref_ad, "alt_ad": alt_ad, "af": float(tumor["AF"])}
        report = json.loads((sample / "reports/Case1.small-variants.json").read_text())
        self.assertEqual((report["schema_version"], report["sample"], report["needs_review"]), (1, "Case1", []))
        finding, = report["findings"]
        self.assertEqual([finding[k] for k in ("chrom", "pos", "ref", "alt")], ["chr17", 7675088, "C", "T"])
        self.assertEqual(finding["evidence"], [evidence])
        gene, = finding["genes"]
        self.assertEqual((gene["symbol"], gene["hgnc_id"]), ("TP53", "HGNC:11998"))
        select = gene["consequences"][0]
        self.assertEqual((select["transcript"], select["terms"], select["hgvsc"], select["hgvsp"], select["mane"]),
                         ("NM_000546.6", ["missense_variant"], "NM_000546.6:c.524G>A",
                          "NP_000537.3:p.Arg175His", "MANE Select"))
        self.assertGreater(len(gene["consequences"]), 1)
        with (PROJECT / "assets/knowledge/genes.tsv").open() as handle:
            expected = [{k: row[k] for k in ("disease", "source_group", "citation", "note")}
                        for row in csv.DictReader(handle, delimiter="\t", quoting=csv.QUOTE_NONE) if row["hgnc_id"] == "HGNC:11998"]
        self.assertEqual(gene["memberships"], expected)
        isolated = directory / "copied"
        isolated.mkdir()
        standalone = shutil.copy(sample / "reports/Case1.html", isolated)
        document = OfflineDocument()
        document.feed(Path(standalone).read_text())
        self.assertEqual(document.dependencies, [])
        headers = ["Caller", "FILTER", "DP", "Ref AD", "Alt AD", "AF"]
        self.assertEqual(document.table_rows[document.table_rows.index(headers) + 1],
                         [str(evidence[key]) for key in ("caller", "filter", "dp", "ref_ad", "alt_ad", "af")])
        for membership in expected:
            self.assertIn([membership[key] for key in ("disease", "source_group", "citation", "note")],
                          document.table_rows)
        self.assertIn([select["transcript"], "missense_variant", select["hgvsc"], select["hgvsp"], select["mane"]],
                      document.table_rows)
        visible = " ".join(document.text)
        for value in ["Case1", "Findings: 1", "Needs review: 0", "Small-variant findings", "Needs review",
                      "chr17:7675088", "C>T", "TP53", "HGNC:11998", *map(str, evidence.values()),
                      *select["terms"], select["mane"], select["hgvsc"], select["hgvsp"],
                      *(value for membership in expected for value in membership.values())]:
            self.assertIn(value, visible)

        # A reviewed note can contain literal quotation marks in the prepared TSV.
        quoted = directory / "quoted-knowledge"
        shutil.copytree(knowledge, quoted)
        table = quoted / "genes.tsv"
        note = expected[0]["note"]
        table.write_text(table.read_text().replace(note, f'"{note}"'))
        manifest = quoted / "bundle.json"
        metadata = json.loads(manifest.read_text())
        metadata["genes_sha256"] = hashlib.sha256(table.read_bytes()).hexdigest()
        manifest.write_text(json.dumps(metadata))
        run("-resume", "--input", sheet, "--reference_bundle", bundle, "--knowledge_bundle", quoted,
            "--verify_bundle_checksums", "--outdir", "quoted-results")
        reports = directory / "quoted-results/samples/Case1/reports"
        reviewed = json.loads((reports / "Case1.small-variants.json").read_text())
        self.assertEqual(reviewed["findings"][0]["genes"][0]["memberships"][0]["note"], f'"{note}"')
        document = OfflineDocument()
        document.feed((reports / "Case1.html").read_text())
        self.assertIn([expected[0][key] for key in ("disease", "source_group", "citation")] + [f'"{note}"'],
                      document.table_rows)
