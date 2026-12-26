"""Use native SIFs pinned when the package was built."""

import os
from pathlib import Path
import re
import shutil
import subprocess

from oncohawk.bundles import read_json
from oncohawk.downloads import checksum, fetch, install, mirror_url

RECIPES = {
    "cutadapt": "d2b92f8a8db274a8f70089c97c7c954b8746c758dc880f58abf52814c676c69c",
    "bwa": "3c9982a294720b75e11cc810048d59b3bf923da08a48746120ff3d628c578a2a",
    "samtools": "73b07d13db2cc8db3e9c9da85c371300e21b3bcf286099e20cf915aa4033dc25",
}


def image_record(path, tool):
    try:
        record = read_json(path)
    except ValueError as error:
        raise ValueError(f"{path}: cannot verify SIF checksum: {error}") from error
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


def pin(tool):
    return image_record(Path(__file__).parent / "data" / f"{tool}.json", tool)


def image_path(root, tool):
    return root / pin(tool)["sha256"] / "image.sif"


def retrieve_sif(path, record, local):
    tool = record["tool"]
    if local is not None:
        shutil.copyfile(local, path)
    elif url := mirror_url(f"{tool}/image.sif"):
        fetch(url, path)
    elif ref := record.get("ref"):
        if not re.fullmatch(r"oras://ghcr\.io/micknudsen/oncohawk@sha256:[a-f0-9]{64}", ref):
            raise ValueError(f"Expected immutable {tool} registry digest")
        try:
            subprocess.run(["apptainer", "pull", "--disable-cache", path, ref], check=True)
        except subprocess.CalledProcessError as error:
            raise ValueError(f"Cannot retrieve {tool} SIF from {ref}") from error
    else:
        raise ValueError(f"Missing {tool} SIF. Set ONCOHAWK_IMAGES or ONCOHAWK_MIRROR")


def local_sif(record):
    supply = os.environ.get("ONCOHAWK_IMAGES")
    if not supply:
        return None
    tool = record["tool"]
    directory = Path(supply) / tool
    metadata = directory / "image.json"
    if metadata.exists() and image_record(metadata, tool)["sha256"] != record["sha256"]:
        raise ValueError(f"{metadata}: expected the installed recipe and SIF digest")
    supplied = directory / "image.sif"
    if supplied.exists() or supplied.is_symlink():
        verify_sif(supplied, record["sha256"])
        return supplied
    return None


def stage_image(root, tool):
    record = pin(tool)
    local = local_sif(record)

    def verify(path):
        verify_sif(path, record["sha256"])
        verify_recipe(path, tool)

    install(root, record["sha256"], "image.sif",
            lambda path: retrieve_sif(path, record, local), verify)


def stage_images(root, tools=RECIPES):
    for tool in tools:
        stage_image(root, tool)
