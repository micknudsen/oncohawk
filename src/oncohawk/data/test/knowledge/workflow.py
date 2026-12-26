"""Resolve the installed test preset against its prepared reference."""

from pathlib import Path

from gwflow import Workflow

from oncohawk.knowledge import prepare_knowledge

gwf = Workflow()
prepare_knowledge(gwf, Path(__file__).resolve().parents[1])
