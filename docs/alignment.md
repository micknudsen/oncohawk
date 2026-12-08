# Analyze samples from paired FASTQs

The Oncohawk workflow, selected by `nextflow run .` or explicitly by `nextflow run . --workflow oncohawk`, accepts a [prepared reference bundle](reference-bundle.md) and a sample sheet with one row per gzipped FASTQ pair. It applies shared Cutadapt adapter removal and length filtering, maps each pair with bwa-mem2, and combines rows into one coordinate-sorted, indexed BAM per sample. Duplicate detection considers all lanes of each library together, keeps distinct libraries separate, and retains duplicate records with their flags set. It then runs tumor-only Mutect2 and FilterMutectCalls for each sample, retaining both PASS and rejected records in a compressed, indexed VCF. Offline VEP then creates a second indexed VCF containing RefSeq consequences without replacing the original callset.

It requires the prepared reference bundle and the knowledge bundle built from it. Relative paths passed to `--input`, `--reference_bundle`, `--knowledge_bundle`, and `--outdir` resolve from the launch directory; paths within the sample sheet follow the rule below. Replace `.` with the checkout path when launching outside it.

The workflow uses responsibility-based [process names](process-names.md), including `READS_ALIGN`, `VARIANTS_CALL`, and `VARIANT_CONSEQUENCES_ANNOTATE`. The naming guide maps the previous tool-based names to their replacements for site configurations and execution diagnostics.

## Sample sheet

Use a CSV file with these required columns in any order and at least one data row. A single pair remains supported:

```csv
sample,library,flowcell,lane,fastq_1,fastq_2
S1,L1,FC1,1,/data/S1_R1.fastq.gz,/data/S1_R2.fastq.gz
```

`sample`, `library`, `flowcell`, and `lane` identify the biological and sequencing inputs. Each must match `[A-Za-z0-9][A-Za-z0-9_.-]*`: start with an ASCII letter or digit, followed by letters, digits, underscores, periods, or hyphens. Missing required values and duplicate or unknown column headers fail validation.

Distinct sample IDs must also differ when compared without letter case: `S1` and `s1` cannot coexist in one sheet. This keeps their published BAM and index filenames distinct on case-insensitive filesystems, including the development Mac. Accepted sample names retain their original case; multiple rows with exactly the same sample ID are expected.

`fastq_1` and `fastq_2` identify the corresponding gzipped mate files. Relative paths resolve from the sample-sheet directory, not the launch directory. Each filename must end in `.gz` and match the same safe-character pattern above. Wildcards, using the same file for both mates, and mates with the same basename are rejected. Different rows may use the same basenames in different directories. Missing files and malformed or unusable sequencing inputs fail the workflow.

Each canonical FASTQ path may occur only once anywhere in the sheet, including as the other mate or through a symlink alias. Reusing an input fails even if its metadata is unchanged: this prevents double-counting and assigning the same sequencing input to conflicting samples or read groups. Separate FASTQ chunks with the same sample, library, flowcell, and lane are allowed when their files are distinct.

The optional `options` column contains semicolon-separated `key=value` entries. Only `r1_adapter` and `r2_adapter` are supported; either may be supplied alone. Options apply only to their own row. This example combines two lanes of `S1` library `L1`, a second library for `S1`, and a separate sample that also uses the label `L1`:

```csv
sample,library,flowcell,lane,fastq_1,fastq_2,options
S1,L1,FC1,1,/data/S1_L1_lane1_R1.fastq.gz,/data/S1_L1_lane1_R2.fastq.gz,
S1,L1,FC1,2,/data/S1_L1_lane2_R1.fastq.gz,/data/S1_L1_lane2_R2.fastq.gz,r1_adapter=AGATCGGAAGAGC
S1,L2,FC2,1,/data/S1_L2_R1.fastq.gz,/data/S1_L2_R2.fastq.gz,r2_adapter=CTGTCTCTTATACACATCT
S2,L1,FC3,1,/data/S2_L1_R1.fastq.gz,/data/S2_L1_R2.fastq.gz,r1_adapter=AGATCGGAAGAGC;r2_adapter=CTGTCTCTTATACACATCT
```

| `options` cell | Adapter removal |
| --- | --- |
| `r1_adapter=AGATCGGAAGAGC` | R1 only; R2 sequence is unchanged. |
| `r2_adapter=CTGTCTCTTATACACATCT` | R2 only; R1 sequence is unchanged. |
| `r1_adapter=AGATCGGAAGAGC;r2_adapter=CTGTCTCTTATACACATCT` | Each mate uses its supplied adapter. |
| Blank cell or omitted column | No adapter removal; length filtering still applies. |

Adapter values are nonempty DNA IUPAC sequences (`ACGTRYSWKMBDHVN`, case-insensitive). Whitespace around entries, keys, and values is ignored; whitespace inside a sequence is invalid. Keys are case-sensitive. Empty keys or values, missing or extra `=`, empty entries (including a trailing `;`), unknown keys, and repeated keys fail clearly. Cutadapt syntax such as anchoring (`$`), linked adapters (`...`), adapter files, or extra command-line flags is not accepted as a sequence.

Read-group values are derived consistently from the row:

| SAM field | Value |
| --- | --- |
| `ID` | `rg_` followed by unpadded base64url encoding of the compact JSON array `[sample,library,flowcell,lane]`. |
| `SM` | Sample value. |
| `LB` | Library value. |
| `PU` | Flowcell and lane joined with a period, for example `FC1.1`; literal periods within either component are escaped as `%2E`. |

The same `ID` appears in the header and each read's `RG` tag. The encoded identity keeps sample/library/flowcell/lane boundaries unambiguous. Distinct FASTQ chunks with the same four values share one identical read-group definition; changing any value gives a distinct read-group ID. Library labels are scoped to their sample, so `S1/L1` and `S2/L1` never participate in duplicate detection together.

Internal row identities are hashes of the read-group tuple and canonical mate paths, independent of CSV row order. Internal output names begin with `_`, outside the accepted source-basename and public-identifier namespace. This keeps intermediate outputs from overwriting staged input symlinks or colliding with final sample filenames.

READS_TRIM and READS_ALIGN task labels use `sample / library / flowcell / lane / <12-character hash>` in the console, trace, and execution reports. The suffix is the first 12 characters of the internal row hash, distinguishing separate FASTQ pairs from the same sample/library/flowcell/lane. Both tasks retain the same label for a pair, including when sample-sheet rows are reordered. Display labels are configured separately from the full internal IDs and intermediate filenames; the nf-core modules remain unchanged.

## Local Docker execution

Use the [pinned development runtimes](reference-bundle.md#runtime-pins) and a running Docker installation. Prepare a compact bundle and matching gzipped read pairs, then run from the checkout:

```bash
nextflow run . -profile docker,test \
  --input /path/to/samples.csv \
  --reference_bundle /path/to/prepared-bundle \
  --knowledge_bundle /path/to/prepared-knowledge \
  --outdir /path/to/new-results
```

`--reference_bundle` points to the directory containing format-4 `bundle.json`, `reference.fa`, `reference.fa.fai`, `reference.dict`, the bwa-mem2 indexes, and the prepared `annotation/` subtree. `--outdir` must be a fresh output directory. The Docker profile selects `linux/amd64` containers, including on Apple Silicon; the test profile limits local execution to two CPUs and 4 GiB total task memory. Use compact references locally and full-human-reference inputs on the production cluster.

Analysis accepts only `workflow`, `input`, `reference_bundle`, `knowledge_bundle`,
`verify_bundle_checksums`, and `outdir` as pipeline parameter names. Unsupported
names, including reference-preparation parameters, fail before input processing
or task submission. The [strict parameter policy](../README.md) also covers
parameter/configuration files and previously ignored custom parameters. Use
`-profile` with one dash to select a Nextflow profile; `--profile` fails with a
correction. Existing output-directory protection can report an error first.

Before reading the sample sheet, analysis checks both manifests and their required
files. The format-4 reference bundle must declare compatible annotation software
and cache versions, artifact paths, and a complete checksum inventory for its
alignment and annotation assets. The format-2 knowledge bundle must identify
the knowledge format, declare SHA-256 digests for its gene table, reporting
regions, and paired reference manifest, and contain `genes.tsv` and
`reporting_regions.bed`. Rebuild older bundles using their preparation workflows.

By default, or with `--verify_bundle_checksums false`, these startup checks skip
digest comparisons. Add `--verify_bundle_checksums` to verify every reference
artifact and both knowledge files, and to compare the exact bytes of the reference
`bundle.json` with the digest recorded during knowledge preparation. Both directories
can move independently. Changing even the whitespace in the reference manifest
requires a newly paired knowledge bundle for verified analysis.

Verification streams one file at a time in the Nextflow launcher on the
submission host, once per invocation including `-resume`. Any mismatch fails
before sample processing. Sample-sheet and FASTQ path checks also complete
before Cutadapt submission.

Every pair passes through the same pristine Cutadapt step. Supplied sequences are [regular 3′ adapters](https://cutadapt.readthedocs.io/en/v5.2/guide.html#regular-3-adapters) for the corresponding mate: a full internal match removes the adapter and following sequence, and a partial match at the read's end can also be removed. Cutadapt's default matching rules apply. Adapters are never inferred automatically, and an unconfigured mate receives no adapter removal.

After optional adapter removal, both mates must remain at least **15 bp**: a pair with either mate below 15 bp is discarded, and a pair with both mates exactly 15 bp is retained. Already-trimmed inputs and rows with blank or omitted options receive the same length filtering. No quality trimming is added. A retained short read may remain unmapped.

bwa-mem2 receives the row's read group through `-R` and uses `-Y` supplementary soft clipping. Other mapping settings retain their defaults, apart from configured compute resources. Supplementary alignments retain the complete sequence supplied after preprocessing.

Coordinate-sorted row BAMs are grouped by sample and passed to samtools merge in a stable filename order. Its `-c` setting preserves the shared read-group ID for compatible chunks with identical definitions. Program records remain distinct; `-p` is not enabled. Picard then marks duplicates once per sample using the read groups' `LB` fields, before the final BAM is indexed. This combines lanes within a library without treating matching coordinates from different libraries as duplicates of each other.

## Tumor-only small variants

Each completed duplicate-marked BAM/index feeds the pristine nf-core `gatk4/mutect2` module, followed by `gatk4/filtermutectcalls`. Both use GATK **4.7.0.0**, pinned in the upstream modules installed through nf-core CLI **4.2.1** at `20c6e6407f63748003b47f92837b64fb0a53ffa4`. FilterMutectCalls receives the caller's statistics, VCF/index, and the same masked reference, FASTA index, and sequence dictionary. Its compressed output and tabix index are named `<sample>.mutect2.vcf.gz` and `<sample>.mutect2.vcf.gz.tbi`, retaining both sample identity and the caller name. They remain independently published caller deliverables; calling/filtering statistics stay in task work directories.

Calling and filtering use tool defaults with required input/output wiring. No germline resource, panel of normals, known-sites/hotspot dataset, contamination estimation, orientation-bias model, BQSR, or custom filtering thresholds are added. The VCF retains every final called record with its FILTER labels, including failed filters; no PASS-only file is generated. PASS means the candidate passed these tool filters. Tumor-only calls can include germline variants and artifacts and are **not confirmed somatic variants**.

The two GATK tasks use native Nextflow task-local scratch. GATK 4.7.0.0's [temporary-directory conversion](https://github.com/broadinstitute/gatk/blob/4.7.0.0/src/main/java/org/broadinstitute/hellbender/utils/io/IOUtils.java#L825) percent-encodes spaces while setting `java.io.tmpdir`, breaking temporary codec-resource extraction under a spaced task work path. Scratch keeps the pristine modules' `--tmp-dir .` local to the temporary task directory while Nextflow stages inputs and copies completed outputs back to the work directory. User launch/output directories may still contain spaces.

VEP also uses native task-local scratch because the pristine module expands its cache path from an unquoted working-directory variable. This preserves support for launch paths containing spaces without modifying the upstream module.

The execution environment's temporary/scratch root must be writable, have sufficient capacity for GATK/VEP temporary data and staged outputs, and use a path without spaces or other URI-escaped characters. `scratch = true` uses Nextflow's native temporary-directory selection; a site-specific `scratch` selector may choose an appropriate node-local location. A custom `TMPDIR` containing spaces can reproduce the upstream problem. This is per-task runtime configuration, not a scientific calling/filtering option.

GATK tasks appear in enabled diagnostics. Resource overrides use `VARIANTS_CALL` and `VARIANTS_FILTER` selectors in the existing analysis configuration. SLURM defaults are starting allocations, not full-reference measurements; the existing bounded retry policy applies. No new public workflow or BAM-input mode is introduced.

## Offline RefSeq consequence annotation

Every completed FilterMutectCalls callset feeds the pristine nf-core `ensemblvep/vep` module at `20c6e6407f63748003b47f92837b64fb0a53ffa4`, using VEP **116.3** and a matching human GRCh38 **RefSeq-only cache 116**. Analysis never downloads resources. The prepared unmasked annotation FASTA, its existing index, and explicit contig aliases supply sequence context; alignment and calling continue to use the exact masked alignment FASTA. These shared bundle assets are inputs, not sample-time index destinations.

VEP annotates directly against versioned known RefSeq **NM_** and **NR_** transcripts. It excludes **XM_** and **XR_** models, retains every eligible consequence, and includes both MANE Select and Plus Clinical metadata. There is no MANE-only filter or representative-consequence picking. Native `CSQ` has a header describing its fields, including available gene identifiers/symbols, consequences, HGVSc/HGVSp, and native RefSeq correction information. Missing MANE and inapplicable fields are allowed; noncoding transcripts need not have protein descriptions.

The separate `<sample>.mutect2.vep.vcf.gz` and `.tbi` preserve input records, alleles, genotype/sample fields, and caller FILTER labels, including rejected and model-only records. Empty callsets remain valid indexed VCFs. `--check_ref --dont_skip` requests native reference checks while retaining records: a reference mismatch may yield a warning or CHECK_REF rather than a nonzero exit. Unsupported contigs and empty CSQ do not identify a unique failure reason. No REF repair, custom per-record status, population-frequency, clinical-database, pathogenicity, or treatment enrichment is added.

Native warnings and skipped-record messages go to STDERR in the VEP task's `.command.err` and combined `.command.log`. Retain the Nextflow work directory to preserve them; no dedicated warning sidecar is published. Actual process errors fail the workflow. Annotation failure can leave an already valid original callset and BAM, and other completed samples retain their own outputs; this does not constitute successful annotation of the failed sample.

Consequences describe sequence effects. They do not establish somatic origin, pathogenicity, treatment significance, or a clinical report. MANE metadata identifies transcript relationships for later expert review.

## Outputs and failures

The default output root is `results`; use `--outdir` to choose a different fresh destination. Relative overrides resolve from the launch directory. Quote paths containing spaces. Each sample's BAM and index are grouped under `samples/<sample>/alignments/`, retaining the sample ID in both filenames. An override changes only the root; it does not change the sample hierarchy. Existing output roots, including empty directories, are rejected before processing, preserving previous results.

For the two samples in the example, successful completion publishes one BAM/index, the original VCF/index, the annotated VCF/index, and both report files per sample.

```text
results/
└── samples/
    ├── S1/
    │   ├── alignments/
    │   │   ├── S1.bam
    │   │   └── S1.bam.bai
    │   ├── reports/
    │   │   ├── S1.small-variants.json
    │   │   └── S1.html
    │   └── variants/
    │       ├── S1.mutect2.vcf.gz
    │       ├── S1.mutect2.vcf.gz.tbi
    │       ├── S1.mutect2.vep.vcf.gz
    │       └── S1.mutect2.vep.vcf.gz.tbi
    └── S2/
        ├── alignments/
        │   ├── S2.bam
        │   └── S2.bam.bai
        ├── reports/
        │   ├── S2.small-variants.json
        │   └── S2.html
        └── variants/
            ├── S2.mutect2.vcf.gz
            ├── S2.mutect2.vcf.gz.tbi
            ├── S2.mutect2.vep.vcf.gz
            └── S2.mutect2.vep.vcf.gz.tbi
```

For example, `--outdir /path/to/new-results` places S1's BAM at `/path/to/new-results/samples/S1/alignments/S1.bam`. No flat duplicate BAMs or empty report directories are published. With diagnostics disabled, the tree above contains the entire published analysis output; there is no `execution` directory.

Each sample has a version 1 JSON document with `schema_version`, `sample`, `findings`, and `needs_review`. A finding identifies one alternate allele by chromosome, one-based position, REF, and ALT. Its `evidence` array records the caller, original FILTER, tumor depth, reference and alternate read counts, and caller-reported allele fraction. Each matched gene carries its approved symbol, HGNC ID, versioned RefSeq consequences, and separate disease memberships. The HTML renders this JSON and can be copied and opened on its own. An empty callset produces both files with zero counts.

The report assesses overlap separately for each ALT. An SNV uses the changed base, a deletion uses the deleted bases after removing VCF padding, and an insertion qualifies when either adjacent reference base lies in the reporting region. Multiple matching genes, transcripts, or disease memberships count as one finding for that allele. Alteration notes accompany their memberships as review context.

The report confirms a target by its supplied HGNC ID or by mapping the RefSeq NCBI Gene ID through the reference bundle. A gene symbol alone leaves the assignment unresolved. Each overlapping target without a confirming consequence contributes one item to `needs_review` in JSON and **Needs review** in HTML. The item gives the allele, expected gene and HGNC ID, supplied transcript and gene identifiers, and reason. Confirmed targets for the same allele remain in the finding. Alleles outside the reporting regions contribute to neither count.

If a supplied HGNC ID disagrees with the HGNC ID mapped from the same consequence’s NCBI Gene ID, report generation stops for that sample. The workflow diagnostic identifies the sample, allele, transcript, supplied identifiers, and mapped HGNC ID.

For `ALT=C,G` and tumor `AD=80,15,5`, the G finding carries 80 reference reads, 5 alternate reads, and the second tumor AF value. Each gene lists the RefSeq consequences for that ALT. Missing measurements appear as `null` in JSON and `.` in HTML. PASS findings appear first, followed by eligible flagged findings with the caller’s original FILTER labels.

Each BAM is coordinate-sorted, contains only that sample's records, preserves its read-group headers and read tags, and retains duplicate reads with duplicate flags set. The final index supports regional BAM queries.

If adapter removal and length filtering leave no pairs for a sample, successful completion still produces a valid header-only BAM and its index. The read-group headers are retained, and regional queries return no records. Variant calling also produces a valid header-only VCF and tabix index for these no-call results. An empty row can also be combined with nonempty rows of the same sample. These empty results are distinct from a failed tool or invalid input.

Native Nextflow workflow outputs publish each completed BAM and index after indexing succeeds. A failed preprocessing, mapping, merging, duplicate-marking, or indexing task fails the workflow instead of publishing that sample as completed. A caller/filter failure leaves an already published BAM/index intact. A VCF/index publishes only after filtering completes. Other samples may already have completed; a failed run is not an atomic batch publication. Consult the reported task directory and its `.command.err`/`.command.out` files when diagnosing a failure.

Tool logs and Picard duplicate metrics remain in task work directories. Execution diagnostics are separate from the published BAM/index contract and use the native opt-in controls below.

## Execution diagnostics

Enable any combination of Nextflow's trace, execution report, timeline, and DAG using `-with-trace`, `-with-report`, `-with-timeline`, and `-with-dag`. None is enabled by default. For analysis, their native directory settings place generated artifacts under `<outdir>/execution/`, alongside `samples/`; reference preparation retains its own bundle contract and does not load these analysis settings.

Bare flags use Nextflow's default filenames. To choose predictable filenames, supply relative names:

```bash
nextflow run . -profile docker,test \
  --input /path/to/samples.csv \
  --reference_bundle /path/to/prepared-bundle \
  --knowledge_bundle /path/to/prepared-knowledge \
  --outdir /path/to/new-results \
  -with-trace trace.tsv \
  -with-report report.html \
  -with-timeline timeline.html \
  -with-dag dag.html
```

For two completed samples, this command publishes:

```text
new-results/
├── execution/
│   ├── trace.tsv
│   ├── report.html
│   ├── timeline.html
│   └── dag.html
└── samples/
    ├── S1/
    │   └── alignments/
    │       ├── S1.bam
    │       └── S1.bam.bai
    └── S2/
        └── alignments/
            ├── S2.bam
            └── S2.bam.bai
```

Use bare flags or relative diagnostic filenames; Nextflow rejects absolute diagnostic filenames when these directory settings are active. Use `--outdir` to choose the analysis output root. Native `-output-dir` or configuration `outputDir` settings that resolve to a different root are rejected because they would bypass the output-root validation. Existing site and resource settings remain configurable through `-c` and `-C`; keep output selection in `--outdir`. Default selection and explicit `--workflow oncohawk` use the same paths, including when launching from outside the checkout.

The selected output root is checked while loading analysis configuration, before native diagnostics can create or replace files. A root that already existed before invocation remains an error, even with diagnostics enabled. A failed invocation may leave execution diagnostics and already completed samples. It still fails overall, and it does not publish a failed sample as completed. Choose a new output root for another invocation instead of reusing the failed run's directory. Engine work directories, caches, and `.nextflow.log` retain their normal locations outside this publication layout.

This check also applies to read-only `nextflow config` inspection. Inspect analysis configuration from a launch directory without an existing `results` directory; inspection creates no output directory. An existing selected root causes a clear error without changing its contents. For example, run `nextflow config /absolute/path/to/oncohawk -profile slurm -flat` from a fresh temporary directory. Workflow selection and site/resource settings remain inspectable through the supported configuration files.

## Production with SLURM and Apptainer

The SLURM profile enables [community-style resource retries](resource-retries.md): one retry with growing resource requests, optional native caps, and standard configuration overrides. First-attempt allocations remain unchanged; ordinary local Docker behavior is unchanged.

Copy [the site example](../conf/site.example.config) and replace its queue/account and shared paths. This file contains only shared cluster settings. For the selected Oncohawk workflow, the `slurm` profile automatically loads [alignment process allocations](../conf/oncohawk_resources.config); copy these separately to customize CPU, memory, and time. Allocations for `READS_TRIM`, `READS_ALIGN`, `SAMPLE_ALIGNMENTS_MERGE`, `SAMPLE_DUPLICATES_MARK`, and `SAMPLE_BAM_INDEX` are illustrative, not measured requirements. Inputs, both bundles, work directory, output directory, and Apptainer cache must be accessible to the submission host and compute nodes.

```bash
mkdir -p .local
cp conf/site.example.config .local/site.config
cp conf/oncohawk_resources.config .local/alignment-resources.config
# Edit the shared site settings and alignment resource allocations for your cluster.
nextflow run . -profile slurm -c .local/site.config,.local/alignment-resources.config \
  --input /shared/PROJECT/samples.csv \
  --reference_bundle /shared/PROJECT/bundles/grch38-no-alt \
  --knowledge_bundle /shared/PROJECT/bundles/aml-mds \
  --outdir /shared/PROJECT/results/run-001
```

SLURM/Apptainer and Docker use the same workflow logic and pristine nf-core modules. Conda execution is unsupported. HPC checks are informal operator checks; HPC access, execution evidence, and sign-off never gate ticket or milestone completion. No production-cluster execution or full-reference resource measurement is claimed here.

## Modules and validation

The alignment modules `cutadapt`, `bwamem2/mem`, `samtools/merge`, `picard/markduplicates`, and `samtools/index` were installed with nf-core CLI **4.2.1**, pinned to upstream revision `20c6e6407f63748003b47f92837b64fb0a53ffa4` in [modules.json](../modules.json). Their upstream scripts and container pins remain unchanged; configuration and composition live outside them.

On 2026-11-01, a real public alignment run succeeded on the ARM64 development Mac using Docker's `linux/amd64` containers. The fixture used a 12-kb synthetic reference and one read pair; production resource sizing remains unmeasured. The executed task environments reported:

| Tool | Observed version |
| --- | --- |
| Cutadapt | 5.2 |
| bwa-mem2 | 2.2.1 |
| samtools in the mapping container | 1.22.1 |
| Picard | 3.5.0 |
| samtools in the final indexing container | 1.25 |

Run `python3 -m unittest discover -s tests -v` to exercise the public reference-preparation and alignment interfaces and their composition with real containers. The **Tests and validation** CI check runs the same suite. Tests assert observable BAM content and input/tool failures rather than private parser helpers.

On 2026-11-08, the readable-task-label regression failed against the old hash-only labels, then passed after the change using Nextflow 26.10.5, Java 21, and the pinned Docker images (65 seconds). It checks both processes' trace labels, distinct chunks sharing one read group, row-reordering stability, and the existing BAM/read-group/duplicate-marking assertions. Both pipeline-configuration tests also passed, along with Nextflow lint (existing deprecation warnings), Python compilation, and whitespace checks. The full suite, CI, and SLURM/Apptainer execution were not run for this change.

Adapter acceptance uses designed read sequences to check R1-only, R2-only, both-mate, omitted, and blank settings in final BAMs. It also checks regular 3′ matching, the 14/15-bp boundary after trimming, mate synchronization, supplementary sequence preservation, empty indexed BAMs, and malformed settings. Multiple-input acceptance covers sample isolation, read-group associations, duplicates across lanes within one library, independent libraries, repeated chunks of one read group, input reuse errors, and mixed row-local adapters through reference preparation and final BAM/index queries.
