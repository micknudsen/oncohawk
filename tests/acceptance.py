"""One operator scenario. Run in an empty directory with Oncohawk installed."""

from contextlib import contextmanager
import csv
import json
import os
from pathlib import Path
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


def rows(sheet):
    with sheet.open() as stream:
        return list(csv.reader(stream, delimiter="\t"))


class InstalledExample(unittest.TestCase):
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

        reference = example / "reference"
        with local_workers(reference):
            original = prepare(reference)
            retained = reference / "results" / "verified-sources"
            for name in ("synthetic-v1.fa", "synthetic-v1.gtf"):
                self.assertEqual((retained / name).read_bytes(), (example / name).read_bytes())

            work = reference / "work"
            self.assertTrue(any(p.is_file() for p in work.rglob("*")))
            gwflow(reference, "clean", "--delete")
            self.assertFalse(any(p.is_file() for p in work.rglob("*")))
            self.assertEqual(prepare(reference), original)
            for name in ("synthetic-v1.fa", "synthetic-v1.gtf"):
                source = example / name
                data = source.read_bytes()
                self.assertEqual((retained / name).read_bytes(), data)
                # Reuse must not hide a change invisible to size and mtime checks.
                stat = source.stat()
                source.write_bytes(b"X" + data[1:])
                os.utime(source, ns=(stat.st_atime_ns, stat.st_mtime_ns))
                failure = subprocess.run(
                    ["gwflow", "-b", "local", "run"], cwd=reference, text=True,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                )
                print(failure.stdout, flush=True)
                self.assertNotEqual(failure.returncode, 0)
                self.assertIn(name, failure.stdout)
                self.assertIn("checksum", failure.stdout.lower())
                self.assertEqual((retained / name).read_bytes(), data)
                source.write_bytes(data)

            # Replacing the damaged inputs changes their tracked metadata.
            self.assertTrue(prepare(reference) - original)
            for name in ("synthetic-v1.fa", "synthetic-v1.gtf"):
                self.assertEqual((retained / name).read_bytes(), (example / name).read_bytes())


if __name__ == "__main__":
    unittest.main(verbosity=2)
