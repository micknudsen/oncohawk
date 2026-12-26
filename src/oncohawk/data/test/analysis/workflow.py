"""Check the staged test batch before submitting any work."""

from pathlib import Path

from gwflow import Workflow

from oncohawk.analysis import validate_batch

gwf = Workflow()
validate_batch(Path(__file__).resolve().parents[1])
