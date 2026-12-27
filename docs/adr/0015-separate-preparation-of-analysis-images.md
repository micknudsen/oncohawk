# Prepare analysis images independently of both bundles

Resolving an exon against a verified reference uses Python. When
`prepare_knowledge` also stages the analysis images, a missing Cutadapt
image can prevent publication of the knowledge bundle. Restoring that one
image requires another full reference check, even if both bundles are
complete.

## Separate responsibilities

Add `prepare_analysis` as a fourth gwflow workflow in the same Conda
package, with its own working directory and execution history. An
administrator can run it before either bundle exists. It needs only the
installed analysis presets, the download directory, and sources for
missing images. It requires no bundles, staged resource files, sample
sheets, input sheets, or FASTQ files.

- `prepare_reference` stages the images it needs for indexing independently
  of `prepare_analysis`. For the `test` preset, these are BWA and SAMtools.
- `prepare_knowledge` verifies the exact reference bundle and resolves the
  knowledge definition against it. It neither checks nor retrieves SIFs.
- `prepare_analysis` stages each distinct SIF required for sample analysis
  across the selected presets. For `test`, these are BWA, SAMtools, and
  Cutadapt.
- Sample analysis uses local bundles and images exclusively. A missing
  image stops status, dry-run, or run without triggering retrieval.

## Reuse and recovery

Both workflows that stage images use the existing
[shared download directory and locks](0008-keep-downloads-in-bundle-preparation.md#concurrent-downloads).
On every invocation, even after a successful gwflow attempt,
`prepare_analysis` verifies each SIF's SHA-256 checksum and embedded recipe
fingerprint against the installed release. Reuse verified copies, fetch
only missing images, and stop on a damaged copy without overwriting it.

Administrators must run a separate preparation step. They can restore
Cutadapt without reading or changing either bundle. The split preserves
[bundle identities](0002-reuse-bundles-across-releases.md), analysis reuse
rules, image pins, recipes, sources, and publication policy.

## Earlier decisions

This decision supersedes the three-workflow design in
[ADR 0001](0001-independent-workflows.md) and extends preset selection in
[ADR 0007](0007-supported-presets.md) to image preparation. It supersedes
the assignment of analysis image downloads to bundle preparation in
[ADR 0004](0004-distribute-native-apptainer-images.md) and specifically to
knowledge preparation in [ADR 0008](0008-keep-downloads-in-bundle-preparation.md).
