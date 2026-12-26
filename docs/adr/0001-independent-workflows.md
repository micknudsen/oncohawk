# Distribute three independent workflows in one Conda package

Oncohawk ships reference preparation, knowledge preparation, and tumor analysis
in one Conda package. Each workflow has its own working directory, execution
history, and gwflow state so administrators can prepare shared bundles
independently of sample runs. Analysis stops if either bundle is missing or
incompatible and never starts bundle preparation.

## Keep workflow code self-contained

Oncohawk defines, tests, and releases all three workflows and their tasks
in this repository, including alignment and duplicate marking. It uses
gwflow as the execution engine and runs the [pinned bioinformatics tools](0003-group-tools-in-independently-pinned-images.md)
directly, without depending on other gwflow workflow packages. This keeps
changes to preprocessing and input requirements under Oncohawk's release
process.
