"""Exercise CI image selection offline with simulated GHCR and Apptainer."""

import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from scripts.images import lookup, prepare


def missing():
    return HTTPError("https://ghcr.io", 404, "missing", {},
                     io.BytesIO(b'{"errors":[{"code":"MANIFEST_UNKNOWN"}]}'))


@patch.dict(os.environ, GITHUB_EVENT_NAME="pull_request", GITHUB_REF="refs/pull/42/merge")
class ImageSelectionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.recipes = Path(temp.name) / "images"
        shutil.copytree("images", self.recipes)
        http = patch("urllib.request.OpenerDirector.open")
        self.registry = http.start()
        self.addCleanup(http.stop)

    def miss(self, tool):
        self.registry.side_effect = missing()
        return lookup(self.recipes, tool)

    @patch("subprocess.run")
    def test_only_a_changed_recipe_needs_a_new_build(self, run):
        run.side_effect = self.apptainer
        artifacts = {}

        def candidate(tool):
            plan = self.miss(tool)
            key = plan["cache_key"]
            restored = ""
            if key in artifacts:
                self.files = artifacts[key]
                restored = key
            result = prepare(self.recipes, tool, self.recipes.parent / key, plan, restored)
            artifacts[key] = self.files
            return result["source"]

        tools = ("bwa", "samtools", "cutadapt")
        self.assertRegex(self.miss("bwa")["cache_key"], r"^sif-pr-42-bwa-[a-f0-9]{64}$")
        self.assertEqual(list(map(candidate, tools)), ["build", "build", "build"])
        (self.recipes.parent / "pyproject.toml").write_text('version = "1.2.3"')
        (self.recipes / "bwa/check.sh").chmod(0o600)
        self.assertEqual(list(map(candidate, tools)), ["cache", "cache", "cache"])
        with (self.recipes / "bwa/conda.lock").open("a") as out:
            out.write("# lock update\n")
        self.assertEqual(list(map(candidate, tools)), ["build", "cache", "cache"])

    def publish(self, layer):
        body = json.dumps({"schemaVersion": 2, "layers": [
            {"mediaType": "application/vnd.sylabs.sif.layer.v1.sif",
             "digest": "sha256:" + layer, "size": 123}
        ]}).encode()
        digest = "sha256:" + hashlib.sha256(body).hexdigest()
        response = io.BytesIO(body)
        response.status = 200
        response.headers = {"Docker-Content-Digest": digest,
                            "Content-Type": "application/vnd.oci.image.manifest.v1+json"}
        self.registry.return_value = response
        self.registry.side_effect = None
        return "oras://ghcr.io/micknudsen/oncohawk@" + digest

    @patch("subprocess.run")
    def test_published_hit_selects_immutable_digest_and_disables_cache(self, run):
        run.side_effect = self.apptainer
        prepare(self.recipes, "samtools", self.recipes.parent / "build", self.miss("samtools"), "")
        layer = hashlib.sha256(b"test SIF").hexdigest()
        self.ref = self.publish(layer)
        plan = lookup(self.recipes, "samtools")
        self.assertEqual(plan["cache_key"], "")
        record = prepare(self.recipes, "samtools", self.recipes.parent / "pull", plan, "")
        self.assertEqual(record["ref"], self.ref)
        self.assertEqual(record["sha256"], layer)
        self.assertEqual(record["source"], "published")

        self.ref = self.publish("a" * 64)
        with self.assertRaisesRegex(ValueError, "checksum"):
            prepare(self.recipes, "samtools", self.recipes.parent / "bad",
                    lookup(self.recipes, "samtools"), "")

    def test_registry_manifest_digest_must_match(self):
        self.publish("a" * 64)
        self.registry.return_value.headers["Docker-Content-Digest"] = "sha256:" + "0" * 64
        with self.assertRaisesRegex(ValueError, "digest"):
            lookup(self.recipes, "cutadapt")

    def test_denial_and_malformed_miss_never_allow_build_or_cache(self):
        for code, body in [(403, b"denied"), (404, b'{"errors":[{"code":"DENIED"}]}')]:
            self.registry.side_effect = HTTPError("https://ghcr.io", code, "", {}, io.BytesIO(body))
            with self.assertRaises(HTTPError):
                lookup(self.recipes, "bwa")

    def test_pr_cache_is_never_available_to_a_push_or_release(self):
        for event, ref in [("push", "refs/heads/master"), ("push", "refs/tags/v1.0"),
                           ("workflow_dispatch", "refs/pull/42/merge")]:
            with patch.dict(os.environ, GITHUB_EVENT_NAME=event, GITHUB_REF=ref):
                self.assertEqual(self.miss("bwa")["cache_key"], "")

    def test_unpinned_recipe_cannot_be_selected(self):
        definition = self.recipes / "Apptainer.def"
        definition.write_text("Bootstrap: docker\nFrom: mambaorg/micromamba:latest\n")
        with self.assertRaisesRegex(ValueError, "base"):
            self.miss("bwa")

    def test_build_then_exact_pr_cache_hit_and_refuse_changed_bytes(self):
        plan = self.miss("bwa")
        output = self.recipes.parent / "output"
        with patch("subprocess.run", side_effect=self.apptainer):
            built = prepare(self.recipes, "bwa", output, plan, "")
            self.assertEqual(built["source"], "build")
            cached = prepare(self.recipes, "bwa", output, plan, plan["cache_key"])
            self.assertEqual(cached["source"], "cache")
            self.assertEqual(cached["sha256"], built["sha256"])
            with patch.dict(os.environ, GITHUB_REF="refs/pull/43/merge"):
                with self.assertRaisesRegex(ValueError, "cache"):
                    prepare(self.recipes, "bwa", output, self.miss("bwa"), plan["cache_key"])
            self.files["check.sh"] = b"exit 0"
            with self.assertRaisesRegex(ValueError, "check.sh"):
                prepare(self.recipes, "bwa", output, plan, plan["cache_key"])
            (output / "image.sif").write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "checksum"):
                prepare(self.recipes, "bwa", output, plan, plan["cache_key"])

    def apptainer(self, args, **kwargs):
        """Stand in for Linux-only Apptainer in the offline policy suite."""
        if "pull" in args:
            self.assertEqual(args[-1], self.ref)
            args[-2].write_bytes(b"test SIF")
            return
        if "build" in args:
            work = Path(kwargs["cwd"])
            self.files = {p.name: p.read_bytes() for p in work.iterdir()}
            args[-2].write_bytes(b"test SIF")
            return
        if "test" in args:
            return
        if "inspect" in args:
            data = self.files["Apptainer.def"]
        elif "cat" in args:
            data = self.files[Path(args[-1]).name]
        elif "sh" in args:
            entries = self.files["conda.lock"].decode().splitlines()
            data = b""
            for entry in entries:
                if entry.startswith("https:"):
                    name, sha = entry.split("/")[-1].split("#")
                    data += json.dumps({"fn": name, "sha256": sha}).encode() + b"\0"
        else:
            self.fail(args)
        return subprocess.CompletedProcess(args, 0, stdout=data)
