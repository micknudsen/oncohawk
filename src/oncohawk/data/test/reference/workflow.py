"""Run reference preparation in this directory with gwflow."""

from pathlib import Path

from gwflow import Workflow

from oncohawk.reference import prepare_reference

gwf = Workflow()
prepare_reference(gwf, Path(__file__).resolve().parents[1])
