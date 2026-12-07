include { preparedReference } from './prepared_reference'
include { KNOWLEDGE_BUNDLE_ASSEMBLE } from '../modules/local/knowledge_bundle_assemble'

workflow PREPARE_KNOWLEDGE_BUNDLE {
    main:
    if (!params.reference_bundle)
        error('Knowledge preparation requires --reference_bundle')
    if (workflow.outputDir.exists())
        error('Knowledge bundle output directory already exists; choose a new --outdir')
    if (params.reference_bundle.toString() ==~ /(?i)^(?!file:)[a-z][a-z0-9+.-]*:\/\/.*/)
        error('Knowledge preparation requires a local --reference_bundle directory')
    reference = preparedReference(params.reference_bundle, params.verify_bundle_checksums.toString().toBoolean())
    manifest_sha256 = java.security.MessageDigest.getInstance('SHA-256').digest(reference.manifest.bytes).encodeHex().toString()
    KNOWLEDGE_BUNDLE_ASSEMBLE(file("${projectDir}/assets/knowledge/genes.tsv"), manifest_sha256,
                              reference.annotation_cache, reference.annotation_compatibility, reference.gene_mapping,
                              file("${projectDir}/bin/package_knowledge.py"), file("${projectDir}/bin/refseq_spans.pl"))

    emit:
    bundle = KNOWLEDGE_BUNDLE_ASSEMBLE.out
}
