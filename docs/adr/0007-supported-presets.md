# Support release-supplied knowledge definitions and reference presets

## Selecting bundles for analysis

The operator lists one or more distinct analysis presets for each sample
on a single [sample sheet row](0011-start-from-unaligned-paired-end-reads.md#sample-and-input-sheets).
For example, when the diagnosis is uncertain, `aml,mds` requests two
analyses of the same specimen. Selecting a preset does not establish a
diagnosis. Each sample and preset combination has its own analysis scope,
results, and report. The two knowledge definitions remain separate.

The installed release maps each requested preset to the exact
[bundle identities](0002-reuse-bundles-across-releases.md) and locates both
bundles under the configured bundle directory. Samples share identical
bundles and local SIFs. If a required bundle is missing or incompatible,
analysis identifies the problem and stops without substituting another version.

## Sharing work across analyses of one sample

List the sequencing inputs once. Share processing steps when their inputs,
tools, and settings match. For example, `aml` and `mds` can use one indexed,
duplicate-marked alignment when both use the same reads, reference bundle,
and processing configuration. Sharing a reference alone is insufficient
if the alignment settings differ. Each analysis uses its own knowledge
bundle to select targets and interpret results.

## Selecting bundles for preparation

All four workflows use the same analysis preset names. Each preparation
workflow accepts one or more presets. Both bundle preparation workflows
process each distinct bundle identity once per invocation.
Reference preparation builds or reuses each
[shared reference bundle](0002-reuse-bundles-across-releases.md#sharing-a-reference-across-analysis-presets)
once even when several presets require it. Knowledge preparation requires
the exact reference for each preset and builds or reuses the corresponding
knowledge bundles.

[Analysis image preparation](0015-separate-preparation-of-analysis-images.md)
uses the installed presets to stage each distinct analysis image once per
invocation. Administrators can prepare images for several presets together
before analysts select the appropriate presets for each sample.

## Knowledge definitions

Initially, Oncohawk supports only the knowledge definitions supplied with
the release in use. Laboratories can prepare bundles locally from these
definitions and propose changes through the project's pull request and
testing process. This keeps the analysis scope of each supported preset
consistent with the documentation linked from sample reports.

## Reference presets

Initially, Oncohawk supports only reference presets supplied with the release
in use. Each preset specifies the exact resources, versions, and expected
checksums. Reference preparation verifies local copies and new downloads
against those checksums so laboratories can reuse identical files while
keeping the reference inputs consistent across sites.
