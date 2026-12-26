# Start each sample analysis from unaligned paired-end reads

The initial release requires unaligned paired-end reads and performs
alignment within Oncohawk. Externally supplied BAM or CRAM files are
unsupported as starting inputs. A later analysis of the same sample can
[reuse Oncohawk's retained alignment](0013-retain-the-alignment-and-index.md)
when it remains valid for the requested preset.

## Sample and input sheets

Operators supply two tab-separated files linked by `sample`.

- `samples.tsv` records `sample` and `presets` once per sample. The
  `presets` field contains one or more distinct, comma-separated names,
  for example `aml` or `aml,mds`.
- `inputs.tsv` records `sample`, `library`, `flowcell`, `lane`, `r1`, `r2`,
  and `adapters` once per FASTQ pair.

All [analyses of a sample](0007-supported-presets.md#sharing-work-across-analyses-of-one-sample)
use the same input rows. Adding a preset requires no changes to `inputs.tsv`.

## FASTQ paths

The `r1` and `r2` columns accept absolute and relative paths. Oncohawk
resolves relative paths from the directory containing `inputs.tsv`.
Launching the workflow from a different directory therefore selects the
same files.

## One file pair per read group

The initial release requires exactly one R1 file and one R2 file for each
[read group](../../GLOSSARY.md). If a read group spans several file pairs,
operators must consolidate the parts for each mate in the same order before
analysis. Batch validation rejects repeated read groups before submission
so file splits cannot create artificial sequencing groups.

## FASTQ format and compression

The initial release accepts uncompressed and gzip-compressed FASTQ files.
Operators can supply compressed reads directly without first writing an
uncompressed copy of the whole genome to disk. Other compression formats
are outside the supported input specification.

## Sequencing platform

The initial release supports only Illumina sequencing. Oncohawk sets
`PL=ILLUMINA` for every [generated read group](0012-mark-duplicates-per-library.md#generate-read-groups-from-sequencing-inputs).
This keeps platform validation focused and avoids requiring operators
to repeat a fixed value in the input sheet.

## Libraries without molecular identifiers

The initial release supports only Illumina libraries prepared without
[unique molecular identifiers (UMIs)](../../GLOSSARY.md). Oncohawk marks duplicates
[separately for each library](0012-mark-duplicates-per-library.md).

## Sample indexes

Neither sheet has i7 or i5 columns. Oncohawk does not retain
sample indexes and omits the `BC` field from every SAM read group.
For demultiplexed FASTQ pairs, the sample, library, flow cell, and lane
already distinguish the read groups.

## Specifying adapter sequences

Each row in the input sheet specifies one FASTQ pair.
The required `adapters` column takes one of three values on every row,
even when several rows share a library.

- Select an [adapter alias](../../GLOSSARY.md) from the catalog of
  recommended R1 and R2 sequences versioned with Oncohawk.
- Supply the R1 sequence followed by `+` and the R2 sequence, for example
  `ACGTACGT+TGCATGCA`. These sequences illustrate the syntax only.
- Specify `none` to skip adapter trimming.

The catalog reserves `none` and excludes `+` from alias names.
[Batch validation](0010-validate-the-whole-batch-before-submission.md)
rejects a missing or blank choice on any row before submission.
Trimming choices can differ between read groups from the same library
without changing how Oncohawk [groups reads for duplicate marking](0012-mark-duplicates-per-library.md).

## A mate trimmed to zero bases

If adapter trimming leaves either mate with zero bases, discard both
reads in that pair. This keeps the alignment input paired even when
one mate still has sequence left.
