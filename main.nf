include { PREPARE_KNOWLEDGE_BUNDLE } from './workflows/prepare_knowledge_bundle'
include { PREPARE_REFERENCE_BUNDLE } from './workflows/prepare_reference_bundle'
include { ONCOHAWK } from './workflows/oncohawk'

workflow {
    main:
    workflow_parameters = [
        oncohawk: ['input', 'reference_bundle', 'knowledge_bundle', 'verify_bundle_checksums'],
        prepare_knowledge_bundle: ['reference_bundle', 'verify_bundle_checksums'],
        prepare_reference_bundle: ['fasta', 'exclusions_bed', 'downloads_dir', 'download_ca_bundle',
            'fasta_sha256', 'exclusions_bed_sha256', 'fasta_identity', 'exclusions_bed_identity',
            'annotation_fasta', 'vep_cache', 'annotation_fasta_sha256', 'vep_cache_sha256',
            'annotation_fasta_identity', 'vep_cache_identity', 'hgnc_complete_set', 'hgnc_complete_set_sha256'],
    ]
    if (!workflow_parameters.containsKey(params.workflow))
        error("Unknown workflow '${params.workflow}'; choose oncohawk, prepare_reference_bundle or prepare_knowledge_bundle")
    supported = ['workflow', 'outdir'] + workflow_parameters[params.workflow]
    if (params.workflow == 'oncohawk') {
        if (!(params._oncohawk_output_path instanceof java.net.URI))
            error('Invalid internal output-directory state; do not override _oncohawk_output_path')
        supported += '_oncohawk_output_path'
    }
    unsupported = params.keySet().findAll { name -> !(name in supported) }.sort()
    if (unsupported) {
        correction = 'profile' in unsupported ? ' Use -profile (single dash) to select a Nextflow configuration profile.' : ''
        error("Unsupported pipeline parameters: ${unsupported.collect { name -> '--' + name }.join(', ')}.${correction}")
    }
    reference = channel.empty()
    knowledge = channel.empty()
    completed = channel.empty()
    reports = channel.empty()
    variants = channel.empty()
    if (params.workflow == 'prepare_knowledge_bundle') {
        PREPARE_KNOWLEDGE_BUNDLE()
        knowledge = PREPARE_KNOWLEDGE_BUNDLE.out.bundle.flatten()
    }
    if (params.workflow == 'prepare_reference_bundle') {
        PREPARE_REFERENCE_BUNDLE()
        reference = PREPARE_REFERENCE_BUNDLE.out.bundle.flatten()
    }
    if (params.workflow == 'oncohawk') {
        ONCOHAWK()
        completed = ONCOHAWK.out.samples
        variants = ONCOHAWK.out.variants
        reports = ONCOHAWK.out.reports
    }

    publish:
    knowledge_bundle = knowledge
    reference_bundle = reference
    samples = completed
    sample_reports = reports
    small_variants = variants
}

output {
    knowledge_bundle {
        path { artifact -> artifact >> artifact.name }
        mode 'copy'
        overwrite false
    }
    reference_bundle {
        path { artifact ->
            artifact >> artifact.name
        }
        mode 'copy'
        overwrite false
    }
    sample_reports {
        path { meta, _json, _html -> "samples/${meta.sample}/reports/" }
        mode 'copy'
        overwrite false
    }
    small_variants {
        path { meta, _vcf, _tbi -> "samples/${meta.sample}/variants/" }
        mode 'copy'
        overwrite false
    }
    samples {
        path { meta, _bam, _bai -> "samples/${meta.sample}/alignments/" }
        mode 'copy'
        overwrite false
    }
}
