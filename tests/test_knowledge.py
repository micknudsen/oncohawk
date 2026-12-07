"""Exercise knowledge preparation with local inputs through the root Nextflow CLI."""

import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from annotation_fixture import HGNC_ARGUMENTS, annotation_arguments
from knowledge_expectations import EXPECTED_GROUPS
from reporting_fixture import reporting_cache, tp53_sequence


PROJECT = Path(__file__).resolve().parents[1]


class KnowledgePreparationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = PROJECT / ".local/tests"
        root.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(prefix="knowledge-", dir=root)
        cls.addClassCleanup(temporary.cleanup)
        cls.directory = Path(temporary.name)
        fasta = cls.directory / "reference-input.fa"
        fasta.write_bytes(b">chr1\nACGTTGCAACGTACGT\n>fixture\nACGTTGCAACGTACGT\n>chr17\n" + tp53_sequence() + b"\n")
        bed = cls.directory / "mask.bed"
        bed.write_text("chr1\t0\t2\n")
        cls.config = cls.directory / "offline.config"
        cls.config.write_text("docker.runOptions = '--platform=linux/amd64 --network=none'\n"
                              "docker.fixOwnership = true\n")
        reference = cls.run_workflow("prepare_reference_bundle", "--fasta", str(fasta),
                                     "--exclusions_bed", str(bed),
                                     *annotation_arguments(cls.directory, fasta.read_bytes(),
                                                           cache=reporting_cache(cls.directory)))
        if reference.returncode:
            raise AssertionError(reference.stdout)

    @classmethod
    def run_workflow(cls, selection, *arguments, project=PROJECT):
        command = [os.environ.get("NEXTFLOW", "nextflow"), "-c", str(cls.config), "run", str(project),
                   "-profile", "docker,test", "--workflow", selection, *arguments]
        return subprocess.run(command, cwd=cls.directory, env={**os.environ, "NXF_OFFLINE": "true"},
                              text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    def test_prepares_inspectable_offline_knowledge_bundle(self):
        result = self.run_workflow("prepare_knowledge_bundle", "--reference_bundle", "reference")
        self.assertEqual(result.returncode, 0, result.stdout)
        output = self.directory / "knowledge"
        self.assertEqual(sorted(path.name for path in output.iterdir()),
                         ["bundle.json", "genes.tsv", "reporting_regions.bed"])
        table = output / "genes.tsv"
        self.assertEqual(table.read_bytes(), (PROJECT / "assets/knowledge/genes.tsv").read_bytes())
        manifest = json.loads((output / "bundle.json").read_bytes())
        self.assertEqual(manifest["bundle_format"], "oncohawk_knowledge_bundle")
        self.assertEqual(manifest["bundle_format_version"], 2)
        self.assertEqual(manifest["genes_sha256"], hashlib.sha256(table.read_bytes()).hexdigest())
        self.assertEqual(manifest["reference_manifest_sha256"],
                         hashlib.sha256((self.directory / "reference/bundle.json").read_bytes()).hexdigest())

        with table.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle, delimiter="\t"))
        bed = output / "reporting_regions.bed"
        self.assertEqual(manifest["reporting_regions_sha256"], hashlib.sha256(bed.read_bytes()).hexdigest())
        regions = [line.split("\t") for line in bed.read_text().splitlines()]
        self.assertEqual({gene for _, _, _, gene in regions}, {row["hgnc_id"] for row in rows})
        self.assertEqual(len({gene for _, _, _, gene in regions}), 40)
        self.assertEqual([(chrom, int(start), int(end)) for chrom, start, end, gene in regions
                          if gene == "HGNC:3765"], [("fixture", 1, 8), ("fixture", 11, 16)])
        self.assertEqual([row for row in regions if row[3] == "HGNC:11998"],
                         [["chr17", "7668420", "7687490", "HGNC:11998"]])
        self.assertIn(["fixture", "0", "8", "HGNC:18318"], regions)
        self.assertEqual(len(regions), 41)
        self.assertEqual(len(rows), 67)
        by_gene = {(row["disease"], row["symbol"]): row for row in rows}
        self.assertEqual(len(by_gene), 67)
        for group, expected in EXPECTED_GROUPS.items():
            disease = "MDS" if group == "ipss_m" else "AML"
            observed = {row["symbol"]: row["hgnc_id"] for row in rows
                        if row["disease"] == disease and row["source_group"] == group}
            self.assertEqual(observed, expected, group)
        for row in rows:
            fragments = (["ELN 2022", "Table 4", "10.1182/blood.2022016867"] if row["disease"] == "AML"
                         else ["v2.1", "IPSS-M section", "prognostic", "2022", "Table 1", "10.1056/EVIDoa2200008"])
            for fragment in fragments:
                self.assertIn(fragment, row["citation"], row)
        for membership, terms in {
            ("AML", "FLT3"): ["ITD", "TKD"], ("MDS", "FLT3"): ["ITD", "TKD"],
            ("AML", "CEBPA"): ["in-frame", "bZIP"],
            ("AML", "TP53"): ["10%"], ("MDS", "TP53"): ["multihit"],
            ("MDS", "KMT2A"): ["MLL", "KMT2A-PTD", "partial tandem duplication"],
            ("MDS", "SF3B1"): ["del(5q)", "alpha"],
        }.items():
            for term in terms:
                self.assertIn(term, by_gene[membership]["note"], membership)

    def test_requires_a_checksum_inventory_entry_for_the_offline_mapping(self):
        reference = self.directory / "mapping-reference"
        shutil.copytree(self.directory / "reference", reference)
        manifest_path = reference / "bundle.json"
        manifest = json.loads(manifest_path.read_bytes())
        del manifest["checksums"][manifest["annotation"]["ncbi_gene_to_hgnc"]]
        manifest_path.write_text(json.dumps(manifest))

        result = self.run_workflow("prepare_knowledge_bundle", "--reference_bundle", str(reference),
                                   "--outdir", "uninventoried-mapping")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("Reference bundle must checksum", result.stdout)

    def test_missing_target_transcripts_stop_knowledge_preparation(self):
        source = self.directory / "without-tp53"
        source.mkdir()
        fasta = self.directory / "reference-input.fa"
        result = self.run_workflow("prepare_reference_bundle", "--outdir", "missing-target-reference",
                                   "--fasta", str(fasta), "--exclusions_bed", str(self.directory / "mask.bed"),
                                   *annotation_arguments(source, fasta.read_bytes(), reporting_cache(source, tp53_source="absent")))
        self.assertEqual(result.returncode, 0, result.stdout)
        result = self.run_workflow("prepare_knowledge_bundle", "--reference_bundle", "missing-target-reference",
                                   "--outdir", "missing-target-knowledge")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("No usable RefSeq reporting region for HGNC:11998", result.stdout)
        self.assertFalse((self.directory / "missing-target-knowledge").exists())

    def test_cache_synonyms_resolve_the_annotation_contig_name(self):
        fasta = self.directory / "reference-input.fa"
        result = self.run_workflow("prepare_reference_bundle", "--outdir", "same-name-reference",
                                   "--fasta", str(fasta), "--annotation_fasta", str(fasta),
                                   "--exclusions_bed", str(self.directory / "mask.bed"),
                                   "--vep_cache", str(self.directory / "reporting-cache.tar.gz"), *HGNC_ARGUMENTS)
        self.assertEqual(result.returncode, 0, result.stdout)
        result = self.run_workflow("prepare_knowledge_bundle", "--reference_bundle", "same-name-reference",
                                   "--outdir", "same-name-knowledge")
        self.assertEqual(result.returncode, 0, result.stdout)
        bed = self.directory / "same-name-knowledge/reporting_regions.bed"
        self.assertIn("chr17\t7668420\t7687490\tHGNC:11998", bed.read_text().splitlines())

    def test_reference_artifact_checksums_are_opt_in(self):
        damaged = self.directory / "damaged-reference"
        shutil.copytree(self.directory / "reference", damaged)
        fasta = damaged / "reference.fa"
        fasta.write_bytes(fasta.read_bytes().replace(b"T", b"C"))
        for output, options in [("default-checks", []), ("explicit-false", ["--verify_bundle_checksums", "false"])]:
            with self.subTest(output=output):
                result = self.run_workflow("prepare_knowledge_bundle", "--reference_bundle", str(damaged),
                                           "--outdir", output, *options)
                self.assertEqual(result.returncode, 0, result.stdout)
                manifest = json.loads((self.directory / output / "bundle.json").read_bytes())
                self.assertEqual(manifest["reference_manifest_sha256"],
                                 hashlib.sha256((damaged / "bundle.json").read_bytes()).hexdigest())

        result = self.run_workflow("prepare_knowledge_bundle", "--reference_bundle", str(damaged),
                                   "--outdir", "review", "--verify_bundle_checksums")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("Reference-bundle checksum mismatch: reference.fa", result.stdout)
        self.assertFalse((self.directory / "review").exists())

        fasta.unlink()
        result = self.run_workflow("prepare_knowledge_bundle", "--reference_bundle", str(damaged),
                                   "--outdir", "missing-artifact")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("Reference-bundle artifact missing: reference.fa", result.stdout)
        self.assertFalse((self.directory / "missing-artifact").exists())

    def checkout_table(self, snapshot):
        table = snapshot / "assets/knowledge/genes.tsv"
        table.parent.mkdir(parents=True)
        for name in ["bin", "modules", "workflows", "conf", "main.nf", "nextflow.config"]:
            (snapshot / name).symlink_to(PROJECT / name)
        shutil.copyfile(PROJECT / "assets/knowledge/genes.tsv", table)
        return table

    def test_resume_publishes_the_current_reviewed_table(self):
        snapshot = self.directory / "resumed-checkout"
        table = self.checkout_table(snapshot)
        result = self.run_workflow("prepare_knowledge_bundle", "--reference_bundle", "reference",
                                   "--outdir", "original-knowledge", project=snapshot)
        self.assertEqual(result.returncode, 0, result.stdout)
        before = table.stat()
        revised = table.read_bytes().replace(b"ELN 2022", b"ELN 2023")
        self.assertNotEqual(revised, table.read_bytes())
        table.write_bytes(revised)
        os.utime(table, ns=(before.st_atime_ns, before.st_mtime_ns))
        result = self.run_workflow("prepare_knowledge_bundle", "--reference_bundle", "reference",
                                   "--outdir", "resumed-knowledge", "-resume", project=snapshot)
        self.assertEqual(result.returncode, 0, result.stdout)
        output = self.directory / "resumed-knowledge"
        self.assertEqual((output / "genes.tsv").read_bytes(), revised)
        self.assertEqual(json.loads((output / "bundle.json").read_bytes())["genes_sha256"],
                         hashlib.sha256(revised).hexdigest())

    def test_damaged_shipped_table_fails_before_publication(self):
        snapshot = self.directory / "damaged-checkout"
        table = self.checkout_table(snapshot)
        rows = table.read_text().splitlines()
        rows[2] = rows[1]
        table.write_text("\n".join(rows) + "\n")
        result = self.run_workflow("prepare_knowledge_bundle", "--reference_bundle", "reference",
                                   "--outdir", "damaged", project=snapshot)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("Duplicate disease", result.stdout)
        self.assertFalse((self.directory / "damaged").exists())
