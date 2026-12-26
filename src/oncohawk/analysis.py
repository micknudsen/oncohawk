"""Validate the entire synthetic batch before creating analysis tasks."""

from collections import defaultdict
import os
import re

from oncohawk.bundles import identity, readable_file, regular_file_stat
from oncohawk.downloads import store_root
from oncohawk.images import RECIPES, image_path, pin, verify_sif
from oncohawk.knowledge import knowledge_errors, knowledge_plan
from oncohawk.reference import reference_errors, reference_plan

ADAPTERS = {"test-v1": ("ACGTACGT", "TGCATGCA")}
GROUP = ("sample", "library", "flowcell", "lane")


def sheet(path, columns, errors):
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as error:
        errors.append(f"{path}: {error}")
        return
    header = lines[0].split("\t") if lines else []
    if sorted(header) != sorted(columns):
        errors.append(f"{path}:1: expected columns {', '.join(columns)}")
    if len(lines) < 2:
        errors.append(f"{path}: no data rows")
    for number, line in enumerate(lines[1:], 2):
        fields = line.split("\t")
        row = dict(zip(header, fields))
        where = f"{path}:{number} [{row.get('sample') or '?'}]"
        if len(fields) != len(header):
            errors.append(f"{where}: expected {len(header)} fields")
        for column in columns:
            if not row.get(column, "").strip():
                errors.append(f"{where} {column}: required")
                row[column] = ""
        yield where, row


def check_inputs(path, errors):
    inputs = defaultdict(list)
    groups = defaultdict(list)
    files = defaultdict(list)
    for where, row in sheet(path, (*GROUP, "r1", "r2", "adapters"), errors):
        if row["sample"]:
            inputs[row["sample"]].append((where, row))
        group = tuple(row[key] for key in GROUP)
        if all(group):
            groups[group].append(where)
        choice = row["adapters"]
        if choice == "none":
            row["adapters"] = None
        elif choice in ADAPTERS:
            row["adapters"] = ADAPTERS[choice]
        elif re.fullmatch(r"[ACGTNacgtn]+\+[ACGTNacgtn]+", choice):
            row["adapters"] = choice.upper().split("+")
        elif choice:
            errors.append(f"{where} adapters: invalid choice {choice!r}")

        for column in ("r1", "r2"):
            if not row[column]:
                continue
            read = path.parent / row[column]
            row[column] = str(read)
            try:
                info = regular_file_stat(read)
                files[info.st_dev, info.st_ino].append((where, column, read))
                with read.open("rb"):
                    pass  # Keep the identity even when opening fails.
            except (OSError, ValueError) as error:
                errors.append(f"{where} {column}: {read}: {error}")

    for group, locations in groups.items():
        if len(locations) > 1:
            errors.extend(f"{where} {','.join(GROUP)}: repeated read group {group}"
                          for where in locations)
    for locations in files.values():
        if len(locations) > 1:
            errors.extend(f"{where} {column}: repeated FASTQ {read}"
                          for where, column, read in locations)
    return inputs


def check_sheets(directory, errors):
    samples = defaultdict(list)
    for where, row in sheet(directory / "samples.tsv", ("sample", "presets"), errors):
        if row["sample"]:
            samples[row["sample"]].append(where)
        seen = set()
        for name in row["presets"].split(","):
            if not name.strip():
                errors.append(f"{where} presets: blank preset")
            elif name != "test":
                errors.append(f"{where} presets: unknown preset {name!r}")
            if name in seen:
                errors.append(f"{where} presets: repeated preset {name!r}")
            seen.add(name)

    inputs = check_inputs(directory / "inputs.tsv", errors)
    for sample, locations in samples.items():
        for where in locations:
            if len(locations) > 1:
                errors.append(f"{where} sample: duplicate sample")
            if sample not in inputs:
                errors.append(f"{where} sample: missing from inputs.tsv")
    for sample, locations in inputs.items():
        if sample not in samples:
            errors.extend(f"{where} sample: missing from samples.tsv" for where, _ in locations)

    return samples, {sample: [row for _, row in pairs] for sample, pairs in inputs.items()}


def check_resources(directory):
    errors = []
    setting = os.environ.get("ONCOHAWK_VERIFY_CHECKSUMS", "0")
    if setting not in ("0", "1"):
        errors.append("ONCOHAWK_VERIFY_CHECKSUMS must be 0 or 1")
    full = setting == "1"
    reference = reference_plan()
    knowledge = knowledge_plan()
    bundles = directory / "bundles"
    errors.extend(reference_errors(bundles / "reference" / identity(reference),
                                   reference, full=full))
    errors.extend(knowledge_errors(bundles / "knowledge" / identity(knowledge),
                                   knowledge, full=full))

    try:
        downloads = store_root(directory)
    except (OSError, ValueError, RuntimeError) as error:
        # Path.resolve raises RuntimeError for symlink loops on Python 3.12.
        return [*errors, str(error)]
    for tool in RECIPES:
        try:
            path = image_path(downloads, tool)
            if path.is_symlink() or path.parent.is_symlink():
                raise ValueError(f"Unexpected SIF symlink: {path}")
            readable_file(path)
            if full:
                verify_sif(path, pin(tool)["sha256"])
        except (OSError, ValueError) as error:
            errors.append(f"{tool}: {error}")
    return errors


def validate_batch(directory):
    errors = []
    samples, inputs = check_sheets(directory, errors)
    affected = ", ".join(samples)
    for problem in check_resources(directory):
        errors.append(f"test [{affected}]: {problem}")
    if errors:
        raise SystemExit("Batch validation failed:\n" + "\n".join(errors))
    return inputs
