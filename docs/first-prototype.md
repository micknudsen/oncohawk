# Milestone 1 · From paired reads to exon depth

[GitHub issue #1](https://github.com/micknudsen/oncohawk/issues/1) contains
the specification. The checks below form one end-to-end acceptance test.

The first prototype runs [three independent gwflow workflows](adr/0001-independent-workflows.md)
with real bioinformatics tools and one synthetic preset. The expected
result is **2× depth at every base of the selected exon**, with four
overlapping reads still present in the sample BAM.

## Build and check the package

The current prototype prepares an indexed reference bundle, resolves an
exon against its annotation, and stages the analysis images. Sample
analysis is still pending. The expectations below describe the full
milestone.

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
with the package evidence. Reference preparation checks the local BWA and
SAMtools files against these trusted records and the recipe fingerprints
in the package. Update the [installed pins](../src/oncohawk/images.py)
alongside recipe changes. The installed check fails on a mismatch.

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

Keep the same environment and absolute `ONCOHAWK_IMAGES` path. In the first
terminal, start a separate worker pool from `example/reference`.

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
ls ../images/*/image.sif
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

Knowledge preparation stages BWA, SAMtools, and Cutadapt from the trusted
local supply into `example/images/<sha256>/image.sif`. Each
`example/images/<recipe fingerprint>.json` records the tool and SIF digest.
Every invocation checks the SIF checksums and embedded recipes, including
when gwflow reuses a completed attempt. A staged copy works without the
original supply. A missing copy needs the trusted local supply again.
A damaged copy stops preparation. Changing only an analysis image leaves
both bundle identities intact.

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
