def preparedReference(value, verify_checksums) {
    def root = file(value, checkIfExists: true)
    def manifest = root.resolve('bundle.json')
    if (!manifest.isFile())
        error('Reference bundle must contain bundle.json')
    def bundle
    try {
        bundle = new groovy.json.JsonSlurper().parseText(manifest.text)
    } catch (Exception ignored) {
        error('Reference bundle has malformed bundle.json; rebuild explicitly with --workflow prepare_reference_bundle')
    }
    if (!(bundle instanceof Map) || bundle.bundle_format_version != 4)
        error('Unsupported reference-bundle bundle_format_version; expected 4. Rebuild explicitly with --workflow prepare_reference_bundle to include the offline HGNC mapping')
    def annotation = bundle.annotation
    if (!(annotation instanceof Map) || annotation.software_version != '116.3' ||
        annotation.cache_version != 116 || annotation.species != 'homo_sapiens_refseq' ||
        annotation.assembly != 'GRCh38')
        error('Reference bundle requires compatible VEP 116.3 / RefSeq cache 116 for human GRCh38; rebuild with --workflow prepare_reference_bundle')
    if (bundle.fasta != 'reference.fa' || bundle.bwamem2_index != 'bwamem2/reference.fa' ||
        bundle.fasta_index != 'reference.fa.fai' || bundle.sequence_dictionary != 'reference.dict')
        error('Reference-bundle artifact paths do not match bundle_format_version 4')
    if (annotation.fasta != 'annotation/reference.fa' || annotation.fasta_index != 'annotation/reference.fa.fai' ||
        annotation.cache != 'annotation/cache' || annotation.synonyms != 'annotation/chr_synonyms.txt' ||
        annotation.compatibility != 'annotation/compatibility.json' ||
        annotation.ncbi_gene_to_hgnc != 'annotation/ncbi_gene_to_hgnc.tsv' ||
        !(annotation.refseq_version instanceof String) || !annotation.refseq_version.trim() ||
        !(annotation.mane_version instanceof String) || !annotation.mane_version.trim())
        error('Reference-bundle annotation paths or data versions are malformed; rebuild with --workflow prepare_reference_bundle')
    def artifacts = ['reference.fa', 'reference.fa.fai', 'reference.dict'] + ['.0123', '.amb', '.ann', '.bwt.2bit.64', '.pac']
        .collect { suffix -> "bwamem2/reference.fa${suffix}".toString() }
    artifacts += ['annotation/reference.fa', 'annotation/reference.fa.fai', 'annotation/chr_synonyms.txt',
                  'annotation/compatibility.json', 'annotation/resource_metadata.json', annotation.ncbi_gene_to_hgnc,
                  'annotation/cache/homo_sapiens_refseq/116_GRCh38/info.txt']
    if (!(bundle.checksums instanceof Map) || !bundle.checksums.keySet().containsAll(artifacts) ||
        bundle.checksums.any { relative, checksum ->
            !(relative instanceof String) || !(checksum instanceof String) || !(checksum ==~ /[0-9a-f]{64}/) ||
            relative.startsWith('/') || relative.tokenize('/').any { it in ['.', '..'] } || relative.contains('\\')
        })
        error('Reference bundle must checksum its FASTA, FASTA index, sequence dictionary and all five bwa-mem2 indexes, plus every annotation asset')
    bundle.checksums.keySet().each { relative ->
        def path = root.resolve(relative)
        if (!path.isFile())
            error("Reference-bundle artifact missing: ${relative}")
        if (verify_checksums) {
            def digest = java.security.MessageDigest.getInstance('SHA-256')
            new java.security.DigestInputStream(path.newInputStream(), digest).withCloseable { stream ->
                stream.transferTo(java.io.OutputStream.nullOutputStream())
            }
            if (digest.digest().encodeHex().toString() != bundle.checksums[relative])
                error("Reference-bundle checksum mismatch: ${relative}")
        }
    }
    def cache = root.resolve('annotation/cache/homo_sapiens_refseq/116_GRCh38')
    if (!cache.isDirectory())
        error('Reference-bundle RefSeq cache missing; rebuild with --workflow prepare_reference_bundle')
    def cache_files = java.nio.file.Files.walk(cache).withCloseable { paths ->
        paths.filter { java.nio.file.Files.isRegularFile(it) }.map { root.relativize(it).toString() }.toList()
    }
    if (!cache_files.any { it.endsWith('.gz') } || bundle.checksums.keySet() != (artifacts + cache_files).toSet())
        error('Reference-bundle cache contents do not match its checksum inventory; rebuild with --workflow prepare_reference_bundle')
    return [manifest: manifest, alignment_fasta: root.resolve('reference.fa'), bwamem2: root.resolve('bwamem2'),
            alignment_fai: root.resolve('reference.fa.fai'), alignment_dictionary: root.resolve('reference.dict'),
            annotation_fasta: root.resolve('annotation/reference.fa'), annotation_fai: root.resolve('annotation/reference.fa.fai'),
            annotation_cache: root.resolve(annotation.cache), annotation_cache_release: cache, annotation_synonyms: root.resolve(annotation.synonyms),
            annotation_compatibility: root.resolve(annotation.compatibility), gene_mapping: root.resolve(annotation.ncbi_gene_to_hgnc)]
}
