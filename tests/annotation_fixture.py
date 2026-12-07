"""Inputs for exercising annotation-ready bundles with existing compact references."""

import gzip
from pathlib import Path

CACHE = Path(__file__).parent / "data/vep116/refseq-cache.tar.gz"
VEP_IMAGE = "community.wave.seqera.io/library/ensembl-vep_perl-math-cdf_htslib_gzip_tar:43f77a48cc79bf38"

# Four original columns from the HGNC quarterly archive dated 2026-10-06:
# the 40 curated HGNC IDs, plus example genes including an ambiguous NCBI ID.
HGNC = Path(__file__).parent / "data/hgnc-complete-set-excerpt.tsv"
HGNC_SHA256 = "c4a2340d58efe0e9a7ad8a6341df959b40cad6fdc6b2f235311391d442a44344"
HGNC_ARGUMENTS = ["--hgnc_complete_set", str(HGNC), "--hgnc_complete_set_sha256", HGNC_SHA256]


def annotation_arguments(directory, source, cache=CACHE):
    """Keep the original unmasked bases, with Ensembl primary-contig names."""
    data = gzip.decompress(source) if source.startswith(b"\x1f\x8b") else source
    lines = []
    for line in data.decode().splitlines():
        if line.startswith(">chr"):
            name, *description = line[1:].split(maxsplit=1)
            alias = "MT" if name == "chrM" else name[3:]
            line = ">" + alias + (" " + description[0] if description else "")
        lines.append(line)
    fasta = Path(directory) / "annotation.fa"
    fasta.write_text("\n".join(lines) + "\n")
    return ["--annotation_fasta", str(fasta), "--vep_cache", str(cache), *HGNC_ARGUMENTS]
