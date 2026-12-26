# Retain the duplicate-marked alignment and its index after cleanup

Keep both files as sample outputs through routine workflow cleanup.
The storage cost buys the ability to inspect reads later and to
[share a valid alignment](0007-supported-presets.md#sharing-work-across-analyses-of-one-sample)
with a newly requested analysis of the same sample.

Expose both files to the workflow as retained outputs from the outset,
including through any enclosing composite Tasks. In gwflow 1.2.0,
[cleanup can remove private outputs](https://github.com/MOMA-AUH/gwflow/blob/v1.2.0/docs/reference.md#L2140-L2147)
while [public results and reuse records survive](https://github.com/MOMA-AUH/gwflow/blob/v1.2.0/docs/reference.md#L2248-L2260).

For example, adding `mds` to an existing `aml` request should leave the
alignment Task unchanged when the reads, reference, tools, and processing
settings are identical. Keep the list of requested presets out of that
Task's inputs. A [new consumer can reuse the result](https://github.com/MOMA-AUH/gwflow/blob/v1.2.0/docs/reference.md#L121-L135)
when the producer remains valid and both files and the workflow records
are intact. This applies to Oncohawk's own outputs. New samples still
[start from paired FASTQs](0011-start-from-unaligned-paired-end-reads.md).

## First prototype

Retain the coordinate-sorted, duplicate-marked BAM and its BAI index.
The synthetic data set is small and the BAM can be read without a separate
reference file. After routine cleanup, verify that an indexed query for the
target exon returns the expected reads. The storage format for real
whole-genome samples remains open.
