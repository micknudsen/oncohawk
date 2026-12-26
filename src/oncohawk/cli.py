"""Stage the installed example outside the package."""

import argparse
from pathlib import Path
import shutil


def main():
    parser = argparse.ArgumentParser(prog="oncohawk")
    commands = parser.add_subparsers(required=True)
    stage = commands.add_parser("stage", help="copy the synthetic example to a new directory")
    stage.add_argument("preset", choices=["test"])
    stage.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        shutil.copytree(
            Path(__file__).parent / "data" / args.preset,
            args.directory,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
    except OSError as error:
        parser.error(str(error))
