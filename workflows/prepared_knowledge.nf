include { readBundleManifest; sha256 } from './bundle_files'

def preparedKnowledge(value, reference_manifest, verify_checksums) {
    def root = file(value, checkIfExists: true)
    def bundle = readBundleManifest(root.resolve('bundle.json'), 'Knowledge')
    if (!(bundle instanceof Map) || bundle.bundle_format != 'oncohawk_knowledge_bundle' || bundle.bundle_format_version != 2)
        error('Unsupported knowledge-bundle format; expected oncohawk_knowledge_bundle version 2. Rebuild explicitly with --workflow prepare_knowledge_bundle')
    def artifacts = [genes_sha256: root.resolve('genes.tsv'), reporting_regions_sha256: root.resolve('reporting_regions.bed')]
    (artifacts.keySet() + 'reference_manifest_sha256').each { field ->
        if (!(bundle[field] instanceof String) || !(bundle[field] ==~ /[0-9a-f]{64}/))
            error("Knowledge bundle requires a valid ${field} in bundle.json")
    }
    artifacts.each { field, path ->
        if (!path.isFile())
            error("Knowledge-bundle artifact missing: ${path.name}")
        if (verify_checksums && sha256(path) != bundle[field])
            error("Knowledge-bundle checksum mismatch: ${path.name}")
    }
    if (verify_checksums && sha256(reference_manifest) != bundle.reference_manifest_sha256)
        error('Knowledge-bundle reference pairing mismatch: reference bundle.json differs from the manifest used for knowledge preparation')
    return [genes: artifacts.genes_sha256, regions: artifacts.reporting_regions_sha256]
}
