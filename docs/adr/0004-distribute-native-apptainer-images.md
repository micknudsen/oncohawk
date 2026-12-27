# Distribute native Apptainer images through GitHub Container Registry

For the initial release, Oncohawk distributes container images exclusively
as native Apptainer SIF files so sites can run the exact files tested in CI
without converting images locally. GitHub Actions tests new and reused images
and publishes new SIFs to GitHub Container Registry. The Conda package records
each image's immutable registry manifest digest for retrieval and its SIF
checksum for file verification.

At installation sites, reference preparation downloads images for indexing.
[A separate workflow](0015-separate-preparation-of-analysis-images.md)
stages images for sample analysis, which uses local SIF paths.

## Reuse across builds

Check each image's recipe independently in pull request CI, after merge, and
at release. Prefer a matching published SIF from GitHub Container Registry.
A new Oncohawk version alone never requires a new SIF.

If the registry has no match, pull request CI can reuse an unpublished SIF
cached by the same PR for the exact recipe fingerprint. Build only if neither
source has a match. Repeat verification and tests on every reused image.

This saves repeated builds while a PR evolves. Keep the temporary cache
confined to that PR. Release workflows must never publish an image from a
PR cache.

## What identifies a recipe

The recipe fingerprint covers the base image digest, Apptainer definition,
included files, Conda locks, target architecture, build options, and pinned
versions and binary checksums of Apptainer and `mksquashfs`. Pinning the build
tools makes an upgrade a reviewable change. Updating a shared pin changes
every recipe that uses it. Updating the CI runner alone leaves the recipes
unchanged.
