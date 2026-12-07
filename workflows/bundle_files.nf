def readBundleManifest(manifest, kind) {
    if (!manifest.isFile())
        error("${kind} bundle must contain bundle.json")
    try {
        return new groovy.json.JsonSlurper().parseText(manifest.text)
    } catch (Exception ignored) {
        error("${kind} bundle has malformed bundle.json; rebuild explicitly with --workflow prepare_${kind.toLowerCase()}_bundle")
    }
}

def sha256(path) {
    def digest = java.security.MessageDigest.getInstance('SHA-256')
    new java.security.DigestInputStream(path.newInputStream(), digest).withCloseable { stream ->
        stream.transferTo(java.io.OutputStream.nullOutputStream())
    }
    return digest.digest().encodeHex().toString()
}
