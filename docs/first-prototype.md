# Milestone 1 · From paired reads to exon depth

[GitHub issue #1](https://github.com/micknudsen/oncohawk/issues/1) contains
the specification. The checks below form one end-to-end acceptance test.

The first prototype runs [three independent gwflow workflows](adr/0001-independent-workflows.md)
with real bioinformatics tools and one synthetic preset. The expected
result is **2× depth at every base of the selected exon**, with four
overlapping reads still present in the sample BAM.

## Test inputs

Keep a small synthetic reference and matching annotation in the repository.
Choose one exon of a versioned transcript, for example exon 2 of
`TEST_TX.1`. Record the expected BED interval and per-base depth
independently of the programs that produce the outputs.

List `S1` once in `samples.tsv` with the test preset in `presets`.
Supply one paired FASTQ input per row in [`inputs.tsv`](adr/0011-start-from-unaligned-paired-end-reads.md#sample-and-input-sheets).

| Sample | Library | Flow cell | Lane |
| --- | --- | --- | --- |
| S1 | A | FC01 | 1 |
| S1 | A | FC01 | 2 |
| S1 | A | FC02 | 1 |
| S1 | B | FC02 | 1 |

Give each row one uniquely named pair with the same fragment endpoints
and orientation as the other three. One mate of each pair spans the
entire target exon. Its partner and all other reads lie outside the exon.

## Workflow acceptance checks

- [ ] **Prepare reference bundle.** Build the reference and alignment
  indexes. Repeat preparation and verify reuse of the unchanged bundle.
- [ ] **Prepare knowledge bundle.** Resolve the human-readable exon
  definition against the prepared reference. Compare the BED interval
  with the expected coordinates. Verify reuse on a second preparation
  and confirm the analysis images are available locally.
- [ ] **Run Oncohawk offline.** Use both prepared bundles and the two
  input sheets. Apply the [agreed input checks](adr/0010-validate-the-whole-batch-before-submission.md#first-prototype),
  process and align the reads, then mark duplicates per library.
  Retain the coordinate-sorted BAM and BAI. Analysis must perform
  [no downloads](adr/0008-keep-downloads-in-bundle-preparation.md).

## Result checks

- [ ] **Full BAM.** Verify the read groups and duplicate flags on both
  mates of all four matching pairs. Two of the three pairs from A must
  be marked. Any one may remain unmarked. The pair from B must be unmarked.
- [ ] **Exon depth.** Exclude [duplicate-marked reads](adr/0012-mark-duplicates-per-library.md#exon-depth-in-the-first-prototype).
  Check every target base for one contribution from A and one from B.
- [ ] **Cleanup and reuse.** After routine cleanup, query the exon through
  the [retained index](adr/0013-retain-the-alignment-and-index.md#first-prototype)
  with duplicate reads included. Expect exactly the four overlapping reads,
  two marked. Verify that an unchanged run reuses the alignment attempt.

Variant calling, a sample-level QC gatekeeper, and the storage format for
real whole-genome samples remain outside this milestone.
