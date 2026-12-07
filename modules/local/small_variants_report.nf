process SMALL_VARIANTS_REPORT {
    tag { meta.sample }
    container 'python@sha256:a5bab0ff300f91231c2e68bf73a8a8d60762ac39ce1c50eaf6803e4c38a9062b'

    input:
    tuple val(meta), path(vcf)
    path genes
    path regions
    path mapping
    path builder
    path renderer

    output:
    tuple val(meta), path("${meta.sample}.small-variants.json"), path("${meta.sample}.html")

    script:
    """
    python3 '${builder}' '${meta.sample}' '${vcf}' '${genes}' '${regions}' '${mapping}' '${meta.sample}.small-variants.json'
    python3 '${renderer}' '${meta.sample}.small-variants.json' '${meta.sample}.html'
    """
}
