# Oncohawk

Oncohawk is a gwflow project for tumor-only whole-genome analysis of
hematological cancers. The [first milestone](https://github.com/micknudsen/oncohawk/issues/1)
covers a synthetic sample from paired reads to exon depth.

Follow the [installed example](docs/first-prototype.md) to build the Conda
package, stage the synthetic data, and prepare both bundles and the
[analysis images](docs/first-prototype.md#prepare-the-analysis-images). Align paired
reads, mark duplicates per library, and report exon depth offline.
Compare each base with the supporting reads in the indexed sample BAM.

See [Contributing](CONTRIBUTING.md) for the development workflow, required
checks, and release safeguards.
