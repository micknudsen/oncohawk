"""Validate the batch, align each sample, and report depth over the resolved exon."""

from pathlib import Path

from gwflow import Workflow

from oncohawk.alignment import analyze

gwf = Workflow()
analyze(gwf, Path(__file__).resolve().parents[1])
