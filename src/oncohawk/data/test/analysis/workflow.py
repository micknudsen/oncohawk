"""Align each sample after checking the whole staged batch."""

from pathlib import Path

from gwflow import Workflow

from oncohawk.alignment import analyze

gwf = Workflow()
analyze(gwf, Path(__file__).resolve().parents[1])
