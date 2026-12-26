"""Verify the synthetic reference sources before any indexing."""

import hashlib
from pathlib import Path

from gwflow import Task, shell, task_template

SOURCES = {
    "synthetic-v1.fa": "3b371c2ec95e2a2746d570457e2664ece431aebc1fa12d26db988fb3f5966338",
    "synthetic-v1.gtf": "33a8c758a871ba977d3b0191d89109a9e198d8d215b706582f0e2d53adce4012",
}


@task_template
def verify_sources(sources):
    task = Task(inputs=list(sources.values()))
    for index, (name, source) in enumerate(sources.items()):
        digest = SOURCES[name]
        check = task.target(f"verify_{index}", inputs=[source], outputs=[name])
        check << shell(
            "cp {source} {copy} && "
            f"echo '{digest}  {name}' | sha256sum --check",
            source=source,
            copy=check.output(name),
        )
        task.retain(name, source=check.output(name), path=name)
    return task


def prepare_reference(gwf, directory):
    # Check before gwflow considers reuse, even if a source kept its size and
    # mtime. The job checks the copied bytes again before they can be retained.
    sources = {}
    for name, digest in SOURCES.items():
        path = Path(directory) / name
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise SystemExit(f"Source checksum mismatch for {path}")
        sources[name] = str(path)
    gwf.task(verify_sources(sources), result_dir="verified-sources")
