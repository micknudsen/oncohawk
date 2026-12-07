process KNOWLEDGE_BUNDLE_ASSEMBLE {
    container 'python@sha256:a5bab0ff300f91231c2e68bf73a8a8d60762ac39ce1c50eaf6803e4c38a9062b'

    input:
    path table, stageAs: 'reviewed.tsv'
    val table_sha256
    val manifest_sha256
    path cache_dir, stageAs: 'cache'
    path compatibility, stageAs: 'compatibility.json'
    path mapping, stageAs: 'mapping.tsv'
    path packager
    path reader

    output:
    path 'bundle/*'

    script:
    """
    python3 '${packager}' '${table}' '${table_sha256}' '${manifest_sha256}' '${cache_dir}' '${compatibility}' '${mapping}' '${reader}'
    """
}
