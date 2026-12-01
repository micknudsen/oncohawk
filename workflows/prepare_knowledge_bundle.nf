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
    KNOWLEDGE_BUNDLE_ASSEMBLE(file("${projectDir}/assets/knowledge/genes.tsv"), reference.manifest,
                              file("${projectDir}/bin/package_knowledge.py"))

    emit:
    bundle = KNOWLEDGE_BUNDLE_ASSEMBLE.out
}
