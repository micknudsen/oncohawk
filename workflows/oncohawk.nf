include { preparedKnowledge } from './prepared_knowledge'
include { SMALL_VARIANTS_REPORT } from '../modules/local/small_variants_report'
include { preparedReference } from './prepared_reference'
include { ENSEMBLVEP_VEP as VARIANT_CONSEQUENCES_ANNOTATE } from '../modules/nf-core/ensemblvep/vep/main'
include { CUTADAPT as READS_TRIM } from '../modules/nf-core/cutadapt/main'
include { BWAMEM2_MEM as READS_ALIGN } from '../modules/nf-core/bwamem2/mem/main'
include { SAMTOOLS_MERGE as SAMPLE_ALIGNMENTS_MERGE } from '../modules/nf-core/samtools/merge/main'
include { PICARD_MARKDUPLICATES as SAMPLE_DUPLICATES_MARK } from '../modules/nf-core/picard/markduplicates/main'
include { GATK4_MUTECT2 as VARIANTS_CALL } from '../modules/nf-core/gatk4/mutect2/main'
include { GATK4_FILTERMUTECTCALLS as VARIANTS_FILTER } from '../modules/nf-core/gatk4/filtermutectcalls/main'
include { SAMTOOLS_INDEX as SAMPLE_BAM_INDEX } from '../modules/nf-core/samtools/index/main'

def inputOptions(value, row_number) {
    def options = [:]
    if (!value?.trim())
        return options
    value.split(';', -1).each { entry ->
        def parts = entry.split('=', -1).collect { it.trim() }
        if (parts.size() != 2 || !parts[0] || !parts[1])
            error("Sample-sheet row ${row_number}: malformed options; expected nonempty key=value entries")
        def (key, sequence) = parts
        if (!(key in ['r1_adapter', 'r2_adapter']))
            error("Sample-sheet row ${row_number}: unknown option '${key}'")
        if (options.containsKey(key))
            error("Sample-sheet row ${row_number}: repeated option '${key}'")
        if (!(sequence ==~ /(?i)[ACGTRYSWKMBDHVN]+/))
            error("Sample-sheet row ${row_number}: ${key} must be a DNA IUPAC sequence")
        options[key] = sequence.toUpperCase()
    }
    return options
}

def fastqInput(value, sheet, field, row_number) {
    if (!value?.trim())
        error("Sample-sheet row ${row_number}: missing ${field}")
    def source = sheet.parent.resolve(value.trim()).normalize()
    if (!(source.name ==~ /[A-Za-z0-9][A-Za-z0-9_.-]*/) || !source.name.endsWith('.gz'))
        error("Sample-sheet row ${row_number}: ${field} must name one .gz file with a safe basename")
    def path = file(source, checkIfExists: true)
    if (!path.isFile())
        error("Sample-sheet row ${row_number}: ${field} must be a regular file")
    return path
}

def sampleInputs(table, sheet) {
    if (!table)
        error('Sample sheet is empty')
    def header = table[0].collect { value -> value.trim() }
    def required = ['sample', 'library', 'flowcell', 'lane', 'fastq_1', 'fastq_2']
    header.each { field ->
        if (header.count(field) != 1)
            error("Duplicate sample-sheet column '${field}'")
        if (!(field in required + ['options']))
            error("Unknown sample-sheet column '${field}'")
    }
    required.each { field ->
        if (!(field in header))
            error("Missing sample-sheet column '${field}'")
    }
    if (table.size() < 2)
        error('Sample sheet must contain at least one data row')
    def used_reads = [:]
    def sample_names = [:]
    table.drop(1).withIndex().collect { values, index ->
        def row_number = index + 2
        if (values.size() != header.size())
            error("Sample-sheet row ${row_number}: expected ${header.size()} columns, found ${values.size()}")
        def row = [header, values].transpose().collectEntries { key, value -> [key, value] }
        ['sample', 'library', 'flowcell', 'lane'].each { field ->
            def value = row[field]?.trim()
            if (!value)
                error("Sample-sheet row ${row_number}: missing ${field}")
            if (!(value ==~ /[A-Za-z0-9][A-Za-z0-9_.-]*/))
                error("Sample-sheet row ${row_number}: invalid ${field} identifier '${value}'")
            row[field] = value
        }
        def output_name = row.sample.toLowerCase(java.util.Locale.ROOT)
        if (sample_names.containsKey(output_name) && sample_names[output_name] != row.sample)
            error("Sample-sheet row ${row_number}: sample IDs '${sample_names[output_name]}' and '${row.sample}' differ only by case; output filenames must be distinct on case-insensitive filesystems")
        sample_names[output_name] = row.sample
        def options = inputOptions(row.options, row_number)
        def identity = groovy.json.JsonOutput.toJson([row.sample, row.library, row.flowcell, row.lane])
            .getBytes('UTF-8').encodeBase64().toString().replace('+', '-').replace('/', '_').replace('=', '')
        def platform_unit = "${row.flowcell.replace('.', '%2E')}.${row.lane.replace('.', '%2E')}"
        def group = "@RG\\tID:rg_${identity}\\tSM:${row.sample}\\tLB:${row.library}\\tPU:${platform_unit}"
        def reads = ['fastq_1', 'fastq_2'].collect { field -> fastqInput(row[field], sheet, field, row_number) }
        def real_reads = reads.collect { it.toRealPath().toString() }
        if (real_reads[0] == real_reads[1])
            error("Sample-sheet row ${row_number}: R1 and R2 must be distinct files")
        if (reads[0].name == reads[1].name)
            error("Sample-sheet row ${row_number}: R1 and R2 must have distinct basenames for staging")
        real_reads.each { path ->
            if (used_reads.containsKey(path))
                error("Sample-sheet row ${row_number}: FASTQ file already used in row ${used_reads[path]}; repeated or conflicting read-group assignment")
            used_reads[path] = row_number
        }
        def task_identity = groovy.json.JsonOutput.toJson([identity, real_reads])
        def task_id = java.security.MessageDigest.getInstance('SHA-256')
            .digest(task_identity.getBytes('UTF-8')).encodeHex().toString()
        def task_label = "${row.sample} / ${row.library} / ${row.flowcell} / ${row.lane} / ${task_id.take(12)}"
        [[id: "row_${task_id}".toString(), sample: row.sample, single_end: false, read_group: group,
          task_label: task_label.toString(),
          r1_adapter: options.r1_adapter, r2_adapter: options.r2_adapter],
         reads]
    }
}

workflow ONCOHAWK {
    main:
    if (!params.input || !params.reference_bundle || !params.knowledge_bundle)
        error('Analysis requires --input, --reference_bundle and --knowledge_bundle')
    output_path = params._oncohawk_output_path
    if (!(output_path instanceof java.net.URI))
        error('Invalid internal output-directory state; do not override _oncohawk_output_path')
    if (java.nio.file.Path.of(output_path) != workflow.outputDir)
        error('Analysis output selection must use --outdir; do not override native outputDir or -output-dir')
    verify_checksums = params.verify_bundle_checksums.toString().toBoolean()
    reference = preparedReference(params.reference_bundle, verify_checksums)
    knowledge = preparedKnowledge(params.knowledge_bundle, reference.manifest, verify_checksums)
    sheet = file(params.input, checkIfExists: true)
    inputs = channel.of(sheet)
        .splitCsv(quote: '"').toList()
        .map { table -> sampleInputs(table, sheet) }
        .flatMap { rows -> rows }
    READS_TRIM(inputs)
    READS_ALIGN(READS_TRIM.out.reads, channel.value([[id: 'reference'], reference.bwamem2]),
                channel.value([[id: 'reference'], reference.alignment_fasta]), true)
    sample_bams = READS_ALIGN.out.bam
        .map { meta, bam -> [[id: meta.sample, sample: meta.sample], bam] }
        .groupTuple()
        .map { meta, bams -> [meta, bams.sort { it.name }, []] }
    SAMPLE_ALIGNMENTS_MERGE(sample_bams, channel.value([[:], [], [], []]), '')
    SAMPLE_DUPLICATES_MARK(SAMPLE_ALIGNMENTS_MERGE.out.bam, channel.value([[:], [], []]))
    SAMPLE_BAM_INDEX(SAMPLE_DUPLICATES_MARK.out.bam)
    completed = SAMPLE_DUPLICATES_MARK.out.bam.join(SAMPLE_BAM_INDEX.out.index)

    VARIANTS_CALL(
        completed.map { meta, bam, bai -> [meta, [bam], [bai], []] },
        channel.value([[:], reference.alignment_fasta]), channel.value([[:], reference.alignment_fai, []]),
        channel.value([[:], reference.alignment_dictionary]), [], [], [], [], [], []
    )
    calls = VARIANTS_CALL.out.vcf.join(VARIANTS_CALL.out.tbi).join(VARIANTS_CALL.out.stats)
    VARIANTS_FILTER(
        calls.map { meta, vcf, tbi, stats -> [meta, vcf, tbi, stats, [], [], [], 0] },
        channel.value([[:], reference.alignment_fasta]), channel.value([[:], reference.alignment_fai]),
        channel.value([[:], reference.alignment_dictionary])
    )

    filtered = VARIANTS_FILTER.out.vcf.join(VARIANTS_FILTER.out.tbi)
    VARIANT_CONSEQUENCES_ANNOTATE(
        filtered.map { meta, vcf, _tbi -> [meta, vcf, []] },
        'GRCh38', 'homo_sapiens', '116', channel.value([[:], reference.annotation_cache]),
        channel.value([[:], reference.annotation_fasta]), channel.value([reference.annotation_fai, reference.annotation_synonyms]), [[], []]
    )

    SMALL_VARIANTS_REPORT(VARIANT_CONSEQUENCES_ANNOTATE.out.vcf, knowledge.genes, knowledge.regions,
                          reference.gene_mapping, projectDir.resolve('bin/small_variant_report.py'),
                          projectDir.resolve('bin/render_small_variants.py'))

    emit:
    reports = SMALL_VARIANTS_REPORT.out
    samples = completed
    variants = filtered.mix(VARIANT_CONSEQUENCES_ANNOTATE.out.vcf.join(VARIANT_CONSEQUENCES_ANNOTATE.out.tbi))
}
