# Oncohawk

Oncohawk is a Nextflow workflow for tumor-only short-read DNA WGS analysis. It prepares a reusable **reference bundle** and aligns gzipped FASTQ pairs to produce one coordinate-sorted, indexed BAM per sample with duplicates marked and retained. A sample sheet can combine multiple samples, libraries, lanes, and FASTQ chunks, with optional adapter settings for each mate in each row. Read groups are preserved, and duplicate detection combines lanes within each library while keeping distinct libraries separate. Default analysis continues through tumor-only Mutect2 and FilterMutectCalls, producing an indexed compressed SNV/INDEL VCF per sample with PASS and rejected records retained. Offline VEP adds a separate indexed RefSeq consequence-annotated callset for every sample. A separate workflow prepares the curated AML/MDS knowledge bundle for expert review.

The [AML/MDS report acceptance record](docs/small-variant-report-acceptance.md) traces a known TP53 allele from reads to JSON and standalone HTML. The [annotation acceptance record](docs/variant-annotation-acceptance.md) maps the resource and consequence checks. The [small variant acceptance record](docs/small-variants-acceptance.md) describes the calling/filtering checks. The [milestone 1 acceptance record](docs/milestone-1-acceptance.md) maps the original scope to tests and recorded results as of 2026-11-01. The [architecture migration acceptance record](docs/architecture-migration-acceptance.md) tracks the later shared entrypoint, sample layout, and execution diagnostics separately.

Use Nextflow **26.10.7**, Java **21.0.13+9**, Python **3.12** for tests, and a running Docker installation for local development. Containers supply the bioinformatics tools; Conda execution is unsupported. The [reference-bundle guide](docs/reference-bundle.md) and [alignment guide](docs/alignment.md) describe inputs, outputs, runtime pins, and production use.

Run the compact acceptance tests from the checkout:

```bash
python3 -m unittest discover -s tests -v
```

These tests run real reference preparation, knowledge preparation, alignment, variant calling/filtering, offline annotation, per-sample reporting, and their composition with Docker through the public workflow interfaces. The `docker,test` profiles limit execution to compact fixtures; full-human-reference runs belong on the production cluster.

Launch the repository root with `nextflow run .`. Each invocation selects one workflow:

| Selection | Behavior | Default output directory |
| --- | --- | --- |
| Omit `--workflow`, or use `--workflow oncohawk` | Align reads, call and annotate small variants, and report findings using the prepared reference and knowledge bundles. | `results` |
| `--workflow prepare_reference_bundle` | Prepare a reusable reference bundle explicitly. | `reference` |
| `--workflow prepare_knowledge_bundle` | Prepare the AML/MDS knowledge bundle from the shipped table and a local reference bundle. | `knowledge` |

Unknown workflow names fail before tasks start. Prepare both bundles before launching analysis. Override the selected output root with `--outdir`; relative paths resolve from the launch directory. To launch elsewhere, replace `.` with the checkout path.

Pipeline parameter names are strict: unsupported names fail together before input
processing or task submission. This applies to command-line arguments,
`-params-file` files, and `params` in configuration files, including `-c` additions
and `-C` replacements that include the project configuration. Previously ignored
custom pipeline parameters now fail. Existing output-directory protection can
report an error first.

Use double dashes for pipeline parameters (`--workflow`, `--outdir`, `--input`)
and a single dash for native Nextflow options: **`-profile slurm`**, not
`--profile slurm`. Native options such as `-c`, `-C`, `-resume`, and diagnostic
flags retain their normal behavior.

All three workflows accept `workflow` and `outdir`. Analysis and knowledge preparation
both accept `reference_bundle` and `verify_bundle_checksums`. Analysis also requires
`input` and `knowledge_bundle`. Reference preparation accepts the [reference input,
download, checksum, and source-identity parameters](docs/reference-bundle.md#inputs-and-masking).

Root `main.nf` owns selection and publication; implementations live in `workflows/`. Root `nextflow.config` loads shared and selected-workflow settings from `conf/`, preserving process-selector isolation. Modules remain shared. The former `pipelines/reference` and `pipelines/alignment` entrypoints are removed.

Analysis publishes `<sample>.bam` and `<sample>.bam.bai` under `results/samples/<sample>/alignments/`. An `--outdir` override replaces only `results`, retaining that sample layout and the filenames. Native trace, execution report, timeline, and DAG diagnostics remain opt-in and, when enabled, go under `<outdir>/execution/`. Analysis also publishes `<sample>.mutect2.vcf.gz` and `<sample>.mutect2.vcf.gz.tbi` under `results/samples/<sample>/variants/`. It also publishes `<sample>.mutect2.vep.vcf.gz` and its `.tbi` in the same variants directory. Each sample’s `reports/` directory contains `<sample>.small-variants.json` and `<sample>.html`. Copy the HTML alone to read the report offline. PASS records are tumor-only candidates, not confirmed somatic variants. See [execution diagnostics](docs/alignment.md#execution-diagnostics) for commands and output protection.

Reference URLs use a persistent, integrity-checked download store, defaulting to `downloads` in the launch directory. Set `--downloads_dir /persistent/path` to share it across runs independently of Nextflow work directories and `-resume`. See [persistent downloads](docs/reference-bundle.md#persistent-downloads) for integrity, concurrency, and cluster setup.

Before the first official pipeline release, every commit may break functionality; backward compatibility is not maintained.

Prepare a bundle from your own small fixture:

```bash
nextflow run . --workflow prepare_reference_bundle -profile docker,test \
  --fasta /path/to/small.fa.gz \
  --exclusions_bed /path/to/exclusions.bed \
  --annotation_fasta /path/to/compatible-unmasked.fa.gz \
  --vep_cache /path/to/compatible-refseq116-cache.tar.gz \
  --outdir /path/to/new-bundle
```

Prepare the version 2 knowledge bundle for adult AML and MDS review. For an offline
run, have the pinned runtime and container image available locally. Use a fresh
output directory and the reference bundle from the preceding step. By default,
preparation checks the reference manifest, required paths, and file inventory.
Add `--verify_bundle_checksums` to have the launcher read each reference artifact
and compare its SHA-256 digest with the manifest before submitting the assembly task.
Both modes record the SHA-256 of the supplied reference manifest in the knowledge bundle.

```bash
NXF_OFFLINE=true nextflow run . --workflow prepare_knowledge_bundle -profile docker \
  --reference_bundle /path/to/new-bundle --outdir knowledge
less -S knowledge/genes.tsv
less -S knowledge/reporting_regions.bed
python3 -m json.tool knowledge/bundle.json
shasum -a 256 knowledge/genes.tsv knowledge/reporting_regions.bed /path/to/new-bundle/bundle.json
```

Compare the hashes, in order, with `genes_sha256`, `reporting_regions_sha256`, and
`reference_manifest_sha256` in the knowledge manifest. The last digest identifies
the exact reference manifest across directory moves.

The BED4 file gives the alignment contig, zero-based start, exclusive end, and
HGNC ID. Preparation uses the reference bundle's RefSeq cache, contig aliases,
and offline NCBI Gene ID to HGNC mapping. For each of the 40 targets it takes
the union of full known NM_/NR_ transcript spans, including introns and UTRs,
with zero flanking bases. Disjoint spans get separate rows. Overlapping genes
retain their own labels. Preparation fails if any target lacks usable coordinates.

Each reviewed [gene table](assets/knowledge/genes.tsv) row gives a disease, approved symbol,
HGNC ID, source group, citation, and alteration note. An em dash indicates that
the row has no additional note. The two ELN 2022 Table 4 groups contribute 16
diagnostic/actionable and 20 additional AML genes. The 31 MDS genes follow IPSS-M,
selected for prognostic assessment in the Danish ALG MDS guideline v2.1. Shared
genes have a row for each disease. The rows support expert review of SNVs and short
indels during initial diagnostic workup. For example, establishing the MDS
KMT2A-PTD finding requires evidence of a partial tandem duplication.

Analyze small paired-end fixtures using both prepared bundles. Add `--verify_bundle_checksums` to verify their artifacts and exact reference pairing before processing samples.

```bash
nextflow run . -profile docker,test \
  --input /path/to/samples.csv \
  --reference_bundle /path/to/new-bundle \
  --knowledge_bundle knowledge \
  --outdir /path/to/new-results
```

Use the [sample-sheet examples](docs/alignment.md#sample-sheet) for one pair or multiple samples and a fresh output directory. All pairs pass through Cutadapt; after optional row-local adapter removal, both mates must be at least 15 bp. Each input FASTQ may appear only once in the sheet.

The production `slurm` profile uses Apptainer and the same workflow and pristine nf-core modules. See the [site configuration example](conf/site.example.config) and [cluster instructions](docs/reference-bundle.md#production-with-slurm-and-apptainer). Formal acceptance uses local Docker and required CI; HPC checks are informal and never gate ticket or milestone completion.

Project scope and accepted decisions are in [requirements](docs/requirements.md), [design](docs/design.md), and the root [glossary](GLOSSARY.md).

Reference preparation produces format-4 bundles with a pinned offline NCBI Gene ID to HGNC ID mapping. Rebuild older bundles explicitly; there is no converter or automatic preparation during analysis. Production defaults acquire the NCBI alignment sources, Ensembl RefSeq cache, unmasked primary-assembly FASTA and dated HGNC complete set. Reference preparation derives the identifier mapping from that HGNC source. Compact custom references require compatible custom annotation inputs. See [offline consequence annotation](docs/alignment.md#offline-refseq-consequence-annotation).
