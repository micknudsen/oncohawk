# Distribute four independent workflows in one Conda package

Oncohawk packages reference preparation, knowledge preparation,
[analysis image preparation](0015-separate-preparation-of-analysis-images.md),
and sample analysis together. Each workflow has its own working directory,
execution history, and gwflow state so administrators can prepare shared
bundles and images independently of sample runs. Analysis stops if either
bundle is missing or incompatible and never starts a preparation workflow.

## Keep workflow code self-contained

Oncohawk defines, tests, and releases all four workflows and their tasks
in this repository, including alignment and duplicate marking. It uses
gwflow as the execution engine and runs the [pinned bioinformatics tools](0003-group-tools-in-independently-pinned-images.md)
directly, without depending on other gwflow workflow packages. This keeps
changes to preprocessing and input requirements under Oncohawk's release
process.
