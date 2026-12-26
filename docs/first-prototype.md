# Milestone 1 · From paired reads to exon depth

[GitHub issue #1](https://github.com/micknudsen/oncohawk/issues/1) contains
the specification. The checks below form one end-to-end acceptance test.

The first prototype runs [three independent gwflow workflows](adr/0001-independent-workflows.md)
with real bioinformatics tools and one synthetic preset. The expected
result is **2× depth at every base of the selected exon**, with four
overlapping reads still present in the sample BAM.

## Build and check the package

The current prototype stops after verifying the reference sources. Indexing,
knowledge preparation, and sample analysis are still pending. The expectations
below describe the full milestone.

Use Linux x86-64, Bash, Git, GNU coreutils, and Conda. From the repository
root, build **committed HEAD** and run the same installed example as CI.

```sh
conda create -y -n oncohawk-build --override-channels -c conda-forge python=3.12 conda-build
conda activate oncohawk-build
work=$(mktemp -d)
bash scripts/check-package.sh "$work/qualification"
```

[The check](../scripts/check-package.sh) builds one local Conda package
and verifies its SHA-256 against the installed package in each fresh
environment. It runs [one acceptance test](../tests/acceptance.py) outside
the checkout with gwflow 1.2.0 and the latest stable 1.x version from
MOMA-AUH. Both environments use Python 3.12. Find the Git revision,
package checksum, explicit Conda environment files, and logs in
`$work/qualification`. CI uploads these files and the package together.

## Run the installed example by hand

Use the environment from the latest-version check. Choose a new destination
for each example. Staging refuses to overwrite an existing directory.

```sh
conda activate "$work/qualification/latest"
cd "$work"
oncohawk stage test example
cd example/reference
gwflow config set backend local
gwflow workers -n 2 --max-memory 2g
```

Keep the workers running. In a second terminal, activate the same environment
and enter the same `example/reference` directory. Run the following commands.

```sh
gwflow run
gwflow wait --interval 1
gwflow status --json
ls results/verified-sources
gwflow clean --delete
gwflow run
gwflow wait --interval 1
gwflow status --json
```

The retained FASTA and GTF in `results/verified-sources/` survive cleanup.
These files are unindexed source copies. No completed reference bundle is
available yet. Compare the attempt IDs in the two reports to verify reuse.
Stop the workers with Ctrl+C. Preparation checks both source files against
installed SHA-256 values before reuse and verifies new copies before retaining
them. The automated test also changes each source without changing its size
or modification time, checks for a checksum error, then restores the inputs
with new modification times and verifies a fresh attempt.

## Test inputs and independent expectations

The [test preset](../src/oncohawk/data/test) includes `synthetic-v1.fa`,
`synthetic-v1.gtf`, and `knowledge.json`. The definition selects exon 2 of
`TEST_TX.1`. Its one-based, inclusive coordinates are **501–540**.
The expected zero-based, half-open BED interval is `synthetic1 500 540`.

The sample sheet lists `S1` once under `test`. Each row in
[`inputs.tsv`](adr/0011-start-from-unaligned-paired-end-reads.md#sample-and-input-sheets)
selects `none` for adapters and a distinct pair of plain FASTQs.

| Sample | Library | Flow cell | Lane | Fragment |
| --- | --- | --- | --- | --- |
| S1 | A | FC01 | 1 | `A_01_1` |
| S1 | A | FC01 | 2 | `A_01_2` |
| S1 | A | FC02 | 1 | `A_02_1` |
| S1 | B | FC02 | 1 | `B_02_1` |

For each fragment, R1 spans `[470, 570)` on the forward strand and R2
spans `[720, 820)` on the reverse strand. These four R1 reads cover all
40 target bases. No other reads overlap the exon. Expect two duplicate
pairs in A and zero in B. At **each** target base, expect raw depth 4
and reported depth 2, one read per library.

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
