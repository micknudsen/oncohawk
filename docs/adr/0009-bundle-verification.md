# Verify checksums during preparation and on request during analysis

Both bundle preparation workflows require full checksum verification.
Routine analysis starts and restarts skip full checksum scans to avoid
rereading large shared files before each run. Operators can request full
verification during analysis, for example after moving or restoring bundles.

| Check | Bundle preparation | Oncohawk analysis |
| --- | --- | --- |
| Manifest structure | Required | Required |
| Bundle identities and compatibility | Required | Required |
| Required files exist and are readable | Required | Required |
| Full file checksums | Required | On request |

Neither workflow stage compares file sizes against expected values. Routine
startup checks alone cannot establish that file contents are intact.
Analysis always follows the [no-download rule](0008-keep-downloads-in-bundle-preparation.md),
including when full verification is requested.
