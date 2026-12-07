"""Acceptance tests through the public reference-preparation workflow."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import csv
import gzip
import hashlib
import http.server
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import tempfile
import threading
import time
import unittest
from urllib.parse import urlsplit

from annotation_fixture import CACHE, HGNC, annotation_arguments


PROJECT = Path(__file__).resolve().parents[1]


class ReferencePreparationTests(unittest.TestCase):
    def setUp(self):
        root = PROJECT / ".local" / "tests"
        root.mkdir(parents=True, exist_ok=True)
        self.directory = Path(tempfile.mkdtemp(prefix="reference-", dir=root))
        self.fasta = self.directory / "source.fa.gz"
        with gzip.open(self.fasta, "wt") as handle:
            handle.write(">chr1 description\nACGTACGTACGTACGTACGT\n>chr2\nTTTTCCCCAAAAGGGG\n")
        self.bed = self.directory / "exclusions.bed"
        self.bed.write_text("chr1\t4\t8\nchr2\t0\t2\n")
        self.bundle = self.directory / "bundle"
        self.run_count = 0
        # The fixture HTTP server runs on the host; requests must come from tasks.
        self.http_config = self.directory / "http.config"
        self.http_config.write_text(
            "docker.runOptions = '--platform=linux/amd64 --add-host=host.docker.internal:host-gateway'\n"
            # Work-directory cleanup must also handle root-owned downstream Docker outputs on Linux.
            "docker.fixOwnership = true\n")

    @contextmanager
    def http_sources(self, interrupted=None, delay=0, tls_context=None):
        payloads = {"/source.fa.gz": self.fasta.read_bytes(), "/exclusions.bed": self.bed.read_bytes()}
        self.fixture_payloads = payloads
        requests = Counter()
        request_lock = threading.Lock()
        interrupted = interrupted or {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                with request_lock:
                    requests[self.path] += 1
                    attempt = requests[self.path]
                payload = payloads[urlsplit(self.path).path]
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                if self.path == "/source.fa.gz":
                    time.sleep(delay)
                if attempt <= interrupted.get(self.path, 0):
                    self.wfile.write(payload[:len(payload) // 2])
                    self.close_connection = True
                else:
                    self.wfile.write(payload)

            def do_CONNECT(self):
                with request_lock:
                    requests[self.path] += 1
                # A deliberate proxy response proves HTTPS reached this fixture.
                self.send_error(502, "Fixture tunnel rejected")

            def log_message(self, *_args):
                pass

        with http.server.ThreadingHTTPServer(("0.0.0.0", 0), Handler) as server:
            if tls_context:
                server.socket = tls_context.wrap_socket(server.socket, server_side=True)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                scheme = "https" if tls_context else "http"
                yield f"{scheme}://host.docker.internal:{server.server_port}", requests, payloads
            finally:
                server.shutdown()
                thread.join()

    def private_ca_server(self, hostname="host.docker.internal"):
        certificates = self.directory / "private CA"
        certificates.mkdir()
        (certificates / "ca.cnf").write_text(
            "[req]\nprompt = no\ndistinguished_name = dn\nx509_extensions = ca\n"
            "[dn]\nCN = Oncohawk test CA\n[ca]\nbasicConstraints = critical,CA:TRUE\n"
            "keyUsage = critical,keyCertSign,cRLSign\n")
        (certificates / "server.cnf").write_text(
            f"subjectAltName = DNS:{hostname}\nbasicConstraints = critical,CA:FALSE\n"
            "keyUsage = critical,digitalSignature,keyEncipherment\nextendedKeyUsage = serverAuth\n")
        commands = [
            ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
             "-config", "ca.cnf", "-keyout", "ca.key", "-out", "ca.pem"],
            ["req", "-new", "-newkey", "rsa:2048", "-nodes", "-subj", f"/CN={hostname}",
             "-keyout", "server.key", "-out", "server.csr"],
            ["x509", "-req", "-in", "server.csr", "-CA", "ca.pem", "-CAkey", "ca.key",
             "-set_serial", "1", "-days", "2", "-extfile", "server.cnf", "-out", "server.pem"],
        ]
        for command in commands:
            result = subprocess.run(["openssl", *command], cwd=certificates, text=True,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            self.assertEqual(result.returncode, 0, result.stdout)
        chain = certificates / "chain.pem"
        chain.write_bytes((certificates / "server.pem").read_bytes()
                          + (certificates / "ca.pem").read_bytes())
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(chain, certificates / "server.key")
        return context, certificates / "ca.pem"

    def prepare(self, *arguments, launch_directory=None, default_output=False, project=PROJECT,
                environment=None, profile="docker,test"):
        self.run_count += 1
        run_number = self.run_count
        uri = urlsplit(str(self.fasta))
        payload = getattr(self, "fixture_payloads", {}).get(uri.path)
        if payload is None:
            path = Path(self.fasta) if not uri.scheme else self.directory / "source.fa.gz"
            if not path.is_absolute():
                path = self.directory / path
            payload = path.read_bytes()
        annotation = annotation_arguments(self.directory, payload)
        command = [
            os.environ.get("NEXTFLOW", "nextflow"), "run", str(project), "--workflow", "prepare_reference_bundle",
            "-profile", profile,
            "-c", str(self.http_config),
            "-with-trace", str(self.directory / f"trace-{run_number}.tsv"),
            "--fasta", str(self.fasta), "--exclusions_bed", str(self.bed), *annotation,
            *(["--outdir", str(self.bundle)] if not default_output else []), *arguments,
        ]
        result = subprocess.run(command, cwd=launch_directory or self.directory, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=environment)
        (self.directory / f"workflow-{run_number}.log").write_text(result.stdout)
        self.assertNotIn("There's no process matching config selector", result.stdout)
        self.assertNotIn("WARN: Unrecognized config option", result.stdout)
        self.assertNotRegex(result.stdout,
                            r"WARN: Environment variable `(?:http|https|no)_proxy` evaluates to an empty value|"
                            r"WARN: Environment variable `(?:HTTP|HTTPS|NO)_PROXY` evaluates to an empty value")
        return result

    def test_prepares_masked_indexed_bundle(self):
        result = self.prepare(launch_directory=PROJECT)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assert_reference_labels("source.fa.gz")
        self.assertEqual((self.bundle / "reference.fa.fai").read_text().splitlines(),
                         ["chr1\t20\t6\t20\t21", "chr2\t16\t33\t16\t17"])
        dictionary = (self.bundle / "reference.dict").read_text()
        self.assertIn("SN:chr1\tLN:20", dictionary)
        self.assertIn("SN:chr2\tLN:16", dictionary)
        sequences = {}
        for line in (self.bundle / "reference.fa").read_text().splitlines():
            if line.startswith(">"):
                name = line[1:].split()[0]
                sequences[name] = ""
            else:
                sequences[name] += line
        self.assertEqual(sequences, {
            "chr1": "ACGTNNNNACGTACGTACGT", "chr2": "NNTTCCCCAAAAGGGG",
        })
        expected = {"reference.fa" + suffix for suffix in
                    [".0123", ".amb", ".ann", ".bwt.2bit.64", ".pac"]}
        self.assertEqual({path.relative_to(self.bundle).as_posix() for path in self.bundle.rglob("*")
                          if path.relative_to(self.bundle).parts[0] != "annotation"},
                         {"bundle.json", "reference.fa", "reference.fa.fai", "reference.dict", "bwamem2",
                          "bwamem2/reference.fa.0123", "bwamem2/reference.fa.amb",
                          "bwamem2/reference.fa.ann", "bwamem2/reference.fa.bwt.2bit.64",
                          "bwamem2/reference.fa.pac"})
        self.assertEqual({p.name for p in (self.bundle / "bwamem2").iterdir()}, expected)
        self.assertTrue(all(p.stat().st_size > 0 for p in (self.bundle / "bwamem2").iterdir()))
        self.assertEqual((self.bundle / "bwamem2/reference.fa.amb").read_text().splitlines(),
                         ["36 2 2", "4 4 N", "20 2 N"])
        manifest = json.loads((self.bundle / "bundle.json").read_text())
        self.assertEqual(next(iter(manifest)), "bundle_format_version")
        self.assertEqual(manifest["bundle_format_version"], 4)
        self.assertEqual(manifest["fasta"], "reference.fa")
        annotation = manifest["annotation"]
        self.assertEqual(annotation["software_version"], "116.3")
        self.assertEqual(annotation["cache_version"], 116)
        self.assertEqual(annotation["species"], "homo_sapiens_refseq")
        for key in ("refseq_version", "mane_version"):
            self.assertTrue(annotation[key])
        for relative in ("reference.fa", "reference.fa.fai", "chr_synonyms.txt",
                         "compatibility.json", "resource_metadata.json",
                         "cache/homo_sapiens_refseq/116_GRCh38/info.txt"):
            self.assertTrue((self.bundle / "annotation" / relative).is_file())
        self.assertEqual((self.bundle / "annotation/reference.fa").read_text(),
                         ">1 description\nACGTACGTACGTACGTACGT\n>2\nTTTTCCCCAAAAGGGG\n")
        self.assertEqual(manifest["bwamem2_index"], "bwamem2/reference.fa")
        self.assertEqual(manifest["omitted_exclusions_bed_entries"], [])
        self.assertEqual(manifest["sources"]["fasta"]["uri"], str(self.fasta))
        self.assertEqual(manifest["sources"]["fasta"]["sha256"], hashlib.sha256(self.fasta.read_bytes()).hexdigest())
        self.assertEqual(manifest["sources"]["exclusions_bed"]["sha256"], hashlib.sha256(self.bed.read_bytes()).hexdigest())
        self.assertEqual(manifest["workflow"]["nextflow"], "26.10.7")
        self.assertEqual({entry["tool"] for entry in manifest["tools"]}, {"gunzip", "bedtools", "bwamem2", "samtools", "picard"})
        self.assertTrue(all(entry["version"] for entry in manifest["tools"]))
        self.assertEqual(set(manifest["modules"]), {"gunzip", "bedtools/maskfasta", "bwamem2/index", "samtools/faidx", "picard/createsequencedictionary"})
        hashes = manifest["workflow"]["source_sha256"]
        self.assertIn("workflows/prepare_reference_bundle.nf", hashes)
        self.assertIn("main.nf", hashes)
        self.assertIn("nextflow.config", hashes)
        self.assertIn("conf/prepare_reference_bundle.config", hashes)
        self.assertIn("conf/prepare_reference_bundle_resources.config", hashes)
        self.assertIn("conf/common.config", hashes)
        self.assertIn("bin/validate_reference.py", hashes)
        self.assertIn("bin/download_reference.py", hashes)
        self.assertIn("modules/nf-core/bwamem2/index/main.nf", hashes)
        self.assertFalse(any("oncohawk" in path or "knowledge" in path for path in hashes))
        self.assertFalse(any(path.startswith("conf/containers_") for path in hashes))
        for source, checksum in hashes.items():
            self.assertFalse(Path(source).is_absolute())
            self.assertEqual(hashlib.sha256((PROJECT / source).read_bytes()).hexdigest(), checksum)
        for artifact, checksum in manifest["checksums"].items():
            self.assertFalse(Path(artifact).is_absolute())
            self.assertEqual(hashlib.sha256((self.bundle / artifact).read_bytes()).hexdigest(), checksum)

    def test_slurm_policy_recovers_reference_preparation_with_native_caps(self):
        self.http_config.write_text(
            "process.executor = 'local'\n"
            "apptainer.enabled = false\n"
            "docker.enabled = true\n"
            "docker.runOptions = '--platform=linux/amd64'\n"
            "docker.fixOwnership = true\n"
            "process.resourceLimits = [cpus: 1, memory: 1.GB, time: 10.min]\n"
            "process { withName: REFERENCE_VALIDATE {\n"
            "  beforeScript = { \"printf 'RETRY\\t${task.attempt}\\t${task.cpus}\\t${task.memory.toBytes()}\\t${task.time.toMillis()}\\n'; "
            "if [ ${task.attempt} -eq 1 ]; then exit 143; fi\" }\n"
            "} }\n"
        )
        result = self.prepare(profile="slurm")
        self.assertEqual(result.returncode, 0, result.stdout)
        with (self.directory / f"trace-{self.run_count}.tsv").open() as handle:
            tasks = [row for row in csv.DictReader(handle, delimiter="\t")
                     if ':REFERENCE_VALIDATE (' in row['name']]
        self.assertCountEqual([row['status'] for row in tasks], ['FAILED', 'COMPLETED'])
        observed = []
        for output in (self.directory / 'work').glob('*/*/.command.log'):
            observed.extend(line for line in output.read_text().splitlines() if line.startswith('RETRY\t'))
        self.assertCountEqual(observed, ['RETRY\t1\t1\t1073741824\t600000',
                                         'RETRY\t2\t1\t1073741824\t600000'])
        manifest = json.loads((self.bundle / 'bundle.json').read_text())
        self.assertEqual(manifest['bundle_format_version'], 4)
        self.assertEqual((self.bundle / 'reference.fa').read_text(),
                         '>chr1\nACGTNNNNACGTACGTACGT\n>chr2\nNNTTCCCCAAAAGGGG\n')
        for artifact, checksum in manifest['checksums'].items():
            self.assertEqual(hashlib.sha256((self.bundle / artifact).read_bytes()).hexdigest(), checksum)

    def assert_reference_labels(self, label, downloads=(), compressed=True, annotation_compressed=False):
        with (self.directory / f"trace-{self.run_count}.tsv").open() as handle:
            names = [row["name"].split(":")[-1] for row in csv.DictReader(handle, delimiter="\t")]
        expected = [f"{process} ({label})" for process in
                    ["REFERENCE_VALIDATE", "ALIGNMENT_FASTA_MASK", "ALIGNMENT_MAPPER_INDEX", "ALIGNMENT_FASTA_INDEX",
                     "ALIGNMENT_SEQUENCE_DICTIONARY_CREATE", "REFERENCE_BUNDLE_ASSEMBLE", "ANNOTATION_FASTA_INDEX", "ANNOTATION_PREPARE"]]
        if compressed:
            expected.append(f"ALIGNMENT_FASTA_DECOMPRESS ({label})")
        if annotation_compressed:
            expected.append(f"ANNOTATION_FASTA_DECOMPRESS ({label})")
        expected.extend(f"REFERENCE_DOWNLOAD ({filename} / {kind})" for kind, filename in downloads)
        self.assertCountEqual(names, expected)

    def test_reference_labels_use_url_basename_and_preserve_download_reuse(self):
        with self.http_sources() as (base, requests, _payloads):
            self.fasta = f"{base}/source.fa.gz?download=1#reference"
            self.bed = f"{base}/exclusions.bed"
            for destination in ["first-bundle", "second-bundle"]:
                self.bundle = self.directory / destination
                result = self.prepare()
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assert_reference_labels("source.fa.gz", downloads=[
                    ("fasta", "source.fa.gz"), ("exclusions_bed", "exclusions.bed")])
                manifest = json.loads((self.bundle / "bundle.json").read_text())
                self.assertEqual(manifest["sources"]["fasta"]["identity"], {})
                self.assertEqual(manifest["fasta"], "reference.fa")
                self.assertEqual(manifest["bwamem2_index"], "bwamem2/reference.fa")
        self.assertEqual(requests, {"/source.fa.gz?download=1": 1, "/exclusions.bed": 1})

    def test_annotation_sources_reuse_verified_downloads_across_preparations(self):
        with self.http_sources() as (base, requests, payloads):
            payloads["/annotation.fa.gz"] = gzip.compress(b">1\nACGTACGTACGTACGTACGT\n>2\nTTTTCCCCAAAAGGGG\n")
            payloads["/refseq-cache.tar.gz"] = CACHE.read_bytes()
            payloads["/hgnc.tsv"] = HGNC.read_bytes()
            expected = {name: hashlib.sha256(payloads[path]).hexdigest()
                        for name, path in [("annotation_fasta", "/annotation.fa.gz"),
                                           ("vep_cache", "/refseq-cache.tar.gz"), ("hgnc_complete_set", "/hgnc.tsv")]}
            for destination in ["first", "second"]:
                self.bundle = self.directory / destination
                result = self.prepare(
                    "--annotation_fasta", f"{base}/annotation.fa.gz?download=1#annotation",
                    "--vep_cache", f"{base}/refseq-cache.tar.gz?download=1#cache",
                    "--hgnc_complete_set", f"{base}/hgnc.tsv",
                    "--annotation_fasta_sha256", expected["annotation_fasta"],
                    "--vep_cache_sha256", expected["vep_cache"],
                    "--downloads_dir", str(self.directory / "downloads"))
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assert_reference_labels("source.fa.gz", annotation_compressed=True, downloads=[
                    ("annotation_fasta", "annotation.fa.gz"), ("vep_cache", "refseq-cache.tar.gz"),
                    ("hgnc_complete_set", "hgnc.tsv")])
                manifest = json.loads((self.bundle / "bundle.json").read_text())
                for kind, digest in expected.items():
                    self.assertEqual(manifest["sources"][kind]["sha256"], digest)
                    self.assertEqual(manifest["sources"][kind]["verified_checksum"], f"sha256:{digest}")
                    self.assertTrue(manifest["sources"][kind]["uri"].startswith(base))
            self.assertEqual(requests, {"/annotation.fa.gz?download=1": 1, "/refseq-cache.tar.gz?download=1": 1,
                                        "/hgnc.tsv": 1})

    def test_reference_label_uses_builtin_fasta_basename(self):
        base = ("https://ftp.ncbi.nlm.nih.gov/genomes/all/GCA/000/001/405/"
                "GCA_000001405.15_GRCh38/seqs_for_alignment_pipelines.ucsc_ids/")
        # Reject CONNECT locally: exercise the real default URLs without fetching production data.
        with self.http_sources() as (proxy, requests, _payloads):
            self.fasta = base + "GCA_000001405.15_GRCh38_no_alt_analysis_set.fna.gz"
            self.bed = base + "GCA_000001405.15_GRCh38_GRC_exclusions.bed"
            environment = {key: value for key, value in os.environ.items()
                           if not key.lower().endswith("_proxy")}
            environment.update(https_proxy=proxy, NXF_OFFLINE="true")
            result = self.prepare(environment=environment)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("502 Fixture tunnel rejected", result.stdout)
        self.assertTrue(requests)
        with (self.directory / f"trace-{self.run_count}.tsv").open() as handle:
            names = [row["name"].split(":")[-1] for row in csv.DictReader(handle, delimiter="\t")]
        self.assertTrue(names)
        label = "GCA_000001405.15_GRCh38_no_alt_analysis_set.fna.gz"
        bed_label = "GCA_000001405.15_GRCh38_GRC_exclusions.bed"
        self.assertTrue(set(names) <= {f"REFERENCE_DOWNLOAD ({label} / fasta)",
                                       f"REFERENCE_DOWNLOAD ({bed_label} / exclusions_bed)"}, names)

    def test_defaults_to_reference_in_launch_directory(self):
        result = self.prepare(default_output=True)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertTrue((self.directory / "reference/bundle.json").is_file())

    def test_rejects_invalid_bed_coordinates(self):
        for interval in ["-1\t2", "4\t21", "8\t4", "4\t4", "x\t8"]:
            with self.subTest(interval=interval):
                self.bed.write_text(f"chr1\t{interval}\n")
                result = self.prepare()
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("BED line 1: invalid coordinates", result.stdout)
                self.assertFalse((self.bundle / "bundle.json").exists())

    def test_acquires_http_inputs_with_checksums(self):
        expected = hashlib.sha256(self.fasta.read_bytes()).hexdigest()
        with self.http_sources() as (base, requests, _payloads):
            self.fasta = f"{base}/source.fa.gz"
            self.bed = f"{base}/exclusions.bed"
            result = self.prepare("--fasta_sha256", expected)
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertTrue((self.directory / "downloads").is_dir())
            shutil.rmtree(self.directory / "work")
            shutil.rmtree(self.directory / ".nextflow")
            result = self.prepare("--fasta_sha256", expected,
                                  "--outdir", str(self.directory / "second-bundle"))
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(requests, {"/source.fa.gz": 1, "/exclusions.bed": 1})
        manifest = json.loads((self.bundle / "bundle.json").read_text())
        self.assertEqual(manifest["sources"]["fasta"]["uri"], self.fasta)
        self.assertEqual(manifest["sources"]["fasta"]["sha256"], expected)
        self.assertEqual(manifest["sources"]["fasta"]["verified_checksum"], f"sha256:{expected}")

    def check_http_proxy(self, variables):
        expected = hashlib.sha256(self.fasta.read_bytes()).hexdigest()
        with self.http_sources() as (proxy, requests, _payloads):
            self.fasta = "http://reference.invalid/source.fa.gz"
            self.bed = "http://reference.invalid/exclusions.bed"
            environment = {key: value for key, value in os.environ.items()
                           if not key.lower().endswith("_proxy")}
            environment.pop("REQUEST_METHOD", None)
            environment.update({name: proxy if value == "fixture" else value
                                for name, value in variables.items()})
            environment["NXF_OFFLINE"] = "true"
            result = self.prepare("--fasta_sha256", expected, environment=environment)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(requests, {self.fasta: 1, self.bed: 1})
        manifest = json.loads((self.bundle / "bundle.json").read_text())
        self.assertEqual(manifest["sources"]["fasta"]["sha256"], expected)

    def test_download_jobs_receive_http_proxy(self):
        self.check_http_proxy({"http_proxy": "fixture"})

    def test_download_jobs_receive_uppercase_http_proxy(self):
        self.check_http_proxy({"HTTP_PROXY": "fixture"})

    def test_download_jobs_prefer_lowercase_http_proxy(self):
        self.check_http_proxy({"HTTP_PROXY": "http://127.0.0.1:1", "http_proxy": "fixture"})

    def check_https_proxy(self, variables):
        with self.http_sources() as (proxy, requests, _payloads):
            self.fasta = "https://reference.invalid/source.fa.gz"
            environment = {key: value for key, value in os.environ.items()
                           if not key.lower().endswith("_proxy")}
            environment.pop("REQUEST_METHOD", None)
            environment.update({name: proxy if value == "fixture" else value
                                for name, value in variables.items()})
            environment["NXF_OFFLINE"] = "true"
            result = self.prepare(environment=environment)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertEqual(requests, {"reference.invalid:443": 3})
        self.assertIn("502 Fixture tunnel rejected", result.stdout)
        self.assertFalse((self.bundle / "bundle.json").exists())

    def test_download_jobs_receive_https_proxy(self):
        self.check_https_proxy({"https_proxy": "fixture"})

    def test_download_jobs_receive_uppercase_https_proxy(self):
        self.check_https_proxy({"HTTPS_PROXY": "fixture"})

    def test_download_jobs_prefer_lowercase_https_proxy(self):
        self.check_https_proxy({"HTTPS_PROXY": "http://127.0.0.1:1", "https_proxy": "fixture"})

    def check_direct_download(self, variables, https=False):
        context, ca_bundle = self.private_ca_server() if https else (None, None)
        with self.http_sources(tls_context=context) as (base, requests, _payloads):
            self.fasta = f"{base}/source.fa.gz"
            environment = {key: value for key, value in os.environ.items()
                           if not key.lower().endswith("_proxy")}
            environment.pop("REQUEST_METHOD", None)
            environment.update(variables, NXF_OFFLINE="true")
            arguments = ["--download_ca_bundle", str(ca_bundle)] if ca_bundle else []
            result = self.prepare(*arguments, environment=environment)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(requests, {"/source.fa.gz": 1})

    def test_download_jobs_preserve_empty_lowercase_http_proxy(self):
        self.check_direct_download({"HTTP_PROXY": "http://127.0.0.1:1", "http_proxy": ""})

    def test_download_jobs_preserve_empty_lowercase_https_proxy(self):
        self.check_direct_download({"HTTPS_PROXY": "http://127.0.0.1:1", "https_proxy": ""}, https=True)

    def test_download_jobs_without_proxy_settings(self):
        self.check_direct_download({})

    def test_download_jobs_receive_uppercase_no_proxy(self):
        self.check_direct_download({"http_proxy": "http://127.0.0.1:1", "NO_PROXY": "host.docker.internal"})

    def test_download_jobs_prefer_lowercase_no_proxy(self):
        self.check_direct_download({"http_proxy": "http://127.0.0.1:1",
                                    "NO_PROXY": "wrong.invalid", "no_proxy": "host.docker.internal"})

    def test_download_jobs_quote_proxy_environment(self):
        self.check_direct_download({"http_proxy": "http://127.0.0.1:1",
                                    "no_proxy": "'unused.invalid,$(exit 1),`exit 1`,host.docker.internal"})

    def test_download_jobs_preserve_empty_lowercase_no_proxy(self):
        self.check_http_proxy({"http_proxy": "fixture", "NO_PROXY": "*", "no_proxy": ""})

    def test_download_jobs_ignore_cgi_uppercase_http_proxy(self):
        self.check_direct_download({"HTTP_PROXY": "http://127.0.0.1:1", "REQUEST_METHOD": "GET"})

    def test_download_jobs_trust_configured_ca_bundle(self):
        context, ca_bundle = self.private_ca_server()
        expected = hashlib.sha256(self.fasta.read_bytes()).hexdigest()
        with self.http_sources(tls_context=context) as (base, requests, _payloads):
            self.fasta = f"{base}/source.fa.gz"
            result = self.prepare()
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn("self-signed certificate in certificate chain", result.stdout)
            self.assertIn("--download_ca_bundle", result.stdout)
            self.assertNotIn("retrying", result.stdout)
            self.assertFalse(requests)
            result = self.prepare("--download_ca_bundle", str(ca_bundle),
                                  "--fasta_sha256", expected)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(requests, {"/source.fa.gz": 1})
        manifest = json.loads((self.bundle / "bundle.json").read_text())
        self.assertEqual(manifest["sources"]["fasta"]["sha256"], expected)

    def test_download_jobs_use_ssl_cert_file(self):
        context, ca_bundle = self.private_ca_server()
        environment = dict(os.environ, SSL_CERT_FILE=str(ca_bundle))
        with self.http_sources(tls_context=context) as (base, requests, _payloads):
            self.fasta = f"{base}/source.fa.gz"
            result = self.prepare(environment=environment)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(requests, {"/source.fa.gz": 1})

    def test_download_ca_bundle_preserves_hostname_verification(self):
        context, ca_bundle = self.private_ca_server(hostname="wrong.invalid")
        with self.http_sources(tls_context=context) as (base, requests, _payloads):
            self.fasta = f"{base}/source.fa.gz"
            result = self.prepare("--download_ca_bundle", str(ca_bundle))
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("Hostname mismatch", result.stdout)
        self.assertFalse(requests)
        self.assertFalse((self.bundle / "bundle.json").exists())

    def test_download_ca_bundle_rejects_invalid_pem(self):
        ca_bundle = self.directory / "invalid.pem"
        ca_bundle.write_text("not a certificate\n")
        with self.http_sources() as (base, requests, _payloads):
            self.fasta = f"{base}/source.fa.gz"
            result = self.prepare("--download_ca_bundle", str(ca_bundle))
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("Reference download error", result.stdout)
        self.assertFalse(requests)
        self.assertFalse(list((self.directory / "downloads").glob("*/metadata.json")))

    def test_acquisition_rejects_checksum_mismatch(self):
        result = self.prepare("--fasta_sha256", "0" * 64)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("FASTA checksum mismatch", result.stdout)
        self.assertFalse((self.bundle / "bundle.json").exists())

    def test_retries_interrupted_download_without_committing_partial_bytes(self):
        with self.http_sources(interrupted={"/source.fa.gz": 1}) as (base, requests, payloads):
            self.fasta = f"{base}/source.fa.gz"
            result = self.prepare()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(requests["/source.fa.gz"], 2)
        manifest = json.loads((self.bundle / "bundle.json").read_text())
        self.assertEqual(manifest["sources"]["fasta"]["sha256"],
                         hashlib.sha256(payloads["/source.fa.gz"]).hexdigest())

    def test_concurrent_runs_download_each_asset_once(self):
        store = self.directory / "shared downloads"
        with self.http_sources(delay=8) as (base, requests, _payloads):
            self.fasta = f"{base}/source.fa.gz"
            self.bed = f"{base}/exclusions.bed"
            with ThreadPoolExecutor(max_workers=2) as executor:
                runs = []
                for number in range(2):
                    launch = self.directory / f"launch-{number}"
                    launch.mkdir()
                    runs.append(executor.submit(
                        self.prepare, "--downloads_dir", str(store),
                        "--outdir", str(launch / "bundle"), launch_directory=launch))
                for run in runs:
                    result = run.result(timeout=180)
                    self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(requests, {"/source.fa.gz": 1, "/exclusions.bed": 1})
        self.assertEqual((self.directory / "launch-0/bundle/reference.fa").read_bytes(),
                         (self.directory / "launch-1/bundle/reference.fa").read_bytes())

    def test_dataset_identity_changes_do_not_reuse_another_release(self):
        with self.http_sources() as (base, requests, _payloads):
            self.fasta = f"{base}/source.fa.gz"
            for release in ("v1", "v2"):
                identity = {"dataset": "fixture", "release": release, "assembly": "synthetic"}
                bundle = self.directory / release
                result = self.prepare("--fasta_identity", json.dumps(identity), "--outdir", str(bundle))
                self.assertEqual(result.returncode, 0, result.stdout)
                manifest = json.loads((bundle / "bundle.json").read_text())
                self.assertEqual(manifest["sources"]["fasta"]["identity"], identity)
        self.assertEqual(requests["/source.fa.gz"], 2)
        records = [json.loads(path.read_text()) for path in (self.directory / "downloads").glob("*/metadata.json")]
        self.assertEqual({record["asset"]["identity"]["release"] for record in records}, {"v1", "v2"})

    def test_failed_download_releases_ownership_without_a_completed_entry(self):
        interrupted = {"/source.fa.gz": 3}
        with self.http_sources(interrupted=interrupted) as (base, requests, _payloads):
            self.fasta = f"{base}/source.fa.gz"
            result = self.prepare()
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn("Download failed after 3 attempts", result.stdout)
            self.assertEqual(requests["/source.fa.gz"], 3)
            store = self.directory / "downloads"
            self.assertEqual(list(store.glob("*/metadata.json")), [])
            self.assertEqual(list(store.glob("*/.lock")), [])
            self.assertEqual(list(store.glob("*/.partial-*")), [])
            self.assertFalse(self.bundle.exists())
            interrupted.clear()
            result = self.prepare()
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertEqual(requests["/source.fa.gz"], 4)

    def test_recovers_corrupt_and_incomplete_entries_even_with_resume(self):
        with self.http_sources() as (base, requests, payloads):
            self.fasta = f"{base}/source.fa.gz"
            self.bed = f"{base}/exclusions.bed"
            expected = hashlib.sha256(payloads["/source.fa.gz"]).hexdigest()
            result = self.prepare("--fasta_sha256", expected)
            self.assertEqual(result.returncode, 0, result.stdout)
            records = {}
            for path in (self.directory / "downloads").glob("*/metadata.json"):
                record = json.loads(path.read_text())
                records[record["asset"]["kind"]] = path
            fasta_metadata = records["fasta"]
            record = json.loads(fasta_metadata.read_text())
            source = fasta_metadata.parent / record["generation"] / "source.fa.gz"
            source.write_bytes(b"corrupt source bytes")
            records["exclusions_bed"].write_text("{incomplete metadata")
            result = self.prepare("-resume", "--fasta_sha256", expected,
                                  "--outdir", str(self.directory / "recovered"))
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertEqual(requests, {"/source.fa.gz": 2, "/exclusions.bed": 2})
            # Missing bytes and orphan partial files must not become valid inputs either.
            record = json.loads(fasta_metadata.read_text())
            (fasta_metadata.parent / record["generation"] / "source.fa.gz").unlink()
            records["exclusions_bed"].unlink()
            partial = records["exclusions_bed"].parent / ".partial-interrupted"
            partial.mkdir()
            (partial / "exclusions.bed").write_text("chr1\t0\t20\n")
            result = self.prepare("--fasta_sha256", expected,
                                  "--outdir", str(self.directory / "recovered-missing"))
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertEqual(requests, {"/source.fa.gz": 3, "/exclusions.bed": 3})
        self.assertEqual((self.bundle / "reference.fa").read_bytes(),
                         (self.directory / "recovered-missing/reference.fa").read_bytes())

    def test_uri_and_checksum_changes_cannot_alias_valid_entries(self):
        with self.http_sources() as (base, requests, payloads):
            self.fasta = f"{base}/source.fa.gz"
            result = self.prepare()
            self.assertEqual(result.returncode, 0, result.stdout)
            store = self.directory / "downloads"
            original_metadata = next(store.glob("*/metadata.json"))
            original_record = original_metadata.read_bytes()
            record = json.loads(original_record)
            original_source = original_metadata.parent / record["generation"] / "source.fa.gz"
            result = self.prepare("--fasta_sha256", "0" * 64,
                                  "--outdir", str(self.directory / "bad-checksum"))
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn("checksum mismatch", result.stdout)
            self.assertEqual(requests["/source.fa.gz"], 2)
            self.assertEqual(original_metadata.read_bytes(), original_record)
            self.assertEqual(original_source.read_bytes(), payloads["/source.fa.gz"])
            self.assertEqual(len(list(store.glob("*/metadata.json"))), 1)
            self.assertEqual(list(store.glob("*/.lock")), [])
            expected = hashlib.sha256(payloads["/source.fa.gz"]).hexdigest()
            result = self.prepare("--fasta_sha256", expected,
                                  "--outdir", str(self.directory / "pinned"))
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertEqual(requests["/source.fa.gz"], 3)
            payloads["/other/source.fa.gz"] = gzip.compress(b">chr1\nTTTTTTTTTTTTTTTTTTTT\n>chr2\nAAAAAAAAAAAAAAAA\n")
            self.fasta = f"{base}/other/source.fa.gz"
            result = self.prepare("--outdir", str(self.directory / "different-uri"))
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertEqual(requests["/other/source.fa.gz"], 1)
            self.assertIn("TTTTNNNNTTTTTTTTTTTT", (self.directory / "different-uri/reference.fa").read_text())
            self.assertEqual(len(list(store.glob("*/metadata.json"))), 3)

    def copy_project(self):
        snapshot = self.directory / "pipeline-copy"
        for directory in ("workflows", "modules", "bin", "conf"):
            shutil.copytree(PROJECT / directory, snapshot / directory)
        for name in ("main.nf", "nextflow.config", "modules.json"):
            shutil.copyfile(PROJECT / name, snapshot / name)
        return snapshot

    def test_analysis_only_edits_leave_reference_source_hashes_unchanged(self):
        snapshot = self.copy_project()
        # User paths remain relative to the external launch directory.
        self.fasta = self.fasta.name
        self.bed = self.bed.name
        result = self.prepare(project=snapshot, default_output=True)
        self.assertEqual(result.returncode, 0, result.stdout)
        before = json.loads((self.directory / "reference/bundle.json").read_text())
        for name in ("workflows/oncohawk.nf", "conf/oncohawk.config", "conf/oncohawk_resources.config",
                     "workflows/prepare_knowledge_bundle.nf"):
            with (snapshot / name).open("a") as handle:
                handle.write("\n// Analysis or deferred knowledge revision\n")
        lock_path = snapshot / "modules.json"
        lock = json.loads(lock_path.read_text())
        lock["repos"]["https://github.com/nf-core/modules.git"]["modules"]["nf-core"]["gatk4/mutect2"]["git_sha"] = "analysis-only-revision"
        lock_path.write_text(json.dumps(lock))
        result = self.prepare("--outdir", "revised-reference", project=snapshot)
        self.assertEqual(result.returncode, 0, result.stdout)
        after = json.loads((self.directory / "revised-reference/bundle.json").read_text())
        self.assertEqual(before["workflow"]["source_sha256"], after["workflow"]["source_sha256"])
        self.assertEqual(before["checksums"], after["checksums"])

    def test_downstream_source_changes_reuse_downloads_in_fresh_runs(self):
        snapshot = self.copy_project()
        with self.http_sources() as (base, requests, _payloads):
            self.fasta = f"{base}/source.fa.gz"
            self.bed = f"{base}/exclusions.bed"
            result = self.prepare("--downloads_dir", "stored sources", project=snapshot)
            self.assertEqual(result.returncode, 0, result.stdout)
            changed = ("bin/validate_reference.py", "bin/package_reference.py",
                       "conf/prepare_reference_bundle.config")
            for name in changed:
                with (snapshot / name).open("a") as handle:
                    handle.write("\n# Downstream code revision\n" if name.endswith(".py") else
                                 "\nprocess {\n"
                                 "    withName: ALIGNMENT_FASTA_MASK { ext.args = '' }\n"
                                 "    withName: ALIGNMENT_MAPPER_INDEX { ext.args = '' }\n"
                                 "}\n")
            result = self.prepare("--downloads_dir", "stored sources",
                                  "--outdir", str(self.directory / "revised"), project=snapshot)
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertEqual(requests, {"/source.fa.gz": 1, "/exclusions.bed": 1})
        before = json.loads((self.bundle / "bundle.json").read_text())
        after = json.loads((self.directory / "revised/bundle.json").read_text())
        for name in changed:
            self.assertNotEqual(before["workflow"]["source_sha256"][name],
                                after["workflow"]["source_sha256"][name])
        self.assertEqual(before["checksums"], after["checksums"])
        self.assertTrue((self.directory / "stored sources").is_dir())
        self.assertFalse((self.directory / "downloads").exists())

    def test_records_all_missing_exclusions_contigs(self):
        self.bed.write_text(
            'track name="exclusions"\nchr10_KI270825v1_alt\t0\t188314\tcontamination\n'
            'chr1\t4\t8\nchrMissing\t2\t7\nchrMissing\t8\t10\n'
        )
        result = self.prepare()
        self.assertEqual(result.returncode, 0, result.stdout)
        manifest = json.loads((self.bundle / "bundle.json").read_text())
        self.assertEqual(manifest["omitted_exclusions_bed_entries"], [
            {"line": 2, "contig": "chr10_KI270825v1_alt", "start": 0, "end": 188314,
             "reason": "Contig missing in FASTA"},
            {"line": 4, "contig": "chrMissing", "start": 2, "end": 7,
             "reason": "Contig missing in FASTA"},
            {"line": 5, "contig": "chrMissing", "start": 8, "end": 10,
             "reason": "Contig missing in FASTA"},
        ])
        self.assertIn("ACGTNNNNACGTACGTACGT", (self.bundle / "reference.fa").read_text())
        self.assertIsNone(manifest["sources"]["fasta"]["verified_checksum"])

    def test_accepts_exclusions_with_only_missing_contigs(self):
        self.bed.write_text("chrMissing\t0\t5\n")
        result = self.prepare()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual((self.bundle / "reference.fa").read_text(),
                         ">chr1\nACGTACGTACGTACGTACGT\n>chr2\nTTTTCCCCAAAAGGGG\n")
        manifest = json.loads((self.bundle / "bundle.json").read_text())
        self.assertEqual(manifest["omitted_exclusions_bed_entries"], [
            {"line": 1, "contig": "chrMissing", "start": 0, "end": 5,
             "reason": "Contig missing in FASTA"},
        ])

    def test_accepts_uncompressed_reference_without_changing_input(self):
        original = gzip.decompress(self.fasta.read_bytes())
        self.fasta = self.directory / "reference.fa"
        self.fasta.write_bytes(original)
        result = self.prepare()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assert_reference_labels("reference.fa", compressed=False)
        self.assertEqual(self.fasta.read_bytes(), original)
        self.assertFalse((self.directory / "downloads").exists())
        self.assertIn("ACGTNNNNACGTACGTACGT", (self.bundle / "reference.fa").read_text())

    def test_does_not_overwrite_existing_output(self):
        self.bundle.mkdir()
        sentinel = self.bundle / "bundle.json"
        sentinel.write_text("existing bundle")
        result = self.prepare()
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("output directory already exists", result.stdout)
        self.assertEqual(sentinel.read_text(), "existing bundle")

    def test_rejects_empty_fasta_name_clearly(self):
        with gzip.open(self.fasta, "wt") as handle:
            handle.write(">   \nACGT\n")
        result = self.prepare()
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("FASTA line 1: missing sequence name", result.stdout)
        self.assertFalse((self.bundle / "bundle.json").exists())


if __name__ == "__main__":
    unittest.main()
