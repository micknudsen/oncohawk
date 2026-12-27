"""Stage the installed test preset's images for offline analysis."""

from pathlib import Path

from gwflow import Workflow

from oncohawk.prepare_analysis import prepare_analysis

gwf = Workflow()
prepare_analysis(gwf, Path(__file__).resolve().parents[1])
