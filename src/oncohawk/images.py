"""Use the local SIFs qualified by scripts/images.py."""

import hashlib
import json

RECIPES = {
    "bwa": "3c9982a294720b75e11cc810048d59b3bf923da08a48746120ff3d628c578a2a",
    "samtools": "73b07d13db2cc8db3e9c9da85c371300e21b3bcf286099e20cf915aa4033dc25",
}


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verified_image(directory, tool):
    record = json.loads((directory / tool / "image.json").read_text())
    path = directory / tool / "image.sif"
    if (not isinstance(record, dict) or record.get("tool") != tool
            or record.get("fingerprint") != RECIPES[tool]):
        raise ValueError(f"{path}: expected the installed {tool} recipe")
    if not path.is_file() or checksum(path) != record.get("sha256"):
        raise ValueError(f"{path}: SIF checksum mismatch")
    return path
