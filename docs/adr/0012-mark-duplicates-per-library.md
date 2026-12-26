# Mark duplicates separately for each library

For each sample, Oncohawk preserves read groups and marks duplicates
independently for each physical library, considering all its lanes and
flow cells together. Marking each read group in isolation can miss
duplicates when the same library is sequenced more than once. Comparing
reads across independent libraries can incorrectly mark distinct molecules
as duplicates.

## Generate read groups from sequencing inputs

Operators specify the sample, library, flow cell, and lane in separate
input sheet columns. Oncohawk generates SAM read groups with a unique
`ID` per group, the same `SM` for all reads from a sample and a distinct
`LB` for each library within that sample. Keeping `LB` stable across lanes
and flow cells preserves the grouping required for duplicate marking.

## Exon depth in the first prototype

Keep both mates of duplicate pairs in the BAM with their duplicate flags.
Exclude flagged reads from exon depth. In the [synthetic test](../first-prototype.md),
this leaves one read from each library covering every target base.
