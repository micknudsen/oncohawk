# Reuse prepared bundles across Oncohawk releases

Each release specifies the exact bundle identities it expects so that unrelated
software updates can reuse expensive preparations. A bundle's source data,
definitions, and preparation software determine its identity. A knowledge
bundle also incorporates the identity of the reference bundle used to resolve
its definition.

## Sharing a reference across analysis presets

The analysis preset name does not contribute to reference bundle identity.
Within a configured bundle directory, all presets that require the same
reference identity share one prepared copy, including its indexes. For
example, if `aml` and `mds` resolve to the same reference, preparing the
second preset verifies and reuses the first preset's reference bundle.

## Immutable prepared bundles

Each bundle identity has its own directory. Preparation verifies and reuses
a matching completed bundle and never modifies it in place. A new identity
gets a separate directory so active analyses can finish with the original
inputs and earlier releases can still use them.

## Independence from source downloads

Together, the reference and knowledge bundles contain all reference and
knowledge data required for analysis. Operators can move the bundles or
remove downloaded source files without breaking analysis. This can cost
extra storage when a source file is also needed unchanged in a bundle.
The [required SIF images](0008-keep-downloads-in-bundle-preparation.md#container-images)
remain separate and must be available locally.
