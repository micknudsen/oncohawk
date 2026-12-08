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

from annotation_fixture import VEP_IMAGE, annotation_arguments
from reporting_fixture import FIXTURE_CONTIG, reporting_cache, sample_reads, tp53_sequence

PROJECT = Path(__file__).resolve().parents[1]


def update_knowledge_digest(artifact, key):
    manifest = artifact.parent / "bundle.json"
    metadata = json.loads(manifest.read_text())
    metadata[key] = hashlib.sha256(artifact.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(metadata))


class OfflineDocument(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []
        self.dependencies = []
        self.table_rows = []
        self.cell = None
        self.heading = None
        self.article_rows = None
        self.rows_by_article = {}

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "link", "img", "iframe", "object", "embed", "base"}:
            self.dependencies.append(tag)
        if tag == "h3":
            self.heading = []
        if tag == "tr":
            self.table_rows.append([])
            if self.article_rows is not None:
                self.article_rows.append(self.table_rows[-1])
        if tag in {"th", "td"}:
            self.cell = []

    def handle_endtag(self, tag):
        if tag == "h3":
            self.article_rows = []
            self.rows_by_article["".join(self.heading)] = self.article_rows
            self.heading = None
        if tag == "article":
            self.article_rows = None
        if tag in {"th", "td"}:
            self.table_rows[-1].append("".join(self.cell))
            self.cell = None

    def handle_data(self, data):
        self.text.append(data)
        if self.heading is not None:
            self.heading.append(data)
        if self.cell is not None:
            self.cell.append(data)


class ReportingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = PROJECT / ".local/tests"
        root.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(prefix="report-", dir=root)
        cls.addClassCleanup(temporary.cleanup)
        cls.root = Path(temporary.name)
        cls.sequence = tp53_sequence().decode()
        fasta = cls.root / "genomic.fa"
        fasta.write_text(">chr17\n" + cls.sequence + "\n" + FIXTURE_CONTIG + ">assay\n" + "A" * 400 + "\n")
        bed = cls.root / "mask.bed"
        bed.write_text("# Unmasked TP53 locus\n")
        cls.bundle = cls.root / "reference"
        cls.knowledge = cls.root / "knowledge"
        cls.config = cls.root / "test.config"
        # Let the Linux test runner remove the container-created work directories.
        cls.config.write_text("docker.fixOwnership = true\n")
        cls.run_workflow(cls.root, "--workflow", "prepare_reference_bundle", "--outdir", cls.bundle,
                         "--fasta", fasta, "--exclusions_bed", bed,
                         *annotation_arguments(cls.root, fasta.read_bytes(), reporting_cache(cls.root)))
        cls.run_workflow(cls.root, "--workflow", "prepare_knowledge_bundle", "--reference_bundle", cls.bundle,
                         "--outdir", cls.knowledge)

    @classmethod
    def run_workflow(cls, directory, *arguments, config=None):
        result = subprocess.run([os.environ.get("NEXTFLOW", "nextflow"), "-c", str(config or cls.config),
                                 "run", str(PROJECT), "-profile", "docker,test", *map(str, arguments)],
                                cwd=directory, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if result.returncode:
            raise AssertionError(result.stdout)

    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(dir=self.root))

    def sample_sheet(self, *samples):
        sheet = self.directory / "samples.csv"
        with sheet.open("w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["sample", "library", "flowcell", "lane", "fastq_1", "fastq_2"])
            for sample in samples:
                writer.writerow(sample_reads(self.directory, sample, [(self.sequence, 7675088, "C", "T")]))
        return sheet

    def test_tp53_reads_to_json_and_offline_html(self):
        directory = self.directory
        sheet = self.sample_sheet("Case1")
        self.run_workflow(directory, "--input", sheet, "--reference_bundle", self.bundle,
                          "--knowledge_bundle", self.knowledge)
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
        article = document.rows_by_article["chr17:7675088 C>T"]
        headers = ["Caller", "FILTER", "DP", "Ref AD", "Alt AD", "AF"]
        self.assertEqual(article[article.index(headers) + 1],
                         [str(evidence[key]) for key in ("caller", "filter", "dp", "ref_ad", "alt_ad", "af")])
        for membership in expected:
            self.assertIn([membership[key] for key in ("disease", "source_group", "citation", "note")], article)
        self.assertIn([select["transcript"], "missense_variant", select["hgvsc"], select["hgvsp"], select["mane"]],
                      article)
        visible = " ".join(document.text)
        for value in ["Case1", "Findings: 1", "Needs review: 0", "Small-variant findings", "Needs review",
                      "chr17:7675088", "C>T", "TP53", "HGNC:11998", *map(str, evidence.values()),
                      *select["terms"], select["mane"], select["hgvsc"], select["hgvsp"],
                      *(value for membership in expected for value in membership.values())]:
            self.assertIn(value, visible)

        # A reviewed note can contain literal quotation marks in the prepared TSV.
        quoted = directory / "quoted-knowledge"
        shutil.copytree(self.knowledge, quoted)
        table = quoted / "genes.tsv"
        note = expected[0]["note"]
        table.write_text(table.read_text().replace(note, f'"{note}"'))
        update_knowledge_digest(table, "genes_sha256")
        self.run_workflow(directory, "-resume", "--input", sheet, "--reference_bundle", self.bundle,
                          "--knowledge_bundle", quoted, "--verify_bundle_checksums", "--outdir", "quoted-results")
        reports = directory / "quoted-results/samples/Case1/reports"
        reviewed = json.loads((reports / "Case1.small-variants.json").read_text())
        self.assertEqual(reviewed["findings"][0]["genes"][0]["memberships"][0]["note"], f'"{note}"')
        document = OfflineDocument()
        document.feed((reports / "Case1.html").read_text())
        self.assertIn([expected[0][key] for key in ("disease", "source_group", "citation")] + [f'"{note}"'],
                      document.table_rows)

    def replay_annotations(self, *samples):
        directory = self.directory
        sheet = self.sample_sheet(*samples)
        # Controlled external VEP outputs let the report see exact caller measurements
        # and boundary representations. The reads-to-report case uses native VEP output.
        fixtures = directory / "annotated"
        shutil.copytree(PROJECT / "tests/data/reporting", fixtures)
        subprocess.run(["docker", "run", "--rm", "--network=none", "--platform=linux/amd64",
                        "--user", f"{os.getuid()}:{os.getgid()}", "-v", f"{fixtures}:/fixtures", "-w", "/fixtures",
                        VEP_IMAGE, "sh", "-ec",
                        'for vcf in *.vcf; do bgzip -c "$vcf" > "$vcf.gz"; tabix -p vcf "$vcf.gz"; done'],
                       check=True)
        config = directory / "replay.config"
        config.write_text(self.config.read_text() + """
process {
    withName: VARIANT_CONSEQUENCES_ANNOTATE {
        scratch = false
        afterScript = {
            "cp '${launchDir}/annotated/${meta.sample}.vcf.gz' '${meta.sample}.mutect2.vep.vcf.gz' && " +
            "cp '${launchDir}/annotated/${meta.sample}.vcf.gz.tbi' '${meta.sample}.mutect2.vep.vcf.gz.tbi'"
        }
    }
}
""")
        knowledge = directory / "knowledge"
        shutil.copytree(self.knowledge, knowledge)
        bed = knowledge / "reporting_regions.bed"
        with bed.open("a") as handle:
            handle.write("assay\t99\t200\tHGNC:3765\n"
                         "assay\t249\t250\tHGNC:11998\nassay\t249\t250\tHGNC:7132\n"
                         "assay\t299\t350\tHGNC:11998\n")
        update_knowledge_digest(bed, "reporting_regions_sha256")
        self.run_workflow(directory, "--input", sheet, "--reference_bundle", self.bundle,
                          "--knowledge_bundle", knowledge, "--verify_bundle_checksums", config=config)

    def outputs(self, sample):
        reports = self.directory / "results/samples" / sample / "reports"
        document = OfflineDocument()
        document.feed((reports / f"{sample}.html").read_text())
        report = json.loads((reports / f"{sample}.small-variants.json").read_text())
        return report, document

    def test_missing_consequence_requires_inspection(self):
        self.replay_annotations("Missing")
        report, document = self.outputs("Missing")
        self.assertEqual(report["findings"], [])
        item, = report["needs_review"]
        self.assertEqual([item[k] for k in ("chrom", "pos", "ref", "alt")], ["assay", 310, "A", "C"])
        self.assertEqual((item["symbol"], item["hgnc_id"], item["supplied_identifiers"]),
                         ("TP53", "HGNC:11998", []))
        self.assertIn("no consequence", item["reason"].lower())
        visible = " ".join(document.text)
        self.assertIn("Findings: 0 · Needs review: 1", visible)
        review = visible.split("Needs review", 2)[-1]
        for value in ("assay:310 A>C", "TP53", "HGNC:11998", item["reason"]):
            self.assertIn(value, review)
        self.assertNotIn("No items.", review)

    def test_unresolved_target_preserves_confirmed_findings(self):
        self.replay_annotations("Mixed", "Outside")
        report, document = self.outputs("Mixed")
        genes = [(f["pos"], f["alt"], sorted(g["symbol"] for g in f["genes"])) for f in report["findings"]]
        self.assertCountEqual(genes, [(250, "C", ["TP53"]), (250, "G", ["KMT2A", "TP53"]), (310, "C", ["TP53"])])
        inspections = report["needs_review"]
        self.assertCountEqual([(i["pos"], i["alt"], i["symbol"]) for i in inspections],
                              [(250, "C", "KMT2A"), (250, "T", "TP53"), (250, "T", "KMT2A")])
        for missing in (i for i in inspections if i["alt"] == "T"):
            self.assertEqual(missing["supplied_identifiers"], [])
            self.assertIn("no consequence", missing["reason"].lower())
        item, = [i for i in inspections if i["alt"] == "C"]
        self.assertEqual([item[k] for k in ("chrom", "pos", "ref", "alt", "symbol", "hgnc_id")],
                         ["assay", 250, "A", "C", "KMT2A", "HGNC:7132"])
        self.assertCountEqual(item["supplied_identifiers"], [
            {"transcript": "NM_900002.1", "gene_id": "7157", "hgnc_id": "11998", "symbol": "TP53"},
            {"transcript": "NM_900004.1", "gene_id": None, "hgnc_id": None, "symbol": "KMT2A"},
        ])
        self.assertIn("stable", item["reason"].lower())
        visible = " ".join(document.text)
        self.assertIn("Findings: 3 · Needs review: 3", visible)
        findings, review = visible.split("Small-variant findings", 1)[1].split("Needs review", 1)
        for value in ("assay:250 A>C", "assay:250 A>G", "assay:310 A>C", "TP53", "KMT2A"):
            self.assertIn(value, findings)
        for value in ("assay:250 A>C", "assay:250 A>T", "KMT2A", "HGNC:7132", "TP53", "HGNC:11998", item["reason"]):
            self.assertIn(value, review)
        identifiers = document.rows_by_article["KMT2A (HGNC:7132) at assay:250 A>C"]
        self.assertIn(["NM_900002.1", "7157", "11998", "TP53"], identifiers)
        self.assertIn(["NM_900004.1", ".", ".", "KMT2A"], identifiers)
        for target in ("KMT2A (HGNC:7132)", "TP53 (HGNC:11998)"):
            self.assertEqual(document.rows_by_article[f"{target} at assay:250 A>T"], [])

        report, document = self.outputs("Outside")
        self.assertEqual((report["findings"], report["needs_review"]), ([], []))
        self.assertIn("Findings: 0 · Needs review: 0", " ".join(document.text))

    def test_conflicting_stable_ids_stop_sample_report(self):
        with self.assertRaises(AssertionError) as failed:
            self.replay_annotations("Conflict")
        diagnostic = next(line for line in str(failed.exception).splitlines()
                          if "conflicting stable" in line.lower())
        self.assertRegex(diagnostic, r"\bConflict\b")
        for value in ("assay:310 A>G", "NM_900002.1", "7157", "7132", "KMT2A", "HGNC:11998"):
            self.assertIn(value, diagnostic)
        reports = self.directory / "results/samples/Conflict/reports"
        self.assertFalse((reports / "Conflict.small-variants.json").exists())
        self.assertFalse((reports / "Conflict.html").exists())

    def test_confirmed_alleles_evidence_and_region_boundaries(self):
        self.replay_annotations("Alleles", "Filters")
        report, document = self.outputs("Filters")
        self.assertEqual(report["needs_review"], [])
        findings = report["findings"]
        self.assertEqual([(f["pos"], f["alt"], f["evidence"][0]["filter"]) for f in findings],
                         [(320, "G", "PASS"), (310, "C", "weak_evidence")])
        for finding in findings:
            self.assertEqual([(g["symbol"], g["hgnc_id"]) for g in finding["genes"]], [("TP53", "HGNC:11998")])
        self.assertEqual(findings[1]["evidence"][0], {"caller": "Mutect2", "filter": "weak_evidence",
                         "dp": None, "ref_ad": None, "alt_ad": None, "af": None})
        visible = " ".join(document.text)
        self.assertIn("Findings: 2 · Needs review: 0", visible)
        self.assertLess(visible.index("assay:320 A>G"), visible.index("assay:310 A>C"))
        self.assertIn(["Mutect2", "weak_evidence", ".", ".", ".", "."], document.rows_by_article["assay:310 A>C"])
        self.assertIn(["Mutect2", "PASS", "75", "60", "15", "0.21"], document.rows_by_article["assay:320 A>G"])

        report, document = self.outputs("Alleles")
        self.assertEqual(report["needs_review"], [])
        findings = report["findings"]
        expected_loci = [(97, "AAAAA", "A"), (99, "A", "AC"), (100, "A", "G"),
                         (200, "AA", "ATA"), (200, "A", "C"), (250, "A", "C"), (250, "A", "G")]
        self.assertCountEqual([(f["pos"], f["ref"], f["alt"]) for f in findings], expected_loci)
        self.assertIn("Findings: 7 · Needs review: 0", " ".join(document.text))
        self.assertCountEqual(document.rows_by_article,
                              [f"assay:{pos} {ref}>{alt}" for pos, ref, alt in expected_loci])
        multi = {f["alt"]: f for f in findings if f["pos"] == 250}
        for alt, reads, fraction, term in [("C", 15, 0.14, "synonymous_variant"),
                                           ("G", 5, 0.047, "missense_variant")]:
            finding = multi[alt]
            self.assertEqual(finding["evidence"], [{"caller": "Mutect2", "filter": "strand_bias;weak_evidence",
                             "dp": 107, "ref_ad": 80, "alt_ad": reads, "af": fraction}])
            article = document.rows_by_article[f"assay:250 A>{alt}"]
            self.assertIn(["Mutect2", "strand_bias;weak_evidence", "107", "80", str(reads), str(fraction)], article)
            self.assertCountEqual([row for row in article if row[0].startswith("NM_")],
                                  [["NM_900003.2", term, ".", ".", "MANE Select"],
                                   ["NM_900002.1", term, ".", ".", "."], ["NM_900004.1", term, ".", ".", "."]])
            genes = {gene["symbol"]: gene for gene in finding["genes"]}
            self.assertCountEqual([g["symbol"] for g in finding["genes"]], ["TP53", "KMT2A"])
            self.assertEqual([t["transcript"] for t in genes["TP53"]["consequences"]],
                             ["NM_900003.2", "NM_900002.1"])
            self.assertEqual([t["transcript"] for t in genes["KMT2A"]["consequences"]], ["NM_900004.1"])
            for gene in genes.values():
                for consequence in gene["consequences"]:
                    self.assertEqual(consequence["terms"], [term])
            self.assertCountEqual([m["disease"] for m in genes["TP53"]["memberships"]], ["AML", "MDS"])
            membership, = genes["KMT2A"]["memberships"]
            self.assertIn("Establishing this lesion requires evidence of the duplication itself.", membership["note"])
            self.assertIn([membership[key] for key in ("disease", "source_group", "citation", "note")], article)
