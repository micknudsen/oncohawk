"""One operator scenario. Run in an empty directory with Oncohawk installed."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import csv
import gzip
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from threading import Event, Thread
import time
import unittest
from unittest.mock import patch

from gwf.backends.local import get_socket_path
import oncohawk


EXON_2 = range(501, 541)  # Independent one-based positions in the test preset.


@contextmanager
def mirror(root):
    requests = []
    started, resume = Event(), Event()
    resume.set()

    class Source(SimpleHTTPRequestHandler):
        def __init__(self, *args):
            super().__init__(*args, directory=root)

        def log_request(self, *args):
            # Include unsuccessful requests, even when no file is served.
            requests.append(self.path)
            super().log_request(*args)

        def copyfile(self, source, output):
            if self.path == "/synthetic-v1.fa" and not resume.is_set():
                output.write(source.read(100))
                started.set()
                if not resume.wait(40):
                    return
            super().copyfile(source, output)

    with ThreadingHTTPServer(("127.0.0.1", 0), Source) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}"
            with patch.dict(os.environ, ONCOHAWK_MIRROR=url, ONCOHAWK_IMAGES=""):
                yield requests, started, resume
        finally:
            server.shutdown()
            thread.join()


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


def bundle_snapshots(example):
    return {p: snapshot(p) for p in (example / "bundles").glob("*/*")}


def rows(sheet):
    with sheet.open() as stream:
        return list(csv.reader(stream, delimiter="\t"))


def samtools_view(result, sif, *args):
    command = ["apptainer", "exec", "--cleanenv", sif.resolve(), "samtools", "view", *args]
    return subprocess.check_output(command, cwd=result, text=True).splitlines()


def exon_reads(result, sif):
    region = f"synthetic1:{EXON_2[0]}-{EXON_2[-1]}"
    return [line.split("\t") for line in samtools_view(result, sif, "alignment.bam", region)]


def read_identity(row):
    group, = (tag[5:] for tag in row[11:] if tag.startswith("RG:Z:"))
    return row[0], group, int(row[1]) & 0xD1  # Paired, reverse, first, and second.


class InstalledExample(unittest.TestCase):
    def rejected(self, directory, diagnostic, *command, **settings):
        failure = subprocess.run(
            ["gwflow", "-b", "local", *(command or ("run",))], cwd=directory, text=True,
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

        self.check_image_preparation()
        self.check_downloads()
        retained = self.check_reference(example, mates)
        with patch.dict(os.environ, ONCOHAWK_IMAGES="",
                        ONCOHAWK_MIRROR=Path("absent").resolve().as_uri(),
                        ONCOHAWK_DOWNLOADS=str(Path("empty").resolve())):
            knowledge = self.check_knowledge(example, retained)
        with local_workers(example / "prepare_analysis"):
            prepare(example / "prepare_analysis")
        self.check_analysis(example, retained, knowledge, expected)

    def check_image_preparation(self):
        subprocess.run(["oncohawk", "stage", "test", "staged"], check=True)
        root = Path("images-only")
        root.mkdir()
        workflow = Path("staged/prepare_analysis").rename(root / "prepare_analysis")
        with local_workers(workflow):
            original = prepare(workflow)
            self.assertEqual(prepare(workflow), original)
            self.check_staged_images(root, workflow)
        self.assertFalse((root / "bundles").exists())

    def check_downloads(self):
        subprocess.run(["oncohawk", "stage", "test", "cold"], check=True)
        cold = Path("cold")
        reference = cold / "reference"
        for path in (cold / "bundles", reference / "work", cold / "knowledge/results"):
            self.rejected(reference, "ONCOHAWK_DOWNLOADS", ONCOHAWK_DOWNLOADS=str(path.resolve()))
        downloads = Path("shared").resolve()
        source = Path("mirror")
        source.mkdir()
        supply = Path(os.environ["ONCOHAWK_IMAGES"])
        for tool in ("bwa", "samtools", "cutadapt"):
            (source / tool).symlink_to(supply / tool)
        definition = (cold / "knowledge.json").rename(source / "knowledge.json")
        fasta = (cold / "synthetic-v1.fa").rename(source / "synthetic-v1.fa")
        data = fasta.read_bytes()
        cached = downloads / hashlib.sha256(data).hexdigest() / "resource"
        with (mirror(source) as (requests, started, resume),
              patch.dict(os.environ, ONCOHAWK_DOWNLOADS=str(downloads))):
            fasta.write_bytes(data[:100])
            self.rejected(reference, "checksum")
            self.assertFalse(cached.exists())
            self.assertFalse((cold / "bundles").exists())
            fasta.write_bytes(data)
            with local_workers(reference):
                prepare(reference)
            self.assertEqual(cached.read_bytes(), data)
            self.assertCountEqual([path for path in requests if path.endswith(".sif")],
                                  ["/bwa/image.sif", "/samtools/image.sif"])
            knowledge = cold / "knowledge"
            second = cold / "second"
            second.mkdir()
            shutil.copyfile(reference / "workflow.py", second / "workflow.py")
            cached.unlink()
            requests.clear()
            resume.clear()
            with (local_workers(reference), local_workers(second), local_workers(knowledge),
                  ThreadPoolExecutor(max_workers=2) as pool):
                # Stop the first transfer midstream. Another reference needs
                # the same file, while knowledge needs independent downloads.
                first = pool.submit(gwflow, reference, "status", "--json")
                try:
                    self.assertTrue(started.wait(20))
                    waiter = pool.submit(gwflow, second, "status", "--json")
                    gwflow(knowledge, "status", "--json")
                    self.assertFalse(waiter.done())
                    self.assertFalse(cached.exists())
                    self.assertIn("/knowledge.json", requests)
                finally:
                    resume.set()
                first.result()
                waiter.result()
                self.assertEqual(cached.read_bytes(), data)
                self.assertCountEqual(requests, ["/synthetic-v1.fa", "/knowledge.json"])
                requests.clear()
                prepare(second)
                self.assertFalse(requests)

                original = prepare(knowledge)
                self.assertEqual(prepare(knowledge), original)
                self.assertFalse(requests)
            before = bundle_snapshots(cold)
            images = cold / "prepare_analysis"
            with local_workers(images):
                record = json.loads((supply / "cutadapt/image.json").read_text())
                sif = downloads / record["sha256"] / "image.sif"
                self.assertFalse(sif.exists())
                prepare(images)
                self.assertEqual(requests, ["/cutadapt/image.sif"])
                requests.clear()
                sif.unlink()
                prepare(images)
                self.assertEqual(requests, ["/cutadapt/image.sif"])
                self.assertTrue(sif.is_file())
                self.assertEqual(bundle_snapshots(cold), before)
            self.assertEqual((downloads / hashlib.sha256(definition.read_bytes()).hexdigest()
                              / "resource").read_bytes(), definition.read_bytes())
            cached.write_bytes(b"damaged")
            self.rejected(reference, str(cached))
            self.assertEqual(cached.read_bytes(), b"damaged")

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
            pristine = snapshot(retained)
            self.assertTrue(any(p.is_file() for p in work.rglob("*")))
            gwflow(reference, "clean", "--delete")
            self.assertFalse(any(p.is_file() for p in work.rglob("*")))
            self.assertEqual(prepare(reference), original)
            self.assertEqual(snapshot(retained), pristine)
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

    def check_staged_images(self, example, workflow):
        supplied = Path(os.environ["ONCOHAWK_IMAGES"])
        staged = example / "downloads"
        images = {}
        for tool in ("bwa", "samtools", "cutadapt"):
            record = json.loads((supplied / tool / "image.json").read_text())
            path = staged / record["sha256"] / "image.sif"
            self.assertFalse(path.is_symlink())
            with path.open("rb") as stream:
                self.assertEqual(hashlib.file_digest(stream, "sha256").hexdigest(), record["sha256"])
            images[tool] = path
        report = json.loads((workflow / "results/images/report.json").read_text())
        self.assertEqual(report, {tool: path.parent.name for tool, path in images.items()})

        absent = str(Path("absent-supply").resolve())
        subprocess.run(["gwflow", "-b", "local", "run"], cwd=workflow, check=True,
                       env={**os.environ, "ONCOHAWK_IMAGES": absent})
        # A checksum from another valid local SIF must not satisfy this recipe.
        record = json.loads((supplied / "cutadapt/image.json").read_text())
        catalog = Path("wrong-supply/cutadapt/image.json").resolve()
        catalog.parent.mkdir(parents=True)
        catalog.write_text("{")
        self.rejected(workflow, str(catalog), ONCOHAWK_IMAGES=str(catalog.parent.parent))
        self.assertEqual(catalog.read_text(), "{")
        catalog.write_text(json.dumps({**record, "sha256": images["bwa"].parent.name}))
        self.rejected(workflow, "recipe", ONCOHAWK_IMAGES=str(catalog.parent.parent))
        # A mispackaged release pins the BWA bytes as Cutadapt. Only checking
        # the embedded fingerprint catches the mix-up in an intact store.
        release = Path("wrong-release").resolve()
        package = shutil.copytree(Path(oncohawk.__file__).parent, release / "oncohawk")
        shutil.copyfile(catalog, package / "data/cutadapt.json")
        self.rejected(workflow, "embedded recipe mismatch", ONCOHAWK_IMAGES=absent,
                      PYTHONPATH=str(release))
        cutadapt = images["cutadapt"]
        cutadapt.unlink()
        self.rejected(workflow, "cutadapt", ONCOHAWK_IMAGES=absent,
                      ONCOHAWK_MIRROR=Path(absent).as_uri())
        cutadapt.write_bytes(b"damaged")
        self.rejected(workflow, "SIF checksum")
        self.assertEqual(cutadapt.read_bytes(), b"damaged")
        cutadapt.unlink()
        prepare(workflow)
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
            self.assertEqual(prepare(workflow), original)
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
            definition.write_text("{")
            self.assertIn("checksum", self.rejected(workflow, str(definition.resolve())))
            self.assertEqual(definition.read_text(), "{")
            definition.write_text('{"transcript": "TEST_TX.2", "exon": 2}')
            error = self.rejected(workflow, "Unknown target TEST_TX.2")
            self.assertIn(str(definition.resolve()), error)
            self.assertIn("checksum", error)
            definition.write_text('{"transcript": "TEST_TX.1", "exon": 2, "exon": 3}')
            self.rejected(workflow, "Ambiguous target")
            definition.write_text('{"transcript": "TEST_TX.1", "exon": 3}')
            self.rejected(workflow, "installed definition")
            definition.write_bytes(default + b" ")
            self.rejected(workflow, "checksum")
            definition.write_bytes(default)

        # A new release may select another exon from the same reference.
        second = example / "second-knowledge"
        second.mkdir()
        release = second / "release-definition.json"
        release.write_text('{"transcript": "TEST_TX.1", "exon": 2}\n')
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
        return bundle

    def check_analysis(self, example, reference, knowledge, expected):
        workflow = example / "analysis"
        samples, inputs = example / "samples.tsv", example / "inputs.tsv"
        valid_samples, valid_inputs = samples.read_text(), inputs.read_text()
        record = Path(os.environ["ONCOHAWK_IMAGES"]) / "cutadapt/image.json"
        samtools = record.parents[1] / "samtools/image.json"
        sif = example / "downloads" / json.loads(samtools.read_text())["sha256"] / "image.sif"
        image = example / "downloads" / json.loads(record.read_text())["sha256"] / "image.sif"
        index = reference / "synthetic-v1.fa.sa"
        manifest = knowledge / "manifest.json"
        saved = manifest.read_bytes()
        for name in ("synthetic-v1.fa", "synthetic-v1.gtf", "knowledge.json"):
            (example / name).unlink()
        with mirror(Path("mirror")) as (requests, _, _), local_workers(workflow):
            backup = image.rename("saved-image")
            for command in (("status", "--json"), ("run", "--dry-run"), ("run",)):
                self.rejected(workflow, str(image.resolve()), *command)
                self.assertFalse(image.exists())
            missing = index.rename("saved-index")
            broken = json.loads(saved)
            broken["plan"]["reference"] = "0" * 64
            manifest.write_text(json.dumps(broken))
            samples.write_text(valid_samples + "S1\tunknown\nS2\ttest,test,\n")
            first = (example / "reads/A_01_1_R1.fastq").resolve()
            (example / "link").symlink_to(first)
            (example / "hard").hardlink_to(first)
            inputs.write_text(
                valid_inputs
                + "S3\t\tFC03\t1\tmissing\tmissing2\t\n"
                "S1\tA\tFC01\t1\tlink\thard\tbad-kit\n"
                f"S3\tB\tFC02\t1\t{first}\treads\tACGT+Z\n"
            )
            error = self.rejected(workflow, "duplicate sample")
            for path in (index, manifest, image):
                self.assertIn(str(path.resolve()), error)
            self.assertFalse(requests)
            self.assertFalse(any(p.is_file() for p in (workflow / "work").rglob("*")))
            self.assertFalse(index.exists())
            self.assertFalse(image.exists())
            backup.rename(image)
            missing.rename(index)
            manifest.write_bytes(saved)
            loop = (example / "loop").absolute()
            loop.symlink_to(loop)
            error_with_loop = self.rejected(workflow, "duplicate sample",
                                            ONCOHAWK_DOWNLOADS=str(loop))
            self.assertIn(str(loop), error_with_loop)
            if os.geteuid() != 0:
                # stat still identifies all links to a file we cannot open.
                # An inaccessible bundle must not hide these sheet errors.
                modes = {path: path.stat().st_mode for path in (first, reference.parent)}
                try:
                    for path in modes:
                        path.chmod(0)
                    denied = self.rejected(workflow, "duplicate sample")
                    self.assertIn(str(reference.absolute()), denied)
                    for column in ("2 [S1] r1", "7 [S1] r1", "7 [S1] r2", "8 [S3] r1"):
                        prefix = f"inputs.tsv:{column}:"
                        self.assertIn(f"{prefix} repeated FASTQ", denied)
                        self.assertTrue(any(prefix in line and "Errno 13" in line
                                            for line in denied.splitlines()))
                finally:
                    for path, mode in modes.items():
                        path.chmod(mode)
            for detail in ("samples.tsv:2 [S1] sample", "samples.tsv:3 [S1] sample",
                           "samples.tsv:3 [S1] presets: unknown preset",
                           "samples.tsv:4 [S2] presets: repeated preset",
                           "samples.tsv:4 [S2] presets: blank preset",
                           "samples.tsv:4 [S2] sample: missing from inputs.tsv",
                           "inputs.tsv:6 [S3] sample: missing from samples.tsv",
                           "inputs.tsv:6 [S3] library", "inputs.tsv:6 [S3] adapters",
                           "inputs.tsv:6 [S3] r1:", "inputs.tsv:6 [S3] r2:",
                           "inputs.tsv:2 [S1] r1: repeated FASTQ",
                           "inputs.tsv:7 [S1] r1: repeated FASTQ",
                           "inputs.tsv:7 [S1] r2: repeated FASTQ",
                           "inputs.tsv:8 [S3] r1: repeated FASTQ",
                           "inputs.tsv:8 [S3] r2:", "inputs.tsv:7 [S1] adapters",
                           "inputs.tsv:8 [S3] adapters",
                           "inputs.tsv:2 [S1] sample,library,flowcell,lane",
                           "inputs.tsv:7 [S1] sample,library,flowcell,lane"):
                self.assertIn(detail, error)
            samples.write_text(valid_samples)
            # Separate copies with the same bytes are distinct input files.
            copy = (example / "copy.fastq").resolve()
            shutil.copyfile(first, copy)
            inputs.write_text(valid_inputs.replace("reads/A_01_2_R1.fastq", str(copy))
                              .replace("none", "test-v1", 1).replace("none", "ACGT+TGCA", 1))
            gwflow(workflow, "run", "--dry-run")
            inputs.write_text(valid_inputs)
            # Routine startup checks readability, without comparing sizes or
            # hashing payloads. Request full verification after moving files.
            damaged = (index, knowledge / "target.bed", image)
            for path in damaged:
                path.rename(path.name + ".saved")
                path.write_bytes(b"damaged")
            gwflow(workflow, "status", "--json")
            error = self.rejected(workflow, "checksum", ONCOHAWK_VERIFY_CHECKSUMS="1")
            for path in damaged:
                self.assertIn(str(path.resolve()), error)
                self.assertEqual(path.read_bytes(), b"damaged")
                Path(path.name + ".saved").replace(path)
            status = json.loads(gwflow(workflow, "status", "--json"))
            self.assertFalse(any(task["attempt_id"] for task in status["tasks"]))
            bundles = bundle_snapshots(example)
            gwflow(workflow, "run", "--dry-run")
            with patch.dict(os.environ, ONCOHAWK_VERIFY_CHECKSUMS="1"):
                attempts = prepare(workflow)
            original = self.check_cleanup(workflow, sif, expected, attempts)
            # S1 uses no trimming. Restoring Cutadapt must leave its attempts reusable.
            image.unlink()
            with local_workers(example / "prepare_analysis"), patch.dict(
                os.environ, ONCOHAWK_IMAGES=str(record.parents[1])
            ):
                prepare(example / "prepare_analysis")
            self.assertEqual(prepare(workflow), attempts)
            self.assertEqual(bundle_snapshots(example), bundles)
            self.assertFalse(list((example / "downloads").glob("*/resource")))
            self.check_changed_target(example, original)
            self.check_depth_failure(workflow, knowledge)
            self.assertIn(original, prepare(workflow))
            self.check_depth(workflow / "results", "S1", 2, EXON_2, 2)
            self.check_changed_reads(example, sif, expected, original)
            attempts = prepare(workflow)
            self.check_depth(workflow / "results", "S1", 2, EXON_2, 2)
            self.check_trimming(example, sif)
            self.check_mixed_batch(example, attempts, sif)
            self.assertFalse(requests)

    def alignment_attempt(self, workflow, reusable):
        # JSON status identifies reusable attempts. The detailed preview
        # connects each attempt to its public results and disposable work.
        preview = gwflow(workflow, "run", "--dry-run", "--details")
        for section in preview.split("Details for Task ")[1:]:
            lines = (line.strip() for line in section.splitlines())
            fields = dict(line.split(": ", 1) for line in lines
                          if line.startswith(("Results: ", "Workspace: ", "Attempt: ")))
            if fields.get("Results") == str((workflow / "results/S1").resolve()):
                self.assertIn(fields["Attempt"], reusable)
                return fields["Attempt"], Path(fields["Workspace"])
        self.fail("No gwflow attempt owns results/S1")

    def check_cleanup(self, workflow, sif, expected, attempts):
        result = workflow / "results/S1"
        self.check_alignment(result, sif, expected)
        retained = snapshot(result)
        original, workspace = self.alignment_attempt(workflow, attempts)
        self.assertTrue(workspace.is_dir())
        gwflow(workflow, "clean", "--delete")
        self.assertFalse(workspace.exists())
        self.assertEqual(snapshot(result), retained)
        self.check_alignment(result, sif, expected)
        print("Cleanup preserved four indexed R1 reads, two marked, and depth 2 across exon 2", flush=True)
        unchanged = prepare(workflow)
        self.assertEqual(unchanged, attempts)
        reused, _ = self.alignment_attempt(workflow, unchanged)
        self.assertEqual(reused, original)
        self.assertEqual(snapshot(result), retained)
        print(f"Reused S1 alignment {original} after cleanup", flush=True)
        return original

    def check_changed_target(self, example, original):
        workflow = example / "analysis"
        results = workflow / "results"
        alignment = snapshot(results / "S1")
        # Simulate the same alternate release as in knowledge preparation,
        # without modifying either the installation or any prepared bundle.
        release = (example / "alternate-release").resolve()
        package = shutil.copytree(Path(oncohawk.__file__).parent, release / "oncohawk")
        shutil.copyfile(example / "second-knowledge/release-definition.json",
                        package / "data/test/knowledge.json")
        with patch.dict(os.environ, PYTHONPATH=str(release), ONCOHAWK_VERIFY_CHECKSUMS="1"):
            changed = prepare(workflow)
            reused, _ = self.alignment_attempt(workflow, changed)
        self.assertEqual(reused, original)
        self.assertEqual(snapshot(results / "S1"), alignment)
        self.check_depth(results, "S1", 3, range(1551, 1631), 0)

    def check_depth_failure(self, workflow, knowledge):
        # A readable but damaged BED passes routine preflight. The depth
        # calculation must fail and withhold even the previous result.
        bed = knowledge / "target.bed"
        original = bed.rename("saved-target.bed")
        try:
            # SAMtools exits successfully but stops at contig position 2000.
            bed.write_text("synthetic1\t1998\t2005\n")
            gwflow(workflow, "run")
            self.rejected(workflow, "failed", "wait", "--interval", "1", "--timeout", "120")
            tasks = json.loads(gwflow(workflow, "status", "--json"))["tasks"]
            self.assertIn("failed", [task["state"] for task in tasks])
            self.assertFalse((workflow / "results/exon-depth/S1/test/depth.tsv").exists())
            logs = (workflow / ".gwf/logs").rglob("*.stderr")
            self.assertTrue(any("Batch incomplete [S1]" in path.read_text()
                                for path in logs if path.is_file()))
        finally:
            original.replace(bed)

    def check_changed_reads(self, example, sif, expected, original):
        workflow = example / "analysis"
        sheet = example / "inputs.tsv"
        saved = sheet.read_text()
        try:
            # Keep all three A pairs, but withdraw the independent library.
            sheet.write_text("".join(line for line in saved.splitlines(keepends=True)
                                     if not line.startswith("S1\tB\t")))
            changed, _ = self.alignment_attempt(workflow, prepare(workflow))
            self.assertNotEqual(changed, original)
            results = workflow / "results"
            self.assertCountEqual([row[0] for row in exon_reads(results / "S1", sif)],
                                  [name for group, name in expected.items() if group[1] == "A"])
            self.check_depth(results, "S1", 2, EXON_2, 1)
            print(f"New S1 alignment {changed} without library B", flush=True)
        finally:
            sheet.write_text(saved)

    def check_trimming(self, example, sif):
        workflow = example / "analysis"
        result = workflow / "results/Trim"
        adapters = ("ACGTACGT", "TGCATGCA")
        mates = [(example / f"reads/A_01_1_R{i}.fastq").read_text().splitlines()[1]
                 for i in (1, 2)]
        extended = [seq + tail for seq, tail in zip(mates, adapters)]
        empty_r1 = (adapters[0], extended[1])
        empty_r2 = (extended[0], adapters[1])
        lanes = [
            ("none", [extended]),
            ("test-v1", [extended, empty_r1]),
            ("ACGTACGT+TGCATGCA", [extended, empty_r2]),
            ("test-v1", [empty_r1, empty_r2]),
        ]
        with (example / "samples.tsv").open("a") as samples:
            print("Trim", "test", sep="\t", file=samples)
        with (example / "inputs.tsv").open("a") as inputs:
            for lane, (choice, pairs) in enumerate(lanes, 1):
                paths = []
                for mate, sequences in enumerate(zip(*pairs), 1):
                    path = example / f"lane{lane}_R{mate}.fastq"
                    with path.open("w") as stream:
                        for i, sequence in enumerate(sequences):
                            print(f"@pair{lane}_{i}/{mate}", sequence, "+", "I" * len(sequence),
                                  sep="\n", file=stream)
                    paths.append(path.name)
                print("Trim", "A", "FC01", lane, *paths, choice, sep="\t", file=inputs)
        prepare(workflow)
        groups = [("Trim", "A", "FC01", str(lane)) for lane in range(1, 5)]
        observed = []
        for row in self.check_read_groups(result, sif, groups):
            observed.append((*read_identity(row), row[9]))
        expected = []
        for lane, (r1, r2) in enumerate((extended, mates, mates), 1):
            name, group = f"pair{lane}_0", f"Trim:A:FC01:{lane}"
            expected.append((name, group, 65, r1))
            expected.append((name, group, 145, r2.translate(str.maketrans("ACGT", "TGCA"))[::-1]))
        self.assertCountEqual(observed, expected)
        header, *qc = rows(result / "qc.tsv")
        self.assertEqual(header, ["status", "sample", "library", "flowcell", "lane",
                                  "input_pairs", "surviving_pairs"])
        self.assertCountEqual(qc, [
            ["OK", "Trim", "A", "FC01", "1", "1", "1"],
            ["OK", "Trim", "A", "FC01", "2", "2", "1"],
            ["OK", "Trim", "A", "FC01", "3", "2", "1"],
            ["WARNING", "Trim", "A", "FC01", "4", "2", "0"],
        ])

    def run_mixed_batch(self, workflow):
        run = subprocess.run(["gwflow", "-b", "local", "run"], cwd=workflow, text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        print(run.stdout, flush=True)
        if run.returncode:
            # A deliberately malformed input can fail before its consumer
            # is admitted. No other submission error is expected here.
            self.assertEqual(run.returncode, 1)
            self.assertIn("Submission interrupted", run.stdout)
            self.assertRegex(run.stdout, r"(?m)^ +0 submission acceptances unconfirmed$")
            self.assertIn("not attempted; pre-admission failed", run.stdout)
            self.assertRegex(run.stdout, r"Error: Producer \S+ Completion submission \S+ "
                             r"cannot satisfy its consumer: failed\. Run again\.")

        # wait can report a failed sample before the other samples finish.
        deadline = time.monotonic() + 120
        settled = {"failed", "reusable", "blocked"}
        if run.returncode:
            settled.add("pending")
        withheld = set()
        while True:
            tasks = json.loads(gwflow(workflow, "status", "--json"))["tasks"]
            self.assertLess(time.monotonic(), deadline)
            if any(t["state"] not in settled for t in tasks):
                time.sleep(1)
                continue
            pending = {t["name"] for t in tasks if t["state"] == "pending"}

            # Selecting a pending Task also selects its upstream Tasks.
            # Only continue work that cannot retry a failed sample.
            reusable = {t["name"] for t in tasks if t["state"] == "reusable"}
            failed = {t["name"] for t in tasks if t["state"] == "failed"}
            ready = []
            for name in pending - withheld:
                preview = gwflow(workflow, "run", name, "--dry-run", "--details")
                scope = set(re.findall(r"^Details for Task (\S+):$", preview, re.MULTILINE))
                self.assertIn(name, scope)
                if scope & failed:
                    withheld.add(name)
                elif scope - {name} <= reusable:
                    ready.append(name)
            if not ready:
                self.assertEqual(pending, withheld)
                return tasks
            gwflow(workflow, "run", *ready)

    def check_mixed_batch(self, example, attempts, sif):
        workflow = example / "analysis"
        # A new sample uses gzip, unlabeled reads, and Illumina mate labels.
        pair = [(example / f"reads/A_01_1_R{mate}.fastq").read_text() for mate in (1, 2)]
        first, second = [read.replace(f"/{mate}", "") for mate, read in enumerate(pair, 1)]
        cases = {
            "Mismatch": (first + first, second + second.replace("@A", "@B")),
            "Reversed": (pair[1], pair[0]),
            "WrongLabel": (first, second.replace("@A_01_1", "@A_01_1 1:N:0:1")),
            "Unequal": (first, second + second),
            "Empty": ("", ""),
            "TrimEmpty": ("", ""),
            "TrimMismatch": (first + first, second + second.replace("@A", "@B")),
            "Bad-gzip": (first, second),
            "Good": (first + first.replace("@A_01_1", "@next 1:N:0:1"),
                     second + second.replace("@A_01_1", "@next 2:N:0:1")),
        }
        with ((example / "samples.tsv").open("a") as samples,
              (example / "inputs.tsv").open("a") as inputs):
            # One valid row cannot compensate for a second, empty input pair.
            for mate, read in enumerate(pair, 1):
                (example / f"valid{mate}").write_text(read)
            print("Empty", "A", "FC01", "2", "valid1", "valid2", "none", sep="\t", file=inputs)
            for sample, reads in cases.items():
                print(sample, "test", sep="\t", file=samples)
                paths = []
                for mate, read in enumerate(reads, 1):
                    path = (example / f"{sample} mate {mate}.gz").absolute()
                    compressed = bytearray(gzip.compress(read.encode()))
                    if sample == "Bad-gzip" and mate == 1:
                        compressed[10] |= 6  # Reserved DEFLATE block type.
                    path.write_bytes(compressed)
                    paths.append(path)
                choice = "test-v1" if sample.startswith("Trim") else "none"
                print(sample, "A", "FC01", "1", *paths, choice, sep="\t", file=inputs)
        tasks = self.run_mixed_batch(workflow)
        self.assertTrue(attempts <= {t["attempt_id"] for t in tasks if t["state"] == "reusable"})
        results = workflow / "results"
        reads = samtools_view(results / "Good", sif, "alignment.bam")
        self.assertCountEqual([line.split("\t")[0] for line in reads],
                              ["A_01_1", "A_01_1", "next", "next"])
        self.check_depth(results, "Good", 2, EXON_2, 1)
        self.rejected(workflow, "failed", "wait", "--timeout", "30")
        logs = "\n".join(p.read_text() for p in (workflow / ".gwf/logs").rglob("*.stderr")
                         if p.is_file())
        self.assertCountEqual([path.parent.name for path in results.rglob("alignment.bam")],
                              ["S1", "Trim", "Good"])
        for sample, reason in (("Mismatch", "identifiers"), ("Reversed", "mate label"),
                               ("WrongLabel", "mate label"), ("Unequal", "record counts"),
                               ("Empty", "empty"), ("Bad-gzip", "invalid block type"),
                               ("TrimEmpty", "empty"), ("TrimMismatch", "identifiers")):
            self.assertTrue(any(f"Batch incomplete [{sample}]" in line and reason in line
                                for line in logs.splitlines()), logs)

    def check_read_groups(self, result, sif, expected):
        self.assertTrue((result / "alignment.bam.bai").is_file())

        lines = samtools_view(result, sif, "-h", "alignment.bam")
        self.assertIn("SO:coordinate", lines[0].split("\t"))
        groups = [dict(field.split(":", 1) for field in line.split("\t")[1:])
                  for line in lines if line.startswith("@RG\t")]
        self.assertCountEqual([group["ID"] for group in groups],
                              [":".join(group) for group in expected])
        for group in groups:
            sample, library, _, _ = group["ID"].split(":")
            self.assertEqual((group["SM"], group["LB"], group["PL"]),
                             (sample, library, "ILLUMINA"))
            self.assertNotIn("BC", group)
        return [line.split("\t") for line in lines if not line.startswith("@")]

    def check_alignment(self, result, sif, expected):
        alignments = self.check_read_groups(result, sif, expected)
        self.assertEqual([int(row[3]) for row in alignments], [471] * 4 + [721] * 4)
        observed = [(*read_identity(row), row[2], row[3], row[5]) for row in alignments]
        self.assertCountEqual(observed, [
            (name, ":".join(group), flags, "synthetic1", pos, "100M")
            for group, name in expected.items() for flags, pos in [(65, "471"), (145, "721")]
        ])
        # Both mates of any two A pairs must be marked.
        marked = Counter(row[0] for row in alignments if int(row[1]) & 0x400)
        self.assertNotIn("B_02_1", marked)
        self.assertCountEqual(marked.values(), [2, 2])
        self.assertCountEqual(exon_reads(result, sif), alignments[:4])

        # All CIGARs above are 100M, so each read covers 100 consecutive bases.
        libraries = {name: group[1] for group, name in expected.items()}
        for position in EXON_2:
            spanning = [row for row in alignments if int(row[3]) <= position < int(row[3]) + 100]
            self.assertEqual(len(spanning), 4, position)
            counted = [libraries[row[0]] for row in spanning if not int(row[1]) & 0x400]
            self.assertCountEqual(counted, ["A", "B"], position)
        self.check_depth(result.parent, "S1", 2, EXON_2, 2)

    def check_depth(self, results, sample, exon, positions, depth):
        header, *observed = rows(results / "exon-depth" / sample / "test/depth.tsv")
        self.assertEqual(header, ["sample", "preset", "transcript", "exon",
                                  "contig", "position", "depth"])
        self.assertEqual(observed, [
            [sample, "test", "TEST_TX.1", str(exon), "synthetic1", str(pos), str(depth)]
            for pos in positions
        ])


if __name__ == "__main__":
    unittest.main(verbosity=2)
