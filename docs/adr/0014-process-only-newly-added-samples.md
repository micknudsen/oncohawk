# Process only newly added samples after cleanup

Samples from one patient can arrive at different times. An operator must
be able to keep one workflow directory, clean up intermediate work, and
later append new samples to the [sample and input sheets](0011-start-from-unaligned-paired-end-reads.md#sample-and-input-sheets).
An incremental run must submit work only for the new samples.

Use only the rows relevant to a sample when defining its Task inputs.
Appending unrelated rows must leave earlier samples' results and execution
histories intact. Previous failures remain visible. Retrying a failed
sample requires an explicit request.

## Example

Suppose S1 failed and S2 completed. After routine cleanup, the operator
adds S3 to both sheets. Only S3 runs. S1 still shows its original failure,
and S2 keeps its [retained alignment and index](0013-retain-the-alignment-and-index.md).
Neither S1 nor S2 receives a new attempt.

## Scope

Adding a lane or a preset to an existing sample is a separate change.
How to select new samples and how to apply [batch validation](0010-validate-the-whole-batch-before-submission.md)
when earlier FASTQs have been archived remain open.
