process KNOWLEDGE_BUNDLE_ASSEMBLE {
    container 'python@sha256:a5bab0ff300f91231c2e68bf73a8a8d60762ac39ce1c50eaf6803e4c38a9062b'
    cache 'deep'

    input:
    path table, stageAs: 'reviewed.tsv'
    path manifest, stageAs: 'reference.json'
    path packager

    output:
    path 'bundle/*'

    script:
    """
    python3 '${packager}' '${table}' '${manifest}'
    """
}
