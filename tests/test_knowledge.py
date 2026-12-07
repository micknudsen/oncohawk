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

from annotation_fixture import annotation_arguments
from knowledge_expectations import EXPECTED_GROUPS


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
        fasta.write_text(">chr1\nACGTTGCAACGTACGT\n")
        bed = cls.directory / "mask.bed"
        bed.write_text("chr1\t0\t2\n")
        cls.config = cls.directory / "offline.config"
        cls.config.write_text("docker.runOptions = '--platform=linux/amd64 --network=none'\n"
                              "docker.fixOwnership = true\n")
        reference = cls.run_workflow("prepare_reference_bundle", "--fasta", str(fasta),
                                     "--exclusions_bed", str(bed),
                                     *annotation_arguments(cls.directory, fasta.read_bytes()))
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
        self.assertEqual(sorted(path.name for path in output.iterdir()), ["bundle.json", "genes.tsv"])
        table = output / "genes.tsv"
        self.assertEqual(table.read_bytes(), (PROJECT / "assets/knowledge/genes.tsv").read_bytes())
        manifest = json.loads((output / "bundle.json").read_bytes())
        self.assertEqual(manifest["bundle_format"], "oncohawk_knowledge_bundle")
        self.assertEqual(manifest["bundle_format_version"], 1)
        self.assertEqual(manifest["genes_sha256"], hashlib.sha256(table.read_bytes()).hexdigest())
        self.assertEqual(manifest["reference_manifest_sha256"],
                         hashlib.sha256((self.directory / "reference/bundle.json").read_bytes()).hexdigest())

        with table.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle, delimiter="\t"))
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

    def test_requires_offline_mapping_and_optionally_verifies_its_bytes(self):
        reference = self.directory / "mapping-reference"
        shutil.copytree(self.directory / "reference", reference)
        manifest_path = reference / "bundle.json"
        manifest = json.loads(manifest_path.read_bytes())
        relative = manifest["annotation"]["ncbi_gene_to_hgnc"]
        table = reference / relative
        with table.open("ab") as handle:
            handle.write(b"\n")

        def prepare(output, *options):
            return self.run_workflow("prepare_knowledge_bundle", "--reference_bundle", str(reference),
                                     "--outdir", output, *options)

        result = prepare("unverified-mapping")
        self.assertEqual(result.returncode, 0, result.stdout)
        result = prepare("verified-mapping", "--verify_bundle_checksums")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(f"Reference-bundle checksum mismatch: {relative}", result.stdout)

        table.unlink()
        result = prepare("missing-mapping")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(f"Reference-bundle artifact missing: {relative}", result.stdout)
        del manifest["checksums"][relative]
        manifest_path.write_text(json.dumps(manifest))
        result = prepare("uninventoried-mapping")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("Reference bundle must checksum", result.stdout)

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

    def test_damaged_shipped_table_fails_before_publication(self):
        snapshot = self.directory / "damaged-checkout"
        table = snapshot / "assets/knowledge/genes.tsv"
        table.parent.mkdir(parents=True)
        for name in ["bin", "modules", "workflows", "conf", "main.nf", "nextflow.config"]:
            (snapshot / name).symlink_to(PROJECT / name)
        rows = (PROJECT / "assets/knowledge/genes.tsv").read_text().splitlines()
        rows[2] = rows[1]
        table.write_text("\n".join(rows) + "\n")
        result = self.run_workflow("prepare_knowledge_bundle", "--reference_bundle", "reference",
                                   "--outdir", "damaged", project=snapshot)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("Duplicate disease", result.stdout)
        self.assertFalse((self.directory / "damaged").exists())
