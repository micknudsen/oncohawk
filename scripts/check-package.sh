#!/usr/bin/env bash
# Build once, then test two new environments outside the source tree.
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
out=$(realpath -m "${1:?provide a new directory outside the checkout}")
mkdir "$out"
cd "$out"
unset PYTHONPATH ONCOHAWK_DOWNLOADS ONCOHAWK_MIRROR ONCOHAWK_VERIFY_CHECKSUMS
git -C "$root" rev-parse HEAD > revision.txt
mkdir source
git -C "$root" archive HEAD pyproject.toml LICENSE conda-recipe src | tar -xf - -C source
# Freeze the qualified file digests and any immutable registry references.
for tool in bwa samtools cutadapt; do
    cp "$ONCOHAWK_IMAGES/$tool/image.json" "source/src/oncohawk/data/$tool.json"
done
channels=(--override-channels -c MOMA-AUH -c gwforg -c conda-forge)
conda build --no-anaconda-upload "${channels[@]}" --output-folder "$out/channel" source/conda-recipe
packages=("$out"/channel/noarch/oncohawk-*.conda)
test "${#packages[@]}" -eq 1
sha256sum "${packages[0]}" > artifact.sha256

# Ask for exact versions so a failed solve cannot silently choose an older release.
minimum=1.2.0
latest=$(python - <<'PYTHON'
import json
from urllib.request import urlopen
from packaging.version import Version

with urlopen("https://api.anaconda.org/package/MOMA-AUH/gwflow", timeout=60) as response:
    files = json.load(response)["files"]
versions = [Version(f["version"]) for f in files
            if "main" in f["labels"] and f["basename"].startswith(("noarch/", "linux-64/"))]
print(max(v for v in versions if v.major == 1 and not v.is_prerelease))
PYTHON
)
test -n "$latest"
for mode in minimum latest; do
    version=$minimum
    if [[ $mode == latest ]]; then version=$latest; fi
    prefix="$out/$mode"
    conda create -y -p "$prefix" -c "file://$out/channel" "${channels[@]}" \
        "gwflow==$version" oncohawk
    conda list --explicit --sha256 -p "$prefix" > "$mode.lock"
    grep -Fx "file://${packages[0]}#$(cut -d' ' -f1 artifact.sha256)" "$mode.lock"
    mkdir "run-$mode"
    (
        cd "run-$mode"
        conda run -p "$prefix" python -I -c 'import oncohawk, oncohawk.alignment, oncohawk.analysis, oncohawk.depth, oncohawk.downloads, oncohawk.images, oncohawk.knowledge, oncohawk.prepare_analysis, oncohawk.reference'
        conda run --no-capture-output -p "$prefix" python -I "$root/tests/acceptance.py"
    ) 2>&1 | tee "$mode.log"
done
