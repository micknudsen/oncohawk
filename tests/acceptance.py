"""One operator scenario. Run in an empty directory with Oncohawk installed."""

from contextlib import contextmanager
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import unittest

from gwf.backends.local import get_socket_path


@contextmanager
def local_workers(directory):
    command = ["gwflow", "-b", "local", "workers", "-n", "2", "--max-memory", "2g"]
    with subprocess.Popen(command, cwd=directory) as workers:
        try:
            socket = get_socket_path(directory)
            deadline = time.monotonic() + 30
            while not socket.is_socket():
                if workers.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("Local gwflow workers failed to start")
                time.sleep(0.1)
            yield
        finally:
            workers.terminate()
            workers.wait(timeout=30)


def gwflow(directory, *args):
    result = subprocess.run(["gwflow", "-b", "local", *args], cwd=directory,
                            text=True, stdout=subprocess.PIPE)
    print(result.stdout, flush=True)
    result.check_returncode()
    return result.stdout


def prepare(directory):
    gwflow(directory, "run")
    gwflow(directory, "wait", "--interval", "1", "--timeout", "120")
    tasks = json.loads(gwflow(directory, "status", "--json"))["tasks"]
    if not tasks or any(t["state"] != "reusable" or not t["attempt_id"] for t in tasks):
        raise AssertionError(tasks)
    return {t["attempt_id"] for t in tasks}


def snapshot(directory):
    return {p.name: (p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes())
            for p in directory.iterdir()}


def rows(sheet):
    with sheet.open() as stream:
        return list(csv.reader(stream, delimiter="\t"))


class InstalledExample(unittest.TestCase):
    def rejected(self, directory, diagnostic, **settings):
        failure = subprocess.run(
            ["gwflow", "-b", "local", "run"], cwd=directory, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env={**os.environ, **settings},
        )
        print(failure.stdout, flush=True)
        self.assertNotEqual(failure.returncode, 0)
        self.assertIn(diagnostic, failure.stdout)
        return failure.stdout

    def test_synthetic_example(self):
        subprocess.run(["oncohawk", "stage", "test", "example"], check=True)
        example = Path("example")
        self.assertEqual(rows(example / "samples.tsv"), [["sample", "presets"], ["S1", "test"]])
        header, *inputs = rows(example / "inputs.tsv")
        self.assertEqual(header, ["sample", "library", "flowcell", "lane", "r1", "r2", "adapters"])
        expected = {
            ("S1", "A", "FC01", "1"): "A_01_1",
            ("S1", "A", "FC01", "2"): "A_01_2",
            ("S1", "A", "FC02", "1"): "A_02_1",
            ("S1", "B", "FC02", "1"): "B_02_1",
        }
        self.assertCountEqual([tuple(row[:4]) for row in inputs], expected.keys())
        self.assertEqual(len({(example / p).resolve() for row in inputs for p in row[4:6]}), 8)
        fasta = (example / "synthetic-v1.fa").read_text().splitlines()
        self.assertEqual(fasta[0], ">synthetic1")
        dna = "".join(fasta[1:])
        # Independent 0-based endpoints. Only R1 intersects [500, 540).
        mates = {1: dna[470:570], 2: dna[720:820].translate(str.maketrans("ACGT", "TGCA"))[::-1]}
        for *group, r1, r2, adapters in inputs:
            self.assertEqual(adapters, "none")
            for mate, path in enumerate([r1, r2], 1):
                name, sequence, separator, quality = (example / path).read_text().splitlines()
                self.assertEqual(name, f"@{expected[tuple(group)]}/{mate}")
                self.assertEqual(sequence, mates[mate])
                self.assertEqual(separator, "+")
                self.assertEqual(len(sequence), len(quality))

        retained = self.check_reference(example, mates)
        self.check_knowledge(example, retained)

    def check_reference(self, example, mates):
        reference = example / "reference"
        with local_workers(reference):
            original = prepare(reference)
            bundles = example / "bundles" / "reference"
            retained, = bundles.iterdir()
            manifest = json.loads((retained / "manifest.json").read_text())
            self.assertEqual(manifest["identity"], retained.name)
            images = Path(os.environ["ONCOHAWK_IMAGES"])
            plan = {
                "sources": {name: hashlib.sha256((example / name).read_bytes()).hexdigest()
                            for name in ("synthetic-v1.fa", "synthetic-v1.gtf")},
                "recipes": {tool: json.loads((images / tool / "image.json").read_text())["fingerprint"]
                            for tool in ("bwa", "samtools")},
                "preparation": "reference-v1",
                "bwa_algorithm": "is",
            }
            self.assertEqual(manifest["plan"], plan)
            self.assertEqual(retained.name, hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest())
            indexes = {"synthetic-v1.fa." + suffix
                       for suffix in ("fai", "amb", "ann", "bwt", "pac", "sa")}
            files = indexes | {"synthetic-v1.fa", "synthetic-v1.gtf"}
            self.assertEqual(set(manifest["sha256"]), files)
            for name in files:
                path = retained / name
                self.assertFalse(path.is_symlink())
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),
                                 manifest["sha256"][name])
            self.assertEqual((retained / "synthetic-v1.fa.fai").read_text().split()[:2],
                             ["synthetic1", "2000"])
            for name in ("synthetic-v1.fa", "synthetic-v1.gtf"):
                self.assertEqual((retained / name).read_bytes(), (example / name).read_bytes())

            work = reference / "work"
            self.assertTrue(any(p.is_file() for p in work.rglob("*")))
            gwflow(reference, "clean", "--delete")
            self.assertFalse(any(p.is_file() for p in work.rglob("*")))
            self.assertEqual(prepare(reference), original)
            damaged_images = Path("damaged-images").resolve()
            (damaged_images / "bwa").mkdir(parents=True)
            shutil.copyfile(images / "bwa/image.json", damaged_images / "bwa/image.json")
            (damaged_images / "bwa/image.sif").write_bytes(b"damaged")
            self.rejected(reference, "SIF checksum", ONCOHAWK_IMAGES=str(damaged_images))
            for name in ("synthetic-v1.fa", "synthetic-v1.gtf"):
                source = example / name
                data = source.read_bytes()
                self.assertEqual((retained / name).read_bytes(), data)
                # Reuse must not hide a change invisible to size and mtime checks.
                stat = source.stat()
                source.write_bytes(b"X" + data[1:])
                os.utime(source, ns=(stat.st_atime_ns, stat.st_mtime_ns))
                self.assertIn("checksum", self.rejected(reference, name).lower())
                self.assertEqual((retained / name).read_bytes(), data)
                source.write_bytes(data)

            # Replacing the damaged inputs changes their tracked metadata.
            self.assertTrue(prepare(reference) - original)
            for name in ("synthetic-v1.fa", "synthetic-v1.gtf"):
                self.assertEqual((retained / name).read_bytes(), (example / name).read_bytes())

            index = retained / "synthetic-v1.fa.bwt"
            saved = index.read_bytes()
            damaged = bytes([saved[0] ^ 1]) + saved[1:]
            index.write_bytes(damaged)
            self.rejected(reference, index.name)
            self.assertEqual(index.read_bytes(), damaged)
            index.write_bytes(saved)
            metadata = retained / "manifest.json"
            saved = metadata.read_bytes()
            metadata.write_text(json.dumps({**manifest, "identity": "0" * 64}))
            self.rejected(reference, "manifest.json")
            metadata.write_bytes(saved)
            missing = retained.rename("missing")
            self.rejected(reference, retained.name)
            missing.rename(retained)

        unchanged = snapshot(retained)
        second = example / "second-reference"
        second.mkdir()
        shutil.copyfile(reference / "workflow.py", second / "workflow.py")
        with local_workers(second):
            prepare(second)
            report = json.loads((second / "results/reference/report.json").read_text())
            self.assertEqual(report, {"identity": retained.name, "action": "reused"})
            self.assertEqual(snapshot(retained), unchanged)
            backup = index.rename(example / "backup")
            self.rejected(second, index.name)
            self.assertFalse(index.exists())
            backup.rename(index)
            # BWA can prefer a competing .64 index to the verified files.
            stray = retained / "synthetic-v1.fa.64.bwt"
            stray.write_bytes(b"unexpected")
            self.rejected(second, stray.name)
            self.assertEqual(stray.read_bytes(), b"unexpected")
            stray.unlink()

            # A release that changes the BWA indexing algorithm must also
            # invalidate the preparation report in an existing workflow.
            (second / "workflow.py").write_text(
                "from pathlib import Path\n"
                "from gwflow import Workflow\n"
                "from oncohawk.reference import prepare_reference\n"
                "gwf = Workflow()\n"
                "prepare_reference(gwf, Path(__file__).resolve().parents[1], bwa_algorithm='rb2')\n"
            )
            prepare(second)
            changed, = set(bundles.iterdir()) - {retained}
            new = json.loads((changed / "manifest.json").read_text())
            self.assertEqual(changed.name, new["identity"])
            self.assertEqual(new["plan"]["bwa_algorithm"], "rb2")
            self.assertEqual(snapshot(retained), unchanged)

        # Move the completed bundle away from the inputs and both histories.
        moved = retained.rename(retained.name)
        hidden = example.rename("hidden")
        try:
            sam = subprocess.check_output(
                ["apptainer", "exec", "--cleanenv", images / "bwa/image.sif",
                 "bwa", "mem", "synthetic-v1.fa", "-"],
                cwd=moved, input=f">A_01_1\n{mates[1]}\n", text=True,
            )
            self.assertIn("A_01_1\t0\tsynthetic1\t471\t", sam)
            self.assertIn('transcript_id "TEST_TX.1"', (moved / "synthetic-v1.gtf").read_text())
        finally:
            hidden.rename(example)
            moved.rename(retained)
        return retained

    def check_staged_images(self, example, workflow, original):
        supplied = Path(os.environ["ONCOHAWK_IMAGES"])
        staged = example / "images"
        images = {}
        for tool in ("bwa", "samtools", "cutadapt"):
            record = json.loads((supplied / tool / "image.json").read_text())
            self.assertEqual(json.loads((staged / (record["fingerprint"] + ".json")).read_text()),
                             record)
            path = staged / record["sha256"] / "image.sif"
            self.assertFalse(path.is_symlink())
            with path.open("rb") as stream:
                self.assertEqual(hashlib.file_digest(stream, "sha256").hexdigest(), record["sha256"])
            images[tool] = path

        absent = str(Path("absent-supply").resolve())
        subprocess.run(["gwflow", "-b", "local", "run"], cwd=workflow, check=True,
                       env={**os.environ, "ONCOHAWK_IMAGES": absent})
        # A checksum from another valid local SIF must not satisfy this recipe.
        record = json.loads((supplied / "cutadapt/image.json").read_text())
        catalog = staged / (record["fingerprint"] + ".json")
        catalog.write_text(json.dumps({**record, "sha256": images["bwa"].parent.name}))
        self.rejected(workflow, "recipe", ONCOHAWK_IMAGES=absent)
        catalog.write_text(json.dumps(record))
        cutadapt = images["cutadapt"]
        cutadapt.unlink()
        self.rejected(workflow, "cutadapt", ONCOHAWK_IMAGES=absent)
        cutadapt.write_bytes(b"damaged")
        self.rejected(workflow, "SIF checksum")
        self.assertEqual(cutadapt.read_bytes(), b"damaged")
        cutadapt.unlink()
        self.assertEqual(prepare(workflow), original)
        self.assertTrue(cutadapt.is_file())

    def check_knowledge(self, example, reference):
        workflow = example / "knowledge"
        with local_workers(workflow):
            missing = reference.rename("hidden-reference")
            self.rejected(workflow, reference.name)
            self.assertFalse(reference.exists())
            missing.rename(reference)
            manifest = reference / "manifest.json"
            saved = manifest.read_bytes()
            manifest.write_text(json.dumps({**json.loads(saved), "identity": "0" * 64}))
            self.rejected(workflow, "Incompatible reference")
            manifest.write_bytes(b'{"identity": "wrong",' + saved[1:])
            self.rejected(workflow, "Duplicate")
            manifest.write_bytes(saved)
            unchanged = snapshot(reference)
            original = prepare(workflow)
            bundles = example / "bundles/knowledge"
            bundle, = bundles.iterdir()
            result = json.loads((workflow / "results/knowledge/report.json").read_text())
            self.assertEqual(result, {"identity": bundle.name, "action": "built"})
            manifest = json.loads((bundle / "manifest.json").read_text())
            self.assertEqual(manifest["identity"], bundle.name)
            plan = {
                "reference": reference.name,
                "definition": {"transcript": "TEST_TX.1", "exon": 2},
                "preparation": "knowledge-v1",
            }
            self.assertEqual(manifest["plan"], plan)
            self.assertEqual(bundle.name, hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest())
            bed = bundle / "target.bed"
            self.assertEqual(bed.read_bytes(), b"synthetic1\t500\t540\n")
            self.assertEqual(manifest["sha256"], {
                "target.bed": hashlib.sha256(bed.read_bytes()).hexdigest()
            })
            pristine = snapshot(bundle)
            self.check_staged_images(example, workflow, original)
            self.assertEqual(snapshot(bundle), pristine)
            metadata = bundle / "manifest.json"
            saved = metadata.read_bytes()
            # JSON 2.0 compares equal to 2 in Python but has a different identity.
            manifest["plan"]["definition"]["exon"] = 2.0
            metadata.write_text(json.dumps(manifest))
            self.rejected(workflow, "Incompatible knowledge")
            metadata.write_bytes(b'{"identity": "wrong",' + saved[1:])
            self.rejected(workflow, "Duplicate")
            metadata.write_bytes(saved)
            missing = bundle.rename("hidden-knowledge")
            self.rejected(workflow, bundle.name)
            missing.rename(bundle)
            saved = bed.read_bytes()
            bed.write_bytes(b"synthetic1\t501\t540\n")
            self.rejected(workflow, "checksum")
            bed.write_bytes(saved)
            pristine = snapshot(bundle)

            definition = example / "knowledge.json"
            default = definition.read_bytes()
            definition.write_text('{"transcript": "TEST_TX.2", "exon": 2}')
            self.rejected(workflow, "Unknown target TEST_TX.2")
            definition.write_text('{"transcript": "TEST_TX.1", "exon": 2, "exon": 3}')
            self.rejected(workflow, "Ambiguous target")
            definition.write_text('{"transcript": "TEST_TX.1", "exon": 3}')
            self.rejected(workflow, "installed definition")
            definition.write_bytes(default)

        # A new release may select another exon from the same reference.
        second = example / "second-knowledge"
        second.mkdir()
        release = second / "release-definition.json"
        release.write_text('{"transcript": "TEST_TX.1", "exon": 2}')
        (second / "workflow.py").write_text(
            "from pathlib import Path\n"
            "from gwflow import Workflow\n"
            "from oncohawk.knowledge import prepare_knowledge\n"
            "gwf = Workflow()\n"
            "root = Path(__file__).resolve().parents[1]\n"
            "release = Path(__file__).resolve().with_name('release-definition.json')\n"
            "prepare_knowledge(gwf, root, definition=release)\n"
        )
        with local_workers(second):
            prepare(second)
            report = json.loads((second / "results/knowledge/report.json").read_text())
            self.assertEqual(report, {"identity": bundle.name, "action": "reused"})
            release.write_text('{"transcript": "TEST_TX.1", "exon": 3}')
            self.rejected(second, "installed definition")
            definition.write_text('{"transcript": "TEST_TX.1", "exon": 3}')
            prepare(second)
            changed, = set(bundles.iterdir()) - {bundle}
            self.assertEqual((changed / "target.bed").read_bytes(), b"synthetic1\t1550\t1630\n")
            definition.write_bytes(default)
        self.assertEqual(snapshot(reference), unchanged)
        self.assertEqual(snapshot(bundle), pristine)


if __name__ == "__main__":
    unittest.main(verbosity=2)
