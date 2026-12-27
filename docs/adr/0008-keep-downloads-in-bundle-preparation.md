# Keep downloads in the three preparation workflows

Only reference, knowledge, and analysis image preparation may download
files. Sample analysis uses local files exclusively and stops
if a required input or image is missing. This keeps sample runs independent
of network and registry availability.

## Automatic downloads during preparation

Each preparation workflow automatically downloads the missing files it
needs from the sources specified by the release. All three verify the
[checksums](0009-bundle-verification.md) of downloaded files and any copies
supplied by the operator. Reuse matching files. On a mismatch, stop and
identify the affected file without overwriting it.

## Persistent download directory

All three preparation workflows share a configurable directory for downloaded
resources and SIFs across Oncohawk releases. Keep it separate from prepared
bundles and gwflow's managed work, results, and execution history. This
uses additional storage but lets preparation reuse verified downloads
after a workflow directory is removed. Analysis reads the required local
SIFs and gets all reference and knowledge data from the
[prepared bundles](0002-reuse-bundles-across-releases.md#independence-from-source-downloads).
It never writes to the download directory.

## Identifying downloads

Use the expected SHA-256 checksum of each resource or SIF file as its key
in the download directory. This lets releases share identical files and
keeps different versions of the same filename separate. Preserve the
human-readable filename, description, and source for each use in the
release metadata. For SIFs, the registry manifest digest selects the remote
image and the file checksum identifies the local copy.

## Concurrent downloads

Coordinate preparation runs with a lock per SHA-256 checksum, including
across nodes sharing the download directory. The lock holder checks for
an existing file before downloading. It downloads a missing file to a
temporary path, verifies its checksum, and atomically moves it into place.
Waiting runs then verify and reuse the completed file. This prevents
duplicate transfers and partial reads while allowing unrelated downloads
to proceed concurrently.

## Container images

Reference preparation downloads and verifies the SIFs it needs for indexing.
Knowledge preparation neither checks nor downloads SIFs.
[Analysis image preparation](0015-separate-preparation-of-analysis-images.md)
checks every distinct SIF needed for sample analysis across the selected
presets on every invocation and retrieves only missing images.

Use local SIF paths for analysis targets. With a registry reference,
[gwflow can pull a missing image during run, dry-run, or status](https://github.com/MOMA-AUH/gwflow/blob/v1.2.0/docs/reference.md#L1265-L1270).
An empty cache must never cause a download during analysis.

Store the images separately from the bundles. If only an analysis image
changes, an administrator can rerun `prepare_analysis` to stage it
without changing either [bundle identity](0002-reuse-bundles-across-releases.md)
or rebuilding either bundle.
