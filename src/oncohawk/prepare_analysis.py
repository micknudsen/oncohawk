"""Prepare the local images required for offline sample analysis."""

import json
from pathlib import Path
import shlex
import sys

from gwflow import Task, task_template

from oncohawk.downloads import preparation_store
from oncohawk.images import RECIPES, image_path, pin, stage_images, verify_sif


def report_images(downloads):
    """Confirm the worker sees the pinned files in shared storage."""
    digests = {}
    for tool in RECIPES:
        digest = pin(tool)["sha256"]
        verify_sif(image_path(downloads, tool), digest)
        digests[tool] = digest
    Path("report.json").write_text(json.dumps(digests, indent=2) + "\n")


@task_template
def check_images(downloads):
    inputs = [str(image_path(downloads, tool)) for tool in RECIPES]
    task = Task(inputs=inputs)
    target = task.target("verify", inputs=inputs, outputs=["report.json"])
    target << shlex.join([sys.executable, "-m", "oncohawk.prepare_analysis", str(downloads)])
    task.retain("report", source=target.output("report.json"), path="report.json")
    return task


def prepare_analysis(gwf, directory):
    try:
        downloads = preparation_store(gwf, directory)
        # A reusable worker report cannot guarantee the shared store is intact.
        stage_images(downloads)
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from error
    gwf.task(check_images(downloads), result_dir="images")


if __name__ == "__main__":
    report_images(Path(sys.argv[1]))
