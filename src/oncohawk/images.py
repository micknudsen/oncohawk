"""Use the local SIFs qualified by scripts/images.py."""

import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from oncohawk.bundles import read_json

RECIPES = {
    "cutadapt": "d2b92f8a8db274a8f70089c97c7c954b8746c758dc880f58abf52814c676c69c",
    "bwa": "3c9982a294720b75e11cc810048d59b3bf923da08a48746120ff3d628c578a2a",
    "samtools": "73b07d13db2cc8db3e9c9da85c371300e21b3bcf286099e20cf915aa4033dc25",
}


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def image_record(path, tool):
    record = read_json(path)
    if (not isinstance(record, dict) or record.get("tool") != tool
            or record.get("fingerprint") != RECIPES[tool]
            or not isinstance(record.get("sha256"), str)
            or not re.fullmatch(r"[a-f0-9]{64}", record["sha256"])):
        raise ValueError(f"{path}: expected the installed {tool} recipe and SIF digest")
    return record


def verify_sif(path, digest):
    if not path.is_file() or checksum(path) != digest:
        raise ValueError(f"{path}: SIF checksum mismatch")


def verify_recipe(path, tool):
    command = ["apptainer", "exec", "--cleanenv", path, "cat", "/opt/fingerprint"]
    try:
        fingerprint = subprocess.check_output(command)
    except subprocess.CalledProcessError as error:
        raise ValueError(f"{path}: cannot read embedded recipe") from error
    if fingerprint != RECIPES[tool].encode():
        raise ValueError(f"{path}: embedded recipe mismatch")


def verified_image(directory, tool):
    record = image_record(directory / tool / "image.json", tool)
    path = directory / tool / "image.sif"
    verify_sif(path, record["sha256"])
    return path


def stage_sif(directory, record, source):
    digest = record["sha256"]
    tool = record["tool"]
    path = directory / digest / "image.sif"
    with (directory / f".{digest}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.is_symlink() or path.parent.is_symlink():
            raise ValueError(f"Expected a local SIF: {path}")
        if path.exists():
            verify_sif(path, digest)
            verify_recipe(path, tool)
            return
        if not source:
            raise ValueError(f"Missing {tool} SIF at {path}. Set ONCOHAWK_IMAGES")
        path.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=directory) as work:
            staged = Path(work) / "image.sif"
            shutil.copyfile(source / "image.sif", staged)
            verify_sif(staged, digest)
            verify_recipe(staged, tool)
            staged.rename(path)


def stage_images(directory):
    """Keep local SIFs by checksum and their trusted records by recipe."""
    directory.mkdir(exist_ok=True)
    supply = os.environ.get("ONCOHAWK_IMAGES")
    for tool, recipe in RECIPES.items():
        catalog = directory / f"{recipe}.json"
        source = Path(supply) / tool if supply else None
        supplied = source and (source / "image.json").is_file()
        if not supplied and not catalog.is_file():
            raise ValueError(f"Missing {tool} image record. Set ONCOHAWK_IMAGES")
        record = image_record(source / "image.json" if supplied else catalog, tool)
        stage_sif(directory, record, source if supplied else None)
        if not catalog.exists() or image_record(catalog, tool) != record:
            with tempfile.TemporaryDirectory(dir=directory) as work:
                staged = Path(work) / "image.json"
                staged.write_text(json.dumps(record, indent=2) + "\n")
                staged.replace(catalog)
