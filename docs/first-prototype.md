# Milestone 1 · From paired reads to exon depth

[GitHub issue #1](https://github.com/micknudsen/oncohawk/issues/1) contains
the specification. The checks below form one end-to-end acceptance test.

The first prototype runs [four independent gwflow workflows](adr/0001-independent-workflows.md)
with real bioinformatics tools and one synthetic preset. The expected
result is **2× depth at every base of the selected exon**, with four
overlapping reads still present in the sample BAM.

## Build and check the package

The current prototype prepares an indexed reference bundle, resolves an
exon against its annotation, and stages the analysis images. It trims
and aligns paired reads, marks duplicates, and reports depth offline.

Use Linux x86-64, Bash, Git, GNU coreutils, and Conda. First
[prepare the local SIFs](#check-the-prototype-tools). In the same shell,
from the repository root, build **committed HEAD** and run the same installed
example as CI.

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

## Check the prototype tools

The installed example job prepares three native Linux x86-64 Apptainer
images before testing either Conda environment. Each image has its own
explicit Conda lock with a SHA-256 checksum per package. A tool update
changes only the tasks that use its image.

| Image | Prototype role | Independent check inside the SIF |
| --- | --- | --- |
| [BWA 0.7.19](../images/bwa) | Build alignment indexes and align with BWA-MEM | Index a reference and align a read at the expected coordinate |
| [SAMtools 1.25](../images/samtools) | Index FASTA, process and index BAM, mark duplicates per library, and report depth | Index a FASTA, fix mates, sort, mark duplicates, index a BAM, and check duplicate flags and depth |
| [Cutadapt 5.2](../images/cutadapt) | Trim paired reads | Trim distinct adapters and check both output sequences |

On a disposable Ubuntu 24.04 x86-64 runner with user namespaces enabled,
Python 3, curl, and sudo, run these checks independently of Conda packaging
from a trusted checkout. Installation and local builds use sudo.

```sh
bash scripts/install-apptainer.sh
export ONCOHAWK_IMAGES=$(mktemp -d)
for tool in bwa samtools cutadapt; do
    python3 scripts/images.py local "$tool" || exit 1
done
```

Both installed-package tests inherit `ONCOHAWK_IMAGES` in CI. Each tool
directory contains `image.sif` and `image.json`. The latter records the
tool, recipe fingerprint, SIF SHA-256, source, PR cache key when applicable,
and immutable registry reference when published. CI retains the JSON files
with the package evidence. The build script copies the three qualified
records into the package as `oncohawk/data/<tool>.json`. A development
package built with unpublished SIFs requires exactly those bytes. Keep
PR builds and their records within that PR. Never publish them. Update
the [installed recipe pins](../src/oncohawk/images.py) alongside recipe
changes. The installed check fails on a mismatch.

### How CI chooses each SIF

The [lookup](../scripts/images.py) hashes the tool name, [definition](../images/Apptainer.def)
including the base digest, explicit lock, tool check, target architecture,
build arguments, and version and binary SHA-256 pins for Apptainer and
its bundled `mksquashfs`. A shared definition or builder change affects
all three fingerprints. Oncohawk version and runner updates alone affect none.

1. Look up `ghcr.io/micknudsen/oncohawk:build-<tool>-<fingerprint>`
   anonymously. Verify the manifest digest, pull its native SIF by immutable
   digest, and check the file against the layer SHA-256. Only a registry
   404 reporting `MANIFEST_UNKNOWN` or `NAME_UNKNOWN` confirms a miss.
2. On a miss, the [PR action](../.github/actions/image/action.yml) can restore
   exactly `sif-pr-<number>-<tool>-<fingerprint>` from the PR cache.
   Verify the stored identity and file checksum. Other events skip this cache.
3. Build missing images from the pinned recipe. Check the embedded definition,
   fingerprint, lock, tool check, and installed package records, and run the
   image test for every source. Registry errors and verification failures
   stop the job. Only verified PR builds enter the cache. CI publishes nothing.

## Run the installed example by hand

Use the environment from the latest-version check. Choose a new destination
for each example. Staging refuses to overwrite an existing directory.
You can [prepare the analysis images](#prepare-the-analysis-images) as soon
as you stage the example, or follow the steps below in order.

```sh
conda activate "$work/qualification/latest"
cd "$work"
oncohawk stage test example
cd example/reference
gwflow config set backend local
gwflow workers -n 2 --max-memory 2g
```

Keep the workers running. In a second terminal, activate the same environment,
export the same absolute `ONCOHAWK_IMAGES` path, and enter the same
`example/reference` directory. Run the following commands.

```sh
gwflow run
gwflow wait --interval 1
gwflow status --json
cat results/reference/report.json
cat ../bundles/reference/*/manifest.json
gwflow clean --delete
gwflow run
gwflow wait --interval 1
gwflow status --json
```

Compare the two status reports for the same attempt ID. Stop the workers
with Ctrl+C. To repeat preparation with an independent gwflow history,
create `../second-reference`, copy just `workflow.py` there, and repeat
the worker and run steps in that directory. The new `report.json` should
say `reused` and give the original identity.

### Share verified downloads

All three preparations use `example/downloads` by default. To share files
across separately staged examples or package versions, set
`ONCOHAWK_DOWNLOADS` to the same absolute directory in both terminals
before the first preparation. Use a shared filesystem with cross-node
`flock` and atomic rename support. Keep downloads outside the bundle
directory and all workflow directories, including work, results, and
execution history.

| Input | Default source for the test preset | Stored file under the download directory |
| --- | --- | --- |
| Synthetic genome `synthetic-v1.fa` | Installed test FASTA | `<sha256>/resource` |
| Transcript annotation `synthetic-v1.gtf` | Installed test GTF | `<sha256>/resource` |
| Exon selection `knowledge.json` | Installed knowledge definition | `<sha256>/resource` |
| BWA, SAMtools, and Cutadapt | Qualified local `<tool>/image.sif` or the installed immutable GHCR reference | `<sha256>/image.sif` |

Preparation checks staged resource files in place. If one is missing,
it checks the shared directory and retrieves a missing copy. Reference
preparation stages BWA and SAMtools independently. Analysis image
preparation stages all three images. You can unset `ONCOHAWK_IMAGES`
once they are staged.
For a published image, preparation can pull its pinned manifest with
Apptainer and verify the resulting SIF against its separate file digest.

To supply a mirror, set `ONCOHAWK_MIRROR` to its base URL. Serve resources
by the filenames above and SIFs at `<tool>/image.sif`. On a miss, the
mirror replaces the packaged data or registry as the download source.
A supplied local SIF takes priority. A mirror or local record cannot change the
package's expected checksums. The installed test uses a loopback HTTP
server and the qualified test images, without requiring a public release.

Each transfer holds a per-checksum lock. The holder verifies a temporary
file before renaming it into place. Other preparations waiting for the
same file verify it again. Keep the lock files in place. Retry a failed
transfer by rerunning preparation. If an existing file fails verification,
preserve it for investigation and move it aside before retrying.

After both bundles are prepared, you can remove the downloaded
`resource` files and staged FASTA, GTF, and definition. Keep the
bundles and local SIFs available for offline analysis.

### Inspect the reference bundle

Find the FASTA, GTF, SAMtools FASTA index, five BWA indexes, and manifest
in `example/bundles/reference/<identity>/`. The directory is independent
of the input copies, SIFs, and gwflow history. Preparation checks the
installed source digests, verifies exon bounds, fetches the indexed contig,
and aligns a probe before publishing a new directory by atomic rename.
Each preparation checks the manifest, identity, and SHA-256 of every
required file before reuse. A missing, damaged, or unexpected file stops
preparation.
Preserve the affected directory for investigation.

The identity is the SHA-256 of the manifest's `plan` serialized in Python
with `json.dumps(plan, sort_keys=True).encode()`. This covers the versioned
source files and checksums, BWA and SAMtools recipes, preparation version,
and BWA indexing algorithm. Preset labels and package release metadata
do not enter the plan. Bump the preparation version when a software
change affects the prepared data. The test preset uses `bwa index -a is`.
The installed example also exercises a changed preparation with
`prepare_reference(..., bwa_algorithm="rb2")`. This creates a separate
identity and preserves the original indexes.

### Prepare the knowledge bundle

Knowledge preparation uses Python and neither checks nor retrieves images.
In the first terminal, start a separate worker pool from `example/reference`.

```sh
cd ../knowledge
gwflow config set backend local
gwflow workers -n 2 --max-memory 2g
```

In the second terminal, also start from `example/reference`.

```sh
cd ../knowledge
cat ../knowledge.json
gwflow run
gwflow wait --interval 1
gwflow status --json
cat results/knowledge/report.json
cat ../bundles/knowledge/*/manifest.json
cat ../bundles/knowledge/*/target.bed
gwflow run
gwflow wait --interval 1
gwflow status --json
```

Compare attempt IDs again, then stop the workers. Knowledge preparation
requires the exact verified reference, including its indexes. It checks
the staged definition against the installed one and requires one matching
exon in the bundled GTF. The BED start is the GTF start minus one. The
end coordinate retains its numeric value.

The knowledge manifest uses the same identity calculation as the reference
manifest. Its plan includes the reference identity, transcript version,
exon number, and preparation version. Resolution uses Python in the
installed package. Bump the preparation version for software changes
affecting resolution. A new release selecting a different exon gets a
separate bundle. The installed check simulates this with exon 3 and
verifies that both the original BED and reference indexes survive.

### Prepare the analysis images

The [independent image workflow](adr/0015-separate-preparation-of-analysis-images.md)
uses the installed `test` preset and the [shared download directory](#share-verified-downloads).
It needs no bundles, staged resource files, sheets, or reads. If an older
staged example lacks this workflow, stage a new example and copy only
`prepare_analysis/` alongside the original `analysis/`.
You can also copy just `workflow.py` from `prepare_analysis/` into a fresh
working directory and set `ONCOHAWK_DOWNLOADS` to the shared path.

For the staged example, start in `example/knowledge` in both terminals.
Keep the same environment and absolute `ONCOHAWK_IMAGES` path for the
local SIFs. In the first terminal, run the workers.

```sh
cd ../prepare_analysis
gwflow config set backend local
gwflow workers -n 2 --max-memory 2g
```

In the second terminal, prepare the images and inspect the worker's
report of verified SHA-256 digests for BWA, SAMtools, and Cutadapt.

```sh
cd ../prepare_analysis
gwflow run
gwflow wait --interval 1
gwflow status --json
cat results/images/report.json
ls "${ONCOHAWK_DOWNLOADS:-../downloads}"/*/image.sif
```

Stop the workers with Ctrl+C. Every time gwflow loads this preparation
workflow, including for status or a dry run, it checks SIF checksums and
embedded recipes and retrieves missing images. This also applies when
gwflow can reuse a previous report. To restore Cutadapt, repeat this
step with a [source for the missing image](#share-verified-downloads).
You can leave both bundles and their preparation histories alone.

### Validate and align the batch offline

Start sample analysis from `example/prepare_analysis` after all three preparations
succeed. Keep the same `ONCOHAWK_DOWNLOADS` setting and Conda environment.
You can disconnect from the network. The installed check removes the
staged FASTA, GTF, and definition, monitors a local download mirror for
requests, and checks that analysis leaves the prepared bundles untouched.

```sh
cd ../analysis
unset ONCOHAWK_IMAGES
gwflow config set backend local
gwflow workers -n 2 --max-memory 2g
```

In the second terminal, also start from `example/prepare_analysis`.

```sh
cd ../analysis
unset ONCOHAWK_IMAGES
gwflow status --json
gwflow run --dry-run
ONCOHAWK_VERIFY_CHECKSUMS=1 gwflow run
gwflow wait --interval 1
gwflow status --json
```

The workflow checks the whole batch before submission. To see the diagnostics, repeat
a row in `../inputs.tsv` and rerun. Correct all reported problems before
retrying. Keep the workers running through the cleanup and reuse checks.

- Use tab-separated files with headers. In `../samples.tsv`, list each
  `sample` once. The `presets` field takes distinct comma-separated
  analysis preset names supplied by the release. This prototype supplies
  only `test`.
- In `../inputs.tsv`, list every sample with one row per distinct
  combination of `sample`, `library`, `flowcell`, and `lane`. Supply
  readable `r1` and `r2` files using absolute paths or paths relative to
  the input sheet. Each file can occur only once, including through
  symbolic links or hard links. Validation uses device and inode numbers
  without reading FASTQ contents.
- Set `adapters` on every row. Choose `none`, the synthetic catalog alias
  `test-v1` (`ACGTACGT+TGCATGCA`), or two nonempty sequences joined by
  `+` in R1 then R2 order. The prototype accepts A, C, G, T, and N in
  either case. Omit sample indexes from both sheets.

Analysis checks both manifests against the installed plans, checks the
bundle inventories, and requires readable files and local SIFs at the
exact expected paths. It never starts preparation or retrieves missing
files. Routine startup can miss truncated or changed contents. Set
`ONCOHAWK_VERIFY_CHECKSUMS=1` to verify every bundle payload and local
SIF against its SHA-256 digest. Leave it unset or use `0` for routine
checks. All three preparation workflows always verify checksums.

### Inspect the alignment

Supply plain or gzip-compressed four-line Illumina FASTQ records. As it
streams each pair to BWA-MEM, Oncohawk checks that each row has at least
one pair and the files have the same counts and identifiers in order.
Mate labels such as `/1` or ` 2:N:0:1` must match the column when present.
Unlabeled reads are accepted. A failed sample leaves the batch incomplete.
`gwflow wait` returns a failure and may exit while other samples continue.
Keep workers running, inspect `gwflow status --json`, and use `gwflow logs`
to locate the failed job's stderr. Check the current attempt succeeded
before interpreting files, since an earlier run may have left results.

If a sample fails while `gwflow run` is still submitting jobs, gwflow
can report that a producer cannot satisfy its consumer and interrupt
submission. Check the receipt for unconfirmed submissions. If there are
none, let the admitted jobs settle, then check `gwflow status --json`.
For each pending Task, copy its name into `gwflow run TASK --dry-run`.
If the preview shows only the pending work and reusable prerequisites,
use `gwflow run TASK` and `gwflow wait TASK --interval 1` to finish it.
Skip any selection that would retry a failed sample until you have
investigated the cause. Running the whole batch again can retry failures.

Rows with `none` send validated pairs directly to BWA-MEM. For each
other row, Cutadapt trims the selected R1 and R2 adapters from the 3′
ends before alignment. It treats N as a literal base and uses the pinned
version's default error and overlap settings. If either mate trims to
zero bases, Cutadapt discards the pair.

The retained `qc.tsv` lists the input and surviving pair counts for
every read group. A **WARNING** identifies the sample, library, flow
cell, and lane when no pairs survive. Other groups still contribute
their reads. An empty pair of input files fails the sample even if
another read group has usable pairs.

From `example/analysis`, inspect the retained files and query the exon.

```sh
samtools=$(python -c 'from oncohawk.images import pin; print(pin("samtools")["sha256"])')
sif=$(realpath "${ONCOHAWK_DOWNLOADS:-../downloads}/$samtools/image.sif")
(
    cd results/S1
    ls alignment.bam alignment.bam.bai
    cat qc.tsv
    apptainer exec --cleanenv "$sif" samtools view -h alignment.bam
    apptainer exec --cleanenv "$sif" samtools view alignment.bam synthetic1:501-540
)
```

The coordinate-sorted BAM contains both mates of each fragment below.
The query returns the four R1 reads, including two marked as duplicates
(SAM flag `0x400`). Each read group ID joins sample,
library, flow cell, and lane with colons. Each component, SM, and LB uses
URL percent encoding to preserve special characters. The platform is
ILLUMINA and no BC field is present.

SAMtools fixes mate information within each read group before sorting.
It then compares fragments across all lanes and flow cells of each
library and marks both mates of duplicate pairs. Oncohawk combines the
marked libraries into one indexed sample BAM. The first run with this
change recomputes earlier unmarked alignments.

Each sample has its own alignment task. Up to 100 ASCII letters and digits form a
literal sample key such as `S1`. Other identifiers use `id_` followed by
the SHA-256 digest of the JSON-encoded sample name. The key identifies
the sample's results directory and the suffix in the task list. Only
that sample's input rows with resolved adapters, read files, reference
and indexes, and local BWA and SAMtools images enter the alignment. A sample with
trimming enabled also depends on the Cutadapt image. The list of requested
presets, knowledge bundle, and unrelated input rows stay outside the task.

### Inspect per-base exon depth

From `example/analysis`, confirm the current run succeeded before reading
the result for sample `S1` and preset `test`.

```sh
gwflow status --json
cat results/exon-depth/S1/test/depth.tsv
```

Each row gives the sample, preset, transcript version, exon number,
contig, one-based position, and depth. Expect 40 rows for `TEST_TX.1`
exon 2, from `synthetic1` position 501 through 540 inclusive, each at
depth 2. SAMtools uses its default read filters, including exclusion
of duplicate-marked reads. The BAM retains both mates of marked pairs.

The depth task reads the prepared BED interval and the retained BAM
and BAI. Changing the knowledge target alone reuses the alignment.
The installed example also checks exon 3 at positions 1551 through
1630, including all 80 positions with zero coverage.

If SAMtools fails or omits a position, the depth task fails, and the
analysis remains incomplete. Check the sample diagnostic in the job's
stderr. A missing result cannot establish zero depth.

### Clean work and verify reuse

Stay in `example/analysis` with the original sheets, FASTQs, bundles,
and SIFs available. Use the same `sif` variable as in
[Inspect the alignment](#inspect-the-alignment). In the preview, find
the section whose `Results` path ends in `results/S1`. Record its
`Attempt` and `Workspace` before cleanup.

```sh
gwflow run --dry-run --details
gwflow clean --delete
(
    cd results/S1
    ls alignment.bam alignment.bam.bai
    apptainer exec --cleanenv "$sif" samtools view alignment.bam synthetic1:501-540
)
gwflow run
gwflow wait --interval 1
gwflow status --json
gwflow run --dry-run --details
```

Cleanup removes the recorded workspace. The indexed query must still
return all four R1 reads, including two marked duplicates. The same
alignment attempt must be `reusable` in JSON status and still own
`results/S1` in the preview.

To see when a new attempt is required, temporarily omit library B from
the synthetic input sheet. This replaces the previous sample results.

```sh
cp ../inputs.tsv ../inputs.original.tsv
awk -F '\t' '$2 != "B"' ../inputs.original.tsv > ../inputs.tsv
gwflow run
gwflow wait --interval 1
gwflow run --dry-run --details
cat results/exon-depth/S1/test/depth.tsv
mv ../inputs.original.tsv ../inputs.tsv
gwflow run
gwflow wait --interval 1
cat results/exon-depth/S1/test/depth.tsv
```

Expect a different alignment attempt and depth 1 at all 40 positions
without B. Restoring the sheet and rerunning returns every position to
depth 2. Stop the workers with Ctrl+C. For the automated check, compare
the attempt IDs in `minimum.log` and `latest.log` within each run.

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

- [x] **Prepare reference bundle.** Build the reference and alignment
  indexes. Repeat preparation and verify reuse of the unchanged bundle.
- [x] **Prepare knowledge bundle.** Resolve the human-readable exon
  definition against the prepared reference. Compare the BED interval
  with the expected coordinates. Verify reuse on a second preparation
  with no images available.
- [x] **Prepare analysis images.** Stage the three verified images without
  bundles or input data. Reject damaged images and incorrect recipes.
- [x] **Share downloads.** Check cold preparation, concurrent access,
  failed transfers, reuse from independent directories, and restoration
  of Cutadapt without changing either bundle or rerunning the untrimmed alignment.
- [x] **Validate offline.** Check both sheets, bundles, and staged images
  together, report independent errors, and verify that a rejected batch
  leaves no analysis attempts.
- [x] **Align offline.** Use both prepared bundles and the two
  input sheets. Apply the [agreed input checks](adr/0010-validate-the-whole-batch-before-submission.md#first-prototype),
  check both mates and their read groups, and query the retained
  coordinate-sorted BAM through its BAI. Analysis must perform
  [no downloads](adr/0008-keep-downloads-in-bundle-preparation.md).
- [x] **Trim per read group.** The installed test adds a synthetic sample
  named `Trim` with four lanes from one library. Lane 1 keeps the adapter
  tails. Lanes 2 and 3 use `test-v1` and its explicit sequences, respectively,
  yielding identical 100-base mates. Lane 4 loses both pairs and triggers a
  warning in `results/Trim/qc.tsv`. The BAM contains three complete pairs.
- [x] **Mark duplicates.** Mark duplicates per library. Confirm the
  indexed query returns all four R1 reads with their flags intact.

## Result checks

- [x] **Full BAM.** Verify the read groups and duplicate flags on both
  mates of all four matching pairs. Two of the three pairs from A must
  be marked. Any one may remain unmarked. The pair from B must be unmarked.
- [x] **Exon depth.** Exclude [duplicate-marked reads](adr/0012-mark-duplicates-per-library.md#exon-depth-in-the-first-prototype).
  Check every target base for one contribution from A and one from B.
- [x] **Cleanup and reuse.** After routine cleanup, query the exon through
  the [retained index](adr/0013-retain-the-alignment-and-index.md#first-prototype)
  with duplicate reads included. Expect exactly the four overlapping reads,
  two marked. Verify that an unchanged run reuses the alignment attempt
  and that removing library B requires a new one.

Variant calling, a sample-level QC gatekeeper, and the storage format for
real whole-genome samples remain outside this milestone.
