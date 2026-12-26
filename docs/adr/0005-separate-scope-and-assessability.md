# Separate analysis scope, reporting scope, and sample-specific assessability

The knowledge definition states which alterations Oncohawk searches for and
which findings qualify for reporting. The analysis records whether each
target could be assessed in the individual sample. This distinction prevents
an empty report from implying that all targets were adequately assessed.

## Sample reports show limitations by exception

The report highlights sample-specific limitations that affect interpretation.
Omit the limitations section when all assessments pass. Keep detailed quality
metrics in supplementary files and general limitations on the website. A
compact link identifies the exact release and preset and takes the reader
to the matching documentation without repeating it in every report.

## Authority for analysis scope

The knowledge definition alone determines analysis scope. A caller may
inspect extra sequence around a target, but changing callers or adjusting
interval padding must leave the declared boundaries intact. This lets a
reviewer determine scope without knowing how a caller searches for variants.

## Variant length and detection capability

Length alone never excludes an otherwise qualifying alteration from analysis
scope. Document the capabilities and limitations of the detection methods
separately so that changes in how a release detects an alteration leave the
biological target definition intact. Several methods may contribute evidence
for the same alteration class.

## Small deletions at a target boundary

For a rule covering small deletions, one deleted base inside the target is
enough to satisfy the location criterion. Requiring the entire deletion to
fall inside the target would exclude events that remove part of a targeted
exon and extend into an intron. All other criteria still apply.

## Small insertions at a target boundary

For a rule covering small insertions, the insertion site meets the location
criterion when at least one of its two immediately flanking reference bases
lies in the target. This includes both edges of an exon symmetrically,
regardless of which flank a caller uses to represent the insertion.
All other criteria still apply.

## Small deletion-insertions at a target boundary

A small deletion-insertion meets the location criterion if at least one
replaced reference base lies in the target. As with deletions, the affected
reference bases determine overlap. Unchanged flanking bases do not count.

## Equivalent placements

Count a small insertion or deletion once. Its location qualifies if any
equivalent placement on the same genomic reference satisfies the applicable
boundary rule. This keeps the caller's choice of coordinates in repetitive
sequence from changing analysis scope. Reporting eligibility remains separate.
