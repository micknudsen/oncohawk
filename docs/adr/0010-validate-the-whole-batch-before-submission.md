# Validate the whole batch before submission and isolate failures during execution

Before submitting any analysis jobs, Oncohawk checks the
[sample and input sheets](0011-start-from-unaligned-paired-end-reads.md#sample-and-input-sheets),
the required read files, and the local bundles and images for every selected
preset. If any check fails, submit no jobs and report all detected problems
together with the affected sample identifiers where available. This lets the
operator correct the batch in one pass and avoids partial submission caused by
configuration errors.

Each sample must occur exactly once in `samples.tsv` and at least once
in `inputs.tsv`. Report duplicate sample definitions and identifiers
missing from either sheet, with the affected files and rows.

The `presets` field must contain one or more distinct
[analysis presets](0007-supported-presets.md#selecting-bundles-for-analysis)
supplied by the installed release. A single row for `S1` with `aml,mds`
requests both analyses. Reject two rows for `S1` even if they specify
different presets. Reject blank, unknown, or repeated names such as the
second `aml` in `aml,aml`. Check the resources required by every requested
preset before submitting any jobs.

## Repeated FASTQ inputs

Each FASTQ file may appear only once across all `r1` and `r2` entries
in a batch, including the two mates on a single row. After resolving
[FASTQ paths](0011-start-from-unaligned-paired-end-reads.md#fastq-paths),
compare file identities using filesystem metadata and report every
affected sample, row, and column before submission. This catches alternate
paths, symbolic links, and hard links to the same file without reading or
hashing its contents. Separate copies with identical contents pass this
check.

## Paired FASTQ synchronization

During read processing, check that R1 and R2 have matching read
identifiers in the same order and reach the end of their files together.
Apply these checks even when `adapters` is `none`. Use the existing
read stream to avoid a separate pass over the FASTQ files. Reuse a
tool's built-in checks once tests confirm that they enforce the required
behavior. A mismatch fails the affected sample and marks the batch
incomplete.

## Mate labels in FASTQ headers

During the same pass, check every explicit mate label against the
`inputs.tsv` column. A mate 2 label in `r1` or a mate 1 label in `r2`
fails the sample even when the read identifiers and counts match.
Unlabeled reads remain supported and undergo the same synchronization
checks.

## Empty FASTQ inputs

Every row of `inputs.tsv` must supply at least one read pair before
trimming. Check this during the existing read pass because two empty
files have equal record counts. An empty pair of files fails the affected
sample even if other rows for that sample contain valid reads.

## A read group contributes no pairs after filtering

When a valid input row yields zero pairs after successful trimming and
filtering, flag the affected read group prominently in the
[QC report](../../GLOSSARY.md). Continue analysis with the remaining
pairs. This warning alone neither fails the sample nor marks the batch
incomplete.

## First prototype

Keep the input checks and read group warning above. The first prototype
has no sample-level QC gatekeeper. Downstream Tasks use their ordinary
dependencies, even if filtering leaves no read pairs for the sample.
If a Task fails on unusable data, apply the sample failure policy below.
Revisit the need for a gatekeeper once the workflow runs end to end.

## Sample-specific failures during execution

After submission, a runtime failure confined to one sample leaves independent
samples running. Identify the failed sample and mark the batch incomplete.
Preserve results and reports for completed samples and reuse work that
remains valid on retry. This avoids repeating successful analyses when only
one sample needs attention.

## Final sample reports

Generate a final report for each sample and preset only after every mandatory
step for that analysis has succeeded. A technical failure leaves the
analysis incomplete, and missing results could otherwise be mistaken for
negative findings.
Keep intermediate results and logs available for recovery. When a completed
assessment identifies a quality-control limitation, include it in the report
under the [exception reporting policy](0005-separate-scope-and-assessability.md#sample-reports-show-limitations-by-exception).
